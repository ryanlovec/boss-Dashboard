"""仅监听本机的桌面服务。HTTP 边界负责参数解析与文件流。"""
from __future__ import annotations

import asyncio

import sqlite3
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

from . import analytics, json_data, review
from .dashboard import Dashboard
from .iphone import IPhoneClient, IPhoneError
from .phone_link import PhoneLink

STATIC = Path(__file__).parent / "web"
UPLOADS = {"import": {".mp4", ".mov", ".m4v", ".mkv", ".flv", ".ts", ".webm"},
           "metrics": {".csv", ".xlsx", ".jsonl"}, "transcript": {".srt", ".json"}}


def respond(value, *, status=200):
    return web.json_response(value, status=status, dumps=json_data.dumps)


@web.middleware
async def local_only(request: web.Request, handler):
    host = request.host.split(":")[0].lower()
    origin = request.headers.get("Origin")
    if (host not in ("127.0.0.1", "localhost") or
            (origin and origin != "http://" + request.host) or
            request.headers.get("Sec-Fetch-Site") == "cross-site" or
            (request.method == "POST" and request.headers.get("X-Boss") != "1")):
        raise web.HTTPForbidden()
    try:
        response = await handler(request)
    except web.HTTPException:
        raise
    except sqlite3.IntegrityError:
        response = respond({"error": "该直播间已添加，请检查主播列表"}, status=409)
    except (TypeError, KeyError, ValueError, IPhoneError) as exc:
        response = respond({"error": str(exc)[:250] or "参数不完整"}, status=400)
    except Exception as exc:
        response = respond({"error": f"请求未完成（{type(exc).__name__}），请检查本机环境和配置"}, status=500)
    response.headers.update({
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; media-src 'self' blob:; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
    })
    return response


