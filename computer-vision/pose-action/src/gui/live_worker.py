"""实时分析线程：抓帧 → 分析 → 画面叠加 → 显示与录像。

输入三种：
    camera  本机摄像头，按到达节奏处理；
    video   本地视频文件，按文件帧率节流，模拟摄像头节奏；
    stream  网络流（手机摄像头 App 提供的 MJPEG / RTSP 地址），按到达节奏处理。

stream 与 camera 同属实时源：时间戳取墙钟，不按帧率节流；区别只在打开方式——
camera 走设备序号与 MSMF 后端，stream 走 URL 与 FFmpeg 后端。

线程只负责取帧与分析，界面通过信号接收 QImage 与状态。停表时的汇总
（analyzer.finish）也在此线程完成，避免卡住界面。

界面左侧显示「原始帧」：frame_ready 发出的 QImage 就是未叠加的 frame 本身，
与 state.landmarks 来自同一次 analyzer.step(frame)；骨架由界面右侧用
state.landmarks 单独绘制。录像仍写入叠加骨架与 HUD 的画面（不改现有产物）。
"""

from __future__ import annotations

import os
import time

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from counter import STATE_DOWN, STATE_UNKNOWN, STATE_UP
from realtime import RealtimeAnalyzer
from skeleton import draw_hud, draw_pose

STATE_TEXT = {STATE_UNKNOWN: "--", STATE_UP: "UP", STATE_DOWN: "DOWN"}


def open_stream(url: str):
    """打开网络流（手机摄像头 App 提供的 MJPEG / RTSP 地址）。

    MJPEG over HTTP 与 RTSP 都由 FFmpeg 后端处理；个别设备只认默认后端，
    故打不开时回退再试一次。BUFFERSIZE 设 1 是为了压低缓冲延迟——
    OpenCV 默认会攒若干帧，画面比真人慢好几秒，看起来像“卡住”。

    返回的 VideoCapture 可能仍未打开，由调用方判断 isOpened()。
    """
    cap = cv2.VideoCapture(str(url), cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(str(url))
    if cap.isOpened():
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
    return cap


class LiveWorker(QThread):
    """一帧一帧跑，直到 stop()。"""

    frame_ready = Signal(QImage, object)   # 画面, LiveFrame
    failed = Signal(str)
    summary = Signal(dict)                 # 停表后的最终结果

    def __init__(self, kind: str, target, action_config: dict, pose_config: dict,
                 adaptive: bool = False, record_path: str = "", parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.target = target
        self.action_config = dict(action_config)
        self.pose_config = dict(pose_config)
        self.adaptive = bool(adaptive)
        self.record_path = record_path
        self._running = True
        self._paused = False
        self._writer: cv2.VideoWriter | None = None

    def stop(self) -> None:
        self._running = False

    def pause(self) -> None:
        """暂停取帧：不读帧、不推进分析，画面与骨架停在当前帧（视频模式用）。"""
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    # ---------------------------------------------------------------- 主循环

    def run(self) -> None:
        cap = None
        analyzer = None
        try:
            cap = self._open()
            if cap is None or not cap.isOpened():
                if self.kind == "camera":
                    self.failed.emit("摄像头打不开。")
                elif self.kind == "stream":
                    self.failed.emit(
                        f"网络流打不开：{self.target}\n"
                        "检查手机与电脑是否同一 Wi-Fi、App 是否已开始推流、地址是否带 /video。"
                    )
                else:
                    self.failed.emit(f"视频打不开：{self.target}")
                return

            fps_source = cap.get(cv2.CAP_PROP_FPS) or 30.0
            if not np.isfinite(fps_source) or fps_source <= 0:
                fps_source = 30.0

            analyzer = RealtimeAnalyzer(
                self.action_config, self.pose_config, adaptive=self.adaptive
            )

            started = time.perf_counter()
            paused_total = 0.0          # 视频节拍：累计暂停时长，暂停期间不欠帧
            pause_started: float | None = None
            index = 0
            fps_text = 0.0
            fps_mark = started
            fps_count = 0

            while self._running:
                if self._paused:
                    if pause_started is None:
                        pause_started = time.perf_counter()
                    time.sleep(0.02)
                    continue
                if pause_started is not None:
                    paused_total += time.perf_counter() - pause_started
                    pause_started = None

                if self.kind == "video":
                    wait = (started + paused_total + index / fps_source
                            - time.perf_counter())
                    if wait > 0:
                        time.sleep(min(wait, 0.05))

                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                # 实时源的时刻取墙钟；视频文件取「第几帧 ÷ 帧率」，可复现
                live = self.kind in ("camera", "stream")
                stamp = (time.perf_counter() - started) if live else index / fps_source
                state = analyzer.step(frame, stamp)
                index += 1

                fps_count += 1
                now = time.perf_counter()
                if now - fps_mark >= 0.5:
                    fps_text = fps_count / (now - fps_mark)
                    fps_mark, fps_count = now, 0

                # 录像沿用叠加骨架 + HUD 的画面；界面的左视图发出未叠加的原始帧
                if self.record_path:
                    canvas = self._overlay(frame, state, fps_text)
                    self._write(canvas, frame.shape)

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                height, width = rgb.shape[:2]
                image = QImage(rgb.data, width, height, 3 * width,
                               QImage.Format_RGB888).copy()
                self.frame_ready.emit(image, state)

            # 停表：用缓存关键点走离线链路复算
            report = analyzer.finish()
            payload = {
                "count": int(analyzer._count),
                "report": report,
                "frames": index,
                "seconds": time.perf_counter() - started,
            }
            self.summary.emit(payload)
        except Exception as exc:  # 线程内异常不能抛出，转成提示
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if self._writer is not None:
                self._writer.release()
                self._writer = None
            if cap is not None:
                cap.release()
            if analyzer is not None:
                analyzer.close()

    # ---------------------------------------------------------------- 辅助

    def _open(self):
        if self.kind == "video":
            return cv2.VideoCapture(str(self.target))
        if self.kind == "stream":
            return open_stream(self.target)
        # 摄像头：本机 CAP_DSHOW 打不开，MSMF 与默认后端可用
        index = int(self.target)
        cap = cv2.VideoCapture(index, cv2.CAP_MSMF)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(index)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        return cap

    def _overlay(self, frame: np.ndarray, state, fps: float) -> np.ndarray:
        canvas = frame.copy()
        draw_pose(canvas, state.landmarks, visibility_threshold=0.5)
        angle = "--" if state.angle != state.angle else f"{state.angle:.1f}"
        lines = [
            f"COUNT {state.count}",
            f"ANGLE {angle} deg  {STATE_TEXT.get(state.state, '--')}",
            f"FPS {fps:.1f}",
        ]
        draw_hud(canvas, lines, origin=(12, 30), line_height=26)
        return canvas

    def _write(self, canvas: np.ndarray, shape: tuple) -> None:
        if not self.record_path:
            return
        if self._writer is None:
            height, width = shape[:2]
            self._writer = cv2.VideoWriter(
                self.record_path, cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (width, height)
            )
        if self._writer.isOpened():
            self._writer.write(canvas)
