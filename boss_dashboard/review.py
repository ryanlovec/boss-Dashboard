"""可重跑的复盘任务。录像、转写和已完成的历史报告相互独立。"""
from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from . import ai, analytics, coaching, commerce, motion, processing, review_skill, signals, vision
from .db import Database
from .recorder import StreamRecorder
from .transcriber import LocalTranscriber, timed_segment
from .criteria import DIMENSIONS, dimensions


def pending_radar(axes: list[dict]) -> list[dict]:
    return [dict(d, score=None, time=None, reason="等待有依据的 AI 评估", suggestion="") for d in axes]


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


def load_segments(folder: Path, warnings: list[str] | None = None) -> list[dict]:
    for name in ("导入文字稿.json", "原始文字稿.json"):
        if (folder / name).exists():
            source = analytics.read_json(folder / name, {}).get("segments", [])
            valid = list(filter(timed_segment, source))
            if warnings is not None and len(valid) < len(source):
                warnings.append(f"{len(source) - len(valid)} 条字幕时间或格式无效，已保留原稿并跳过对齐")
            return valid
    return []


def archive_segments(folder: Path) -> list[dict]:
    timeline = analytics.read_json(folder / "时间轴.json", None)
    return load_segments(folder) if timeline is None else list(filter(timed_segment, timeline))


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


async def recording_spans(folder: Path) -> list[dict]:
    """录像、后台和现场互动共用去掉断流间隙后的分段时钟。"""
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
    return spans


async def process(db: Database, session_id: int) -> None:
    session = db.session(session_id)
    with processing.track(session):
        await _process(db, session)


async def _process(db: Database, session: dict) -> None:
    session_id = session["id"]
    folder = Path(session["directory"])
    anchor = db.get_anchor(session["anchor_id"])
    video = await archive_video(folder, session)
    db.update_session(session_id, video_path=video)
    duration = await duration_of(video)
    processing.update("archive", "正在整理互动记录和经营数据")
    if (folder / "现场互动.jsonl").exists() and not (folder / "导入互动.json").exists():
        spans = await recording_spans(folder)
        started = datetime.fromisoformat(session["started_at"]).timestamp()
        rows = await asyncio.to_thread(analytics.aggregate, event_rows(folder, started, spans), 0.)
        analytics.save_json(folder / "互动数据.json", rows)

    settings = db.settings()
    metrics = await asyncio.to_thread(analytics.metrics_for, folder)
    metrics = [m for m in metrics if 0 <= m["time"] <= duration]
    db.update_session(session_id, summary=analytics.summarize(metrics, duration))
    warnings = []
    if anchor.auto_transcribe and not (folder / "导入文字稿.json").exists():
        processing.update("transcribe", "正在准备本机语音转写")
        try:
            outputs = await LocalTranscriber().transcribe(video, folder)
            db.update_session(session_id, transcript_path=outputs["txt"])
        except Exception as exc:
            warnings.append(f"转写未完成（{type(exc).__name__}），请检查 MLX 或导入 SRT 后重试")
    segments = [s for s in await asyncio.to_thread(load_segments, folder, warnings) if s["start"] <= duration]
    if segments:
        from .voice import enrich
        processing.update("transcribe", f"正在分析 {len(segments)} 段字幕的语速和停顿")
        segments = await asyncio.to_thread(enrich, segments, folder)
    await asyncio.to_thread(analytics.save_json, folder / "时间轴.json", segments)
    events = analytics.highlights(metrics, segments)
    processing.update("frames", "正在定位关键画面和互动时段")
    try:
        frames = await vision.extract_frames(video, folder, settings["frame_interval"], events)
    except Exception as exc:
        warnings.append(f"抽帧未完成（{type(exc).__name__}），请检查 FFmpeg 和可用空间")
        frames = []

    processing.update("motion", "正在准备本机动作检测")
    movement = await motion.analyze(video, folder, frames, duration)
    await asyncio.to_thread(analytics.save_json, folder / "动作时间轴.json", movement)
    processing.update("align", "正在对齐字幕、动作和经营数据")
    table = await asyncio.to_thread(signals.timeline, segments, metrics, duration, movement, [])
    selected = await asyncio.to_thread(signals.annotate, segments, table)
    processing.update("align", "正在汇总逐句对照和训练建议")
    # 长录像转写期间可能修改了共享权限或复盘模式，交付材料前重新读取。
    settings = db.settings()
    axes = dimensions(settings["dimensions"])
    report = await asyncio.to_thread(analytics.local_report, segments, metrics, duration)
    report["radar"] = pending_radar(axes)
    report["skill"] = review_skill.scorecard(report["radar"])
    product_rows = await asyncio.to_thread(analytics.business_rows, folder)
    report["commerce"] = await asyncio.to_thread(commerce.statements, metrics, segments, duration, product_rows)
    report["coaching"] = await asyncio.to_thread(coaching.snapshot, table, movement, report)
    report["warnings"] = warnings
    report["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    await asyncio.to_thread(publish, folder, report)
    shared = frames if settings["images_enabled"] else []
    try:
        if settings["deepseek_enabled"] and (settings["codex_enabled"] or session["manual_review"]):
            processing.update("screening", "正在准备 DeepSeek 文字预筛")
            from . import credentials, deepseek
            key = await asyncio.to_thread(credentials.read, db.path.parent)
            plan = await deepseek.prepare(folder, selected, metrics, shared, axes, key)
            report["cache"] = plan.pop("cache", {})
            report["text_notes"] = plan.pop("text_notes", [])
            notes = {n["time"]: n for n in report["text_notes"]}
            for row in table["rows"]:
                if row["time"] in notes:
                    row["rewrite"] = notes[row["time"]]["rewrite"]
            report["coaching"]["training"] = coaching.training(table["rows"], report)
            if plan.get("screening_error"):
                warnings.append(f"DeepSeek 预筛未完成（{plan['screening_error']}），已改用本地抽样")
            await asyncio.to_thread(analytics.save_json, folder / "复盘报告.json", report)
        else:
            processing.update("screening", "正在本机筛选复盘材料")
            plan = await asyncio.to_thread(ai.prepare, folder, selected, metrics, shared,
                                           axes, settings["full_review"])
    except ValueError as exc:
        warnings.append(str(exc))
        db.update_session(session_id, status="error", error="。".join(warnings))
        return
    # 本地统计与采样计划先落盘，Codex 离线不会阻塞其他场次转写。
    processing.update("screening", f"正在保存 {len(plan['parts'])} 批复盘材料")
    job = uuid4().hex
    work = folder / "复盘任务" / job
    work.mkdir(parents=True)
    plan["local"] = report
    plan["duration"] = duration
    await asyncio.to_thread(analytics.save_json, work / "材料.json", plan)
    db.update_session(session_id, status="pending_review", error=None, review_job=job,
                      review_batch=1, review_total=len(plan["parts"]), attempts=0, retry_at=0)


def publish(folder: Path, report: dict) -> None:
    versions = folder / "复盘历史"
    versions.mkdir(exist_ok=True)
    analytics.save_json(versions / datetime.now().strftime("%Y%m%d-%H%M%S-%f.json"), report)
    analytics.save_json(folder / "复盘报告.json", report)
