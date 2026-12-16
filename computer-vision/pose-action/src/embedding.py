"""归一化姿态嵌入（position- and scale-invariant pose embedding）。

用途：把一帧的 33 点关键点编码成定长向量，作为传统机器学习分类器的输入。
它是路线 B（机器学习）的特征来源，也是与路线 A（关节角 + 状态机）对照的变量。

三个处理步骤：

1. **平移归一化**：以左右髋中点为原点。消除人在画面中的位置差异。
2. **尺度归一化**：除以姿态尺度，即 max(躯干长 × 2.5, 各点到原点的最大距离)。
   消除身高、拍摄距离、分辨率差异。躯干长取肩中点与髋中点距离，只用 x、y 分量。
3. **成对关节向量差**：21 对关节的向量差，每对保留 3 个分量（带方向），共 63 维。
   取向量差而非标量距离，是为了保留肢体的朝向信息——标量距离无法区分
   手臂前伸与后摆。

与坐标空间无关是这套特征的核心价值：本项目实测的三种公开数据源分别使用
像素坐标、世界坐标、归一化坐标三种互不兼容的空间，只有经过上述归一化后
才落在同一可比空间内。

无效帧约定：输入含 NaN 时输出整行 NaN，不做插补。上层负责丢弃或补帧。
"""

from __future__ import annotations

import numpy as np

import skeleton

# 成对关节定义：(配对名, 端点 A, 端点 B)。向量方向为 A → B。
# "hip_mid" 与 "shoulder_mid" 为虚拟中点，由左右髋、左右肩平均得到。
PAIR_NAMES: tuple[tuple[str, str, str], ...] = (
    # 躯干：唯一贯穿上下的参考向量
    ("torso", "shoulder_mid", "hip_mid"),
    # 单关节段
    ("l_shoulder_elbow", "left_shoulder", "left_elbow"),
    ("r_shoulder_elbow", "right_shoulder", "right_elbow"),
    ("l_elbow_wrist", "left_elbow", "left_wrist"),
    ("r_elbow_wrist", "right_elbow", "right_wrist"),
    ("l_hip_knee", "left_hip", "left_knee"),
    ("r_hip_knee", "right_hip", "right_knee"),
    ("l_knee_ankle", "left_knee", "left_ankle"),
    ("r_knee_ankle", "right_knee", "right_ankle"),
    # 跨两个关节，反映肢体总体伸展程度
    ("l_shoulder_wrist", "left_shoulder", "left_wrist"),
    ("r_shoulder_wrist", "right_shoulder", "right_wrist"),
    ("l_hip_ankle", "left_hip", "left_ankle"),
    ("r_hip_ankle", "right_hip", "right_ankle"),
    # 跨三个关节
    ("l_shoulder_ankle", "left_shoulder", "left_ankle"),
    ("r_shoulder_ankle", "right_shoulder", "right_ankle"),
    ("l_hip_wrist", "left_hip", "left_wrist"),
    ("r_hip_wrist", "right_hip", "right_wrist"),
    # 跨身体，反映左右对称性
    ("elbow_elbow", "left_elbow", "right_elbow"),
    ("knee_knee", "left_knee", "right_knee"),
    ("wrist_wrist", "left_wrist", "right_wrist"),
    ("ankle_ankle", "left_ankle", "right_ankle"),
)

EMBEDDING_DIM = len(PAIR_NAMES) * 3


def _point(pts: np.ndarray, name: str) -> np.ndarray:
    """按名字取点，支持 hip_mid / shoulder_mid 两个虚拟中点。

    pts: (N, 33, C)
    """
    if name == "hip_mid":
        return (pts[:, skeleton.LEFT_HIP] + pts[:, skeleton.RIGHT_HIP]) / 2.0
    if name == "shoulder_mid":
        return (pts[:, skeleton.LEFT_SHOULDER] + pts[:, skeleton.RIGHT_SHOULDER]) / 2.0
    return pts[:, skeleton.LANDMARK_NAMES.index(name)]


