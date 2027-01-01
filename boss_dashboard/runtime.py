from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

from aiohttp import web
from filelock import FileLock, Timeout

from .dashboard import Dashboard
from .db import Database
from .server import application
from .service import MonitoringService


async def host(root: Path, port: int | None, *, managed: bool = False):
    root.mkdir(parents=True, exist_ok=True)
    lock = FileLock(root / "boss-dashboard.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        raise RuntimeError("该数据目录已有新天众梦AI主播蒸馏平台在运行，请先关闭之前的窗口或监控服务") from None
    db = Database(root / "boss-dashboard.sqlite3")
    runner = None
    worker = None
    try:
        service = MonitoringService(db, root / "直播档案")
        if port is not None:
            runner = web.AppRunner(application(Dashboard(db, service)), access_log=None)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", port)
            await site.start()
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            logging.info("新天众梦AI主播蒸馏平台 %s", url)
            if managed:
                # 原生应用持有写端。正常退出或窗口进程异常终止都会关闭管道，让录制安全收尾。
                loop = asyncio.get_running_loop()
                def parent_closed():
                    if not os.read(sys.stdin.fileno(), 1024):
                        loop.remove_reader(sys.stdin.fileno())
                        service.stop_event.set()
                        service.wakeup.set()
                loop.add_reader(sys.stdin.fileno(), parent_closed)
                print(f"BOSS_READY {url}", flush=True)
        worker = asyncio.create_task(service.run())
        await asyncio.shield(worker)
    finally:
        try:
            if worker:
                service.stop_event.set()
                service.wakeup.set()
            if runner:
                await runner.cleanup()
            if worker:
                await worker
        finally:
            db.close()
            lock.release()


def desktop(root: Path):
    if sys.platform != "darwin":
        raise RuntimeError("原生桌面端需要 Apple Silicon Mac，其他平台请使用 boss-dashboard serve")
    script = Path(__file__).resolve().parent.parent / "scripts" / "start-mac.command"
    if not script.is_file():
        raise RuntimeError("请在源码仓库运行 zsh scripts/start-mac.command，或直接打开新天众梦AI主播蒸馏平台.app")
    os.execl("/bin/zsh", "zsh", str(script), "--data", str(root))
