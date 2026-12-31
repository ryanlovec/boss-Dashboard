"""DeepSeek 密钥由 macOS 钥匙串管理，设置数据库仅保留状态和开关。"""
from __future__ import annotations

import sys
from pathlib import Path

_SERVICE = "local.boss-dashboard.deepseek"


def _vault():
    if sys.platform != "darwin":
        raise RuntimeError("请在 Mac 端设置 DeepSeek 密钥")
    from keyring.backends.macOS import Keyring
    return Keyring()


def change(directory: Path, key: str, remove: bool) -> None:
    if remove and key:
        raise ValueError("无法同时更换和删除密钥")
    if not remove and (not key.isascii() or not key.isprintable() or " " in key or not 8 <= len(key) <= 512):
        raise ValueError("请填写有效的 DeepSeek API Key")
    account = str(directory.resolve())
    try:
        vault = _vault()
        if remove:
            if vault.get_password(_SERVICE, account) is not None:
                vault.delete_password(_SERVICE, account)
        else:
            vault.set_password(_SERVICE, account, key)
    except Exception:
        raise ValueError("无法更新 macOS 钥匙串，请在 Mac 上检查钥匙串权限后重试") from None


def read(directory: Path) -> str:
    try:
        return _vault().get_password(_SERVICE, str(directory.resolve())) or ""
    except Exception:
        # 钥匙串锁定时仍可按本地规则精简证据，界面不暴露底层报错。
        return ""
