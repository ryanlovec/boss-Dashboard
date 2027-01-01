"""已安装的原生版从签名的 GitHub Release 更新。源码与开发环境不参与自动替换。"""
from __future__ import annotations

import asyncio
import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__, codex_client, update_feed as feed
from .models import utc_now

INTERVAL = 1800
APP_NAME = "新天众梦AI主播蒸馏平台.app"


def describe(release):
    return f"{release.version} · 构建 {release.build}" if release else ""


def version(app: Path) -> feed.Release:
    with (app / "Contents/Info.plist").open("rb") as f:
        info = plistlib.load(f)
    if (info.get("CFBundleIdentifier") != "local.boss-dashboard.desktop"
            or info.get("CFBundleExecutable") != "BossDashboard"):
        raise feed.FeedError("应用标识不匹配，已取消更新")
    return feed.Release(info["CFBundleShortVersionString"], info["BossUpdateBuild"])


def unpack(archive: Path, stage: Path, expected: feed.Release) -> Path:
    """验签后只展开本产品的一个应用包。保留签名要求的执行权限，拒绝链接。"""
    app = stage / APP_NAME
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist()) > 5000 or sum(i.file_size for i in z.infolist()) > 300 * 1024**2:
            raise feed.FeedError("更新包解压大小超出限制")
        for entry in z.infolist():
            path = PurePosixPath(entry.filename)
            mode = entry.external_attr >> 16
            if (path.parts[:2] != (APP_NAME, "Contents") or ".." in path.parts
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG) or "\\" in entry.filename):
                raise feed.FeedError("更新包文件结构异常，已停止安装")
            dest = stage.joinpath(*path.parts)
            dest.parent.mkdir(exist_ok=True, parents=True)
            with z.open(entry) as source, dest.open("xb") as out:
                shutil.copyfileobj(source, out)
            dest.chmod(0o755 if mode & 0o111 else 0o644)
    if version(app) != expected:
        raise feed.FeedError("安装包中的版本与发布信息不一致")
    runtime = (app / "Contents/Resources/BUILD_ID").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]+", runtime):
        raise feed.FeedError("安装包运行环境编号无效")
    return app


