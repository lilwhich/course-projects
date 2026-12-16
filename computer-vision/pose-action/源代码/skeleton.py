# ──────────────────────────────────────────────────────────────────────
#  支撑件 · skeleton.py —— 画骨架与画面文字
#
#  它不参与任何计算，只负责「把已经算出来的东西画到画面上」。
#  放进讲解目录，是因为答辩演示时画面上那些骨架和数字都出自这里。
#
#  一个必须知道的约定：
#    ★ OpenCV 的 putText 用 Hershey 矢量字体，**没有中文字形**。
#      写中文会变成一排方块。所以画面 HUD 与图内文字一律只用 ASCII。
#      报告里那些带中文的图表是用 matplotlib 画的，而 matplotlib 的默认字体
#      同样没有中文——两处都要注意，这是踩过的坑。
#
#  另一个设计点：
#    不直接用 mediapipe 的 drawing_utils，而是自己写连接表。
#    理由是这套连接要能按动作裁剪：深蹲只看下肢与躯干，
#    引体重点在上肢，现成的全量绘制给不了这种取舍。
# ──────────────────────────────────────────────────────────────────────
"""33 点骨架拓扑与绘制。

不依赖 mediapipe.solutions.drawing_utils，自行定义连接表与绘制逻辑。
理由：
  1. 连接表需按动作裁剪——深蹲只看下肢与躯干，引体向上重点在上肢，
     现成的全量绘制无法按需取舍；
  2. 后续要在骨架上叠加角度标注、阶段提示与不合格部位高亮，
     自研绘制才有插入点。

关键点索引采用 BlazePose 33 点标准（与 mediapipe 一致）：
    0        鼻子
    1~6      双眼（内/中/外）
    7~8      双耳
    9~10     嘴角
    11~12    肩（左/右）
    13~14    肘
    15~16    腕
    17~22    手（小指、食指、拇指）
    23~24    髋
    25~26    膝
    27~28    踝
    29~32    脚跟、脚尖
"""

from __future__ import annotations

import cv2
import numpy as np

NUM_LANDMARKS = 33

LANDMARK_NAMES: list[str] = [
    "nose",
    "left_eye_inner", "left_eye", "left_eye_outer",
    "right_eye_inner", "right_eye", "right_eye_outer",
    "left_ear", "right_ear",
    "mouth_left", "mouth_right",
    "left_shoulder", "right_shoulder",
    "left_elbow", "right_elbow",
    "left_wrist", "right_wrist",
    "left_pinky", "right_pinky",
    "left_index", "right_index",
    "left_thumb", "right_thumb",
    "left_hip", "right_hip",
    "left_knee", "right_knee",
    "left_ankle", "right_ankle",
    "left_heel", "right_heel",
    "left_foot_index", "right_foot_index",
]

# 索引别名，供特征提取引用，避免代码里散落魔数
NOSE = 0
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
LEFT_ELBOW, RIGHT_ELBOW = 13, 14
LEFT_WRIST, RIGHT_WRIST = 15, 16
LEFT_HIP, RIGHT_HIP = 23, 24
LEFT_KNEE, RIGHT_KNEE = 25, 26
LEFT_ANKLE, RIGHT_ANKLE = 27, 28
LEFT_HEEL, RIGHT_HEEL = 29, 30
LEFT_FOOT_INDEX, RIGHT_FOOT_INDEX = 31, 32

# 骨架连接表：(起点索引, 终点索引, 归属)
# 归属用于配色：center 躯干中线 / left 左侧 / right 右侧 / face 面部
POSE_CONNECTIONS: list[tuple[int, int, str]] = [
    # 躯干
    (11, 12, "center"),
    (11, 23, "center"),
    (12, 24, "center"),
    (23, 24, "center"),
    # 左臂
    (11, 13, "left"), (13, 15, "left"),
    (15, 17, "left"), (15, 19, "left"), (15, 21, "left"), (17, 19, "left"),
    # 右臂
    (12, 14, "right"), (14, 16, "right"),
    (16, 18, "right"), (16, 20, "right"), (16, 22, "right"), (18, 20, "right"),
    # 左腿
    (23, 25, "left"), (25, 27, "left"),
    (27, 29, "left"), (27, 31, "left"), (29, 31, "left"),
    # 右腿
    (24, 26, "right"), (26, 28, "right"),
    (28, 30, "right"), (28, 32, "right"), (30, 32, "right"),
    # 面部
    (0, 1, "face"), (1, 2, "face"), (2, 3, "face"), (3, 7, "face"),
    (0, 4, "face"), (4, 5, "face"), (5, 6, "face"), (6, 8, "face"),
    (9, 10, "face"),
]