def _to_xyz(landmarks: np.ndarray) -> np.ndarray:
    """统一为 (N, 33, 3)。只有 x、y 的输入（2 维）补 z = 0。"""
    arr = np.asarray(landmarks, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[1] != skeleton.NUM_LANDMARKS:
        raise ValueError(f"期望形状 (N, {skeleton.NUM_LANDMARKS}, C)，收到 {arr.shape}")
    if arr.shape[2] >= 3:
        return arr[:, :, :3].copy()
    if arr.shape[2] == 2:
        z = np.zeros((arr.shape[0], skeleton.NUM_LANDMARKS, 1), dtype=np.float64)
        return np.concatenate([arr, z], axis=2)
    raise ValueError(f"关键点至少需 2 个分量，收到 {arr.shape[2]}")


def pose_scale(landmarks: np.ndarray, torso_multiplier: float = 2.5) -> np.ndarray:
    """姿态尺度 (N,)。取 max(躯干长 × 乘数, 各点到髋中点的最大距离)。

    只使用 x、y 分量。z 由 MediaPipe 单独回归，尺度与另两轴不一致，
    混入会引入随拍摄距离变化的偏差。
    """
    pts = _to_xyz(landmarks)
    hip_mid = _point(pts, "hip_mid")
    shoulder_mid = _point(pts, "shoulder_mid")

    torso = np.linalg.norm((shoulder_mid - hip_mid)[:, :2], axis=-1)
    centred = pts - hip_mid[:, None, :]
    max_dist = np.max(np.linalg.norm(centred[:, :, :2], axis=-1), axis=1)
    return np.maximum(torso * torso_multiplier, max_dist)


def normalize_pose(landmarks: np.ndarray, torso_multiplier: float = 2.5) -> np.ndarray:
    """平移与尺度归一化后的关键点，(N, 33, 3)。"""
    pts = _to_xyz(landmarks)
    hip_mid = _point(pts, "hip_mid")
    centred = pts - hip_mid[:, None, :]
    size = pose_scale(landmarks, torso_multiplier)
    with np.errstate(invalid="ignore", divide="ignore"):
        normalised = centred / size[:, None, None]
    # 尺度退化（同一点重复、全零帧）时整帧置 NaN，避免除零得到 inf
    bad = ~np.isfinite(size) | (size <= 1e-9)
    if np.any(bad):
        normalised[bad] = np.nan
    return normalised


def pose_embedding(landmarks: np.ndarray, torso_multiplier: float = 2.5) -> np.ndarray:
    """归一化姿态嵌入，(N, 63)。

    landmarks: (N, 33, C)，C ≥ 2。坐标为任意线性空间（像素、归一化、世界坐标皆可）。
    """
    pts = normalize_pose(landmarks, torso_multiplier)
    # 乘 100 不改变可分性，只让数值落在便于观察的量级
    pts = pts * 100.0
    vectors = [_point(pts, b) - _point(pts, a) for _, a, b in PAIR_NAMES]
    return np.concatenate(vectors, axis=1)


def raw_coordinates(landmarks: np.ndarray, normalize: bool = True) -> np.ndarray:
    """基线特征：展平的 33 点坐标，(N, 99)。

    normalize=True 时做平移与尺度归一化但不取向量差，用于对照实验——
    区分「归一化本身带来的收益」与「成对向量差带来的收益」。
    """
    pts = normalize_pose(landmarks) if normalize else _to_xyz(landmarks)
    return pts.reshape(pts.shape[0], -1)


def embedding_to_vector(landmarks: np.ndarray, mode: str = "embedding",
                        torso_multiplier: float = 2.5) -> np.ndarray:
    """按模式产出特征矩阵。mode ∈ {"embedding", "coords", "coords_raw"}。"""
    if mode == "embedding":
        return pose_embedding(landmarks, torso_multiplier)
    if mode == "coords":
        return raw_coordinates(landmarks, normalize=True)
    if mode == "coords_raw":
        return raw_coordinates(landmarks, normalize=False)
    raise ValueError(f"未知特征模式：{mode}")


def feature_names(mode: str = "embedding") -> list[str]:
    """特征列名，供 CSV 落盘与重要性分析使用。"""
    if mode == "embedding":
        names: list[str] = []
        for pair, a, b in PAIR_NAMES:
            for axis in "xyz":
                names.append(f"{pair}_{axis}")
        return names
    if mode in ("coords", "coords_raw"):
        return [f"{n}_{axis}" for n in skeleton.LANDMARK_NAMES for axis in "xyz"]
    raise ValueError(f"未知特征模式：{mode}")
