"""可重跑的复盘任务。录像、转写和已完成的历史报告相互独立。"""
from __future__ import annotations

import asyncio
import json
import math
import os
from datetime import datetime
from pathlib import Path

from . import analytics, vision
from .db import Database
from .recorder import StreamRecorder
from .transcriber import LocalTranscriber
from .criteria import DIMENSIONS, dimensions


def api_key() -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    import keyring
    try:
        return keyring.get_password("BossDashboard", "openai") or ""
    except keyring.errors.KeyringError:
        return ""


def store_key(value: str) -> None:
    import keyring
    try:
        if value:
            keyring.set_password("BossDashboard", "openai", value)
        elif keyring.get_password("BossDashboard", "openai"):
            keyring.delete_password("BossDashboard", "openai")
    except keyring.errors.KeyringError:
        raise ValueError("系统钥匙串不可用，可在启动时配置 OPENAI_API_KEY") from None


def pending_radar(axes: list[dict]) -> list[dict]:
    return [dict(d, score=None, time=None, reason="等待有依据的 AI 评估", suggestion="") for d in axes]


def checked_radar(axes, radar, rows, segments, frames, duration):
    available = {k for r in rows for k in r}
    required = {"引流": {"entered"}, "留人": {"left", "retention"},
                "互动": {"comments", "likes", "follows", "gifts"}, "转化": {"orders", "gmv", "paid"}}
    result = pending_radar(axes)
    for slot in result:
        name = slot["name"]
        axis = next((a for a in radar if a.get("name") == name), {})
        score, t = axis.get("score"), axis.get("time")
        slot["reason"] = axis.get("reason") or "支持该维度的证据不足"
        slot["suggestion"] = axis.get("suggestion", "")
        if slot["description"] == next((d["description"] for d in DIMENSIONS if d["name"] == name), None):
            if ((name in required and not available.intersection(required[name])) or
                    (name == "镜头表现" and not frames) or (name == "话术" and not segments)):
                slot.update(reason="本场缺少该维度所需的证据", suggestion="")
                continue
        if (isinstance(score, (float, int)) and 0 <= score <= 100 and
                isinstance(t, (float, int)) and 0 <= t <= duration):
            slot.update(score=round(score), time=t)
    return result


async def media_command(*args: str) -> bytes:
    proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        output, _ = await proc.communicate()
    except asyncio.CancelledError:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode:
        raise ValueError(f"{args[0]} 无法处理媒体文件，请检查格式和剩余磁盘空间")
    return output


async def duration_of(video: Path) -> float:
    raw = await media_command("ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-select_streams", "v:0", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(video))
    info = json.loads(raw)
    value = float(info.get("format", {}).get("duration", 0))
    if not info["streams"] or not math.isfinite(value) or value <= 0:
        raise ValueError("未识别出有效录像")
    return value


def load_segments(folder: Path) -> list[dict]:
    for name in ("导入文字稿.json", "原始文字稿.json"):
        if (folder / name).exists():
            return analytics.read_json(folder / name, {}).get("segments", [])
    return []


def event_rows(folder: Path, started: float, spans: list[dict]):
    """对齐直播间墙钟和去掉断流空白后的录像时间。"""
    with (folder / "现场互动.jsonl").open(encoding="utf8") as f:
        i = 0
        for line in f:
            try:
                evt = json.loads(line)
            except json.JSONDecodeError:
                continue
            stamp = evt["timestamp"]
            if spans:
                while i+1 < len(spans) and stamp >= spans[i+1]["start"]:
                    i += 1
                span = spans[i]
                offset = stamp - span["start"]
                if not 0 <= offset < span["duration"]:
                    continue
                evt["timestamp"] = span["offset"] + offset
            else:
                evt["timestamp"] = stamp - started
            yield evt


async def archive_video(folder: Path, session: dict) -> Path:
    video = folder / "直播录像.mp4"
    if video.is_file() and video.stat().st_size:
        return video
    if session["video_path"] and Path(session["video_path"]).is_file():
        original = Path(session["video_path"])
        if original.suffix.lower() in (".mp4", ".m4v"):
            return original
        # WebKit 难以直接播放 FLV、TS 和部分 MKV，原件独立保存。
        stage = folder / "转封装中.mp4"
        options = ("ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file,pipe",
                   "-i", str(original), "-map", "0:v:0", "-map", "0:a:0?")
        try:
            await media_command(*options, "-c", "copy", "-movflags", "+faststart", str(stage))
        except ValueError:
            await media_command(*options, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-threads", "2",
                                "-c:a", "aac", "-movflags", "+faststart", str(stage))
        await duration_of(stage)
        stage.replace(video)
        return video
    parts = sorted(p for p in folder.glob("原始录像*.ts") if p.stat().st_size)
    if not parts:
        raise ValueError("录制中断，未收到可归档的 TS，原始文件未删除")
    return await StreamRecorder().remux_parts(parts, video)


