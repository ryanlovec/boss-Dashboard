"""从固定 GitHub 发布页获取桌面更新，由 Sigstore 核对发布工作流。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from collections.abc import Callable
from contextlib import ExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import aiohttp
from yarl import URL

_REPO = "ryanlovec/boss-Dashboard"
_LATEST = f"https://api.github.com/repos/{_REPO}/releases/latest"
_IDENTITY = f"https://github.com/{_REPO}/.github/workflows/macos.yml@refs/heads/main"
_ZIP = "BossDashboard-AppleSilicon.zip"
_BUNDLE = _ZIP + ".sigstore.json"
_LIMITS = {_ZIP: 128 * 1024 * 1024, _BUNDLE: 1024 * 1024}
_NUMBER = r"(?:0|[1-9][0-9]{0,9})"
_VERSION = rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
_BUILD = r"[1-9][0-9]{0,15}\.[1-9][0-9]{0,15}"


class FeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    build: str


def _numbers(release: Release) -> tuple[int, ...]:
    if not (re.fullmatch(_VERSION, release.version)
            and (release.build == "0.0" or re.fullmatch(_BUILD, release.build))):
        raise FeedError("无法识别应用版本或构建号，请检查安装来源")
    return tuple(map(int, f"{release.version}.{release.build}".split(".")))


def newer(candidate: Release, current: Release) -> bool:
    return _numbers(candidate) > _numbers(current)


def _asset_url(build: str, name: str) -> str:
    if not re.fullmatch(_BUILD, build):
        raise FeedError("更新构建号无效，已停止下载")
    return f"https://github.com/{_REPO}/releases/download/desktop-{build}/{name}"


def _parse(data: dict) -> Release:
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise FeedError("未收到有效的正式发布信息")
    match = re.fullmatch(rf"Boss Dashboard ({_VERSION}) \(({_BUILD})\)", str(data.get("name")))
    if not match or data.get("tag_name") != f"desktop-{match[2]}":
        raise FeedError("更新版本与发布标签不匹配")
    release = Release(match[1], match[2])
    assets = data.get("assets")
    if not isinstance(assets, list) or not all(isinstance(a, dict) for a in assets):
        raise FeedError("更新附件列表无效")
    for name, limit in _LIMITS.items():
        matches = [asset for asset in assets if asset.get("name") == name]
        if len(matches) != 1 or matches[0].get("state") != "uploaded":
            raise FeedError("更新包或签名文件缺失、重复或尚未上传完成")
        asset = matches[0]
        if asset.get("browser_download_url") != _asset_url(release.build, name):
            raise FeedError("更新附件来源不可信")
        if type(asset.get("size")) is not int or not 0 < asset["size"] <= limit:
            raise FeedError("更新附件大小异常")
    return release


@asynccontextmanager
async def _session(timeout: int):
    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=timeout, connect=10, sock_read=30),
            headers={"Accept-Encoding": "identity"}, auto_decompress=False,
        ) as session:
            yield session
    except asyncio.TimeoutError:
        raise FeedError("连接更新服务超时，请稍后重试") from None
    except aiohttp.ClientError:
        raise FeedError("无法连接 GitHub 更新服务，请检查网络后重试") from None


async def _chunks(response: aiohttp.ClientResponse, limit: int):
    if response.status != 200:
        raise FeedError(f"GitHub 更新请求失败（HTTP {response.status}），请稍后重试")
    size = response.content_length
    if size is not None and not 0 < size <= limit:
        raise FeedError("更新文件大小异常")
    received = 0
    async for chunk in response.content.iter_chunked(128 * 1024):
        received += len(chunk)
        if received > limit:
            raise FeedError("更新文件超出大小限制")
        yield received, chunk
    if not received or (size is not None and received != size):
        raise FeedError("收到的更新文件不完整，请重试")


async def latest() -> Release | None:
    async with _session(20) as session:
        async with session.get(_LATEST, allow_redirects=False,
                               headers={"Accept": "application/vnd.github+json"}) as response:
            if response.status == 404:
                return None
            body = bytearray()
            async for _, chunk in _chunks(response, 1024 * 1024):
                body.extend(chunk)
    try:
        return _parse(json.loads(body))
    except (ValueError, RecursionError):
        raise FeedError("无法读取 GitHub 发布信息，请稍后重试") from None


@asynccontextmanager
async def _asset(session: aiohttp.ClientSession, url: str):
    async with session.get(url, allow_redirects=False) as response:
        if response.status not in {301, 302, 303, 307, 308}:
            yield response
            return
        # 保留 GitHub 临时链接的原始查询串，只允许跳转一次到发布附件域名。
        try:
            target = URL(response.headers.get("Location", ""), encoded=True)
        except ValueError:
            raise FeedError("更新下载地址无效") from None
        if target.scheme != "https" or target.raw_authority != "release-assets.githubusercontent.com":
            raise FeedError("更新下载地址不可信")
    async with session.get(target, allow_redirects=False) as response:
        yield response


async def download(release: Release, folder: Path, progress: Callable[[int], None]) -> Path:
    progress(0)
    try:
        async with _session(300) as session:
            folder.mkdir(parents=True, exist_ok=True)
            with ExitStack() as failed:
                for name, limit in _LIMITS.items():
                    file = folder / name
                    async with _asset(session, _asset_url(release.build, name)) as response:
                        with file.open("xb") as output:
                            failed.callback(file.unlink, missing_ok=True)
                            async for received, chunk in _chunks(response, limit):
                                output.write(chunk)
                                if name == _ZIP and response.content_length:
                                    progress(min(99, received * 100 // response.content_length))
                failed.pop_all()
    except OSError:
        raise FeedError("无法保存更新文件，请检查磁盘空间和目录权限") from None
    progress(100)
    return folder / _ZIP


async def verify(archive: Path) -> None:
    archive = archive.absolute()
    bundle = archive.with_name(archive.name + ".sigstore.json")
    if not archive.is_file() or not bundle.is_file():
        raise FeedError("缺少更新包或签名文件，已停止安装")
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-m", "sigstore", "verify", "identity",
            "--cert-identity", _IDENTITY, "--cert-oidc-issuer", "https://token.actions.githubusercontent.com",
            "--bundle", str(bundle), str(archive),
            env={key: value for key, value in os.environ.items() if not key.startswith("SIGSTORE_")},
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            result = await asyncio.wait_for(process.wait(), timeout=90)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    except asyncio.TimeoutError:
        raise FeedError("更新签名验证超时，已停止安装，请检查网络后重试") from None
    except OSError:
        raise FeedError("无法运行 Sigstore 验证程序，已停止安装") from None
    if result:
        raise FeedError("更新签名验证未通过，已停止安装，请检查网络和发布来源")
