from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from .dashboard import clean_anchor
from .db import Database
from .models import Anchor
from .runtime import desktop, host
from .streamcap_adapter import DouyinStreamSource


def _codex_parser(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="查看复盘状态")
    sub.add_parser("models", help="列出已保存的话术训练模型")
    compare = sub.add_parser("compare", help="用标杆模型对照另一场录像")
    compare.add_argument("model_id", type=int, help="话术模型 ID")
    compare.add_argument("session_id", type=int, help="新人场次 ID")
    compare.add_argument("--node-id", type=int, help="按节点读取对应原话和证据")
    weekly = sub.add_parser("weekly", help="对比最近七天和此前七天的支付与投流数据")
    weekly.add_argument("--anchor-id", type=int, help="只查询一位主播，默认整个团队")
    sessions = sub.add_parser("list", help="列出待复盘场次")
    sessions.add_argument("--limit", type=int, default=30, help="最多返回的场次数，默认 30")
    sessions.add_argument("--all", dest="pending_only", action="store_false", help="包括历史场次")
    for action, help_text in (
        ("materials", "读取当前批次的复盘材料与关键帧路径"),
        ("submit", "从标准输入读取包含 job_id、batch、result 的 JSON 对象，写回一批结果"),
        ("report", "读取已有复盘报告"),
    ):
        command = sub.add_parser(action, help=help_text, description=help_text)
        command.add_argument("session_id", type=int, metavar="ID", help="场次 ID")


def _codex(root: Path, args: argparse.Namespace) -> dict:
    from .codex_bridge import ReviewTools

    tools = ReviewTools(root)
    if args.action == "status":
        return tools.status()
    if args.action == "models":
        return tools.training_models()
    if args.action == "compare":
        return tools.compare_training(args.model_id, args.session_id, args.node_id)
    if args.action == "weekly":
        return tools.weekly(args.anchor_id)
    if args.action == "list":
        return tools.list_sessions(args.limit, args.pending_only)
    if args.action == "materials":
        return tools.materials(args.session_id)
    if args.action == "report":
        return tools.report(args.session_id)
    if args.action != "submit":
        raise ValueError("未知的复盘命令")
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        raise ValueError(f"标准输入的 JSON 格式有误，请检查第 {exc.lineno} 行第 {exc.colno} 列") from None
    if (not isinstance(payload, dict) or not isinstance(payload.get("job_id"), str)
            or type(payload.get("batch")) is not int or not isinstance(payload.get("result"), dict)):
        raise ValueError("请通过标准输入提交包含 job_id 字符串、batch 整数和 result 对象的 JSON")
    return tools.submit(args.session_id, payload["job_id"], payload["batch"], payload["result"])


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
    sub.add_parser("desktop-service", help="由原生桌面端管理的本机服务")
    sub.add_parser("serve").add_argument("--port", type=int, default=8765)
    sub.add_parser("sessions")
    sub.add_parser("probe").add_argument("room_url")
    sub.add_parser("mcp", help="通过标准输入输出提供 Codex 复盘工具")
    _codex_parser(sub.add_parser("codex", help="以 JSON 读取材料和提交复盘"))
    args = parser.parse_args()
    # 机器接口使用 UTF-8，避免 Windows 父进程默认编码破坏中文 JSON 或启动信号。
    if args.command in {"codex", "desktop-service", "mcp"}:
        for stream in (sys.stdin, sys.stdout):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    root = args.data.expanduser().resolve()
    logging.basicConfig(level=logging.WARNING if args.command == "mcp" else logging.INFO,
                        stream=sys.stderr, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "mcp":
            try:
                from .codex_tools import create_server
            except ModuleNotFoundError as exc:
                if exc.name != "mcp":
                    raise
                raise RuntimeError("当前环境缺少 MCP 依赖，请更新老板看台项目依赖后重试") from None

            create_server(root).run(transport="stdio")
        elif args.command == "codex":
            print(json.dumps(_codex(root, args), ensure_ascii=False, separators=(",", ":")))
        elif args.command == "desktop":
            desktop(root)
        elif args.command == "desktop-service":
            asyncio.run(host(root, 0, managed=True))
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
        if args.command == "desktop-service" and isinstance(exc, RuntimeError):
            print(f"BOSS_ERROR {exc}", flush=True)
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
