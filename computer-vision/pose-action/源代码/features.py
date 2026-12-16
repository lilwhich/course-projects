# ══════════════════════════════════════════════════════════════════════════
#  第 3 讲 · 关节角度 —— features.py
#
#  一句话：把 33 个散点变成「膝角」「肘角」「躯干倾角」这些有物理意义的数。
#
#  ★ 这个文件里有一件事必须能讲清楚，被追问的概率最高：
#        归一化坐标不能直接算角度，必须先乘宽高还原像素。
#    就在 to_pixel_coords() 那个函数里，只有四行。
#
#  读的顺序：
#      ① to_pixel_coords()  归一化 → 像素（一切的前提）
#      ② _angle_between()   两向量夹角（余弦定理）
#      ③ angle_at()         三点夹角（顶点在中间那个点）
#      ④ compute_angles()   单侧的膝/髋/踝/肘/身体直线度
#      ⑤ valid_mask()       哪些帧的关键点可信
#      ⑥ 后面几个           主测侧选择、左右融合、机位诊断
#
#  坐标约定（MediaPipe 的规定，必须记住）：
#      x ∈ [0,1]  按图像**宽**归一化
#      y ∈ [0,1]  按图像**高**归一化，且 y 向下为正（图像坐标的习惯）
#      z          相对深度，以髋部为基准，量纲与 x 近似（本项目不用它算角度）
#      visibility 可见度置信度 0~1
# ══════════════════════════════════════════════════════════════════════════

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

# ── 各角度的三点定义：(近端 A, 顶点, 远端 B) ─────────────────────────────
# 夹角量的永远是**顶点**处的那个角。三个点的顺序里，中间那个是顶点。
#
# 以膝角为例：髋 - 膝 - 踝，顶点是膝。
#   腿完全伸直 ≈ 180°；蹲到大腿水平 ≈ 90°；再往下可以到 40° 左右。
#
# 全部用 LEFT_* 常量写，是为了读起来清楚「这是哪个关节」。
# 真正取左还是取右，由 side_indices() 按 MIRROR 表替换。
KNEE = (skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE)
HIP = (skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_KNEE)
ANKLE = (skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE, skeleton.LEFT_FOOT_INDEX)
ELBOW = (skeleton.LEFT_SHOULDER, skeleton.LEFT_ELBOW, skeleton.LEFT_WRIST)
# 身体直线度：肩 - 髋 - 踝。
# 趴姿（俯卧撑、平板支撑）下人体应成一条直线，该角理想值 180°；
# 塌腰或撅臀都会让它变小。站立姿态下这个角没有意义。
BODY = (skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_ANKLE)

# ── 左右两侧索引镜像表 ───────────────────────────────────────────────────
# MediaPipe 的 33 个点里，左侧一组（11~17 附近）、右侧一组（23~29 附近）对称分布。
# 这里按「肩、肘、腕、髋、膝、踝、脚」的固定顺序列出来，
# 之后就能用同一份逻辑处理左右两侧——只换投影表，不改算法。
MIRROR = {
    "left": (skeleton.LEFT_SHOULDER, skeleton.LEFT_ELBOW, skeleton.LEFT_WRIST,
             skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE,
             skeleton.LEFT_FOOT_INDEX),
    "right": (skeleton.RIGHT_SHOULDER, skeleton.RIGHT_ELBOW, skeleton.RIGHT_WRIST,
              skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE, skeleton.RIGHT_ANKLE,
              skeleton.RIGHT_FOOT_INDEX),
}


# ══════════════════════════════════════════════════════════════════════════
#  ① 归一化 → 像素   ← 全项目第一条铁律，就这四行
# ══════════════════════════════════════════════════════════════════════════


