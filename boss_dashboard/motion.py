"""本机连续姿态采样。缓存测量值，跨分段合并动作，不向外部服务传图。"""
from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import tempfile
from pathlib import Path

from . import processing, vision

_BLOCK = 300
_ROOT = Path(__file__).resolve().parents[1]


def _command() -> list[str]:
    bundle = os.getenv("BOSS_DESKTOP_BUNDLE")
    app = Path(bundle) if bundle else _ROOT / "dist/新天众梦AI主播蒸馏平台.app"
    helper = app / "Contents/MacOS/BodyVision"
    source = _ROOT / "scripts/body-vision.swift"
    if bundle or (helper.is_file() and helper.stat().st_mtime_ns >= source.stat().st_mtime_ns):
        return [str(helper)]
    # 从源码直接启动服务时可能还没有构建过 .app。
    return ["/usr/bin/xcrun", "swift", str(source)]


async def _extract(video: Path, work: Path, start: int, step: int) -> list[tuple[float, Path]]:
    # 每个时间格只取第一张实际存在的画面。使用毫秒 PTS，断流缺口不复制上一帧。
    filters = (f"select='isnan(prev_selected_t)+gt(floor(t/{step}),floor(prev_selected_t/{step}))',"
               "scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2")
    await vision._capture(
        "ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "2",
        "-protocol_whitelist", "file,pipe", "-ss", str(start), "-t", str(_BLOCK),
        "-i", str(video), "-map", "0:v:0", "-an", "-vf", filters, "-fps_mode", "vfr",
        "-enc_time_base", "1:1000", "-frame_pts", "1", "-q:v", "3", str(work / "%08d.jpg"),
    )
    return [(start + int(path.stem) / 1000, path) for path in sorted(work.glob("*.jpg"))]


async def _observe(video: Path, existing: dict, start: int, end: float, step: int) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        times = range(start, math.ceil(end), step)
        if all(t in existing and existing[t].is_file() for t in times):
            batch = [(float(t), existing[t]) for t in times]
        else:
            batch = await _extract(video, Path(tmp), start, step)
        batch = [(t, path) for t, path in batch if start <= t < end]
        if not batch:
            return []
        data = await vision._capture(*_command(), *(str(path) for _, path in batch))
        rows = json.loads(data)
        if len(rows) != len(batch):
            raise ValueError("动作样本与画面数量不一致")
        return [dict(row, time=t) for row, (t, _) in zip(rows, batch)]


async def _measure(video: Path, folder: Path, frames: list[dict], duration: float, step: int) -> list[dict]:
    stat = video.stat()
    source = [1, video.name, stat.st_size, stat.st_mtime_ns, duration, step]
    existing = {frame["time"]: folder / "frames" / frame["file"] for frame in frames
                if Path(frame["file"]).name == frame["file"]}
    cache = folder / ".motion"
    cache.mkdir(exist_ok=True)
    observations = []
    blocks = range(0, math.ceil(duration), _BLOCK)
    for index, start in enumerate(blocks):
        processing.update("motion", f"正在分析第 {index+1} 段录像的动作，共 {len(blocks)} 段",
                          index, len(blocks))
        checkpoint = cache / f"block-{start:08d}.json"
        if checkpoint.is_file():
            try:
                saved = json.loads(checkpoint.read_text(encoding="utf-8"))
                if saved["source"] == source:
                    observations.extend(saved["rows"])
                    continue
            except (KeyError, ValueError, TypeError):
                pass
        end = min(start + _BLOCK, duration)
        rows = await asyncio.wait_for(_observe(video, existing, start, end, step), timeout=300)
        if rows:
            vision._publish_json(checkpoint, {"source": source, "rows": rows})
        observations.extend(rows)
    processing.update("motion", f"正在整理 {len(observations)} 个动作采样点", len(blocks), len(blocks))
    return observations


