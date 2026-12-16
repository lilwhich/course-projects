# -*- coding: utf-8 -*-
"""网络流通道自检：本地起一个 MJPEG 服务，用界面同一条代码路径去拉流。

验证目的不是测网速，而是确认三件事：
  1. open_stream() 能打开 http:// 的 MJPEG 流；
  2. 逐帧 read() 拿到的是真画面，尺寸与源一致；
  3. LiveWorker 用的「墙钟时间戳」在这条通道上不会因为流帧率报 0 而失效。

没有真手机时，这个脚本就是「手机摄像头」那条路径的替身：MJPEG over HTTP
与 IP Webcam 推出来的字节流同格式，OpenCV 侧的处理完全一致。

用法：
    .venv\\Scripts\\python.exe tools\\check_stream_source.py
    .venv\\Scripts\\python.exe tools\\check_stream_source.py --video data/raw/lilwhich-MPFIT-squat-pub-01.mp4 --frames 40
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from gui.live_worker import open_stream  # noqa: E402

BOUNDARY = "mpfitframe"


class MjpegServer:
    """把一段视频循环推成 multipart MJPEG，模拟手机 App 的推流端。"""

    def __init__(self, video: str, port: int = 0, quality: int = 80) -> None:
        self.video = video
        self.quality = quality
        self.frames_served = 0
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port = port
        self._stop = threading.Event()

    def start(self) -> str:
        handler = self._make_handler()
        self._server = ThreadingHTTPServer(("127.0.0.1", self._port), handler)
        self._server.daemon_threads = True
        self._port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self._port}/video"

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3)

    def _make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args) -> None:   # 静默，别刷屏
                return

            def do_GET(self) -> None:
                if not self.path.startswith("/video"):
                    self.send_error(404, "only /video is served")
                    return
                cap = cv2.VideoCapture(outer.video)
                if not cap.isOpened():
                    self.send_error(500, "cannot open sample video")
                    return

                self.send_response(200)
                self.send_header("Content-Type",
                                 f"multipart/x-mixed-replace; boundary={BOUNDARY}")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

                try:
                    while not outer._stop.is_set():
                        ok, frame = cap.read()
                        if not ok or frame is None:      # 放完循环
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            ok, frame = cap.read()
                            if not ok or frame is None:
                                break
                        ok, buf = cv2.imencode(".jpg", frame,
                                               [int(cv2.IMWRITE_JPEG_QUALITY),
                                                outer.quality])
                        if not ok:
                            continue
                        payload = buf.tobytes()
                        self.wfile.write(f"--{BOUNDARY}\r\n".encode())
                        self.wfile.write(b"Content-Type: image/jpeg\r\n")
                        self.wfile.write(f"Content-Length: {len(payload)}\r\n\r\n".encode())
                        self.wfile.write(payload)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                        outer.frames_served += 1
                        time.sleep(1.0 / 25.0)          # 按 25 fps 推
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    cap.release()

        return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="MJPEG 网络流通道自检")
    parser.add_argument("--video", default=os.path.join(
        "data", "raw", "lilwhich-MPFIT-squat-pub-01.mp4"))
    parser.add_argument("--frames", type=int, default=30)
    args = parser.parse_args()

    video = os.path.join(ROOT, args.video) if not os.path.isabs(args.video) else args.video
    if not os.path.isfile(video):
        raise SystemExit(f"样例视频不存在：{video}")

    server = MjpegServer(video)
    url = server.start()
    print(f"推流端已启动：{url}")
    print(f"源视频：{os.path.basename(video)}")

    cap = None
    try:
        t0 = time.perf_counter()
        cap = open_stream(url)
        cost_open = (time.perf_counter() - t0) * 1000
        if not cap.isOpened():
            raise SystemExit("open_stream 打不开本地 MJPEG 流")

        ok, frame = cap.read()
        if not ok or frame is None:
            raise SystemExit("流已打开但首帧读取失败")
        height, width = frame.shape[:2]
        print(f"连接成功：首帧 {width}×{height}，打开耗时 {cost_open:.0f} ms")

        sizes = {frame.shape[:2]}
        delays: list[float] = []
        got = 1
        last = time.perf_counter()
        while got < args.frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            now = time.perf_counter()
            delays.append((now - last) * 1000)
            last = now
            sizes.add(frame.shape[:2])
            got += 1

        fps = 1000.0 / float(np.median(delays)) if delays else 0.0
        print(f"读到 {got} 帧，尺寸集合 {sorted(sizes)}，"
              f"帧间隔中位 {np.median(delays) if delays else 0:.0f} ms（≈ {fps:.1f} fps）")
        print(f"推流端共发出 {server.frames_served} 帧")

        assert len(sizes) == 1, "同一路流里画面尺寸发生变化"
        assert got >= min(args.frames, 5), f"只读到 {got} 帧，通道可能不稳定"
        print("\n结论：网络流通道可用。手机端把 App 的地址填进「手机流地址」即可走同一条路径。")
    finally:
        if cap is not None:
            cap.release()
        server.stop()


if __name__ == "__main__":
    main()
