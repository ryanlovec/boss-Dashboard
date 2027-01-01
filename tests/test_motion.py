import asyncio
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from boss_dashboard import motion


def single(t, **values):
    return dict(time=t, people=1, center=0.5, **values)


def test_stable_postures_and_mouth_changes_are_timestamped():
    rows = [single(0, mouth=0.03), single(1, mouth=0.12, raised=True),
            single(2, raised=True), single(3, raised=True, yaw=0.6),
            single(4, yaw=0.5), single(5, head=0.15, pitch=0.4, together=True),
            single(6, head=0.06, together=True)]
    samples, summary = motion._timeline(rows, 6.25, 1)
    assert samples[1]["labels"] == ["口型变化", "抬手"]
    assert samples[3]["labels"] == ["抬手", "转头候选"]
    assert samples[-1]["end"] == 6.25
    assert {r["name"]: (r["count"], r["seconds"]) for r in summary} == {
        "抬手": (1, 3), "转头候选": (1, 2), "口型变化": (1, 1),
        "低头候选": (1, 1.25), "展示动作候选": (1, 1.25),
    }


def test_ambiguous_absent_and_isolated_samples_are_not_actions():
    rows = [dict(time=0, people=0), dict(time=1, people=0),
            single(2, raised=True), dict(time=3, people=2, raised=True),
            dict(time=4, people=0), dict(time=5, people=0),
            dict(time=6, people=1, raised=True), single(7, raised=True),
            dict(time=8, people=0), single(9, mouth=0.12),
            dict(time=10, people=1, center=0.8, mouth=0.01)]
    samples, summary = motion._timeline(rows, 11, 1)
    assert summary == []
    assert all(not s["labels"] for s in samples)


def test_departure_needs_previous_visibility_and_excludes_gaps():
    rows = [single(0), dict(time=2, people=0), dict(time=4, people=0),
            dict(time=12, people=0), dict(time=14, people=0), single(16),
            dict(time=18, people=0), dict(time=20, people=0)]
    samples, summary = motion._timeline(rows, 20.5, 2)
    assert summary == [dict(name="离镜候选", count=2, seconds=6.5)]
    assert samples[2]["end"] == 6 and not samples[3]["labels"]


def test_subject_position_jump_starts_a_separate_episode():
    rows = [dict(time=t, people=1, center=x, raised=True) for t, x in enumerate([0.2, 0.2, 0.7, 0.7])]
    _, summary = motion._timeline(rows, 4, 1)
    assert summary == [dict(name="抬手", count=2, seconds=4)]


def test_non_mac_and_failed_detection_are_explained(tmp_path, monkeypatch):
    video = tmp_path / "test.mp4"
    video.touch()
    monkeypatch.setattr(motion, "sys", SimpleNamespace(platform="win32"))
    result = asyncio.run(motion.analyze(video, tmp_path, [], 2))
    assert "macOS" in result["message"] and not result["samples"]
    monkeypatch.setattr(motion, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(motion, "_observe", AsyncMock(side_effect=RuntimeError("private path")))
    result = asyncio.run(motion.analyze(video, tmp_path, [], 2))
    assert result["sample_count"] == 0 and not result["summary"]
    assert "未完成" in result["message"] and "private path" not in result["message"]


def test_resume_after_timeout_and_invalidate_when_video_changes(tmp_path, monkeypatch):
    video = tmp_path / "test.mp4"
    video.touch()
    monkeypatch.setattr(motion, "sys", SimpleNamespace(platform="darwin"))
    observe = AsyncMock(side_effect=[[single(299, raised=True)], asyncio.TimeoutError(),
                                     [single(300, raised=True)], [single(299)], [single(300)]])
    monkeypatch.setattr(motion, "_observe", observe)
    result = asyncio.run(motion.analyze(video, tmp_path, [], 300.25))
    assert "超时" in result["message"] and not result["samples"]
    result = asyncio.run(motion.analyze(video, tmp_path, [], 300.25))
    assert observe.await_count == 3 and result["sample_count"] == 2
    assert result["summary"] == [dict(name="抬手", count=1, seconds=1.25)]
    video.write_bytes(b"new")
    result = asyncio.run(motion.analyze(video, tmp_path, [], 300.25))
    assert observe.await_count == 5 and result["summary"] == []


def test_packaged_command_and_existing_frames(tmp_path, monkeypatch):
    app = tmp_path / "新天众梦AI主播蒸馏平台.app"
    monkeypatch.setenv("BOSS_DESKTOP_BUNDLE", str(app))
    (tmp_path / "frames").mkdir()
    files = {t: tmp_path / "frames" / f"frame-{t}.jpg" for t in (300, 302)}
    for file in files.values():
        file.touch()
    capture = AsyncMock(return_value=json.dumps([{"people": 0}, {"people": 0}]))
    monkeypatch.setattr(motion.vision, "_capture", capture)
    rows = asyncio.run(motion._observe(tmp_path / "test.mp4", files, 300, 304, 2))
    assert [r["time"] for r in rows] == [300, 302]
    capture.assert_awaited_once_with(str(app / "Contents/MacOS/BodyVision"), *map(str, files.values()))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="需要 FFmpeg")
def test_ffmpeg_uses_real_timestamps_without_filling_gaps(tmp_path):
    video = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=red:size=96x64:rate=30000/1001:duration=5.3",
                    "-vf", "select='not(between(t,1,3))'", "-fps_mode", "vfr", str(video)], check=True)
    images = asyncio.run(motion._extract(video, tmp_path, 0, 1))
    assert [t for t, _ in images] == pytest.approx([0, 3.003, 4.004, 5.005], abs=0.002)
    assert all(path.stat().st_size for _, path in images)


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision 仅在 Mac 可用")
def test_native_helper_handles_empty_scene(tmp_path, monkeypatch):
    from PIL import Image

    built = list((motion._ROOT / "dist").glob("mac-*/安装/新天众梦AI主播蒸馏平台.app"))
    if built:
        app = max(built, key=lambda path: path.stat().st_mtime)
        monkeypatch.setenv("BOSS_DESKTOP_BUNDLE", str(app))
    image = tmp_path / "empty.jpg"
    Image.new("RGB", (360, 640)).save(image)
    rows = asyncio.run(motion._observe(tmp_path / "test.mp4", {0: image}, 0, 1, 1))
    assert rows == [dict(people=0, time=0)]
