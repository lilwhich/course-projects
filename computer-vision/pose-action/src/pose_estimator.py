"""33 点姿态估计封装。

对外只暴露 (33, 4) 的 numpy 数组（x, y, z, visibility），隐藏
mp.solutions 的 protobuf 结构——上层模块因此不依赖 mediapipe 的具体
API 形态。若将来换成 Tasks API 或别的姿态估计库，只需替换本文件。

坐标约定：x、y 为归一化图像坐标（0~1，y 向下），
z 为相对深度（以髋部为基准的相对值，量纲与 x 近似），
visibility 为可见度置信度（0~1）。
"""

from __future__ import annotations

import cv2
import numpy as np

import mediapipe as mp


class PoseEstimator:
    """封装 mp.solutions.pose.Pose。

    model_complexity: 0=lite, 1=full, 2=heavy。
    本机 mediapipe 0.10.21 三档均可用，是「精度—速度」对比实验的变量。
    """

    NUM_LANDMARKS = 33

    def __init__(
        self,
        model_complexity: int = 1,
        smooth_landmarks: bool = True,
        enable_segmentation: bool = False,
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
        static_image_mode: bool = False,
    ) -> None:
        self.model_complexity = model_complexity
        self._pose = mp.solutions.pose.Pose(
            static_image_mode=static_image_mode,
            model_complexity=model_complexity,
            smooth_landmarks=smooth_landmarks,
            enable_segmentation=enable_segmentation,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )

    @classmethod
    def from_config(cls, config: dict) -> "PoseEstimator":
        return cls(
            model_complexity=int(config.get("model_complexity", 1)),
            smooth_landmarks=bool(config.get("smooth_landmarks", True)),
            enable_segmentation=bool(config.get("enable_segmentation", False)),
            min_detection_confidence=float(config.get("min_detection_confidence", 0.5)),
            min_tracking_confidence=float(config.get("min_tracking_confidence", 0.5)),
        )

    def process(self, frame_bgr: np.ndarray) -> np.ndarray | None:
        """处理一帧 BGR 图像。

        返回 (33, 4) float32 数组；未检出人体时返回 None。
        注意：None 与「全零数组」含义不同——全零是检测到但坐标退化，
        上层应分别处理，不可混用同一套判据。
        """
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = self._pose.process(rgb)
        if results.pose_landmarks is None:
            return None

        landmarks = results.pose_landmarks.landmark
        out = np.zeros((self.NUM_LANDMARKS, 4), dtype=np.float32)
        count = min(len(landmarks), self.NUM_LANDMARKS)
        for i in range(count):
            lm = landmarks[i]
            out[i] = (lm.x, lm.y, lm.z, lm.visibility)
        return out

    def close(self) -> None:
        if self._pose is not None:
            self._pose.close()
            self._pose = None

    def __enter__(self) -> "PoseEstimator":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