async def form_data(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError("无效的 JSON 对象")
    return body


async def _receive_file(root: Path, kind: str, suffix: str, read_chunk) -> Path:
    if suffix not in UPLOADS[kind]:
        raise ValueError("可导入 " + "、".join(sorted(UPLOADS[kind])))
    file = root / ("source" + suffix)
    limit = 1024**4 if kind == "import" else 256 * 1024**2
    with file.open("xb") as target:
        while chunk := await read_chunk(1024 * 512):
            if target.tell() + len(chunk) > limit:
                raise ValueError("导入文件过大，请按场次拆分")
            await asyncio.to_thread(target.write, chunk)
    if not file.stat().st_size:
        raise ValueError("请选择非空文件")
    return file


def _offset(value: str) -> float:
    offset = float(value or 0)
    if not -604800 <= offset <= 604800:
        raise ValueError("偏移秒数不在有效范围")
    return offset


async def read_upload(request, root: Path, kind: str):
    # 原生 URLSession 从文件直接传输，长录像无需在客户端再拼一份 multipart 文件。
    if request.content_type == "application/octet-stream":
        fields = {"offset": _offset(request.query.get("offset", ""))}
        if kind == "import":
            fields["anchor_id"] = int(request.query["anchor_id"])
        suffix = request.query.get("suffix", "").lower()
        return await _receive_file(root, kind, suffix, request.content.read), fields
    reader = await request.multipart()
    result = {}
    file = None
    async for part in reader:
        if part.name == "anchor_id":
            result[part.name] = int(await part.text())
        elif part.name == "offset":
            result["offset"] = _offset(await part.text())
        elif part.name == "file" and file is None:
            suffix = Path(part.filename or "").suffix.lower()
            file = await _receive_file(root, kind, suffix, part.read_chunk)
    if not file:
        raise ValueError("请选择非空文件")
    return file, result


class Routes:
    def __init__(self, dashboard: Dashboard):
        self.board = dashboard
        self.phones = IPhoneClient()
        self.link = PhoneLink(self.phones)
        self.preview_cache = {}
        self.preview_slots = asyncio.Semaphore(2)

    async def static(self, request):
        name = request.match_info.get("file") or "index.html"
        path = STATIC / name
        if path.suffix.lower() not in (".js", ".html", ".css", ".svg", ".woff2", ".png", ".ico") or not path.is_file():
            raise web.HTTPNotFound()
        result = web.FileResponse(path)
        if path.suffix == ".js":
            result.content_type = "text/javascript"
        return result

    async def training(self, request):
        if request.method == "GET":
            return respond(self.board.training.catalog())
        return respond(await self.board.training.run(request.match_info["action"], await form_data(request)))

    async def general(self, request):
        action = request.match_info["action"]
        if action == "state":
            return respond(await self.board.state())
        if action == "team":
            return respond(await self.board.team(int(request.query.get("days", 7))))
        if action == "phones":
            return respond(await self.phones.overview())
        body = await form_data(request)
        if action == "update":
            return respond(self.board.service.updates.request(body.get("action")))
        if action == "monitor":
            return respond(await self.board.settings({"monitoring": body["enabled"]}))
        if action == "settings":
            return respond(await self.board.settings(body))
        if action == "ask":
            return respond(await self.board.ask(body["question"]))
        raise web.HTTPNotFound()

    async def edit(self, request):
        aid = request.match_info.get("aid")
        return respond(self.board.edit_anchor(int(aid) if aid else None, await form_data(request),
                                                         request.match_info.get("action")))

    async def portal(self, request):
        return respond(await self.board.service.portals.action(
            int(request.match_info["aid"]), request.match_info["source"], await form_data(request)))

    async def preview(self, request):
        aid = int(request.match_info["aid"])
        live = self.board.service.active.get(aid)
        if not live:
            raise web.HTTPNotFound()
        cached = self.preview_cache.get(aid)
        if cached and cached[0] == live.id and time.monotonic()-cached[1] < 6:
            return web.Response(body=cached[2], content_type="image/jpeg")
        parts = sorted(live.directory.glob("原始录像*.ts"))
        if not parts or parts[-1].stat().st_size < 10000:
            raise web.HTTPNotFound()
        async with self.preview_slots:
            data = await asyncio.wait_for(review.media_command(
                "ffmpeg", "-v", "error", "-sseof", "-4", "-i", str(parts[-1]), "-frames:v", "1",
                "-vf", "scale=384:-2", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1"), 12)
            self.preview_cache[aid] = (live.id, time.monotonic(), data)
        return web.Response(body=data, content_type="image/jpeg")

    async def upload(self, request):
        action = request.match_info.get("kind", "import")
        with tempfile.TemporaryDirectory(dir=self.board.db.path.parent) as storage:
            file, fields = await read_upload(request, Path(storage), action)
            if action == "import":
                await review.duration_of(file)
                data = self.board.import_video(fields["anchor_id"], file)
            else:
                data = await self.board.supplement(int(request.match_info["sid"]), action, file, fields.get("offset", 0))
        return respond(data)

    async def archive(self, request):
        sid = int(request.match_info["sid"])
        action = request.match_info.get("action")
        row = self.board.db.session(sid)
        folder = Path(row["directory"])
        if action == "sync":
            self.board.editable(sid)
            self.board.service.portals.schedule(sid, manual=True)
            return respond({"ok": True})
        if action == "retry":
            self.board.editable(sid)
            self.board.service.enqueue(sid, manual=True)
            return respond({"ok": True})
        if action == "notes":
            data = await form_data(request)
            text = str(data["text"]).strip()
            seconds = analytics.seconds(data["time"])
            if not 1 <= len(text) <= 2000:
                raise ValueError("批注限 1 至 2000 字")
            self.board.db.add_note(sid, seconds, text)
            return respond({"ok": True})
        if action in ("video", "clip"):
            if not row["video_path"] or not Path(row["video_path"]).is_file():
                raise web.HTTPNotFound()
            video = Path(row["video_path"])
            if action == "clip":
                return await self.clip(request, video, sid)
            return web.FileResponse(video)
        if "file" in request.match_info:
            frame = folder / "frames" / request.match_info["file"]
            if frame.is_symlink() or not frame.is_file():
                raise web.HTTPNotFound()
            return web.FileResponse(frame)
        if action == "coaching":
            return respond(await self.board.coaching(sid, int(request.query.get("span", "60"))))
        detail = await self.board.detail(sid)
        if action == "analysis":
            duration = detail["session"]["summary"].get("duration", 0)
            data = await asyncio.to_thread(analytics.correlations, detail["segments"], detail["metrics"], duration)
            return respond(data)
        if "format" in request.match_info:
            from .exports import render
            fmt = request.match_info["format"]
            body, mime, name = await asyncio.to_thread(render, "html" if fmt == "pdf" else fmt, detail)
            disposition = "inline" if fmt == "pdf" else "attachment"
            return web.Response(body=body, content_type=mime,
                headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name)}"})
        return respond(detail)

    async def clip(self, request, video: Path, sid: int):
        start, end = (analytics.seconds(request.query[k]) for k in ("start", "end"))
        if end <= start or end-start > 600 or start >= await review.duration_of(video):
            raise ValueError("请选择录像中 0 至 600 秒的有效片段")
        folder = video.parent / "选段"
        folder.mkdir(exist_ok=True)
        output = folder / f"clip-{sid}-{start:.3f}-{end:.3f}.mp4"
        if not output.exists():
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                dest = Path(temp) / "clip.mp4"
                await review.media_command("ffmpeg", "-v", "error", "-ss", str(start), "-i", str(video),
                    "-t", str(end-start), "-c:v", "libx264", "-preset", "veryfast", "-threads", "2",
                    "-c:a", "aac", "-movflags", "+faststart", str(dest))
                dest.replace(output)
        return web.FileResponse(output, headers={"Content-Disposition": f'attachment; filename="{output.name}"'})

    async def phone_link(self, request):
        action = "status"
        if request.method == "POST":
            body = await form_data(request)
            if set(body) != {"action"} or body["action"] not in ("connect", "disconnect", "open", "start"):
                raise ValueError("不支持的手机连接操作")
            action = body["action"]
        return respond(await self.link.run(action))

    async def phone(self, request):
        device = request.match_info["device"]
        if request.method == "GET":
            return web.Response(body=await self.phones.screenshot(device), content_type="image/jpeg")
        data = await form_data(request)
        action = data.pop("action")
        return respond(await self.phones.control(device, action, data))


def application(board: Dashboard) -> web.Application:
    @web.middleware
    async def track_writes(request, handler):
        if request.method != "POST" and not request.path.endswith("/clip"):
            return await handler(request)
        updates = board.service.updates
        if updates.restarting:
            return respond({"error": "看台正在升级，重启后请重试"}, status=503)
        updates.requests += 1
        try:
            return await handler(request)
        finally:
            updates.requests -= 1

    app = web.Application(middlewares=[local_only, track_writes])
    r = Routes(board)
    sid = r"/api/sessions/{sid:\d+}"
    aid = r"/api/anchors/{aid:\d+}"
    app.add_routes([
        web.get("/api/{action:state|team|phones}", r.general),
        web.post("/api/{action:monitor|settings|ask|update}", r.general),
        web.get("/api/training", r.training),
        web.post("/api/training/{action:open|preview|save|remove|correct}", r.training),
        web.post("/api/anchors", r.edit), web.post(aid, r.edit),
        web.post(aid + "/portals/{source:douyin|qianchuan}", r.portal),
        web.post(aid + "/{action:delete|stop}", r.edit), web.get(aid + "/preview", r.preview),
        web.post("/api/import", r.upload), web.post(sid + "/{kind:metrics|transcript}", r.upload),
        web.get(sid, r.archive), web.get(sid + "/{action:video|clip|analysis|coaching}", r.archive),
        web.post(sid + "/{action:retry|notes|sync}", r.archive),
        web.get(sid + r"/frames/{file:(?:frame|sheet)-[0-9]+\.jpg}", r.archive),
        web.get(sid + "/export/{format:json|md|html|pdf|docx|txt|srt}", r.archive),
        web.get("/api/iphone-link", r.phone_link),
        web.post("/api/iphone-link", r.phone_link),
        web.get("/api/phones/{device}/screen", r.phone),
        web.post("/api/phones/{device}/control", r.phone),
        web.get("/", r.static), web.get(r"/{file:[a-zA-Z0-9_.-]+}", r.static),
    ])
    return app