CONNECTION_COLORS: dict[str, tuple[int, int, int]] = {
    "center": (235, 235, 235),   # 近白
    "left": (255, 200, 0),       # 青蓝（BGR）
    "right": (0, 140, 255),      # 橙（BGR）
    "face": (170, 170, 170),
}

LANDMARK_COLORS: dict[str, tuple[int, int, int]] = {
    "center": (255, 255, 255),
    "left": (255, 235, 130),
    "right": (140, 200, 255),
    "face": (190, 190, 190),
}

_SUBSET_BY_INDEX: dict[int, str] = {i: "center" for i in range(NUM_LANDMARKS)}
for _a, _b, _group in POSE_CONNECTIONS:
    _SUBSET_BY_INDEX[_a] = _group
    _SUBSET_BY_INDEX[_b] = _group

# 动作相关的关键点子集：深蹲只关心躯干与下肢
LOWER_BODY_INDICES: tuple[int, ...] = (
    LEFT_SHOULDER, RIGHT_SHOULDER, LEFT_HIP, RIGHT_HIP,
    LEFT_KNEE, RIGHT_KNEE, LEFT_ANKLE, RIGHT_ANKLE,
    LEFT_HEEL, RIGHT_HEEL, LEFT_FOOT_INDEX, RIGHT_FOOT_INDEX,
)


# 关键点 → 像素坐标。
# 与 features.to_pixel_coords 是同一个换算，但它只做单帧、只为画图服务。
# 两处都存在的代价是「同一件事写了两遍」，但绘图不该去 import 特征模块，
# 那是反向依赖。
def landmarks_to_pixels(landmarks: np.ndarray, width: int, height: int) -> np.ndarray:
    """归一化坐标 → 像素坐标，返回 (33, 2) float32。"""
    pts = np.empty((landmarks.shape[0], 2), dtype=np.float32)
    pts[:, 0] = landmarks[:, 0] * width
    pts[:, 1] = landmarks[:, 1] * height
    return pts


# 画骨架：按连接表把关键点连成线段，再画点。
# 可见度低于阈值的点不画——画出来会误导人以为那里有检测结果。
def draw_pose(
    frame: np.ndarray,
    landmarks: np.ndarray | None,
    visibility_threshold: float = 0.5,
    line_thickness: int = 3,
    circle_radius: int = 4,
    inplace: bool = True,
) -> np.ndarray:
    """在帧上叠加骨架。landmarks 为 (33,4) 数组或 None。

    可见度低于阈值的关键点不绘制——遮挡部位不画，避免给出错误视觉暗示。
    """
    canvas = frame if inplace else frame.copy()
    if landmarks is None:
        return canvas

    height, width = canvas.shape[:2]
    pts = landmarks_to_pixels(landmarks, width, height)
    visibility = landmarks[:, 3]

    for start, end, group in POSE_CONNECTIONS:
        if visibility[start] < visibility_threshold or visibility[end] < visibility_threshold:
            continue
        p1 = (int(round(pts[start, 0])), int(round(pts[start, 1])))
        p2 = (int(round(pts[end, 0])), int(round(pts[end, 1])))
        cv2.line(canvas, p1, p2, CONNECTION_COLORS[group], line_thickness, cv2.LINE_AA)

    for idx in range(landmarks.shape[0]):
        if visibility[idx] < visibility_threshold:
            continue
        center = (int(round(pts[idx, 0])), int(round(pts[idx, 1])))
        color = LANDMARK_COLORS[_SUBSET_BY_INDEX[idx]]
        cv2.circle(canvas, center, circle_radius, color, -1, cv2.LINE_AA)

    return canvas


# 在左上角画几行等宽 ASCII 文字（帧号、耗时、计数）。
# 参数是字符串列表，调用方决定写什么，这里只管排版。
def draw_hud(
    frame: np.ndarray,
    lines: list[str],
    origin: tuple[int, int] = (12, 28),
    line_height: int = 24,
) -> np.ndarray:
    """左上角状态栏。仅使用英文与数字——OpenCV 内置字体不含中文字形。"""
    x, y = origin
    for i, text in enumerate(lines):
        pos = (x, y + i * line_height)
        cv2.putText(frame, text, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, text, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    return frame
