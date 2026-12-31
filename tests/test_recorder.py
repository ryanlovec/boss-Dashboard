import asyncio
import shutil
import subprocess
from contextlib import suppress
from pathlib import Path

import pytest

from boss_dashboard.recorder import StreamRecorder


@pytest.fixture
def media(tmp_path: Path) -> Path:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("需安装 FFmpeg 和 ffprobe 才能进行真实媒体测试")
    source = tmp_path / "输入.ts"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "8", "-c:v", "mpeg2video",
        "-c:a", "aac", "-f", "mpegts", str(source),
    ], check=True)
    return source


def duration(path: Path) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-of", "csv=p=0", "-show_entries", "format=duration",
        str(path),
    ]))


def test_natural_eof_and_atomic_remux(media: Path):
    async def run():
        recorder = StreamRecorder()
        root = media.parent / "主播 A's"
        first, second = root / "原始.ts", root / "续录.ts"
        out = root / "归档.mp4"
        for part in (first, second):
            assert await recorder.record(str(media), part, asyncio.Event()) == part
        original = first.read_bytes()
        with pytest.raises(FileExistsError):
            await recorder.record(str(media), first, asyncio.Event())
        assert first.read_bytes() == original
        assert await recorder.remux_mp4(first, out) == out
        assert duration(out) == pytest.approx(8, abs=0.2)
        empty = root / "空.ts"
        empty.touch()
        assert await recorder.remux_parts([first, empty, second], out) == out
        assert duration(out) == pytest.approx(16, abs=0.3)
        saved = out.read_bytes()
        broken = root / "损坏.ts"
        broken.write_bytes(b"broken")
        with pytest.raises(RuntimeError, match="转封装"):
            await recorder.remux_parts([first, broken], out)
        with pytest.raises(RuntimeError, match="非空"):
            await recorder.remux_parts([empty, root / "缺失.ts"], out)
        with pytest.raises(ValueError):
            await recorder.remux_mp4(first, first)
        assert first.read_bytes() == original and out.read_bytes() == saved
        assert set(root.iterdir()) == {first, second, out, empty, broken}

    asyncio.run(run())


@pytest.mark.parametrize("cancel", [True, False])
def test_http_stop_and_cancel(media: Path, cancel: bool):
    async def stream(_reader, writer):
        try:
            await _reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: video/mp2t\r\n\r\n")
            data = media.read_bytes()
            while True:
                for i in range(0, len(data), 32768):
                    writer.write(data[i:i + 32768])
                    await writer.drain()
                    await asyncio.sleep(0.02)
        except ConnectionError:
            pass
        finally:
            writer.close()

    async def run():
        server = await asyncio.start_server(stream, "127.0.0.1", 0)
        async with server:
            url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/live.ts"
            stop = asyncio.Event()
            raw = media.parent / "录制.ts"
            task = asyncio.create_task(StreamRecorder().record(url, raw, stop))
            while not task.done() and (not raw.exists() or raw.stat().st_size < 65536):
                await asyncio.sleep(0.02)
            assert not task.done()
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                stop.set()
                assert await task == raw
            assert duration(raw) > 0
            raw.rename(raw.with_name("已关闭.ts"))

    asyncio.run(asyncio.wait_for(run(), 12))


def test_http_retry_and_no_credentials_in_logs(media: Path):
    attempts = 0

    async def stream(reader, writer):
        nonlocal attempts
        await reader.readuntil(b"\r\n\r\n")
        attempts += 1
        if attempts == 1:
            writer.write(b"HTTP/1.1 503 Unavailable\r\nContent-Length: 0\r\n\r\n")
        elif attempts == 2:
            data = media.read_bytes()
            writer.write(f"HTTP/1.1 200 OK\r\nContent-Length: {len(data)}\r\n\r\n".encode())
            writer.write(data)
        else:
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        with suppress(ConnectionError):
            await writer.drain()
        writer.close()

    async def run():
        server = await asyncio.start_server(stream, "127.0.0.1", 0)
        async with server:
            url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/live.ts?token=secret"
            recorder = StreamRecorder()
            logs = []
            raw = media.parent / "重连.ts"
            assert await recorder.record(url, raw, asyncio.Event(), logs.append) == raw
            assert duration(raw) == pytest.approx(8, abs=0.2)
            with pytest.raises(RuntimeError) as error:
                await recorder.record(url, media.parent / "失败.ts", asyncio.Event(), logs.append)
            assert attempts == 3
            assert "secret" not in str(logs) + str(error.value)
            assert any("拒绝" in message for message in logs)

    asyncio.run(asyncio.wait_for(run(), 12))
