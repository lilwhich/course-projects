"""关节角度与姿态特征提取。

铁律：归一化坐标不可直接算角度。
mediapipe 的 x、y 分别按图像宽、高归一化（x∈[0,1] 对应宽，y∈[0,1] 对应高）。
横屏与竖屏素材宽高比不同，同一姿态的归一化坐标尺度不同，直接代入夹角
公式会随宽高比产生系统偏差。本模块统一在像素坐标下计算：x*width、y*height。

无效帧约定：参与计算的关键点若可见度低于阈值、或坐标为 NaN，则该帧
对应特征置 NaN。NaN 与 0 含义不同——0 表示坐标退化到图像原点，
NaN 表示该帧不可用，上层必须区分。
"""

from __future__ import annotations

import numpy as np

import skeleton

# 各角度的三点定义：(名前缀, 顶点, 远端 A, 远端 B)，角度在顶点处测量
KNEE = (skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE)
HIP = (skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_KNEE)
ANKLE = (skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE, skeleton.LEFT_FOOT_INDEX)
ELBOW = (skeleton.LEFT_SHOULDER, skeleton.LEFT_ELBOW, skeleton.LEFT_WRIST)
# 身体直线度：肩-髋-踝。趴姿（俯卧撑、平板支撑）下人体应成一条直线，
# 该角理想值为 180°；塌腰或撅臀使其减小。站立姿态下该角无意义。
BODY = (skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_ANKLE)

# 左右两侧索引镜像表
MIRROR = {
    "left": (skeleton.LEFT_SHOULDER, skeleton.LEFT_ELBOW, skeleton.LEFT_WRIST,
             skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE,
             skeleton.LEFT_FOOT_INDEX),
    "right": (skeleton.RIGHT_SHOULDER, skeleton.RIGHT_ELBOW, skeleton.RIGHT_WRIST,
              skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE, skeleton.RIGHT_ANKLE,
              skeleton.RIGHT_FOOT_INDEX),
}


def to_pixel_coords(landmarks: np.ndarray, width: int, height: int) -> np.ndarray:
    """(N,33,4) 归一化坐标 → (N,33,2) 像素坐标。"""
    pts = np.asarray(landmarks[..., :2], dtype=np.float64).copy()
    pts[..., 0] *= float(width)
    pts[..., 1] *= float(height)
    return pts


