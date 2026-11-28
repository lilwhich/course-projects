"""程序入口。

无参数运行 → 弹出图形面板选角色；带参数则直接进对应对战模式。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from rps import game, launcher, net, server, vision

log = logging.getLogger("rps")


def log_file() -> Path:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent
    return base / "rps.log"


def setup_logging() -> None:
    handlers: list[logging.Handler] = []
    try:
        handlers.append(logging.FileHandler(log_file(), encoding="utf-8"))
    except Exception:
        pass
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def pick_port(start: int, tries: int = 40) -> int:
    """从 start 起找一个空闲端口，方便同机双开。"""
    for p in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError(f"{start}-{start + tries} 之间没有空闲端口")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="石头剪刀布 · 双人实时对战")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--host", action="store_true", help="直接作为主机启动")
    g.add_argument("--join", metavar="IP", help="直接作为从机，连接指定 IP")
    p.add_argument("--name", default="玩家")
    p.add_argument("--cam", type=int, default=0, help="摄像头索引，默认 0")
    p.add_argument("--game-port", type=int, default=launcher.DEFAULT_GAME_PORT)
    p.add_argument("--web-port", type=int, default=8000)
    p.add_argument("--no-browser", action="store_true")
    return p.parse_args()


async def app_main(cfg: dict) -> None:
    cam = vision.GestureCamera(index=cfg["cam"])
    ok = await asyncio.to_thread(cam.start)
    if not ok:
        log.error("摄像头不可用：%s", cam.error)

    if cfg["role"] == "host":
        session = game.HostSession(cam, cfg["name"])
        # 把本机地址挂到状态里，网页顶部直接给对面看
        session.advertise = {"ip": launcher.local_ips()[0],
                             "port": cfg["game_port"]}
    else:
        session = game.GuestSession(cam, cfg["name"])

    stop = asyncio.Event()
    web_port = pick_port(cfg["web_port"])
    app = server.make_app(session, stop)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", web_port).start()
    url = f"http://127.0.0.1:{web_port}"
    log.info("界面地址 %s", url)

    gs = gc = None
    if cfg["role"] == "host":
        gs = net.GameServer(session, cfg["game_port"])
        await gs.start()
    else:
        gc = net.GameClient(session, cfg["host"], cfg["game_port"])
        asyncio.create_task(gc.run())

    if cfg.get("browser"):
        await asyncio.to_thread(webbrowser.open, url)

    try:
        await stop.wait()
    finally:
        log.info("正在退出")
        if gs:
            await gs.stop()
        if gc:
            gc.stop()
        await runner.cleanup()
        await asyncio.to_thread(cam.stop)


def launch(role: str | None = None) -> int:
    """role: 'host' / 'guest' / None（走启动面板）。

    RPS-Host.exe 与 RPS-Guest.exe 分别以固定角色调用它，
    同一个 main.py 也可用命令行参数指定。
    """
    setup_logging()
    args = parse_args()

    if role is None:
        if args.host:
            role = "host"
        elif args.join:
            role = "guest"

    if role == "host":
        cfg = {"role": "host", "host": None, "game_port": args.game_port,
               "name": args.name or os.environ.get("USERNAME") or "玩家"}
    elif role == "guest":
        if args.join:
            cfg = {"role": "guest", "host": args.join,
                   "game_port": args.game_port, "name": args.name}
        else:
            picked = launcher.run_join_prompt(args.game_port)
            if picked is None:
                return 0
            cfg = picked
    else:
        picked = launcher.run_launcher(args.game_port)
        if picked is None:
            return 0
        cfg = picked

    cfg.update({"cam": args.cam, "web_port": args.web_port,
                "browser": not args.no_browser})

    try:
        asyncio.run(app_main(cfg))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        log.exception("启动失败")
        if getattr(sys, "frozen", False):
            try:
                import tkinter.messagebox as mb
                mb.showerror("启动失败", f"{exc}\n\n详见 {log_file()}")
            except Exception:
                pass
        return 1
    return 0


def run() -> int:
    return launch(None)


if __name__ == "__main__":
    sys.exit(launch(None))
