"""从本地录像提取整秒画面，按录制时间保存索引和带时间码的联系表。"""

from __future__ import annotations

import asyncio
import json
import math
import tempfile
from contextlib import suppress
from pathlib import Path

from . import processing


_BLOCK_SECONDS = 300
_SHEET_SIZE = 12


async def _capture(*args: str) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"未找到 {args[0]}，请安装完整的 FFmpeg") from exc
    try:
        stdout, stderr = await process.communicate()
    except asyncio.CancelledError:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        await process.communicate()
        raise
    if process.returncode:
        raise RuntimeError(f"无法读取录像画面，{stderr.decode(errors='replace')[-500:].strip()}")
    return stdout


def _windows(events: list[float], start: int) -> list[list[int]]:
    """把密集或相邻事件合并成一段，避免 FFmpeg 命令随事件数量增长。"""
    windows: list[list[int]] = []
    for event in events:
        center = round(event) - start
        left, right = max(0, center - 30), min(_BLOCK_SECONDS - 1, center + 30)
        if left > right:
            continue
        if windows and left <= windows[-1][1] + 1:
            windows[-1][1] = right
        else:
            windows.append([left, right])
    return windows


def _publish_json(path: Path, value: object) -> None:
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / path.name
        temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)


def _keep_distinct(candidates: Path, folder: Path, start: int, previous: Path | None) -> list[dict]:
    from PIL import Image, ImageChops, ImageStat

    def preview(path: Path):
        with Image.open(path) as image:
            return image.convert("RGB").resize((48, 48), Image.Resampling.BOX)

    last = preview(previous) if previous else None
    kept = []
    for path in sorted(candidates.glob("*.jpg")):
        if not 0 <= int(path.stem) < _BLOCK_SECONDS:
            continue
        frame = preview(path)
        if last is not None:
            change = ImageStat.Stat(ImageChops.difference(frame, last))
            if max(change.mean) < 2.0:
                continue
        second = start + int(path.stem)
        name = f"frame-{second:08d}.jpg"
        path.replace(folder / name)
        kept.append({"time": second, "file": name})
        last = frame
    return kept


def _sheets(folder: Path, frames: list[dict]) -> None:
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    with Image.open(folder / frames[0]["file"]) as sample:
        portrait = sample.height > sample.width
    width, height, columns = (190, 320, 4) if portrait else (320, 180, 3)
    font = ImageFont.load_default(size=19)
    with tempfile.TemporaryDirectory(dir=folder) as work:
        for page, offset in enumerate(range(0, len(frames), _SHEET_SIZE), 1):
            batch = frames[offset:offset + _SHEET_SIZE]
            rows = math.ceil(len(batch) / columns)
            cell_w, cell_h = width + 12, height + 38
            sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), "#111827")
            draw = ImageDraw.Draw(sheet)
            for i, frame in enumerate(batch):
                left, top = (i % columns) * cell_w + 6, (i // columns) * cell_h + 6
                with Image.open(folder / frame["file"]) as image:
                    sheet.paste(ImageOps.pad(image, (width, height), color="#070b10"), (left, top))
                minutes, second = divmod(frame["time"], 60)
                hour, minute = divmod(minutes, 60)
                draw.text((left + 3, top + height + 4), f"{hour:02}:{minute:02}:{second:02}",
                          fill="white", font=font)
            target = Path(work) / f"sheet-{page:04d}.jpg"
            sheet.save(target, quality=90)
            target.replace(folder / target.name)


async def extract_frames(video: Path, directory: Path, interval: int, events: list[float]) -> list[dict]:
    """每 interval 秒和切镜时抽帧，事件前后 30 秒内每秒取样，再去掉近似重复画面。"""
    if not isinstance(interval, int) or interval < 1:
        raise ValueError("抽帧间隔必须为正整数秒")
    events = sorted(t for t in events if math.isfinite(t) and t >= 0)
    folder = directory / "frames"
    folder.mkdir(parents=True, exist_ok=True)
    stat = video.stat()
    source = [video.name, stat.st_size, stat.st_mtime_ns, interval]
    probe = await _capture("ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
                           "-select_streams", "v:0",
                           "-show_entries", "stream=index:format=duration", "-of", "json", str(video))
    info = json.loads(probe)
    if not info.get("streams"):
        raise RuntimeError("录像中没有视频轨道，无法抽帧")
    try:
        duration = math.ceil(float(info["format"]["duration"]))
    except (KeyError, ValueError, OverflowError) as exc:
        raise RuntimeError("无法读取录像时长，请检查 MP4 是否已完整归档") from exc

    frames: list[dict] = []
    pending = folder / ".sheets-pending"
    blocks = range(0, duration, _BLOCK_SECONDS)
    for index, start in enumerate(blocks):
        processing.update("frames", f"正在筛选第 {index+1} 段录像的画面，共 {len(blocks)} 段",
                          index, len(blocks))
        windows = _windows(events, start)
        previous = frames[-1]["file"] if frames else None
        settings = [source, start, windows, previous]
        checkpoint = folder / f".block-{start:08d}.json"
        if checkpoint.is_file():
            block = json.loads(checkpoint.read_text(encoding="utf-8"))
            if block["settings"] == settings and all(
                (folder / row["file"]).is_file() for row in block["frames"]
            ):
                frames.extend(block["frames"])
                continue
        # fps 设置时间基为 1 秒，frame_pts 文件名即当前片段中的采样秒数。
        rules = [f"not(mod(t+{start},{interval}))", "gt(scene,0.30)"]
        rules.extend(f"between(t,{left},{right})" for left, right in windows)
        filters = ("fps=1:round=up:eof_action=pass,"
                   "scale=512:512:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                   f"select='{'+'.join(rules)}'")
        pending.touch()
        with tempfile.TemporaryDirectory(dir=folder) as work:
            await _capture(
                "ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "2",
                "-protocol_whitelist", "file,pipe",
                "-ss", str(start), "-t", str(_BLOCK_SECONDS), "-i", str(video),
                "-map", "0:v:0", "-an", "-vf", filters, "-fps_mode", "vfr",
                "-frame_pts", "1", "-q:v", "3", str(Path(work) / "%08d.jpg"),
            )
            kept = await asyncio.to_thread(_keep_distinct, Path(work), folder, start,
                                           folder / previous if previous else None)
        _publish_json(checkpoint, {"settings": settings, "frames": kept})
        frames.extend(kept)
    if not frames:
        raise RuntimeError("未提取到有效画面，请检查视频轨道")
    processing.update("frames", f"正在整理 {len(frames)} 张关键帧", len(blocks), len(blocks))
    index = folder / "index.json"
    pages = math.ceil(len(frames) / _SHEET_SIZE)
    if pending.exists() or not index.exists() or any(
        not (folder / f"sheet-{page:04d}.jpg").is_file() for page in range(1, pages + 1)
    ):
        await asyncio.to_thread(_sheets, folder, frames)
        _publish_json(index, frames)
        pending.unlink(missing_ok=True)
    return frames
