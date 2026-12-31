from __future__ import annotations

import asyncio
import math
import shutil
import tempfile
import wave
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Iterator

from . import json_data, processing


SAMPLE_RATE = 16_000


class TranscriptionUnavailable(RuntimeError):
    pass


@contextmanager
def _new_file(path: Path) -> Iterator[Path]:
    """同卷临时文件写完才发布。并发重试也不能覆盖已有原稿。"""
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        yield staged
        try:
            path.hardlink_to(staged)
        except FileExistsError:
            raise
        except OSError:
            # exFAT 不支持硬链接，使用独占创建，已有原稿不覆盖。
            with path.open("xb") as dest:
                try:
                    with staged.open("rb") as src:
                        shutil.copyfileobj(src, dest)
                except BaseException:
                    dest.close()
                    path.unlink(missing_ok=True)
                    raise


def timed_segment(row) -> bool:
    if not isinstance(row, dict) or not isinstance(row.get("text"), str):
        return False
    start, end = row.get("start"), row.get("end")
    return (all(type(t) in (int, float) and math.isfinite(t) for t in (start, end))
            and 0 <= start <= end)


def _read_result(path: Path) -> dict[str, Any]:
    try:
        result = json_data.loads(path.read_text(encoding="utf-8"))
        if isinstance(result, dict) and isinstance(result.get("segments"), list):
            return result
    except ValueError:
        pass
    raise TranscriptionUnavailable(f"{path.name} 格式不完整，已保留原文件，请检查后重试")


class LocalTranscriber:
    """保留整场 WAV 和逐段识别结果，合并为统一时间轴的 JSON、TXT、SRT。"""

    def __init__(self, model: str = "mlx-community/whisper-large-v3-turbo",
                 ffmpeg: str = "ffmpeg", *, chunk_seconds: int = 600):
        if chunk_seconds <= 0:
            raise ValueError("转写分段时长必须大于零")
        self.model = model
        self.ffmpeg = ffmpeg
        self.chunk_seconds = chunk_seconds

    async def transcribe(self, media_path: Path, output_dir: Path) -> dict[str, Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        json_path = output_dir / "原始文字稿.json"
        txt_path = output_dir / "原始文字稿.txt"
        srt_path = output_dir / "字幕.srt"
        if json_path.exists():
            processing.update("transcribe", "正在读取已有文字稿")
            result = _read_result(json_path)
        else:
            wav_path = output_dir / "audio.wav"
            if not wav_path.exists():
                processing.update("transcribe", "正在从录像提取音频")
                with _new_file(wav_path) as staged:
                    await self._extract_audio(media_path, staged)
                    _audio_frames(staged)
            result = await self._transcribe_chunks(wav_path)
            with _new_file(json_path) as staged:
                staged.write_text(json_data.dumps(result, indent=2), encoding="utf-8")
        segments = result["segments"]
        if not txt_path.exists():
            with _new_file(txt_path) as staged:
                lines = (s["text"].strip() for s in segments
                         if isinstance(s, dict) and isinstance(s.get("text"), str))
                staged.write_text("\n".join(lines), encoding="utf-8")
        if not srt_path.exists():
            with _new_file(srt_path) as staged:
                staged.write_text(_to_srt(segments), encoding="utf-8")
        return {"json": json_path, "txt": txt_path, "srt": srt_path}

    async def _transcribe_chunks(self, wav_path: Path) -> dict[str, Any]:
        total = _audio_frames(wav_path)
        step = self.chunk_seconds * SAMPLE_RATE
        folder = wav_path.parent / "转写分段"
        folder.mkdir(exist_ok=True)
        source = [self.model, step, total, wav_path.stat().st_mtime_ns]
        segments = []
        texts = []
        chunks = range(0, total, step)
        for index, start in enumerate(chunks):
            processing.update("transcribe", f"正在处理第 {index+1} 段音频，共 {len(chunks)} 段",
                              index, len(chunks))
            count = min(step, total - start)
            checkpoint = folder / f"{index:06d}.json"
            if checkpoint.exists():
                part = _read_result(checkpoint)
                if part.get("source") != source:
                    raise TranscriptionUnavailable("音频、模型或分段时长已变化，请检查原转写分段")
            else:
                part = json_data.clean(await asyncio.to_thread(self._recognize, wav_path, start, count))
                with _new_file(checkpoint) as staged:
                    staged.write_text(json_data.dumps({**part, "source": source}),
                                      encoding="utf-8")
            texts.append(part["text"])
            offset = start / SAMPLE_RATE
            duration = count / SAMPLE_RATE
            for segment in part["segments"]:
                if not timed_segment(segment):
                    # 保留无法对齐的原文，不虚构时间或让它占用第 0 秒。
                    if isinstance(segment, dict) and isinstance(segment.get("text"), str):
                        segments.append(dict(segment, id=len(segments), start=None, end=None))
                    continue
                begin = min(duration, max(0, segment["start"]))
                end = min(duration, max(begin, segment["end"]))
                item = dict(segment, id=len(segments), start=offset + begin, end=offset + end)
                if type(item.get("seek")) in (int, float):  # Whisper 的 mel 帧间隔为 10 毫秒
                    item["seek"] += round(offset * 100)
                segments.append(item)
        processing.update("transcribe", "正在合并分段文字稿", len(chunks), len(chunks))
        return {"language": "zh", "segments": segments, "text": "".join(texts)}

    def _recognize(self, path: Path, start: int, count: int) -> dict[str, Any]:
        with wave.open(str(path), "rb") as audio:
            audio.setpos(start)
            pcm = audio.readframes(count)
        if len(pcm) != count * 2:
            raise TranscriptionUnavailable("WAV 音频不完整，请检查原文件")
        return self._run_mlx(pcm)

    async def _extract_audio(self, media_path: Path, wav_path: Path) -> None:
        if shutil.which(self.ffmpeg) is None:
            raise TranscriptionUnavailable("未找到 ffmpeg，无法提取音频")
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror",
               "-protocol_whitelist", "file,pipe", "-i", str(media_path),
               "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
               "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", str(wav_path)]
        process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                        stderr=asyncio.subprocess.PIPE)
        try:
            _, stderr = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            await process.communicate()
            raise
        if process.returncode != 0:
            raise TranscriptionUnavailable(f"音频提取失败: {stderr.decode(errors='replace')}")

    def _run_mlx(self, pcm: bytes) -> dict[str, Any]:
        try:
            import mlx_whisper
            import numpy as np
        except ImportError as exc:
            raise TranscriptionUnavailable(
                "未安装 mlx-whisper。请安装 `pip install 'boss-dashboard[transcription]'`"
            ) from exc
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        result = mlx_whisper.transcribe(samples, path_or_hf_repo=self.model,
                                        language="zh", word_timestamps=False)
        return {"language": result["language"], "segments": result["segments"], "text": result["text"]}


def _audio_frames(path: Path) -> int:
    try:
        with wave.open(str(path), "rb") as audio:
            if audio.getparams()[:3] == (1, 2, SAMPLE_RATE) and audio.getnframes():
                return audio.getnframes()
    except (wave.Error, EOFError):
        pass
    raise TranscriptionUnavailable("音频为空或不是单声道 16 kHz 16 位 PCM WAV，请检查音频文件")


def _to_srt(segments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for index, segment in enumerate(filter(timed_segment, segments), 1):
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
