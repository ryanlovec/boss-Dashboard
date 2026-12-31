from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path

from .dashboard import clean_anchor
from .db import Database
from .models import Anchor
from .runtime import desktop, host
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
    sub.add_parser("desktop")
    sub.add_parser("serve").add_argument("--port", type=int, default=8765)
    sub.add_parser("sessions")
    sub.add_parser("probe").add_argument("room_url")
    args = parser.parse_args()
    root = args.data.expanduser().resolve()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "desktop":
            desktop(root)
        elif args.command in ("serve", "run"):
            asyncio.run(host(root, getattr(args, "port", None)))
        elif args.command == "probe":
            s = DouyinStreamSource(cookies=os.environ.get("BOSS_DASHBOARD_DOUYIN_COOKIE")).inspect_sync(args.room_url)
            print(json.dumps({"is_live": s.is_live, "anchor_name": s.anchor_name, "title": s.title,
                "has_record_url": bool(s.record_url), "quality_urls": {"flv": bool(s.flv_url),
                "m3u8": bool(s.m3u8_url)}}, ensure_ascii=False, indent=2))
        else:
            db = Database(root / "boss-dashboard.sqlite3")
            try:
                if args.command == "add-anchor":
                    anchor = clean_anchor(Anchor(None, args.name, args.room_url, args.team), {})
                    print(f"已添加主播，ID={db.add_anchor(anchor)}")
                elif args.command == "list-anchors":
                    for a in db.list_anchors():
                        print(f"{a.id}\t{a.name}\t{a.room_url}")
                elif args.command == "sessions":
                    for s in db.recent_sessions():
                        print(f"{s['id']}\t{s['status']}\t{s['started_at']}\t{s['directory']}")
            finally:
                db.close()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