def _postures(row: dict) -> set[str]:
    labels = set()
    if row.get("raised"):
        labels.add("抬手")
    if row.get("together"):
        labels.add("展示动作候选")
    if abs(row.get("yaw", 0)) >= 0.45:
        labels.add("转头候选")
    # 鼻尖接近肩线，且脸有俯仰角或鼻尖已低至肩线附近。仅凭俯仰角无法区分方向。
    height = row.get("head", 1)
    if height <= 0.08 or (height <= 0.20 and abs(row.get("pitch", 0)) >= 0.22):
        labels.add("低头候选")
    return labels


def _timeline(rows: list[dict], duration: float, step: int) -> tuple[list[dict], list[dict]]:
    """静态姿势至少连续两次才记录。无人前须有可靠单人画面，口型只比较相邻正脸。"""
    samples = []
    breaks = set()
    previous = {}
    prior_labels = set()
    seen = False
    for i, row in enumerate(rows):
        t, people = row["time"], row["people"]
        next_time = rows[i + 1]["time"] if i + 1 < len(rows) else duration
        sample = dict(time=t, end=min(t + step, next_time, duration), people=people,
                      reliable=people == 1 and "center" in row, labels=[])
        if (not previous or t - previous["time"] > step + 0.2 or
                ("center" in row and "center" in previous and abs(row["center"] - previous["center"]) > 0.25)):
            breaks.add(i)
            seen = False
            prior_labels = set()

        if people == 1 and "center" in row:
            labels = _postures(row)
            if seen and "mouth" in previous and "mouth" in row and abs(row["mouth"] - previous["mouth"]) >= 0.06:
                sample["labels"].append("口型变化")
            seen = True
        elif people == 0 and seen:
            labels = {"离镜候选"}
        else:
            labels = set()
            seen = False

        for name in sorted(prior_labels & labels):
            if name not in samples[-1]["labels"]:
                samples[-1]["labels"].append(name)
            sample["labels"].append(name)
        samples.append(sample)
        prior_labels, previous = labels, row

    totals = {}
    for i, sample in enumerate(samples):
        for name in sample["labels"]:
            item = totals.setdefault(name, dict(name=name, count=0, seconds=0.0))
            if i in breaks or name not in samples[i-1]["labels"]:
                item["count"] += 1
            item["seconds"] += sample["end"] - sample["time"]
    for item in totals.values():
        item["seconds"] = round(item["seconds"], 3)
    return samples, list(totals.values())


async def analyze(video: Path, folder: Path, frames: list[dict], duration: float) -> dict:
    """按录像秒数取样，失败时仍可继续文字和音频复盘。"""
    def unavailable(message: str) -> dict:
        return dict(source="未检测", message=message, sample_count=0, samples=[], summary=[])

    if sys.platform != "darwin":
        return unavailable("本机动作检测需要 macOS 的 Apple Vision，当前平台未检测。")
    if not math.isfinite(duration) or duration <= 0:
        return unavailable("录像时长无效，无法定位动作。")
    step = 2 if duration > 3600 else 1
    try:
        rows = await _measure(video, folder, frames, duration, step)
        if not rows:
            return unavailable("未读到可检测的画面，请检查录像的视频轨道。")
        samples, summary = _timeline(rows, duration, step)
    except asyncio.TimeoutError:
        return unavailable("本机动作检测超时，重试时将复用已完成片段。")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        return unavailable("本机动作检测未完成，请检查 FFmpeg、录像和 Mac 应用，源码版还需 Apple 命令行工具。")
    message = (f"本机约每 {step} 秒取样，时长按采样估算。多人、遮挡或置信度不足时动作未知。"
               "双手在胸前靠拢仅为展示候选，口型变化可能来自说话。")
    if not any("center" in row for row in rows):
        message = "未检出可靠的单人画面，无法判断动作。"
    return dict(source="Apple Vision（本机）", message=message,
                sample_count=len(samples), samples=samples, summary=summary)
