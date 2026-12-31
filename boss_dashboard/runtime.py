from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import Future
from pathlib import Path

from aiohttp import web
from filelock import FileLock, Timeout

from .dashboard import Dashboard
from .db import Database
from .server import application
from .service import MonitoringService


async def host(root: Path, port: int | None, ready: Future | None = None):
    root.mkdir(parents=True, exist_ok=True)
    lock = FileLock(root / "boss-dashboard.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        raise RuntimeError("该数据目录已有老板看台在运行，请先关闭之前的窗口或监控服务") from None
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
            logging.info("老板看台 %s", url)
            if ready:
                loop = asyncio.get_running_loop()
                def close():
                    loop.call_soon_threadsafe(service.stop_event.set)
                    loop.call_soon_threadsafe(service.wakeup.set)
                ready.set_result((url, close))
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
    try:
        import webview
    except ImportError:
        raise RuntimeError("请安装桌面依赖，或使用 boss-dashboard serve 启动浏览器版本") from None

    ready = Future()

    def background():
        try:
            asyncio.run(host(root, 0, ready))
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc)
            else:
                logging.error("监控服务已停止（%s）", type(exc).__name__)

    thread = threading.Thread(target=background, name="boss-local-service")
    thread.start()
    url, close = ready.result()
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window("老板看台", url=url, width=1400, height=920, min_size=(940, 660),
                              background_color="#111413")
        webview.start()
    finally:
        close()
        thread.join()
