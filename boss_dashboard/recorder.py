from __future__ import annotations

import asyncio
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Callable


class FfmpegUnavailable(RuntimeError):
    pass


class StreamRecorder:
    """直接录制直播流。原始 TS 文件保留，MP4 只作为便于回放的副本。"""

    def __init__(self, ffmpeg: str = "ffmpeg"):
        if shutil.which(ffmpeg) is None:
            raise FfmpegUnavailable("未找到 ffmpeg，请安装 FFmpeg 并加入 PATH")
        self.ffmpeg = ffmpeg

    async def record(self, stream_url: str, raw_path: Path,
                     stop_event: asyncio.Event,
                     on_log: Callable[[str], None] | None = None) -> Path:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-reconnect", "1",
               "-reconnect_streamed", "1", "-reconnect_delay_max", "10", "-i", stream_url,
               "-c", "copy", "-f", "mpegts", str(raw_path)]
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )

        async def drain_stderr() -> None:
            if process.stderr is None:
                return
            while True:
                line = await process.stderr.readline()
                if not line:
                    break
                if on_log:
                    on_log(line.decode(errors="replace").rstrip())

        stderr_task = asyncio.create_task(drain_stderr())
        stop_task = asyncio.create_task(stop_event.wait())
        process_task = asyncio.create_task(process.wait())
        try:
            done, _ = await asyncio.wait((stop_task, process_task), return_when=asyncio.FIRST_COMPLETED)
            if process_task in done and not stop_event.is_set():
                await stderr_task
                raise RuntimeError(f"ffmpeg 录制进程提前退出，退出码 {process.returncode}")
        finally:
            stop_task.cancel()
            if process.returncode is None:
                process.send_signal(signal.SIGINT)
                try:
                    await asyncio.wait_for(process_task, timeout=15)
                except asyncio.TimeoutError:
                    process.kill()
                    await process_task
            elif not process_task.done():
                await process_task
            await stderr_task
        if process.returncode not in (0, 255, -signal.SIGINT):
            raise RuntimeError(f"ffmpeg 录制失败，退出码 {process.returncode}")
        return raw_path

    async def remux_mp4(self, raw_path: Path, mp4_path: Path) -> Path:
        mp4_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-y", "-i", str(raw_path),
               "-c", "copy", "-movflags", "+faststart", str(mp4_path)]
        result = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                       stderr=asyncio.subprocess.PIPE)
        _, stderr = await result.communicate()
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg 转码失败: {stderr.decode(errors='replace')}")
        return mp4_path