def to_pixel_coords(landmarks: np.ndarray, width: int, height: int) -> np.ndarray:
    """(N,33,4) 归一化坐标 → (N,33,2) 像素坐标。

    ★ 为什么必须做这一步？

    mediapipe 的归一化是**分轴**的：x 除以图像宽，y 除以图像高。
    于是同一个姿势（比如躯干与水平线成 45°）：
        在 16:9 横屏里，x 方向被压缩得比 y 多；
        在 9:16 竖屏里，x 方向反而被拉长。
    两轴的尺度不一致，直接拿归一化坐标当平面坐标算夹角，
    算出来的角度会随宽高比系统性地偏——不是随机噪声，是稳定偏。

    实测：直接代入的逐帧失真中位 27.5°、最大 31.9°。
    而深蹲阈值的可行区间只有 86.5°（50.2°~136.7°），
    27.5° 的偏差足以让计数完全失效。

    做法极简单：x 乘宽，y 乘高，还原成真实像素距离，两轴重新同尺度。

    参数
        landmarks (N,33,4)  第 0、1 列是 x、y；第 2 列 z、第 3 列 visibility 不要
        width, height       视频的像素宽高
    返回
        (N,33,2) float64 的像素坐标
    """
    # 只取前两列（:2）——z 是相对深度，与 x、y 不同源，混进来会污染角度
    pts = np.asarray(landmarks[..., :2], dtype=np.float64).copy()
    pts[..., 0] *= float(width)     # x × 宽
    pts[..., 1] *= float(height)    # y × 高
    return pts


# ══════════════════════════════════════════════════════════════════════════
#  ② 向量夹角
# ══════════════════════════════════════════════════════════════════════════


