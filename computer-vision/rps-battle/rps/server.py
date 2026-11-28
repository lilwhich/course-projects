"""本地 Web 服务：页面、MJPEG 视频流、WebSocket 状态推送。

浏览器只访问 127.0.0.1，属于安全上下文，无需证书即可正常显示。
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from aiohttp import web

log = logging.getLogger("rps.web")

BOUNDARY = "rpsframe"


def web_root() -> Path:
    """源码运行取项目内 web/，打包后取解包临时目录。"""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "web"
    return Path(__file__).resolve().parent.parent / "web"


def make_app(session, stop: asyncio.Event | None = None) -> web.Application:
    app = web.Application()
    app["session"] = session
    app["stop"] = stop
    app["clients"] = 0
    app["last_seen"] = asyncio.get_running_loop().time()
    app.router.add_get("/", index)
    app.router.add_get("/video", video)
    app.router.add_get("/ws", websocket)
    app.router.add_post("/quit", quit_app)
    app.router.add_get("/{name}", static_file)
    if stop is not None:
        app.on_startup.append(_watch_idle)
    return app


async def _watch_idle(app: web.Application) -> None:
    """浏览器关掉之后，留一个没人看的进程没有意义，闲置太久就自行退出。"""
    async def loop() -> None:
        while True:
            await asyncio.sleep(5)
            if app["clients"] <= 0 and asyncio.get_running_loop().time() - app["last_seen"] > 120:
                log.info("网页已关闭，程序退出")
                app["stop"].set()
                return
    asyncio.create_task(loop())


async def quit_app(request: web.Request) -> web.StreamResponse:
    stop = request.app.get("stop")
    if stop is not None:
        stop.set()
    return web.json_response({"ok": True})


async def index(request: web.Request) -> web.StreamResponse:
    path = web_root() / "index.html"
    if not path.exists():
        return web.Response(text="web/index.html 缺失", status=500)
    return web.FileResponse(path)


async def static_file(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    path = (web_root() / name).resolve()
    if not str(path).startswith(str(web_root().resolve())) or not path.exists():
        return web.Response(status=404)
    return web.FileResponse(path)


async def video(request: web.Request) -> web.StreamResponse:
    session = request.app["session"]
    cam = session.cam
    resp = web.StreamResponse(headers={
        "Content-Type": f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        "Cache-Control": "no-store, no-cache, must-revalidate",
        "Pragma": "no-cache",
        "Connection": "close",
    })
    await resp.prepare(request)
    try:
        while True:
            jpeg = cam.get_jpeg()
            if jpeg:
                await resp.write(
                    f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                    f"Content-Length: {len(jpeg)}\r\n\r\n".encode())
                await resp.write(jpeg)
                await resp.write(b"\r\n")
            await asyncio.sleep(0.05)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    return resp


async def websocket(request: web.Request) -> web.StreamResponse:
    session = request.app["session"]
    ws = web.WebSocketResponse(heartbeat=25)
    await ws.prepare(request)
    request.app["clients"] += 1
    request.app["last_seen"] = asyncio.get_running_loop().time()

    async def pump() -> None:
        try:
            while not ws.closed:
                await ws.send_json({"t": "state", "s": session.snapshot()})
                await asyncio.sleep(0.1)
        except (ConnectionResetError, RuntimeError):
            pass

    task = asyncio.create_task(pump())
    try:
        async for msg in ws:
            request.app["last_seen"] = asyncio.get_running_loop().time()
            if msg.type != web.WSMsgType.TEXT:
                continue
            import json
            try:
                data = json.loads(msg.data)
            except json.JSONDecodeError:
                continue
            if data.get("t") == "ready":
                await session.toggle_ready()
    finally:
        request.app["clients"] -= 1
        request.app["last_seen"] = asyncio.get_running_loop().time()
        task.cancel()
    return ws
