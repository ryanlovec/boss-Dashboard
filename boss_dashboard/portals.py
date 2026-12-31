"""按主播保留浏览器会话，下播后同步报表。浏览器操作与复盘队列分开。"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

from . import analytics, portal_browser as browser, review
from .models import utc_now

BACKOFF = (60, 240, 600)


def align(rows: list[dict], spans: list[dict]) -> list[dict]:
    """以各录制分段的实际起点和媒体时长对齐。断流期间的采样不归到下一段。"""
    if not spans:
        return []
    index, result = 0, []
    for row in sorted(rows, key=lambda r: r["time"]):
        t = row["time"]
        while index + 1 < len(spans) and spans[index+1]["start"] <= t:
            index += 1
        span = spans[index]
        elapsed = t - span["start"]
        if 0 <= elapsed < span["duration"]:
            result.append(dict(row, time=round(span["offset"] + elapsed, 3)))
    return result


class Portals:
    def __init__(self, db, job_ready, review_ready):
        self.db, self.conn = db, db.connection
        self.job_ready, self.review_ready = job_ready, review_ready
        self.wake = asyncio.Event()
        self.windows = {}
        self.errors = {}
        self.busy = None

    def directory(self, aid, source):
        return self.db.path.parent / ".browser-profiles" / f"{aid}-{source}"

    def _config(self, key):
        return self.conn.execute("SELECT * FROM portals WHERE anchor_id=? AND source=?", key).fetchone()

    def accounts(self, aid):
        result = []
        for source, label in browser.LABELS.items():
            key = (aid, source)
            entry = self._config(key)
            state, message = (entry["state"], entry["message"]) if entry else ("off", "尚未绑定")
            if key in self.errors:
                state, message = "error", self.errors[key]
            if key in self.windows:
                window = self.windows[key]
                state = "binding" if window.get("context") else "opening"
                message = window.get("message", "请在专用浏览器中登录并打开直播报表")
            elif key == self.busy:
                state, message = "syncing", "正在获取分时明细"
            result.append(dict(source=source, label=label, state=state, message=message,
                               enabled=bool(entry and entry["enabled"]), match=entry["account"] if entry else "",
                               updated=entry["updated"] if entry else ""))
        return result

    def statuses(self, sid=None):
        by_session = defaultdict(list)
        query = "SELECT session_id,source,state,message,rows,updated FROM portal_sync"
        rows = (self.conn.execute(query) if sid is None else
                self.conn.execute(query + " WHERE session_id=?", (sid,)))
        for row in rows:
            item = dict(row)
            by_session[item.pop("session_id")].append(dict(item, label=browser.LABELS[row["source"]]))
        return by_session

    async def _login(self, key, window):
        aid, source = key
        try:
            async with browser.profile(self.directory(*key), visible=True) as context:
                context.on("close", lambda *_: window["close"].set())
                page = context.pages[0] if context.pages else await context.new_page()
                config = self._config(key)
                target = config["url"] if config else "https://" + browser.HOSTS[source][0] + "/"
                await page.goto(browser.stable_url(target, source), wait_until="commit", timeout=25000)
                window["context"] = context
                await window["close"].wait()
        except ValueError:
            self.errors[key] = "无法启动专用浏览器，请检查 Google Chrome 安装和绑定地址"
        except Exception:
            if not window["close"].is_set():
                self.errors[key] = "无法打开官方报表，请检查网络与 Google Chrome 安装"
        finally:
            self.windows.pop(key, None)
            self.wake.set()

    async def _close(self, window):
        window["close"].set()
        if not window.get("context"):
            window["task"].cancel()
        await asyncio.gather(window["task"], return_exceptions=True)

    async def action(self, aid: int, source: str, data: dict):
        self.db.get_anchor(aid)
        if source not in browser.LABELS:
            raise ValueError("未知报表平台")
        key = (aid, source)
        action = data.get("action")
        window = self.windows.get(key)
        if self.busy == key and action != "disable":
            raise ValueError("该账号正在同步，请稍后再试")
        if action == "open":
            if window:
                raise ValueError("该平台的登录窗口已打开")
            self.errors.pop(key, None)
            self.windows[key] = window = {"close": asyncio.Event()}
            window["task"] = asyncio.create_task(self._login(key, window))
        elif action == "bind":
            match = data.get("match", "")
            if not isinstance(match, str) or len(match.strip()) > 64 or any(ord(c) < 32 for c in match):
                raise ValueError("请输入不超过 64 字的账号或主播名")
            if not window or not window.get("context"):
                raise ValueError("请先打开专用登录窗口")
            try:
                url = await browser.binding(window["context"], source)
            except ValueError as exc:
                window["message"] = str(exc)
                raise
            except Exception:
                raise ValueError("无法读取当前标签页，请等报表加载完成后再试") from None
            if window["close"].is_set():
                raise ValueError("窗口已关闭，请重新登录")
            await self._close(window)
            with self.conn:
                self.conn.execute("INSERT OR REPLACE INTO portals VALUES (?,?,?,?,1,'ready',?,?)",
                                  (*key, url, match.strip(), "已记录报表页，下播后验证并获取数据", utc_now()))
                self.conn.execute("""UPDATE portal_sync SET state='queued',due=0,attempts=0,message='重新登录后等待补采',
                    updated=? WHERE source=? AND state='login_required' AND session_id IN
                    (SELECT id FROM live_sessions WHERE anchor_id=?)""", (utc_now(), source, aid))
        elif action in ("cancel", "disable"):
            if window:
                await self._close(window)
                self.windows.pop(key, None)
            self.errors.pop(key, None)
            if action == "disable":
                self.disable(aid, source)
        else:
            raise ValueError("不支持的绑定操作")
        self.wake.set()
        return {"ok": True}

    def disable(self, aid, source):
        with self.conn:
            self.conn.execute("""UPDATE portals SET enabled=0,state='off',message='自动获取已停用',updated=?
                              WHERE anchor_id=? AND source=?""", (utc_now(), aid, source))
            self.conn.execute("""UPDATE portal_sync SET state='disabled',message='已停用',updated=?
                WHERE source=? AND state IN ('queued','syncing','retry','login_required') AND session_id IN
                (SELECT id FROM live_sessions WHERE anchor_id=?)""", (utc_now(), source, aid))
        self.job_ready.set()
        self.review_ready.set()

    def schedule(self, sid, *, manual=False):
        session = self.db.session(sid)
        if not (Path(session["directory"]) / "录制分段.json").is_file():
            if manual:
                raise ValueError("仅自动录制的场次有真实时间基准，导入录像请使用分时表")
            return
        if manual and self.conn.execute("""SELECT 1 FROM portal_sync WHERE session_id=?
                         AND state IN ('queued','syncing')""", (sid,)).fetchone():
            raise ValueError("本场已在同步")
        configs = list(self.conn.execute("SELECT * FROM portals WHERE anchor_id=? AND enabled=1",
                                         (session["anchor_id"],)))
        if not configs and manual:
            raise ValueError("请先在系统设置绑定一个报表后台")
        with self.conn:
            for cfg in configs:
                self.conn.execute("""INSERT INTO portal_sync(session_id,source,state,message,updated)
                   VALUES (?,?,'queued','等待获取报表',?) ON CONFLICT(session_id,source) DO UPDATE SET
                   state='queued',message='等待重新获取',attempts=0,due=0,updated=excluded.updated
                   WHERE ?""", (sid, cfg["source"], utc_now(), manual))
        self.wake.set()

    def recover(self):
        with self.conn:
            self.conn.execute("UPDATE portal_sync SET state='queued',message='恢复同步' WHERE state='syncing'")
        for row in self.conn.execute("SELECT id FROM live_sessions WHERE status='recording'").fetchall():
            self.schedule(row["id"])

    def _next(self):
        return self.conn.execute("""SELECT j.*,s.anchor_id,s.directory,p.url,p.account FROM portal_sync j
            JOIN live_sessions s ON j.session_id=s.id JOIN portals p ON p.anchor_id=s.anchor_id AND p.source=j.source
            WHERE p.enabled AND j.state IN ('queued','retry') AND j.due<=?
            AND s.status NOT IN ('recording','processing','reviewing') ORDER BY j.due,j.session_id,j.source LIMIT 1""",
            (time.time(),)).fetchone()

    def _finish(self, job, state, message, count=None):
        due = 0
        if state == "retry":
            attempt = job["attempts"]
            if attempt >= len(BACKOFF):
                state = "error"
            else:
                due = time.time() + BACKOFF[attempt]
                message += f"，{BACKOFF[attempt]//60} 分钟后重试"
        now = utc_now()
        with self.conn:
            updated = self.conn.execute("""UPDATE portal_sync SET state=?,message=?,updated=?,due=?,
                attempts=attempts+1,rows=COALESCE(?,rows) WHERE session_id=? AND source=? AND state='syncing'""",
                (state, message, now, due, count, job["session_id"], job["source"]))
            if updated.rowcount:
                self.conn.execute("""UPDATE portals SET state=?,message=?,updated=?
                    WHERE anchor_id=? AND source=? AND enabled""",
                    ("ready" if state in ("success", "retry") else state, message, now, job["anchor_id"], job["source"]))

    async def sync(self, job):
        sid, source = job["session_id"], job["source"]
        key = (job["anchor_id"], source)
        folder = Path(job["directory"])
        self.busy = key
        with self.conn:
            self.conn.execute("UPDATE portal_sync SET state='syncing',message='正在读取后台',updated=?"
                              " WHERE session_id=? AND source=?", (utc_now(), sid, source))
        try:
            if key in self.windows:
                raise browser.LoginRequired("请先完成浏览器绑定，完成后自动补采")
            spans = await review.recording_spans(folder)
            if not spans:
                raise ValueError("缺少有效的录制时间段，未合并报表")
            start, end = spans[0]["start"], spans[-1]["start"] + spans[-1]["duration"]
            raw = await asyncio.wait_for(browser.fetch(self.directory(*key), source, job["url"],
                                                       job["account"], start, end), 90)
            rows = align(raw, spans)
            if not rows:
                raise browser.ReportPending("数据未覆盖有效录制时间")
            if not self._config(key)["enabled"]:
                return
            target = folder / f"后台-{source}.json"
            if rows != analytics.read_json(target, []):
                session = self.db.session(sid)
                if session["status"] != "queued":
                    self.db.request_processing(sid, bool(session["manual_review"]))
                analytics.save_json(target, rows)
            self._finish(job, "success", f"已对齐 {len(rows)} 行分时数据", len(rows))
        except browser.LoginRequired as exc:
            self._finish(job, "login_required", str(exc))
        except browser.ReportPending as exc:
            self._finish(job, "retry", str(exc))
        except ValueError as exc:
            message = str(exc) if type(exc) is ValueError and str(exc).startswith((
                "无法启动专用浏览器", "缺少有效的录制", "同一时段匹配", "发现多个分时", "报表页数过多",
                "无法读取后台分时")) else "后台数据格式不匹配，请核对已绑定的报表页"
            self._finish(job, "error", message)
        except Exception:
            # Playwright 的原始错误可能带地址、网页文本和文件路径，不能发送至界面、模型或日志。
            self._finish(job, "retry", "报表读取中断，请检查浏览器和网络")
        finally:
            self.busy = None
            self.job_ready.set()
            self.review_ready.set()

    async def run(self):
        try:
            while True:
                self.wake.clear()
                job = self._next()
                if job:
                    await self.sync(job)
                else:
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), 5)
        finally:
            await asyncio.gather(*(self._close(w) for w in list(self.windows.values())), return_exceptions=True)
