from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any


class TranscriptionUnavailable(RuntimeError):
    pass


class LocalTranscriber:
    """优先调用 mlx-whisper，保留原始 JSON 并导出 TXT/SRT。"""

    def __init__(self, model: str = "large-v3-turbo", ffmpeg: str = "ffmpeg"):
        self.model = model
        self.ffmpeg = ffmpeg

    async def transcribe(self, media_path: Path, output_dir: Path) -> dict[str, Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        wav_path = output_dir / "audio.wav"
        await self._extract_audio(media_path, wav_path)
        result = await asyncio.to_thread(self._run_mlx, wav_path)
        json_path = output_dir / "原始文字稿.json"
        txt_path = output_dir / "原始文字稿.txt"
        srt_path = output_dir / "字幕.srt"
        json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        txt_path.write_text("\n".join(str(s.get("text", "")).strip() for s in result.get("segments", [])), encoding="utf-8")
        srt_path.write_text(_to_srt(result.get("segments", [])), encoding="utf-8")
        return {"json": json_path, "txt": txt_path, "srt": srt_path}

    async def _extract_audio(self, media_path: Path, wav_path: Path) -> None:
        if shutil.which(self.ffmpeg) is None:
            raise TranscriptionUnavailable("未找到 ffmpeg，无法提取音频")
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(media_path),
               "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)]
        process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                        stderr=asyncio.subprocess.PIPE)
        _, stderr = await process.communicate()
        if process.returncode != 0:
            raise TranscriptionUnavailable(f"音频提取失败: {stderr.decode(errors='replace')}")

    def _run_mlx(self, wav_path: Path) -> dict[str, Any]:
        try:
            import mlx_whisper
        except ImportError as exc:
            raise TranscriptionUnavailable(
                "未安装 mlx-whisper。请安装 `pip install 'boss-dashboard[transcription]'`"
            ) from exc
        result = mlx_whisper.transcribe(str(wav_path), path_or_hf_repo=self.model,
                                        language="zh", word_timestamps=False)
        return {"language": result.get("language", "zh"), "segments": result.get("segments", []),
                "text": result.get("text", "")}


def _to_srt(segments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for index, segment in enumerate(segments, 1):
        start = _timestamp(float(segment.get("start", 0)))
        end = _timestamp(float(segment.get("end", 0)))
        blocks.append(f"{index}\n{start} --> {end}\n{str(segment.get('text', '')).strip()}\n")
    return "\n".join(blocks)


def _timestamp(value: float) -> str:
    millis = max(0, round(value * 1000))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