async def command(args, timeout, message):
    process = await asyncio.create_subprocess_exec(*args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        if await asyncio.wait_for(process.wait(), timeout):
            raise feed.FeedError(message)
    except asyncio.TimeoutError:
        raise feed.FeedError(message) from None
    finally:
        if process.returncode is None:
            await codex_client._stop(process)


async def codex_plan(current, release):
    # 模型仅收到验证过的数字版本，不传发布说明、下载地址、本机路径或业务资料。
    result = await asyncio.wait_for(codex_client.run(
        instructions="用户已开启新天众梦AI主播蒸馏平台自动升级。工作流签名和应用身份已由本地验证。"
                     "当目标版本更高，或版本相同但目标构建号更高时，选择 install 并返回目标构建号。"
                     "数字分段比较。其余情况选择 defer。由本机在空闲时执行安装，不生成命令。",
        material={"current": vars(current), "target": vars(release)},
        schema={"type": "object", "additionalProperties": False, "required": ["action", "build"],
                "properties": {"action": {"type": "string", "enum": ["install", "defer"]},
                               "build": {"type": "string"}}}), 100)
    return result == {"action": "install", "build": release.build}


class DesktopUpdates:
    def __init__(self, service):
        self.service = service
        self.root = service.db.path.parent.resolve()
        self.target = None
        self.current = feed.Release(__version__, "0.0")
        self.latest = self.approved = None
        self.checked, self.progress = "", 0
        self.requests = 0
        self.restarting = False
        self.wake = asyncio.Event()
        self.action = None
        self.state("unsupported", "源码和浏览器独立服务不会自行替换程序，请安装正式 Mac 应用以启用自动升级。")
        path = os.environ.get("BOSS_DESKTOP_BUNDLE")
        if sys.platform != "darwin" or not path or str(os.getppid()) != os.getenv("BOSS_DESKTOP_PID"):
            return
        app = Path(path).resolve()
        if (app.name != APP_NAME or "AppTranslocation" in app.parts or app.parts[:2] == ("/", "Volumes")
                or not os.access(app.parent, os.W_OK)):
            self.state("unsupported", "请退出并将「新天众梦AI主播蒸馏平台.app」移到可写的「应用程序」目录，再启动。")
            return
        try:
            self.current = version(app)
            feed.newer(self.current, self.current)
            if self.current.version != __version__:
                raise ValueError
        except (OSError, ValueError, KeyError, plistlib.InvalidFileException, feed.FeedError):
            self.state("unsupported", "当前版本信息异常，请重新安装正式版。")
            return
        self.target = app
        self.state("idle" if self.enabled else "off")

    @property
    def enabled(self):
        return self.target is not None and self.service.db.settings()["auto_update"]

    def state(self, stage, message=""):
        self.stage, self.message = stage, message

    def result(self):
        try:
            data = json.loads((self.root / ".update-result.json").read_text(encoding="utf8"))
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def status(self):
        message = self.message
        if self.target and self.stage in ("idle", "current"):
            result = self.result()
            if result.get("build") == self.current.build and result.get("ok") is True:
                message = "已自动升级并确认本机服务启动成功。"
        return dict(supported=bool(self.target), enabled=self.enabled, current=describe(self.current),
                    latest=describe(self.latest), stage=self.stage, message=message,
                    progress=self.progress, checked=self.checked)

    def request(self, action):
        if not self.target:
            raise ValueError("当前运行方式不支持自动升级")
        if self.action or self.stage not in ("off", "idle", "current", "available", "error"):
            raise ValueError("正在处理更新，请稍后再试")
        if action == "disable":
            self.service.db.configure(auto_update=False)
            self.state("off")
        elif action in ("enable", "check", "install"):
            if action == "install" and self.stage != "available":
                raise ValueError("请先检查更新")
            if action == "enable":
                self.service.db.configure(auto_update=True)
            self.action = action
            self.state("checking")
        else:
            raise ValueError("未知的更新操作")
        self.wake.set()
        return {"ok": True}

    def busy(self):
        s = self.service
        return bool(self.requests or s.active or s.portals.busy or s.portals.windows or
                    s.db.connection.execute("""SELECT 1 FROM live_sessions
                        WHERE status IN ('recording','processing','reviewing','queued') LIMIT 1""").fetchone() or
                    s.db.connection.execute("""SELECT 1 FROM portal_sync
                        WHERE state IN ('queued','syncing') LIMIT 1""").fetchone())

    async def idle(self):
        while self.busy():
            self.state("waiting", "正在录制、导入、取数或复盘，结束后自动继续。")
            await asyncio.sleep(5)
        if self.service.stop_event.is_set():
            raise asyncio.CancelledError

    async def check(self, action):
        self.state("checking")
        self.progress = 0
        requested = self.latest
        release = await feed.latest()
        self.checked = utc_now()
        self.latest = release
        if not release or not feed.newer(release, self.current):
            self.state("current")
            return
        manual = action == "install"
        if manual and requested != release:
            self.state("available", "刚刚发布了其他版本，请核对后再次点安装。")
            return
        if action == "check" or (not manual and not self.enabled):
            self.state("available")
            return
        result = self.result()
        if not manual and result.get("ok") is False and result.get("build") == release.build:
            self.state("available", "上次升级未完成，已暂停此版本的自动重试。可检查环境后手动安装。")
            return
        await self.install(release, manual)

    async def install(self, release, manual):
        target = self.target
        if not target or version(target) != self.current or not feed.newer(release, self.current):
            raise feed.FeedError("本机版本已变更，请重新启动看台")
        if shutil.disk_usage(target.parent).free < 2 * 1024**3:
            raise feed.FeedError("磁盘可用空间不足 2 GB，请先释放空间")
        await self.idle()
        stage = Path(tempfile.mkdtemp(prefix=".boss-update-", dir=target.parent))
        handed_off = False
        try:
            with tempfile.TemporaryDirectory(prefix="boss-package-") as tmp:
                self.state("downloading")
                archive = await feed.download(release, Path(tmp), lambda n: setattr(self, "progress", n))
                self.state("verifying")
                await feed.verify(archive)
                app = await asyncio.to_thread(unpack, archive, stage, release)
            runtime = Path("Contents/Resources/BUILD_ID")
            if (app / runtime).read_text().strip() == (target / runtime).read_text().strip():
                raise feed.FeedError("新版运行目录与当前版本冲突，已取消更新")
            await command(["/usr/bin/codesign", "--verify", "--strict", str(app)], 60, "应用签名校验未通过")
            if not manual and self.approved != release:
                await self.idle()
                self.state("planning")
                try:
                    approved = await codex_plan(self.current, release)
                except (codex_client.CodexUnavailable, asyncio.TimeoutError):
                    approved = False
                if not approved:
                    self.state("available", "Codex 暂未确认升级，请检查登录或点「安装更新」直接安装已验证的版本。")
                    return
                self.approved = release
            await self.idle()
            self.state("preparing", "正在为新版本安装独立依赖，当前看台可继续使用。")
            script = app / "Contents/Resources/scripts/start-mac.command"
            await command(["/bin/zsh", str(script), "--service", str(self.root), "prepare"],
                          900, "新版本依赖安装失败，仍在使用原版。请检查网络和磁盘空间。")
            await self.idle()
            # 同一事件循环内完成最终空闲检查和移交。新直播任务不得插入两者之间。
            if version(target) != self.current:
                raise feed.FeedError("本机版本已变更，请重新启动看台")
            self.handoff(app, release)
            handed_off = True
        finally:
            if not handed_off:
                shutil.rmtree(stage, ignore_errors=True)

    def handoff(self, app, release):
        helper = Path(__file__).with_name("update_helper.py")
        subprocess.Popen([sys.executable, "-I", str(helper), "--old-pid", str(os.getppid()),
                          "--service-pid", str(os.getpid()), "--target", str(self.target),
                          "--candidate", str(app), "--data", str(self.root), "--build", release.build],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, cwd=self.root)
        self.restarting = True
        self.state("installing")
        print("BOSS_UPDATE_RESTART", flush=True)

    async def run(self):
        if not self.target:
            return
        delay = 15
        while not self.restarting:
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()
            action, self.action = self.action, None
            delay = INTERVAL
            if not self.enabled and not action:
                continue
            try:
                await self.check(action)
            except feed.FeedError as exc:
                self.state("error", str(exc))
            except Exception:
                self.state("error", "更新未完成，仍在使用当前应用。请检查网络、磁盘或安装目录权限。")