async def process(db: Database, session_id: int) -> None:
    session = db.session(session_id)
    folder = Path(session["directory"])
    anchor = db.get_anchor(session["anchor_id"])
    video = await archive_video(folder, session)
    db.update_session(session_id, video_path=video)
    duration = await duration_of(video)
    if (folder / "现场互动.jsonl").exists() and not (folder / "导入互动.json").exists():
        spans = []
        offset = 0.
        for part in analytics.read_json(folder / "录制分段.json", []):
            path = folder / part["file"]
            if not path.exists() or not path.stat().st_size:
                continue
            try:
                length = await duration_of(path)
            except (ValueError, KeyError):
                continue
            spans.append(dict(start=part["start"], duration=length, offset=offset))
            offset += length
        started = datetime.fromisoformat(session["started_at"]).timestamp()
        rows = await asyncio.to_thread(analytics.aggregate, event_rows(folder, started, spans), 0.)
        analytics.save_json(folder / "互动数据.json", rows)

    settings = db.settings()
    metrics = await asyncio.to_thread(analytics.metrics_for, folder)
    metrics = [m for m in metrics if 0 <= m["time"] <= duration]
    db.update_session(session_id, summary=analytics.summarize(metrics, duration))
    warnings = []
    if anchor.auto_transcribe and not (folder / "导入文字稿.json").exists():
        try:
            outputs = await LocalTranscriber().transcribe(video, folder)
            db.update_session(session_id, transcript_path=outputs["txt"])
        except Exception as exc:
            warnings.append(f"转写未完成（{type(exc).__name__}），请检查 MLX 或导入 SRT 后重试")
    segments = [s for s in await asyncio.to_thread(load_segments, folder) if 0 <= s["start"] <= duration]
    if segments:
        from .voice import enrich
        segments = await asyncio.to_thread(enrich, segments, folder)
        analytics.save_json(folder / "时间轴.json", segments)
    events = analytics.highlights(metrics, segments)
    try:
        frames = await vision.extract_frames(video, folder, settings["frame_interval"], events)
    except Exception as exc:
        warnings.append(f"抽帧未完成（{type(exc).__name__}），请检查 FFmpeg 和可用空间")
        frames = []

    axes = dimensions(settings["dimensions"])
    report = await asyncio.to_thread(analytics.local_report, segments, metrics, duration)
    report["radar"] = pending_radar(axes)
    if settings["cloud_enabled"] and (segments or metrics or (settings["images_enabled"] and frames)):
        try:
            from .ai import review
            key = api_key()
            if not key:
                raise ValueError("缺少 API Key")
            shared = frames if settings["images_enabled"] else []
            db.update_session(session_id, status="reviewing")
            ai_report = await review(model=settings["model"], api_key=key, segments=segments,
                metrics=metrics, frames=shared, directory=folder, images_enabled=settings["images_enabled"],
                dimensions=axes, full=settings["full_review"], max_requests=settings["max_requests"])
            ai_report["radar"] = checked_radar(axes, ai_report.get("radar", []), metrics, segments, shared, duration)
            ai_report["findings"] = [f for f in ai_report["findings"] if 0 <= f["time"] <= duration]
            ai_report["statistics"] = report
            report = ai_report
        except Exception as exc:
            message = str(exc) if isinstance(exc, RuntimeError) and str(exc).startswith("OpenAI") else type(exc).__name__
            warnings.append(f"云端复盘未完成（{message}），已保留本地统计。请检查模型、密钥和额度")
    report["warnings"] = warnings
    report["model"] = settings["model"] if report["source"] == "GPT" else None
    report["comparison"] = "各项按当前定义独立评估。比较范围仅限同一主播、相同标准的有效记录。"
    report["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    versions = folder / "复盘历史"
    versions.mkdir(exist_ok=True)
    analytics.save_json(versions / datetime.now().strftime("%Y%m%d-%H%M%S-%f.json"), report)
    analytics.save_json(folder / "复盘报告.json", report)
    db.update_session(session_id, status="error" if warnings else "completed",
                      error="。".join(warnings) or None, retry_at=0)
