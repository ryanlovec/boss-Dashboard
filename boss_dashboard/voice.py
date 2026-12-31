"""从字幕边界和本地 PCM 估算语速、句间间隔和平均声级，不修改原始文字稿。"""

from __future__ import annotations

import math
import re
import sys
import wave
from array import array
from pathlib import Path


_WORDS = re.compile(r"[\u3400-\u9fff]|[a-zA-Z0-9]+(?:['’-][a-zA-Z0-9]+)*")


def _rms_dbfs(audio: wave.Wave_read, start: float, end: float) -> float | None:
    rate = audio.getframerate()
    first, stop = round(start * rate), round(end * rate)
    if first >= stop or stop > audio.getnframes():
        return None
    audio.setpos(first)
    squares = 0
    remaining = stop - first
    while remaining:
        count = min(remaining, 5 * rate)
        samples = array("h", audio.readframes(count))
        if len(samples) != count:
            return None
        if sys.byteorder == "big":
            samples.byteswap()
        squares += sum(x * x for x in samples)
        remaining -= count
    if not squares:
        return None
    return round(10 * math.log10(squares / (stop - first) / (32768 ** 2)), 1)


def enrich(segments: list[dict], directory: Path) -> list[dict]:
    """声级反映整条混音。字幕间隔可能含其他声音，不能当作实测静音。"""
    try:
        audio = wave.open(str(directory / "audio.wav"), "rb")
    except (OSError, EOFError, wave.Error):
        audio = None
    result = []
    previous = None
    try:
        for segment in segments:
            start, end = segment.get("start"), segment.get("end")
            if not all(isinstance(t, (int, float)) and math.isfinite(t) for t in (start, end)) \
                    or start < 0 or end <= start:
                result.append(dict(segment))
                continue
            words = len(_WORDS.findall(segment.get("text") or ""))
            features = {}
            if words:
                features["chars_per_minute"] = round(words * 60 / (end - start), 1)
            if previous is not None and start >= previous:
                features["pause_before"] = round(start - previous, 3)
            previous = end if previous is None else max(previous, end)
            if audio and audio.getnchannels() == 1 and audio.getsampwidth() == 2:
                try:
                    level = _rms_dbfs(audio, start, end)
                except (OSError, EOFError, ValueError, wave.Error):
                    level = None
                if level is not None:
                    features["rms_dbfs"] = level
            result.append({**segment, "audio": features})
    finally:
        if audio:
            audio.close()
    return result