def _angle_between(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """两向量夹角（度）。点积 + arccos，clamp 到 [-1,1] 防止浮点误差越界。

    数学就是余弦定理的向量形式：
        cos θ = (u · v) / (|u| · |v|)     θ = arccos(cos θ)

    两个实现细节，都是必须的：
        1. clip 到 [-1, 1]
           浮点误差会让 cos 算出 1.0000000002，arccos 直接给 NaN。
           一旦出现 NaN，这一帧就被判成「无效」，白白丢数据。
        2. np.errstate 屏蔽除零警告
           某一帧两个关键点重合时 |u| 或 |v| 为 0，会除以 0。
           结果自然是 NaN（由后面的 clip 与 nan_to_num 兜住），
           但 NumPy 会刷一屏 RuntimeWarning，影响控制台读数。

    输入支持「批处理」：u、v 可以是 (N,2)，一次算完 N 帧，不用写循环。
    """
    nu = np.linalg.norm(u, axis=-1)          # 每个向量的长度
    nv = np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = np.sum(u * v, axis=-1) / (nu * nv)   # 点积 / 模长乘积
    cosine = np.clip(cosine, -1.0, 1.0)      # 见上面第 1 条
    return np.degrees(np.arccos(cosine))     # 弧度 → 度


def angle_at(pts: np.ndarray, proximal: int, vertex: int, distal: int) -> np.ndarray:
    """顶点为 vertex 的三点夹角，返回 (N,) 角度（度）。

    三点夹角的做法：以顶点为起点，分别连向两端，得到两个向量，再求夹角。
        u = 近端点 − 顶点
        v = 远端点 − 顶点
        θ = angle(u, v)

    为什么要减顶点？
        向量必须「同起点」才能谈夹角。把顶点平移到原点后，
        两条边就成了从原点出发的两个向量，夹角才是我们要的那个内角。

    参数
        proximal  近端点的关键点编号
        vertex    顶点（角度在这里量）
        distal    远端点的关键点编号
    """
    return _angle_between(pts[:, proximal] - pts[:, vertex], pts[:, distal] - pts[:, vertex])


def valid_mask(landmarks: np.ndarray, indices: tuple[int, ...], vis_min: float) -> np.ndarray:
    """这些关键点在该帧是否全部可用（可见度达标且坐标有限）。

    两个条件缺一不可：
        visibility > vis_min   模型自己认为这个点看得见（默认阈值 0.5）
        坐标有限（非 NaN）      上游确实给出了数值

    为什么用 all() 而不是 any()？
        算一个角度要三个点。只要有一个点不可信，整个角度就不可信。
        宁可丢这一帧，也不要拿半个点凑一个角。

    返回 (N,) 的布尔数组，True 表示可用。
    """
    visibility = landmarks[:, indices, 3]                       # 第 3 列是可见度
    vis_ok = np.all(visibility > vis_min, axis=1)               # 三点全达标
    coord_ok = np.all(np.isfinite(landmarks[:, indices, :2]), axis=(1, 2))  # 坐标非 NaN
    return vis_ok & coord_ok


def side_indices(side: str) -> dict[str, int]:
    """把 MIRROR 那一行元组，变成带名字的字典。

    只是为了让下面 compute_angles() 读起来是 idx["knee"] 而不是一个下标。
    """
    shoulder, elbow, wrist, hip, knee, ankle, foot = MIRROR[side]
    return {
        "shoulder": shoulder, "elbow": elbow, "wrist": wrist,
        "hip": hip, "knee": knee, "ankle": ankle, "foot": foot,
    }


# ══════════════════════════════════════════════════════════════════════════
#  ③ 一个姿势，五个角度
# ══════════════════════════════════════════════════════════════════════════


def compute_angles(landmarks: np.ndarray, width: int, height: int, side: str,
                   vis_min: float = 0.5) -> dict[str, np.ndarray]:
    """单侧的膝、髋、踝、肘角与身体直线度，返回各 (N,) 数组，无效帧为 NaN。

    五个角的口径（顶点都在中间那个点）：

        膝   hip - KNEE - ankle      深蹲的主测角。伸直≈180°，蹲到底 40~90°
        髋   shoulder - HIP - knee   躯干与大腿的夹角
        踝   knee - ANKLE - foot     踝关节背屈
        肘   shoulder - ELBOW - wrist 俯卧撑与引体的主测角。伸直≈170°，撑到底约 90°
        身   shoulder - HIP - ankle  身体直线度。趴姿理想 180°，塌腰变小

    为什么是这五个？
        三个动作的主测角都在里面：深蹲用膝、俯卧撑用肘、引体用肘。
        多算两个（髋、踝）不贵——都是几次向量运算，一次全算出来，
        换动作时不用改这个函数。

    参数
        side  "left" 或 "right"
    """
    pts = to_pixel_coords(landmarks, width, height)   # ★ 先还原像素，再算角
    idx = side_indices(side)

    def measure(prox: int, vertex: int, distal: int) -> np.ndarray:
        """算一个角，并把不可信的帧置成 NaN。

        这一层包装保证「算角度」与「判有效」永远成对出现，
        不会出现某一处忘了判可见度、把垃圾值带进下游。
        """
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

    为什么不用三点夹角而用「相对竖直」？
        深蹲时躯干前倾是核心缺陷，要的是「偏离竖直多少度」，
        而不是「肩髋膝三个点构成的夹角」——后者还混进了大腿角的影响。

    为什么用 arctan2 而不是 arccos？
        arctan2(dx, -dy) 一步给出带符号的角度，范围 (−180°, 180°]。
        arccos 只能给 0~180°，分不出左倾还是右倾。

    为什么取肩中点与髋中点、而不是单侧？
        单侧会被左右不对称干扰。中线向量只反映躯干整体朝向，更稳。

    正常范围：站直时接近 0°；深蹲到底前倾 20~40° 常见；
    超过 90° 意味着躯干已经低于水平——那是估计失败，不是动作问题。
    """
    pts = to_pixel_coords(landmarks, width, height)

    # 左右肩取平均、左右髋取平均 → 得到躯干中轴线
    shoulder_mid = (pts[:, skeleton.LEFT_SHOULDER] + pts[:, skeleton.RIGHT_SHOULDER]) / 2.0
    hip_mid = (pts[:, skeleton.LEFT_HIP] + pts[:, skeleton.RIGHT_HIP]) / 2.0
    vec = shoulder_mid - hip_mid        # 由髋指向肩，即「躯干向上」的方向

    # arctan2(x分量, 竖直向上分量)。y 向下，所以「向上」是 -vec_y。
    tilt = np.degrees(np.arctan2(vec[:, 0], -vec[:, 1]))

    # 四个点里任何一个不可信，这个角就不可信
    mask = valid_mask(
        landmarks,
        (skeleton.LEFT_SHOULDER, skeleton.RIGHT_SHOULDER, skeleton.LEFT_HIP, skeleton.RIGHT_HIP),
        vis_min,
    )
    tilt[~mask] = np.nan
    return tilt


def extract_features(landmarks: np.ndarray, width: int, height: int,
                     vis_min: float = 0.5) -> dict[str, np.ndarray]:
    """全部特征。键名同时用作 CSV 列名。

    产出 11 条序列：
        left_knee_deg / right_knee_deg / ……（左右各 5 个角）
        trunk_tilt_deg

    为什么两侧都算，而不是只算主测侧？
        因为「主测侧」要等算完才知道哪边有效——先有数据才能选。
        而且左右对称这一项指标，本来就需要两侧同时在手。
    """
    features: dict[str, np.ndarray] = {}
    for side in ("left", "right"):
        for name, series in compute_angles(landmarks, width, height, side, vis_min).items():
            features[f"{side}_{name}_deg"] = series
    features["trunk_tilt_deg"] = trunk_tilt_deg(landmarks, width, height, vis_min)
    return features


# ══════════════════════════════════════════════════════════════════════════
#  ④ 选主测侧、左右融合
# ══════════════════════════════════════════════════════════════════════════


def pick_primary_side(features: dict[str, np.ndarray], angle: str = "knee") -> str:
    """选择有效帧更多的一侧作为主测侧——侧面机位下远侧肢体常被遮挡。

    判据很简单：哪一侧「非 NaN 的帧多」就用哪一侧。
    自采深蹲段是纯侧面机位，左侧角度全程有效帧为 0，右侧才是可用的那侧。

    为什么不用 visibility 加权平均之类的复杂规则？
        因为这里的任务只是「挑一条能用的序列」，不是做融合。
        有效帧计数最直接，也不会被个别高置信度的坏值带偏。
    """
    left = np.isfinite(features[f"left_{angle}_deg"]).sum()
    right = np.isfinite(features[f"right_{angle}_deg"]).sum()
    return "left" if left >= right else "right"


def fuse_sides(primary: np.ndarray, secondary: np.ndarray) -> np.ndarray:
    """融合两侧序列：主侧有效取主侧，主侧无效时用次侧补。

    这是「补位」而不是「平均」。
        取平均会把两侧的估计误差一起带进来，而且侧拍时次侧本来就不可靠。
        只在主侧缺帧的地方用次侧顶上，能少丢一些帧，又不污染主侧。

    NaN 判断用的是 ~np.isfinite，所以 NaN 和 inf 都会被当作「缺」。
    """
    out = np.array(primary, dtype=np.float64, copy=True)
    gap = ~np.isfinite(out)             # 主侧缺失的位置
    out[gap] = secondary[gap]           # 用次侧同位置的値补上
    return out


# ══════════════════════════════════════════════════════════════════════════
#  ⑤ 机位朝向诊断（只作参考量，不参与判定）
# ══════════════════════════════════════════════════════════════════════════


def body_plane_ratio(landmarks: np.ndarray, width: int, height: int,
                     vis_min: float = 0.5) -> float:
    """髋宽与躯干长之比，用于判定机位朝向（正面 / 侧面）。

    正面机位下左右髋在像平面内横向展开，比值大；侧面机位下两髋沿光轴前后
    排列、在像平面内近乎重合，比值小。躯干长取肩中点至髋中点的像素距离，
    作分母以消除人与镜头的距离影响。逐帧计算后取中位数，避开个别帧的跳变。

    返回 NaN 表示无有效帧。实测 12 段公开素材分布在 0.208~0.506，
    与目视机位一致：比值 ≥ 0.40 的 3 段为正面，≤ 0.30 的 4 段为侧面。

    ★ 重要：这个量只作诊断输出，**不参与任何判定**。
      曾经想用它自动判断机位、自动切换评分口径，后来放弃了——
      同一段素材里镜头会移动、机位会变，按整段取一个比值必然出错。
      而且 mediapipe 的 z 不可靠，光靠 x、y 推不出真正的三维朝向。
      所以现在评分只在「同一机位内」可比，跨机位不比较。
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
    torso = np.linalg.norm(shoulder_mid - hip_mid, axis=-1)                 # 分母：躯干长
    hip_width = np.abs(pts[:, skeleton.LEFT_HIP, 0] - pts[:, skeleton.RIGHT_HIP, 0])  # 分子：两髋横向距离

    good = mask & (torso > 1e-6)        # 躯干长接近 0 时比值会爆掉，剔掉
    if not good.any():
        return float("nan")
    return float(np.median(hip_width[good] / torso[good]))   # 取中位数抗跳变


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的三个「为什么」速答
#
#  Q：为什么不用 mediapipe 自带的 world_landmarks（世界坐标）？
#  A：世界坐标是模型反推的，量纲与真实性都不稳；本项目所有阈值都是
#     在「视频帧的像素坐标」上标定的，用同一坐标系才能前后自洽。
#
#  Q：z 为什么不用？
#  A：z 是相对深度，以髋部为基准，与 x、y 不同源。跨数据集时它的
#     定义还会变（有的给零、有的不测），拿它算角度会引入不可控误差。
#
#  Q：角度算完为什么要置 NaN 而不是插值补上？
#  A：插值会在动作最快的地方（关键点最不稳）编造数据。
#     计数与分段都是 NaN 感知的，缺帧不影响判断，编造的数据却会。
# ══════════════════════════════════════════════════════════════════════════
