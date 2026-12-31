from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from .db import Database
from .models import Anchor
from .service import MonitoringService
from .streamcap_adapter import DouyinStreamSource


def main() -> None:
    parser = argparse.ArgumentParser(prog="boss-dashboard")
    parser.add_argument("--data", type=Path, default=Path.home() / "老板看台")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-anchor")
    add.add_argument("name")
    add.add_argument("room_url")
    add.add_argument("--team", default="")
    sub.add_parser("list-anchors")
    sub.add_parser("run")
    sub.add_parser("sessions")
    probe = sub.add_parser("probe")
    probe.add_argument("room_url")
    args = parser.parse_args()
    db = Database(args.data / "boss-dashboard.sqlite3")
    try:
        if args.command == "add-anchor":
            identifier = db.add_anchor(Anchor(None, args.name, args.room_url, args.team))
            print(f"已添加主播，ID={identifier}")
        elif args.command == "list-anchors":
            for anchor in db.list_anchors():
                print(f"{anchor.id}\t{anchor.name}\t{anchor.room_url}")
        elif args.command == "sessions":
            for session in db.recent_sessions():
                print(f"{session['id']}\t{session['status']}\t{session['started_at']}\t{session['directory']}")
        elif args.command == "run":
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
            try:
                asyncio.run(MonitoringService(
                    db, args.data / "直播档案",
                    cookies=os.environ.get("BOSS_DASHBOARD_DOUYIN_COOKIE"),
                ).run())
            except KeyboardInterrupt:
                pass
        elif args.command == "probe":
            snapshot = DouyinStreamSource(
                cookies=os.environ.get("BOSS_DASHBOARD_DOUYIN_COOKIE")
            ).inspect_sync(args.room_url)
            print(json.dumps({
                "is_live": snapshot.is_live,
                "anchor_name": snapshot.anchor_name,
                "title": snapshot.title,
                "has_record_url": bool(snapshot.record_url),
                "quality_urls": {
                    "flv": bool(snapshot.flv_url),
                    "m3u8": bool(snapshot.m3u8_url),
                },
            }, ensure_ascii=False, indent=2))
    finally:
        db.close()

