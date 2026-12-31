import asyncio
import json
import shutil
import subprocess
import wave
from unittest.mock import AsyncMock, Mock

import pytest

from boss_dashboard.transcriber import LocalTranscriber, TranscriptionUnavailable


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="需 FFmpeg 生成并解码测试音频")
def test_ffmpeg_resume_and_global_timestamps(tmp_path, monkeypatch):
    video = tmp_path / "直播录像.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=2.5",
        "-c:a", "aac", str(video),
    ], check=True)
    transcriber = LocalTranscriber(chunk_seconds=1)
    assert transcriber.model == "mlx-community/whisper-large-v3-turbo"
    lengths = []

    def recognize(pcm):
        assert any(pcm)
        lengths.append(len(pcm) // 2)
        if len(lengths) == 2:
            raise RuntimeError("模拟第二段失败")
        text = f"第{len(lengths)}次"
        return {"language": "zh", "text": text, "segments": [
            {"id": 0, "seek": 0, "start": 0.125, "end": 1.2, "text": text},
        ]}

    monkeypatch.setattr(transcriber, "_run_mlx", recognize)
    with pytest.raises(RuntimeError, match="模拟"):
        asyncio.run(transcriber.transcribe(video, tmp_path))
    assert not (tmp_path / "原始文字稿.json").exists()
    assert len(list((tmp_path / "转写分段").glob("*.json"))) == 1
    transcriber.ffmpeg = "missing-ffmpeg"
    files = asyncio.run(transcriber.transcribe(video, tmp_path))
    assert lengths[:3] == [16000] * 3
    assert len(lengths) == 4 and 7900 <= lengths[-1] <= 8500
    with wave.open(str(tmp_path / "audio.wav")) as wav:
        assert sum(lengths[1:]) == wav.getnframes()
    result = json.loads(files["json"].read_text(encoding="utf-8"))
    assert result["text"] == "第1次第3次第4次"
    assert [s["id"] for s in result["segments"]] == [0, 1, 2]
    assert [s["seek"] for s in result["segments"]] == [0, 100, 200]
    assert [s["start"] for s in result["segments"]] == [0.125, 1.125, 2.125]
    assert result["segments"][-1]["end"] == 2 + lengths[-1] / 16000
    assert "00:00:01,125 --> 00:00:02,000" in files["srt"].read_text(encoding="utf-8")
    assert files["txt"].read_text(encoding="utf-8") == "第1次\n第3次\n第4次"
    times = [path.stat().st_mtime_ns for path in files.values()]
    assert asyncio.run(transcriber.transcribe(video, tmp_path)) == files
    assert times == [path.stat().st_mtime_ns for path in files.values()]
    assert len(lengths) == 4


def test_restore_missing_export_preserves_originals(tmp_path):
    original = tmp_path / "原始文字稿.json"
    raw = b'{"segments":[{"start":1,"end":2,"text":"OK"}]}'
    original.write_bytes(raw)
    (tmp_path / "原始文字稿.txt").write_bytes(b"original")
    files = asyncio.run(LocalTranscriber().transcribe(tmp_path / "missing.mp4", tmp_path))
    assert files["json"].read_bytes() == raw
    assert files["txt"].read_bytes() == b"original"
    assert "OK" in files["srt"].read_text(encoding="utf-8")


def test_corrupt_original_is_preserved(tmp_path):
    original = tmp_path / "原始文字稿.json"
    original.write_bytes(b"{")
    with pytest.raises(TranscriptionUnavailable, match="保留"):
        asyncio.run(LocalTranscriber().transcribe(tmp_path / "v.mp4", tmp_path))
    assert original.read_bytes() == b"{"


def test_nonfinite_whisper_metadata_and_invalid_timing(tmp_path, monkeypatch):
    with wave.open(str(tmp_path / "audio.wav"), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes(bytes(32000))
    transcriber = LocalTranscriber()
    result = dict(text="可用文字保留文字", segments=[
        dict(start=0, end=.8, text="可用文字", seek=float("nan"), no_speech_prob=float("nan"),
             words=[{"probability": float("-inf")}]),
        dict(start=.8, end=float("inf"), text="保留文字"),
    ])
    recognize = Mock(return_value=result)
    monkeypatch.setattr(transcriber, "_run_mlx", recognize)
    files = asyncio.run(transcriber.transcribe(tmp_path / "missing.mp4", tmp_path))
    checkpoint = tmp_path / "转写分段" / "000000.json"
    for path in [checkpoint, files["json"]]:
        parsed = json.loads(path.read_bytes(), parse_constant=pytest.fail)
        first, last = parsed["segments"]
        assert first["no_speech_prob"] is None and first["words"][0]["probability"] is None
        assert first["seek"] is None and last["end"] is None
    assert "保留文字" in files["txt"].read_text(encoding="utf-8")
    subtitles = files["srt"].read_text(encoding="utf-8")
    assert "保留文字" not in subtitles and "可用文字" in subtitles

    # 模拟另一台机器留下的旧版分段。恢复时原始检查点不改写，也不重跑 MLX。
    raw = checkpoint.read_bytes().replace(b'"no_speech_prob": null', b'"no_speech_prob": NaN')
    assert b"NaN" in raw
    checkpoint.write_bytes(raw)
    resumed = asyncio.run(transcriber._transcribe_chunks(tmp_path / "audio.wav"))
    json.dumps(resumed, allow_nan=False)
    assert resumed["segments"][0]["no_speech_prob"] is None
    recognize.assert_called_once()
    assert checkpoint.read_bytes() == raw


def test_cancel_reaps_extractor(tmp_path, monkeypatch):
    process = Mock(returncode=None)
    process.communicate = AsyncMock(side_effect=[asyncio.CancelledError, (None, b"")])
    monkeypatch.setattr(shutil, "which", lambda _: "ffmpeg")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(LocalTranscriber().transcribe(tmp_path / "v.mp4", tmp_path))
    process.kill.assert_called_once()
    assert process.communicate.await_count == 2
    assert not list(tmp_path.iterdir())
