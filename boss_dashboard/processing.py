"""本地任务只在运行期间保留进度。Codex 的已提交批次由场次队列提供。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

_STEPS = {"archive": "录像归档", "transcribe": "语音转写", "frames": "关键帧",
          "motion": "动作识别", "align": "逐句对齐", "screening": "文字预筛", "codex": "Codex 复盘"}
_running: dict[tuple, dict] = {}
_current: ContextVar[dict | None] = ContextVar("processing", default=None)
_lock = Lock()


@contextmanager
def track(row: dict):
    """随 asyncio 任务和 to_thread 传递本次运行的进度，退出后旧线程无法更新新任务。"""
    key = row["id"], row["directory"]
    state = dict(stage="archive", detail="正在读取录像")
    with _lock:
        _running[key] = state
    token = _current.set(state)
    try:
        yield
    finally:
        _current.reset(token)
        with _lock:
            if _running.get(key) is state:
                del _running[key]


def update(stage: str, detail: str, done: int | None = None, total: int | None = None) -> None:
    """done 只计已完成的批次。单独使用媒体工具时无需创建场次。"""
    state = _current.get()
    if state is not None:
        with _lock:
            state.update(stage=stage, detail=detail, done=done, total=total)


def _view(stage: str, detail: str, active: bool, done=None, total=None) -> dict:
    return dict(stage=stage, label=_STEPS[stage], detail=detail,
                index=list(_STEPS).index(stage) + 1, steps=list(_STEPS.values()),
                done=done, total=total, active=active)


def progress(row: dict) -> dict | None:
    status = row["status"]
    if status == "queued":
        return _view("archive", "等待重新处理" if row.get("error") else "等待本机处理", False)
    if status == "processing":
        with _lock:
            state = _running.get((row["id"], row["directory"]))
            if state:
                return _view(**state, active=True)
        return _view("archive", "正在准备录像", True)
    if status in ("pending_review", "reviewing"):
        active = status == "reviewing"
        detail = "Codex 正在复盘" if active else "等待 Codex 复盘"
        batch, total = row.get("review_batch"), row.get("review_total")
        if batch and total:
            return _view("codex", f"{detail}第 {batch} 批，共 {total} 批", active, batch - 1, total)
        return _view("codex", detail, active)
    return None
