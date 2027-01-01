"""用离线短片复现旧版文字稿含 NaN 时的归档失败。Mac 验收使用已安装的应用环境。"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestServer

from boss_dashboard import exports, review
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.service import MonitoringService
from boss_dashboard.server import application


async def check_client(board, sid, phase):
    if sys.platform != "darwin":
        return
    async with TestServer(application(board)) as server:
        await asyncio.to_thread(subprocess.run, [
            os.environ["BOSS_QA_CLIENT"], str(server.make_url("/")), str(sid), phase,
        ], check=True, timeout=45)


async def verify(root):
    folder = root / "旧场次"
    folder.mkdir()
    video = folder / "直播录像.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=12",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000",
        "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "aac", video,
        "-t", "6", "-map", "1:a", "-c:a", "pcm_s16le", folder / "audio.wav",
    ], check=True, timeout=30)
    original = folder / "原始文字稿.json"
    raw = """{"segments":[
        {"start": 1, "end": 2, "text": "开场。", "avg_logprob": NaN},
        {"start": 3, "end": 5, "text": "展示商品。", "avg_logprob": -0.25}
    ]}""".encode()
    original.write_bytes(raw)
    with closing(Database(root / "boss-dashboard.sqlite3")) as db:
        db.configure(codex_enabled=False, deepseek_enabled=False, monitoring=False, auto_update=False)
        aid = db.add_anchor(Anchor(None, "离线验收", "", auto_monitor=False, auto_record=False))
        sid = db.create_session(aid, folder, "", {}).id
        db.finish_session(sid, "error", video_path=video,
                          error="归档失败，Out of range float values are not JSON compliant: nan。原始文件已保留")
        board = Dashboard(db, MonitoringService(db, root))
        await check_client(board, sid, "error")
        db.recover()
        assert db.pending(time.time()) == sid, db.session(sid)
        db.update_session(sid, status="processing", error=None)
        # 仅复用旧稿，无需识别、下载模型或启动后台监控。
        with patch.dict(sys.modules, {"mlx_whisper": None}):
            await review.process(db, sid)
        row = db.session(sid)
        assert row["status"] == "pending_review" and not row["error"], row
        assert row["review_job"] and row["review_total"] > 0
        other = root / "新人录屏"
        other.mkdir()
        new_video = other / "新人直播.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15",
            "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=16000", "-t", "7",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "aac", new_video,
        ], check=True, timeout=30)
        newcomer = db.add_anchor(Anchor(None, "新人", "", auto_monitor=False, auto_record=False))
        second = db.create_session(newcomer, other, "", {}).id
        assert second == sid + 1
        db.update_session(second, status="completed", summary={"duration": 7}, video_path=new_video)
        (other / "时间轴.json").write_text(json.dumps([
            {"start": 1, "end": 2, "text": "展示商品。"},
            {"start": 3, "end": 4, "text": "开场。"},
        ]), encoding="utf8")
        await check_client(board, sid, "pending_review")
        detail = await board.detail(sid)
        coach = await board.coaching(sid, 60)

    assert original.read_bytes() == raw and video.is_file()
    assert detail["frames"] and not detail["report"]["warnings"], detail["report"]["warnings"]
    assert len(detail["report"]["radar"]) == 6
    assert detail["segments"][0].get("avg_logprob") is None
    assert [item["quote"] for item in coach["rows"]] == ["开场。", "展示商品。"]
    assert all(item["audio"]["rms_dbfs"] < 0 for item in coach["rows"])
    if sys.platform == "darwin":
        motion = coach["motion"]
        assert motion["source"].startswith("Apple Vision") and motion["sample_count"] > 0, motion
    json.dumps((detail, coach), allow_nan=False)
    for file in folder.rglob("*.json"):
        if file != original:
            json.dumps(json.loads(file.read_bytes()), allow_nan=False)
    exported = json.loads(exports.render("json", detail)[0])
    json.dumps(exported, allow_nan=False)
    assert exported["segments"] == detail["segments"]
    assert "展示商品。" in exports.render("srt", detail)[0].decode()
    print("归档恢复、原稿保留、严格 JSON、字幕导出、六维和逐句通过。动作检测", coach["motion"]["source"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.platform == "darwin":
        assert (Path(os.environ["BOSS_DESKTOP_BUNDLE"]) / "Contents/MacOS/BodyVision").is_file()
        assert Path(review.__file__).resolve().is_relative_to(Path(sys.prefix).parent)
    with tempfile.TemporaryDirectory(prefix="归档回归 ") as root:
        asyncio.run(verify(Path(root)))
