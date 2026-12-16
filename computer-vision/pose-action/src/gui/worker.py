"""界面层与算法层之间的后台任务。

分析一段几百帧的视频要十几秒，放在主线程会把界面卡住。本模块把
src/analysis.py 的同步链路包成 Qt 线程，向外回报进度、结果与错误。
"""

from __future__ import annotations

import os
import sys

import cv2
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import analysis  # noqa: E402

PREVIEW_MAX_SIDE = 480   # 预览帧长边像素，够看清动作即可，减小跨线程传输
PREVIEW_EVERY = 2        # 每 2 帧发一次，约 15 帧/秒


class AnalyseWorker(QThread):
    """跑一段视频的完整分析，回报进度，可中途取消。"""

    progressed = Signal(int, int)   # 已完成帧数, 总帧数
    frame_ready = Signal(QImage)    # 分析过程中的画面（带骨架），仅 preview=True 时发
    succeeded = Signal(object)      # analysis.run_video 的返回字典
    failed = Signal(str)
    aborted = Signal()

    def __init__(self, video_path: str, pose_config: dict, action_config: dict,
                 depth_mode: str | None = None, adaptive: bool = False,
                 preview: bool = False, parent=None):
        super().__init__(parent)
        self.video_path = video_path
        self.pose_config = pose_config
        self.action_config = action_config
        self.depth_mode = depth_mode
        self.adaptive = adaptive
        self.preview = bool(preview)
        self._cancel = False
        self._seen = 0

    def cancel(self) -> None:
        self._cancel = True

    def _on_frame(self, canvas, landmarks) -> None:
        """逐帧回调：缩到预览尺寸后转 QImage，跨线程交给界面。"""
        self._seen += 1
        if self._seen % PREVIEW_EVERY:
            return
        height, width = canvas.shape[:2]
        longest = max(height, width)
        if longest > PREVIEW_MAX_SIDE:
            scale = PREVIEW_MAX_SIDE / float(longest)
            canvas = cv2.resize(
                canvas, (int(round(width * scale)), int(round(height * scale))),
                interpolation=cv2.INTER_AREA,
            )
        rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        self.frame_ready.emit(
            QImage(rgb.data, width, height, 3 * width, QImage.Format_RGB888).copy()
        )

    def run(self) -> None:  # noqa: D102
        try:
            info = analysis.run_video(
                self.video_path, self.pose_config, self.action_config,
                depth_mode=self.depth_mode, adaptive=self.adaptive,
                progress=lambda done, total: self.progressed.emit(int(done), int(total)),
                should_cancel=lambda: self._cancel,
                on_frame=self._on_frame if self.preview else None,
            )
        except Exception as exc:  # 文件不可读、非 ASCII 路径等都在这里兜住
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        if info is None:
            self.aborted.emit()
        else:
            self.succeeded.emit(info)


class BatchWorker(QThread):
    """逐段跑一个目录下的视频，回报段级进度与每段结果。"""

    item_done = Signal(int, int, str, object)  # 已完成段数, 总段数, 文件名, info 或 None
    failed = Signal(str)
    aborted = Signal()

    def __init__(self, paths: list[str], pose_config: dict, action_config_getter,
                 depth_mode: str | None = None, adaptive: bool = False, parent=None):
        super().__init__(parent)
        self.paths = list(paths)
        self.pose_config = pose_config
        self.action_config_getter = action_config_getter
        self.depth_mode = depth_mode
        self.adaptive = adaptive
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:  # noqa: D102
        total = len(self.paths)
        for index, path in enumerate(self.paths, start=1):
            if self._cancel:
                self.aborted.emit()
                return
            name = os.path.basename(path)
            try:
                action_config = self.action_config_getter(path)
                info = analysis.run_video(
                    path, self.pose_config, action_config,
                    depth_mode=self.depth_mode, adaptive=self.adaptive,
                    should_cancel=lambda: self._cancel,
                )
            except Exception as exc:
                self.failed.emit(f"{name}：{type(exc).__name__}: {exc}")
                self.item_done.emit(index, total, name, None)
                continue
            self.item_done.emit(index, total, name, info)
        if self._cancel:
            self.aborted.emit()
