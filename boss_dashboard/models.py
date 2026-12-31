from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Anchor:
    id: int | None
    name: str
    room_url: str
    team: str = ""
    auto_monitor: bool = True
    auto_record: bool = True
    auto_transcribe: bool = True
    phone_id: str = ""


@dataclass(frozen=True)
class LiveSession:
    id: int
    anchor_id: int
    started_at: str
    directory: Path
    stream_url: str = field(repr=False)


@dataclass(frozen=True)
class StreamSnapshot:
    is_live: bool
    anchor_name: str = ""
    title: str = ""
    record_url: str = field(default="", repr=False)
    flv_url: str = field(default="", repr=False)
    m3u8_url: str = field(default="", repr=False)
    raw: dict[str, Any] | None = field(default=None, repr=False)
