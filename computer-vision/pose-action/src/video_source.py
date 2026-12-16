"""视频源抽象层。

统一的 VideoSource 接口使「摄像头实时输入」与「视频文件离线输入」
对上层算法完全等价——这是同时支持实时运行与离线评估的前提。

本机实测注意（2026-10-09）：
  * 摄像头后端必须用默认值或 cv2.CAP_MSMF；cv2.CAP_DSHOW 在本机打不开
    （报 "can't be used to capture by index"）。
  * Windows 下 cv2.VideoCapture 对含非 ASCII 字符的路径可能直接失败，
    素材文件名统一使用英文。
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod

import cv2
import numpy as np


class VideoSource(ABC):
    """视频源基类。子类需实现 open()。"""

    def __init__(self) -> None:
        self._cap: cv2.VideoCapture | None = None

    # ---------- 生命周期 ----------

    @abstractmethod
    def open(self) -> bool:
        """打开源。失败抛异常，不静默返回 False。"""

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> "VideoSource":
        self.open()
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()

    # ---------- 读取 ----------

    def read(self) -> tuple[bool, np.ndarray | None]:
        """读一帧。返回 (是否成功, BGR 帧或 None)。"""
        if self._cap is None:
            raise RuntimeError("视频源尚未打开，先调用 open()")
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return False, None
        return True, frame

    # ---------- 属性 ----------

    @property
    def width(self) -> int:
        return int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)) if self._cap else 0

    @property
    def height(self) -> int:
        return int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) if self._cap else 0

    @property
    def fps(self) -> float:
        if not self._cap:
            return 0.0
        value = float(self._cap.get(cv2.CAP_PROP_FPS))
        return value if value and value > 0 else 25.0

    @property
    def frame_count(self) -> int:
        """视频文件返回总帧数；摄像头返回 0。"""
        return int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)) if self._cap else 0

    @property
    def is_live(self) -> bool:
        return False

    @property
    def is_open(self) -> bool:
        return self._cap is not None

    @property
    def name(self) -> str:
        return "unknown"


class FileVideoSource(VideoSource):
    """本地视频文件。loop=True 时读完自动回到首帧（便于长时间调试）。"""

    def __init__(self, path: str, loop: bool = False) -> None:
        super().__init__()
        self.path = os.fspath(path)
        self.loop = loop

    def open(self) -> bool:
        if not os.path.isfile(self.path):
            raise FileNotFoundError(f"视频文件不存在：{self.path}")
        non_ascii = [ch for ch in os.path.basename(self.path) if ord(ch) > 127]
        if non_ascii:
            raise ValueError(
                f"文件名含非 ASCII 字符（{''.join(non_ascii[:5])}...）：{self.path}\n"
                "Windows 下 OpenCV 读取中文路径会失败，请改用英文文件名。"
            )
        self._cap = cv2.VideoCapture(self.path)
        if not self._cap.isOpened():
            self._cap = None
            raise RuntimeError(f"OpenCV 无法打开视频：{self.path}")
        return True

    def read(self) -> tuple[bool, np.ndarray | None]:
        ok, frame = super().read()
        if not ok and self.loop:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = super().read()
        return ok, frame

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


class CameraVideoSource(VideoSource):
    """本地摄像头。

    backend 默认 None → 使用 cv2.CAP_ANY（本机实测可用）。
    可显式传 cv2.CAP_MSMF；不要用 cv2.CAP_DSHOW。
    """

    def __init__(
        self,
        index: int = 0,
        backend: int | None = None,
        width: int | None = None,
        height: int | None = None,
        fps: int | None = None,
        warmup_frames: int = 5,
    ) -> None:
        super().__init__()
        self.index = index
        self.backend = backend
        self.width_req = width
        self.height_req = height
        self.fps_req = fps
        self.warmup_frames = warmup_frames

    def open(self) -> bool:
        self._cap = (
            cv2.VideoCapture(self.index)
            if self.backend is None
            else cv2.VideoCapture(self.index, self.backend)
        )
        if not self._cap.isOpened():
            self._cap = None
            raise RuntimeError(
                f"无法打开摄像头 index={self.index}（backend={self.backend}）。\n"
                "本机实测：默认后端与 CAP_MSMF 可用，CAP_DSHOW 不可用。"
            )
        if self.width_req:
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width_req)
        if self.height_req:
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height_req)
        if self.fps_req:
            self._cap.set(cv2.CAP_PROP_FPS, self.fps_req)
        # 摄像头刚打开时前几帧常为黑帧或读取失败，先丢弃
        for _ in range(self.warmup_frames):
            self._cap.read()
        return True

    @property
    def is_live(self) -> bool:
        return True

    @property
    def name(self) -> str:
        return f"camera:{self.index}"


def open_video_source(target: str | int, **kwargs) -> VideoSource:
    """便捷工厂：整数或纯数字串按摄像头处理，其余按视频文件处理。"""
    if isinstance(target, int) or (isinstance(target, str) and target.isdigit()):
        return CameraVideoSource(int(target), **kwargs)
    return FileVideoSource(str(target), **kwargs)
