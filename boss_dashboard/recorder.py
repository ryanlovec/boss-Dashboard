from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO, Callable


class FfmpegUnavailable(RuntimeError):
    pass


# FFmpeg 可能在任意日志行回显签名地址、请求头或 Cookie。只对外提供已知故障分类。
_MESSAGES = {
    b"will reconnect": "网络中断，FFmpeg 正在重连",
    b"403 forbidden": "直播流访问被拒绝，请重新获取授权地址",
    b"404 not found": "找不到直播流，请重新检测直播间",
    b"timed out": "连接直播流超时",
    b"connection refused": "直播流连接被拒绝",
    b"no space left": "磁盘空间不足",
    b"invalid data": "媒体数据无效",
}


async def _read_diagnostics(stderr: asyncio.StreamReader,
                            on_log: Callable[[str], None] | None) -> str:
    last = ""
    while chunk := await stderr.read(8192):
        data = chunk.lower()
        for marker, message in _MESSAGES.items():
            if marker in data and message != last:
                last = message
                if on_log:
                    on_log(message)
    return last


async def _run(cmd: list[str], action: str, *, output: BinaryIO | None = None,
               stop_event: asyncio.Event | None = None,
               on_log: Callable[[str], None] | None = None) -> None:
    isolation = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                 if os.name == "nt" else {"start_new_session": True})
    process = await asyncio.create_subprocess_exec(
        *cmd, stdin=asyncio.subprocess.PIPE, stdout=output or asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE, **isolation,
    )
    diagnostics = asyncio.create_task(_read_diagnostics(process.stderr, on_log))
    exited = asyncio.create_task(process.wait())
    stop = asyncio.create_task(stop_event.wait()) if stop_event is not None else None
    try:
        await asyncio.wait([exited, stop] if stop else [exited],
                           return_when=asyncio.FIRST_COMPLETED)
    finally:
        if stop:
            stop.cancel()
        # q 让 FFmpeg 刷新缓冲并关闭输出，Windows 和 macOS 均不依赖终端信号。
        try:
            if process.returncode is None:
                with suppress(BrokenPipeError, ConnectionResetError):
                    process.stdin.write(b"q\n")
                    await process.stdin.drain()
                await asyncio.wait([exited], timeout=8)
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            process.stdin.close()
            code = await exited
            detail = await diagnostics
    if code != 0:
        reason = f"，{detail}" if detail else ""
        raise RuntimeError(f"FFmpeg {action}失败，退出码 {code}{reason}")


class StreamRecorder:
    """直接录制直播流。原始 TS 文件保留，MP4 只作为便于回放的副本。"""

    def __init__(self, ffmpeg: str = "ffmpeg"):
        if shutil.which(ffmpeg) is None:
            raise FfmpegUnavailable("未找到 ffmpeg，请安装 FFmpeg 并加入 PATH")
        self.ffmpeg = ffmpeg

    async def record(self, stream_url: str, raw_path: Path,
                     stop_event: asyncio.Event,
                     on_log: Callable[[str], None] | None = None) -> Path:
        if stop_event.is_set():
            raise RuntimeError("录制已停止，未收到媒体数据")
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-stdin"]
        if stream_url.lower().startswith(("http://", "https://")):
            # 仅重连异常断线，正常 EOF 交给监控服务判定是否已下播。
            cmd += ["-rw_timeout", "10000000", "-reconnect", "1",
                    "-reconnect_streamed", "1", "-reconnect_on_network_error", "1",
                    "-reconnect_on_http_error", "5xx", "-reconnect_delay_max", "4"]
        cmd += ["-i", stream_url, "-c", "copy", "-f", "mpegts",
                "-flush_packets", "1", "pipe:1"]
        # 独占创建后将文件句柄交给子进程，避免并发检查与打开之间覆盖原件。
        with raw_path.open("xb") as output:
            await _run(cmd, "录制", output=output, stop_event=stop_event, on_log=on_log)
        if raw_path.stat().st_size == 0:
            raise RuntimeError("FFmpeg 录制未收到媒体数据")
        return raw_path

    async def remux_mp4(self, raw_path: Path, mp4_path: Path) -> Path:
        return await self.remux_parts([raw_path], mp4_path)

    async def remux_parts(self, parts: list[Path], mp4_path: Path) -> Path:
        sources = [p.absolute() for p in parts if p.is_file() and p.stat().st_size]
        if not sources:
            raise RuntimeError("没有可归档的非空 TS 片段")
        directory = sources[0].parent
        if any(p.parent != directory or p.suffix.lower() != ".ts" for p in sources):
            raise ValueError("录制片段必须是同一目录的 TS 文件")
        if mp4_path.suffix.lower() != ".mp4":
            raise ValueError("归档目标必须是 MP4 文件")
        mp4_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=mp4_path.parent) as work:
            target = Path(work).absolute() / "archive.mp4"
            cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-xerror"]
            if len(sources) == 1:
                cmd += ["-i", str(sources[0])]
            else:
                manifest = Path(work).absolute() / "parts.ffconcat"
                lines = []
                for part in sources:
                    path = part.as_posix()
                    if "\n" in path or "\r" in path:
                        raise ValueError("片段路径不能包含换行符")
                    escaped = path.replace("'", "'\\''")
                    lines.append(f"file 'file:{escaped}'\n")
                manifest.write_text("".join(lines), encoding="utf-8")
                cmd += ["-f", "concat", "-safe", "0", "-i", str(manifest)]
            cmd += ["-c", "copy", "-movflags", "+faststart", str(target)]
            await _run(cmd, "转封装")
            if not target.is_file() or not target.stat().st_size:
                raise RuntimeError("FFmpeg 转封装未生成有效 MP4")
            target.replace(mp4_path)
        return mp4_path
