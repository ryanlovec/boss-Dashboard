"""手动验证真实 Codex 复盘。仅发送本脚本生成的短样本，消耗一次本机账号额度。"""
import argparse
import asyncio
import subprocess
import tempfile
from pathlib import Path

from boss_dashboard import analytics, codex_client
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.service import MonitoringService


async def exercise(root):
    info = codex_client.status()
    if not info["codex_login"]:
        raise RuntimeError(info["codex_message"])
    db = Database(root / "boss-dashboard.sqlite3")
    db.configure(monitoring=False, codex_enabled=True, images_enabled=True,
                 deepseek_enabled=False, frame_interval=2)
    aid = db.add_anchor(Anchor(None, "合成测试", "", auto_monitor=False,
                               auto_record=False, auto_transcribe=False))
    folder = root / "直播档案" / "样本"
    folder.mkdir(parents=True)
    mp4 = folder / "直播录像.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=300", "-t", "6", "-c:v", "libx264",
                    "-c:a", "aac", str(mp4)], check=True)
    segments = [{"start": 0.5, "end": 2, "text": "想看哪种尺寸，评论里告诉我。"},
                {"start": 3, "end": 5, "text": "先量一下桌面宽度，再选适合你的收纳盒。"}]
    analytics.save_json(folder / "导入文字稿.json", {"segments": segments})
    analytics.save_json(folder / "经营数据.json", [
        {"time": 0, "comments": 0, "online": 12}, {"time": 2, "comments": 3, "online": 13},
        {"time": 5, "comments": 1, "online": 12, "product": "收纳盒", "views": 10,
         "clicks": 2, "spend": 3, "ad_gmv": 0}])
    sid = db.create_session(aid, folder, "", {}).id
    db.finish_session(sid, "queued", video_path=mp4)
    service = MonitoringService(db, folder.parent)
    worker = asyncio.create_task(service.run())
    last = None
    try:
        for _ in range(1200):
            await asyncio.sleep(0.25)
            if worker.done():
                await worker
                raise RuntimeError("后台服务提前退出")
            row = db.session(sid)
            if last != row["status"]:
                last = row["status"]
                print(last, flush=True)
            if row["error"]:
                raise RuntimeError(row["error"])
            if last == "completed":
                detail = await Dashboard(db, service).detail(sid)
                report = detail["report"]
                assert report["source"] == "Codex" and len(report["radar"]) == 6
                assert report["overview"] and detail["frames"]
                assert report["skill"]["profile"] == "通用六维" and report["skill"]["score"] is None
                assert all(f["kind"] in ("高光", "改进", "观察") for f in report["findings"])
                assert report["commerce"]["products"][0]["click_rate"] == 0.2
                assert report["commerce"]["funnel"]["ad_roi"] == 0
                assert all(f["quote"] in {s["text"] for s in segments} for f in report["findings"])
                assert all(axis["score"] is None for axis in report["radar"]
                           if axis["name"] in ("引流", "留人", "转化"))
                print(report["coverage"])
                print("Codex 回写成功。发现", len(report["findings"]), "条，评分", len(report["radar"]), "维")
                return
        raise TimeoutError("超过五分钟未完成，本轮停止")
    finally:
        service.stop_event.set()
        service.wakeup.set()
        await worker
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-codex", required=True, action="store_true",
                        help="使用已登录的 ChatGPT 账号调用 Codex，不启用 DeepSeek")
    parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="boss-codex-") as tmp:
        asyncio.run(exercise(Path(tmp)))