def _angle_between(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """两向量夹角（度）。点积 + arccos，clamp 到 [-1,1] 防止浮点误差越界。"""
    nu = np.linalg.norm(u, axis=-1)
    nv = np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = np.sum(u * v, axis=-1) / (nu * nv)
    cosine = np.clip(cosine, -1.0, 1.0)
    return np.degrees(np.arccos(cosine))


def angle_at(pts: np.ndarray, proximal: int, vertex: int, distal: int) -> np.ndarray:
    """顶点为 vertex 的三点夹角，返回 (N,) 角度（度）。"""
    return _angle_between(pts[:, proximal] - pts[:, vertex], pts[:, distal] - pts[:, vertex])


def valid_mask(landmarks: np.ndarray, indices: tuple[int, ...], vis_min: float) -> np.ndarray:
    """这些关键点在该帧是否全部可用（可见度达标且坐标有限）。"""
    visibility = landmarks[:, indices, 3]
    vis_ok = np.all(visibility > vis_min, axis=1)
    coord_ok = np.all(np.isfinite(landmarks[:, indices, :2]), axis=(1, 2))
    return vis_ok & coord_ok


def side_indices(side: str) -> dict[str, int]:
    shoulder, elbow, wrist, hip, knee, ankle, foot = MIRROR[side]
    return {
        "shoulder": shoulder, "elbow": elbow, "wrist": wrist,
        "hip": hip, "knee": knee, "ankle": ankle, "foot": foot,
    }


def compute_angles(landmarks: np.ndarray, width: int, height: int, side: str,
                   vis_min: float = 0.5) -> dict[str, np.ndarray]:
    """单侧的膝、髋、踝、肘角与身体直线度，返回各 (N,) 数组，无效帧为 NaN。

    body 为肩-髋-踝三点夹角：趴姿下理想值 180°，塌腰或撅臀使其减小。
    """
    pts = to_pixel_coords(landmarks, width, height)
    idx = side_indices(side)

    def measure(prox: int, vertex: int, distal: int) -> np.ndarray:
        values = angle_at(pts, prox, vertex, distal)
        mask = valid_mask(landmarks, (prox, vertex, distal), vis_min)
        values[~mask] = np.nan
        return values

    return {
        "knee": measure(idx["hip"], idx["knee"], idx["ankle"]),
        "hip": measure(idx["shoulder"], idx["hip"], idx["knee"]),
        "ankle": measure(idx["knee"], idx["ankle"], idx["foot"]),
        "elbow": measure(idx["shoulder"], idx["elbow"], idx["wrist"]),
        "body": measure(idx["shoulder"], idx["hip"], idx["ankle"]),
    }


def trunk_tilt_deg(landmarks: np.ndarray, width: int, height: int,
                   vis_min: float = 0.5) -> np.ndarray:
    """躯干相对竖直方向的倾角（度），带符号。

    取肩中点到髋中点的向量，与竖直向上方向求角。
    图像坐标 y 向下，故竖直向上为 (0,-1)。返回正值表示躯干向图像右侧倾。
    """
    pts = to_pixel_coords(landmarks, width, height)
    shoulder_mid = (pts[:, skeleton.LEFT_SHOULDER] + pts[:, skeleton.RIGHT_SHOULDER]) / 2.0
    hip_mid = (pts[:, skeleton.LEFT_HIP] + pts[:, skeleton.RIGHT_HIP]) / 2.0
    vec = shoulder_mid - hip_mid
    tilt = np.degrees(np.arctan2(vec[:, 0], -vec[:, 1]))

    mask = valid_mask(
        landmarks,
        (skeleton.LEFT_SHOULDER, skeleton.RIGHT_SHOULDER, skeleton.LEFT_HIP, skeleton.RIGHT_HIP),
        vis_min,
    )
    tilt[~mask] = np.nan
    return tilt


def extract_features(landmarks: np.ndarray, width: int, height: int,
                     vis_min: float = 0.5) -> dict[str, np.ndarray]:
    """全部特征。键名同时用作 CSV 列名。"""
    features: dict[str, np.ndarray] = {}
    for side in ("left", "right"):
        for name, series in compute_angles(landmarks, width, height, side, vis_min).items():
            features[f"{side}_{name}_deg"] = series
    features["trunk_tilt_deg"] = trunk_tilt_deg(landmarks, width, height, vis_min)
    return features


def pick_primary_side(features: dict[str, np.ndarray], angle: str = "knee") -> str:
    """选择有效帧更多的一侧作为主测侧——侧面机位下远侧肢体常被遮挡。"""
    left = np.isfinite(features[f"left_{angle}_deg"]).sum()
    right = np.isfinite(features[f"right_{angle}_deg"]).sum()
    return "left" if left >= right else "right"


def fuse_sides(primary: np.ndarray, secondary: np.ndarray) -> np.ndarray:
    """融合两侧序列：主侧有效取主侧，主侧无效时用次侧补。"""
    out = np.array(primary, dtype=np.float64, copy=True)
    gap = ~np.isfinite(out)
    out[gap] = secondary[gap]
    return out


def body_plane_ratio(landmarks: np.ndarray, width: int, height: int,
                     vis_min: float = 0.5) -> float:
    """髋宽与躯干长之比，用于判定机位朝向（正面 / 侧面）。

    正面机位下左右髋在像平面内横向展开，比值大；侧面机位下两髋沿光轴前后
    排列、在像平面内近乎重合，比值小。躯干长取肩中点至髋中点的像素距离，
    作分母以消除人与镜头的距离影响。逐帧计算后取中位数，避开个别帧的跳变。

    返回 NaN 表示无有效帧。实测 12 段公开素材分布在 0.208~0.506，
    与目视机位一致：比值 ≥ 0.40 的 3 段为正面，≤ 0.30 的 4 段为侧面。
    """
    pts = to_pixel_coords(landmarks, width, height)
    mask = valid_mask(
        landmarks,
        (skeleton.LEFT_SHOULDER, skeleton.RIGHT_SHOULDER,
         skeleton.LEFT_HIP, skeleton.RIGHT_HIP),
        vis_min,
    )
    if not mask.any():
        return float("nan")

    shoulder_mid = (pts[:, skeleton.LEFT_SHOULDER] + pts[:, skeleton.RIGHT_SHOULDER]) / 2.0
    hip_mid = (pts[:, skeleton.LEFT_HIP] + pts[:, skeleton.RIGHT_HIP]) / 2.0
    torso = np.linalg.norm(shoulder_mid - hip_mid, axis=-1)
    hip_width = np.abs(pts[:, skeleton.LEFT_HIP, 0] - pts[:, skeleton.RIGHT_HIP, 0])

    good = mask & (torso > 1e-6)
    if not good.any():
        return float("nan")
    return float(np.median(hip_width[good] / torso[good]))
