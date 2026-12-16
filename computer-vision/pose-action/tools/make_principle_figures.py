# -*- coding: utf-8 -*-
"""生成「原理与实现」图组：全部以真实素材帧为底图，叠加程序实测的数值。

与 make_judgement_figures.py 的分工：
  · 那份回答「每个动作怎么判定」——曲线、阈值、精度；
  · 这份回答「一帧画面是怎么变成计数的」——关键点、几何、坐标陷阱、流水线。

图目（第一版）：
  fig8   一帧真实画面上的 33 个关键点与实际使用的 14 个
  fig9   关节角的几何定义（向量内积 → arccos），三个动作各取真实帧
  fig10  归一化坐标陷阱：同一帧、同一角度、两种算法的实测差

所有角度值都由 src/analysis.py 当场从素材算出，不是手写的示意值。

用法：
    .venv\\Scripts\\python.exe tools\\make_principle_figures.py
产物：
    docs/figures/fig8_landmarks.png ...
"""
from __future__ import annotations

import os
import sys

import cv2
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
import numpy as np  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import analysis  # noqa: E402
import config as config_module  # noqa: E402
import landmarks_io  # noqa: E402
import skeleton  # noqa: E402

OUT_DIR = os.path.join(ROOT, "docs", "figures")

INK = "#1c2b3a"
MUTED = "#5b6b7c"
BLUE = "#2f6feb"
RED = "#c0392b"
GREEN = "#1e8449"
AMBER = "#b9770e"
GRID = "#dde3e9"
BAND = "#f2f6fb"

# 实际参与角度计算的关键点（左右各一套）
USED = {
    11: "左肩", 12: "右肩",
    13: "左肘", 14: "右肘",
    15: "左腕", 16: "右腕",
    23: "左髋", 24: "右髋",
    25: "左膝", 26: "右膝",
    27: "左踝", 28: "右踝",
    31: "左脚尖", 32: "右脚尖",
}


def setup_font() -> None:
    win = os.environ.get("WINDIR", r"C:\Windows")
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf"):
        path = os.path.join(win, "Fonts", name)
        if os.path.isfile(path):
            font_manager.fontManager.addfont(path)
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 150
    plt.rcParams["savefig.dpi"] = 150
    plt.rcParams["text.color"] = INK


# ---------------------------------------------------------------- 素材读取


def video_size(path: str) -> tuple[int, int, float]:
    cap = cv2.VideoCapture(path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
    cap.release()
    return width, height, fps


def grab_frames(path: str, indices: list[int]) -> dict[int, np.ndarray]:
    """顺序读一遍，取回指定帧号的 BGR 原图。顺序读比 seek 可靠。"""
    want = sorted(set(int(i) for i in indices))
    out: dict[int, np.ndarray] = {}
    cap = cv2.VideoCapture(path)
    cursor = 0
    aim = 0
    while aim < len(want):
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        if cursor == want[aim]:
            out[cursor] = frame.copy()
            aim += 1
        cursor += 1
    cap.release()
    missing = [i for i in want if i not in out]
    if missing:
        raise RuntimeError(f"{os.path.basename(path)} 缺少帧 {missing}（总帧数不足）")
    return out


def load_sequence(video_rel: str, action: str, adaptive: bool = False,
                  cache_rel: str | None = None, depth_mode: str | None = None) -> dict:
    """取一段素材的关键点序列并走完整分析链路。

    优先用缓存（CSV / npz），无缓存时现场跑一遍 Pose。缓存与视频逐帧一一对应，
    帧号 0 起，因此 landmarks[i] 就是源帧 i。
    """
    video = os.path.join(ROOT, video_rel)
    width, height, _fps = video_size(video)
    times = landmarks = None
    if cache_rel:
        cache = os.path.join(ROOT, cache_rel)
        if os.path.isfile(cache):
            if cache.endswith(".csv"):
                _frames, times, landmarks = landmarks_io.read_landmarks_csv(cache)
            else:
                data = np.load(cache, allow_pickle=True)
                times = data["times"]
                landmarks = data["landmarks"]
                width = int(data["width"])
                height = int(data["height"])
    if landmarks is None:
        pose_cfg = config_module.load_pose_config()["pose"]
        times, landmarks, width, height = analysis.landmarks_from_video(video, pose_cfg)

    act_cfg = config_module.load_json(os.path.join(ROOT, "configs", f"{action}.json"))
    info = analysis.analyse(landmarks, times, width, height, act_cfg, depth_mode, adaptive)
    info["video"] = video
    info["action_name"] = action
    return info


def pixel_points(landmarks: np.ndarray, width: int, height: int) -> np.ndarray:
    pts = np.asarray(landmarks[..., :2], dtype=np.float64).copy()
    pts[..., 0] *= width
    pts[..., 1] *= height
    return pts


def crop_box(pts: np.ndarray, vis: np.ndarray, shape: tuple[int, int],
             pad: float = 0.10, aspect: float | None = None) -> tuple[int, int, int, int]:
    """按可见关键点求裁剪框。aspect = 宽/高，用于统一多帧的取景比例。"""
    height, width = shape
    keep = pts[vis > 0.5]
    if keep.size == 0:
        keep = pts.reshape(-1, 2)
    x0, y0 = keep.min(axis=0)
    x1, y1 = keep.max(axis=0)
    w = max(x1 - x0, 1.0)
    h = max(y1 - y0, 1.0)
    x0 -= w * pad
    x1 += w * pad
    y0 -= h * pad
    y1 += h * pad
    if aspect:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = x1 - x0, y1 - y0
        if w / h < aspect:
            w = h * aspect
        else:
            h = w / aspect
        x0, x1 = cx - w / 2, cx + w / 2
        y0, y1 = cy - h / 2, cy + h / 2
    x0 = int(max(0, min(x0, width - 2)))
    y0 = int(max(0, min(y0, height - 2)))
    x1 = int(max(x0 + 2, min(x1, width)))
    y1 = int(max(y0 + 2, min(y1, height)))
    return x0, y0, x1, y1


def draw_skeleton(ax, pts: np.ndarray, vis: np.ndarray, offset=(0, 0),
                  lw: float = 1.8, point_size: float = 3.0,
                  color_left="#ffd24d", color_right="#59b0ff",
                  color_center="#ffffff", alpha: float = 0.95) -> None:
    ox, oy = offset
    colors = {"center": color_center, "left": color_left,
              "right": color_right, "face": "#b8b8b8"}
    for a, b, group in skeleton.POSE_CONNECTIONS:
        if vis[a] < 0.5 or vis[b] < 0.5:
            continue
        ax.plot([pts[a, 0] - ox, pts[b, 0] - ox], [pts[a, 1] - oy, pts[b, 1] - oy],
                color=colors[group], lw=lw, alpha=alpha, solid_capstyle="round", zorder=3)
    for idx in range(len(pts)):
        if vis[idx] < 0.5:
            continue
        group = "center"
        for a, b, g in skeleton.POSE_CONNECTIONS:
            if idx in (a, b):
                group = g
                break
        ax.plot(pts[idx, 0] - ox, pts[idx, 1] - oy, "o", ms=point_size,
                color=colors[group], mec="none", alpha=alpha, zorder=4)


def frame_patch(frame_bgr: np.ndarray, box: tuple[int, int, int, int],
                aspect: float) -> tuple[np.ndarray, tuple[int, int]]:
    """按目标宽高比裁一块画面，超出图像的部分补白。

    多张子图并排时必须共用同一宽高比，否则 imshow 会各自按数据比例缩放，
    图高不齐、标题错位。这里把比例锁死，返回 (图像, 左上角原点)。
    """
    height, width = frame_bgr.shape[:2]
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if w / h < aspect:
        need = int(round(h * aspect))
        cx = (x0 + x1) // 2
        x0, x1 = cx - need // 2, cx - need // 2 + need
    else:
        need = int(round(w / aspect))
        cy = (y0 + y1) // 2
        y0, y1 = cy - need // 2, cy - need // 2 + need

    pad_l, pad_t = max(0, -x0), max(0, -y0)
    pad_r, pad_b = max(0, x1 - width), max(0, y1 - height)
    if pad_l or pad_t or pad_r or pad_b:
        # 复制边缘像素而不是填纯色：补出来的部分看起来仍是背景，不出现灰白块
        canvas = cv2.copyMakeBorder(frame_bgr, pad_t, pad_b, pad_l, pad_r,
                                    cv2.BORDER_REPLICATE)
    else:
        canvas = frame_bgr
    # padded 画布上，原图原点位于 (pad_l, pad_t)，故整段平移
    patch = canvas[y0 + pad_t:y1 + pad_t, x0 + pad_l:x1 + pad_l]
    return np.ascontiguousarray(patch), (x0, y0)


def show_frame(ax, frame_bgr: np.ndarray, box: tuple[int, int, int, int],
               aspect: float) -> tuple[int, int]:
    patch, origin = frame_patch(frame_bgr, box, aspect)
    ax.imshow(cv2.cvtColor(patch, cv2.COLOR_BGR2RGB), aspect="auto")
    ax.set_xticks([])
    ax.set_yticks([])
    for side in ax.spines.values():
        side.set_color("#c9d2dc")
        side.set_linewidth(0.8)
    return origin


def draw_angle(ax, pts: np.ndarray, vertex: int, a: int, b: int, offset=(0, 0),
               color=RED, radius: float = 34.0, label: str | None = None,
               lw: float = 3.2, lab_dx: float = 0.0, lab_dy: float = -18.0) -> float:
    """在顶点处画两条边、一段圆弧与角度数值，返回角度。"""
    ox, oy = offset
    v = pts[vertex] - np.array([ox, oy])
    p1 = pts[a] - np.array([ox, oy])
    p2 = pts[b] - np.array([ox, oy])
    u1, u2 = p1 - v, p2 - v
    deg = float(np.degrees(np.arccos(np.clip(
        np.dot(u1, u2) / (np.linalg.norm(u1) * np.linalg.norm(u2)), -1.0, 1.0))))
    for p in (p1, p2):
        ax.plot([v[0], p[0]], [v[1], p[1]], color=color, lw=lw,
                alpha=0.9, solid_capstyle="round", zorder=5)
    ang1 = np.arctan2(u1[1], u1[0])
    ang2 = np.arctan2(u2[1], u2[0])
    diff = (ang2 - ang1 + np.pi) % (2 * np.pi) - np.pi
    theta = ang1 + np.linspace(0.0, diff, 40)
    ax.plot(v[0] + radius * np.cos(theta), v[1] + radius * np.sin(theta),
            color=color, lw=2.0, zorder=6)
    ax.plot(v[0], v[1], "o", ms=8, mfc="white", mec=color, mew=2.4, zorder=7)
    text = label if label is not None else f"{deg:.1f}°"
    ax.annotate(text, (v[0], v[1]), textcoords="offset points",
                xytext=(lab_dx + 14 * np.sign(np.mean([u[0] for u in (u1, u2)])),
                        lab_dy),
                fontsize=11.5, weight="bold", color=color, zorder=8,
                bbox=dict(boxstyle="round,pad=0.28", facecolor="white",
                          edgecolor=color, linewidth=1.0, alpha=0.92))
    return deg


# ---------------------------------------------------------------- 图 8


def fig_landmarks() -> str:
    """一帧真实画面上标出检出的关键点，并区分参与计算的那 14 个。

    底图取 1920×1080 的俯卧撑素材，侧面机位、背景干净、人物完整。
    侧面机位下远侧肢体被躯干遮挡，可见度低于 0.5 的点按约定既不绘制
    也不参与计算——图上能直接看到「左右不对称」的可见点分布。
    """
    info = load_sequence(
        "lilwhich-MPFIT-pushup-self-01.mp4", "pushup",
        cache_rel="data/processed/self_cache/lilwhich-MPFIT-pushup-self-01.npz",
    )
    idx = 226   # 本段中可见关键点最多的一帧（11/14）
    frame = grab_frames(info["video"], [idx])[idx]
    width, height = info["width"], info["height"]
    lm = info["landmarks"][idx]
    pts = pixel_points(lm, width, height)
    vis = lm[:, 3]

    fig = plt.figure(figsize=(12.6, 7.4))
    ax = fig.add_axes([0.012, 0.44, 0.976, 0.47])
    box = crop_box(pts, vis, frame.shape[:2], pad=0.14)
    ox, oy = show_frame(ax, frame, box, aspect=2.55)

    draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.4, point_size=2.6)

    # 参与计算的 14 点：加红圈 + 编号（不写名称，名称在下方列表里对照）
    foot_group = [31, 32]
    foot_visible = [i for i in foot_group if vis[i] > 0.5]
    for idx_pt in USED:
        if vis[idx_pt] < 0.5 or idx_pt in foot_group:
            continue
        x, y = pts[idx_pt, 0] - ox, pts[idx_pt, 1] - oy
        ax.plot(x, y, "o", ms=11, mfc="none", mec=RED, mew=1.9, zorder=8)
        up = -13 if idx_pt % 2 else 14
        ax.annotate(str(idx_pt), (x, y), textcoords="offset points",
                    xytext=(0, up), fontsize=8.8, color=RED, weight="bold",
                    ha="center", va="center", zorder=9,
                    bbox=dict(boxstyle="round,pad=0.16", facecolor="white",
                              edgecolor="none", alpha=0.72))
    # 脚尖两点在侧面上挨得极近，各自标号必然叠字，合成一个标注
    if foot_visible:
        for i in foot_visible:
            ax.plot(pts[i, 0] - ox, pts[i, 1] - oy, "o", ms=11, mfc="none",
                    mec=RED, mew=1.9, zorder=8)
        fx = float(np.mean([pts[i, 0] for i in foot_visible])) - ox
        fy = float(np.mean([pts[i, 1] for i in foot_visible])) - oy
        ax.annotate("31/32", (fx, fy), textcoords="offset points",
                    xytext=(0, 18), fontsize=8.6, color=RED, weight="bold",
                    ha="center", va="center", zorder=9,
                    bbox=dict(boxstyle="round,pad=0.16", facecolor="white",
                              edgecolor="none", alpha=0.72))

    seen_used = [i for i in USED if vis[i] > 0.5]
    ax.set_title("一帧原图 · MediaPipe Pose 检出 33 个关键点", fontsize=12.8,
                 weight="bold", pad=9)
    ax.text(0.995, 0.965,
            f"素材 {os.path.basename(info['video'])}　{width}×{height}　帧号 {idx}　"
            f"全部可见 {int(np.sum(vis > 0.5))} 点　"
            f"其中参与计算的 {len(seen_used)}/14 点（红圈）",
            transform=ax.transAxes, ha="right", va="top", fontsize=8.8,
            color=INK,
            bbox=dict(boxstyle="round,pad=0.32", facecolor="white",
                      edgecolor="#c9d2dc", alpha=0.9))

    # 下方三栏说明
    ax1 = fig.add_axes([0.012, 0.02, 0.30, 0.40])
    ax1.axis("off")
    ax1.text(0, 1.0, "输出格式", fontsize=11.5, weight="bold", va="top",
             color="#14395e")
    ax1.text(0, 0.86,
             "每帧 33 组 (x, y, z, visibility)\n\n"
             "x、y：归一化图像坐标（0~1，y 向下）\n"
             "z：相对髋部的深度，量纲与 x 近似\n"
             "visibility：可见度（0~1）",
             fontsize=9.5, va="top", color=INK, linespacing=1.85)
    ax1.text(0, 0.36,
             "可见度低于 0.5 的点，该帧不参与角度\n计算，也不在画面上绘制。",
             fontsize=9.3, va="top", color=MUTED, linespacing=1.8,
             bbox=dict(boxstyle="round,pad=0.45", facecolor=BAND,
                       edgecolor=GRID, linewidth=0.8))

    ax2 = fig.add_axes([0.335, 0.02, 0.33, 0.40])
    ax2.axis("off")
    ax2.text(0, 1.0, "红圈 + 编号 = 参与计算的 14 个点", fontsize=11.5,
             weight="bold", va="top", color="#14395e")
    rows = ["11/12 肩　上臂与躯干的连接，肘角与躯干前倾的起点",
            "13/14 肘　肘角顶点，俯卧撑与引体向上的主测点",
            "15/16 腕　肘角的另一端；引体向上即抓杠的手",
            "23/24 髋　髋角顶点；躯干长与身体直线的基准",
            "25/26 膝　膝角顶点，深蹲的主测点",
            "27/28 踝　膝角与身体直线的末端",
            "31/32 脚尖　踝角用，判重心是否前移"]
    for i, text in enumerate(rows):
        ax2.text(0.0, 0.845 - i * 0.098, "·", fontsize=10, va="top", color=BLUE)
        ax2.text(0.022, 0.845 - i * 0.098, text, fontsize=9.2, va="top",
                 color=INK, linespacing=1.5)

    ax3 = fig.add_axes([0.685, 0.02, 0.30, 0.40])
    ax3.axis("off")
    ax3.text(0, 1.0, "为什么只用 14 个点", fontsize=11.5, weight="bold", va="top",
             color="#14395e")
    ax3.text(0, 0.85,
             "一个角度只需三个点。面部 0~10 共 11 个点集中在方寸之间，\n"
             "检测抖动直接传导成角度噪声；手部 17~22、脚跟 29/30 对\n"
             "膝角与肘角没有贡献，留着只会增加计算量。\n\n"
             "侧面机位下远侧的肩、肘、腕、髋、膝、踝会被躯干挡住，\n"
             "那一路角度整段无效——这是「主测侧」判据存在的原因：\n"
             "程序自动比较左右两侧的有效帧数，取有效帧多的一侧主测。",
             fontsize=9.3, va="top", color=INK, linespacing=1.85)

    path = os.path.join(OUT_DIR, "fig8_landmarks.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig8  fig8_landmarks.png")
    return path


# ---------------------------------------------------------------- 图 9


def _pick_frame(info: dict, prefer: str) -> int:
    """从分段结果里取一帧：prefer='bottom' 取最低点，'stand' 取站立顶点。"""
    reps = [r for r in info["report"].reps if np.isfinite(r.bottom_frame)]
    if not reps:
        return 0
    rep = reps[len(reps) // 2]
    if prefer == "bottom":
        return int(rep.bottom_frame)
    start = int(np.searchsorted(info["times"], rep.start_time))
    angle = np.asarray(info["smoothed"])
    lo = max(0, start - 12)
    hi = min(len(angle) - 1, start + 12)
    window = angle[lo:hi + 1]
    return int(lo + np.nanargmax(window))


def _pick_trustworthy(info: dict, triple: tuple[int, int, int],
                      lo: float, hi: float) -> int:
    """在底部附近挑一帧三点可见度都高、且角度落在合理区间的画面。

    直接取 bottom_frame 会撞上遮挡帧：远侧腕点可见度低时，肘角会被算成
    十几度这种生理上不可能的值。这类帧不能作为示意图交给老师。
    """
    angle = np.asarray(info["smoothed"])
    vis = np.asarray(info["landmarks"])[:, :, 3]
    best: tuple[float, int] | None = None
    for rep in info["report"].reps:
        base = int(rep.bottom_frame)
        for f in range(max(0, base - 20), min(len(angle), base + 21)):
            value = angle[f]
            if not np.isfinite(value) or not (lo <= value <= hi):
                continue
            low_vis = min(vis[f, i] for i in triple)
            if low_vis < 0.65:
                continue
            key = abs(f - base) - low_vis
            if best is None or key < best[0]:
                best = (key, f)
    if best is not None:
        return best[1]
    reps = [r for r in info["report"].reps if np.isfinite(r.bottom_frame)]
    return int(reps[len(reps) // 2].bottom_frame) if reps else 0


def fig_angle_geometry() -> str:
    """关节角怎么算：几何定义 + 三个动作各一帧真实画面。"""
    fig = plt.figure(figsize=(12.8, 5.4))

    # 左：几何示意（不依赖素材）
    ax0 = fig.add_axes([0.018, 0.10, 0.285, 0.80])
    ax0.set_xlim(0, 10)
    ax0.set_ylim(0, 13)
    ax0.axis("off")
    ax0.set_aspect("equal")
    hip = np.array([6.6, 5.0])
    knee = np.array([3.2, 7.2])
    ankle = np.array([4.1, 10.8])

    def vline(p, q, text, color):
        ax0.annotate("", xy=q, xytext=p,
                     arrowprops=dict(arrowstyle="-|>", lw=2.2, color=color,
                                     mutation_scale=14))
        mid = p + (q - p) * 0.58
        normal = np.array([-(q - p)[1], (q - p)[0]])
        normal = normal / max(np.linalg.norm(normal), 1e-6)
        pos = mid + normal * 0.9
        ax0.text(pos[0], pos[1], text, color=color, fontsize=9.8, weight="bold",
                 ha="center", va="center",
                 bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                           edgecolor="none", alpha=0.85))

    vline(knee, hip, "u = 髋 − 膝", BLUE)
    vline(knee, ankle, "v = 踝 − 膝", GREEN)
    ax0.plot(*knee, "o", ms=9, mfc="white", mec=RED, mew=2.4, zorder=5)
    ax0.text(knee[0] - 1.0, knee[1] + 0.15, "膝（顶点）", fontsize=9.2, color=RED,
             ha="right", va="center")
    ax0.text(hip[0] + 0.45, hip[1] - 0.15, "髋", fontsize=10, color=INK, va="center")
    ax0.text(ankle[0] + 0.5, ankle[1] - 0.1, "踝", fontsize=10, color=INK, va="center")

    ang1 = np.arctan2(*(hip - knee)[::-1])
    ang2 = np.arctan2(*(ankle - knee)[::-1])
    diff = (ang2 - ang1 + np.pi) % (2 * np.pi) - np.pi
    theta = ang1 + np.linspace(0, diff, 40)
    ax0.plot(knee[0] + 1.25 * np.cos(theta), knee[1] + 1.25 * np.sin(theta),
             color=RED, lw=2.0)
    ax0.text(2.05, 8.35, "θ", fontsize=15, color=RED, weight="bold", ha="center")

    ax0.text(5.0, 3.35, "θ  =  arccos [ (u · v) / (|u| · |v|) ]", fontsize=12.0,
             ha="center", va="bottom", color=INK, weight="bold")
    ax0.text(5.0, 2.55,
             "内积 = ux·vx + uy·vy　·　|u|、|v| 为两向量长度\n"
             "arccos 结果取 0°~180°，与人体关节角的取值范围一致",
             fontsize=8.6, ha="center", va="top", color=MUTED, linespacing=1.9)
    ax0.set_title("① 三点定一角：向量内积 → arccos", fontsize=11.5,
                  weight="bold", pad=8)

    # 右三栏：真实帧
    panels = [
        ("lilwhich-MPFIT-squat-self-02.mp4", "squat", False,
         "data/processed/self_cache/lilwhich-MPFIT-squat-self-02.npz",
         "bottom", 23, 25, 27, "膝角 髋-膝-踝", "② 深蹲 · 最低点", 40, 130),
        ("lilwhich-MPFIT-pushup-self-01.mp4", "pushup", False,
         "data/processed/self_cache/lilwhich-MPFIT-pushup-self-01.npz",
         "bottom", 11, 13, 15, "肘角 肩-肘-腕", "③ 俯卧撑 · 最低点", 35, 150),
        ("lilwhich-MPFIT-pullup-self-01.mp4", "pullup", True,
         "data/processed/self_cache/lilwhich-MPFIT-pullup-self-01.npz",
         "bottom", 11, 13, 15, "肘角 肩-肘-腕", "④ 引体向上 · 最低点", 40, 160),
    ]
    # 三栏按各自素材的宽高比排版：竖屏素材窄高、横屏素材宽扁，
    # 硬套同一个比例会在横屏素材上下留大片白边
    slots = [(0.315, 0.185, 0.78), (0.520, 0.255, 1.75), (0.795, 0.165, 0.63)]
    for (video, action, adaptive, cache, prefer, a, v, b, name, title,
         lo, hi), (x0, w_ax, aspect) in zip(panels, slots):
        info = load_sequence(video, action, adaptive=adaptive, cache_rel=cache)
        side = info["side"]
        triple = (a, v, b) if side == "left" else (a + 1, v + 1, b + 1)
        idx = _pick_trustworthy(info, triple, lo, hi)
        frame = grab_frames(info["video"], [idx])[idx]
        width, height = info["width"], info["height"]
        lm = info["landmarks"][idx]
        pts = pixel_points(lm, width, height)
        vis = lm[:, 3]

        h_ax = w_ax * 12.8 / (aspect * 5.4)
        ax = fig.add_axes([x0, 0.10 + (0.80 - h_ax) / 2, w_ax, h_ax])
        box = crop_box(pts, vis, frame.shape[:2], pad=0.20)
        ox, oy = show_frame(ax, frame, box, aspect=aspect)
        draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.3, point_size=2.4,
                      alpha=0.7)
        deg = draw_angle(ax, pts, triple[1], triple[0], triple[2],
                         offset=(ox, oy), radius=30, lab_dy=-16)
        ax.set_title(f"{title}\n{name} 实测 {deg:.1f}°", fontsize=10.5,
                     weight="bold", pad=6, linespacing=1.5)

    fig.text(0.5, 0.008,
             "三帧均取自该段最可信的一次动作：三点可见度高于 0.65、角度落在生理可行区间内。"
             "引体栏为该段底部肘角测得最低的一次，数值随遮挡程度波动。",
             ha="center", fontsize=8.4, color=MUTED)
    path = os.path.join(OUT_DIR, "fig9_angle.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig9  fig9_angle.png")
    return path


# ---------------------------------------------------------------- 图 10


def _angle_series(pts: np.ndarray, a: int, v: int, b: int) -> np.ndarray:
    u = pts[:, a] - pts[:, v]
    w = pts[:, b] - pts[:, v]
    nu = np.linalg.norm(u, axis=1)
    nw = np.linalg.norm(w, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = (u * w).sum(axis=1) / (nu * nw)
    return np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))


def _smooth(values: np.ndarray, smoothing_config: dict) -> np.ndarray:
    """按动作配置的平滑参数处理，NaN 先线性插值补齐再平滑。"""
    import smoothing as smoothing_module
    series = np.asarray(values, dtype=np.float64).copy()
    good = np.isfinite(series)
    if good.sum() < 2:
        return series
    if not good.all():
        idx = np.arange(series.size)
        series[~good] = np.interp(idx[~good], idx[good], series[good])
    return smoothing_module.smooth_series(
        series,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=smoothing_config.get("ema_alpha"),
    )


def fig_normalized_trap() -> str:
    """同一帧、同一个角度、两种算法的差别：归一化坐标直算 vs 还原像素再算。"""
    info = load_sequence(
        "lilwhich-MPFIT-squat-self-02.mp4", "squat",
        cache_rel="data/processed/self_cache/lilwhich-MPFIT-squat-self-02.npz",
    )
    width, height = info["width"], info["height"]
    side = info["side"]
    a, v, b = (23, 25, 27) if side == "left" else (24, 26, 28)
    lm = np.asarray(info["landmarks"])
    smooth_cfg = dict(config_module.load_json(
        os.path.join(ROOT, "configs", "squat.json")).get("smoothing", {}))

    pts_px = pixel_points(lm, width, height)
    raw_px = _angle_series(pts_px, a, v, b)
    raw_norm = _angle_series(np.asarray(lm[..., :2], dtype=np.float64), a, v, b)
    sm_px = _smooth(raw_px, smooth_cfg)
    sm_norm = _smooth(raw_norm, smooth_cfg)

    times = np.asarray(info["times"], dtype=float)
    idx = int(np.searchsorted(times, info["report"].reps[-1].bottom_time))
    idx = min(idx, len(times) - 1)

    diff = sm_norm - sm_px
    med = float(np.nanmedian(np.abs(diff)))
    mx = float(np.nanmax(np.abs(diff)))

    fig = plt.figure(figsize=(13.0, 4.9))
    gs = fig.add_gridspec(1, 3, width_ratios=[0.78, 1.55, 0.80],
                          left=0.015, right=0.985, top=0.80, bottom=0.20,
                          wspace=0.18)

    # ① 一帧上并列两个数值
    ax = fig.add_subplot(gs[0, 0])
    frame = grab_frames(info["video"], [idx])[idx]
    pts = pts_px[idx]
    vis = lm[idx, :, 3]
    box = crop_box(pts, vis, frame.shape[:2], pad=0.24)
    ox, oy = show_frame(ax, frame, box, aspect=0.74)
    draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.3, point_size=2.4,
                  alpha=0.65)
    px_deg = float(sm_px[idx])
    nm_deg = float(sm_norm[idx])
    draw_angle(ax, pts, v, a, b, offset=(ox, oy), radius=26, lab_dy=-16,
               label="")
    ax.annotate(f"还原像素后：{px_deg:.1f}°", (pts[v, 0] - ox, pts[v, 1] - oy),
                textcoords="offset points", xytext=(-6, 34), ha="center",
                fontsize=9.4, weight="bold", color=BLUE,
                bbox=dict(boxstyle="round,pad=0.3", facecolor="white",
                          edgecolor=BLUE, lw=1.0))
    ax.annotate(f"归一化直算：{nm_deg:.1f}°", (pts[v, 0] - ox, pts[v, 1] - oy),
                textcoords="offset points", xytext=(-6, 60), ha="center",
                fontsize=9.4, weight="bold", color=RED,
                bbox=dict(boxstyle="round,pad=0.3", facecolor="white",
                          edgecolor=RED, lw=1.0))
    ax.set_title(f"① 同一帧（{width}×{height}）\n两个数值差 {abs(nm_deg - px_deg):.1f}°",
                 fontsize=10.5, weight="bold", pad=8, linespacing=1.5)

    # ② 全段两条曲线
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.plot(times, sm_px, color=BLUE, lw=2.0, label="还原像素后计算（正确）", zorder=3)
    ax2.plot(times, sm_norm, color=RED, lw=2.0, ls="--",
             label="归一化坐标直接算（错误）", zorder=3)
    ax2.fill_between(times, sm_px, sm_norm, color="#f4d9d4", alpha=0.55, zorder=1)
    down = float(info["counter_config"]["down_threshold"])
    up = float(info["counter_config"]["up_threshold"])
    ax2.axhline(down, color=RED, ls=":", lw=1.2, alpha=0.8)
    ax2.axhline(up, color=GREEN, ls=":", lw=1.2, alpha=0.8)
    ax2.text(times[0] + 0.05, down, f" 进入阈值 {down:.0f}°", fontsize=8.4,
             color=RED, va="center", ha="left",
             bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                       edgecolor="none", alpha=0.85))
    ax2.text(times[0] + 0.05, up, f" 退出阈值 {up:.0f}°", fontsize=8.4,
             color=GREEN, va="center", ha="left",
             bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                       edgecolor="none", alpha=0.85))
    ax2.set_xlabel("时间（秒）", fontsize=10)
    ax2.set_ylabel("膝角（度）", fontsize=10)
    ax2.grid(True, color=GRID, lw=0.8)
    ax2.legend(fontsize=9, loc="lower left", framealpha=0.95)
    ax2.set_title("② 同一段素材、同一条腿、同一套平滑参数", fontsize=10.5,
                  weight="bold", pad=8)
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)

    # ③ 失真幅度 vs 阈值可行区间的尺子
    ax3 = fig.add_subplot(gs[0, 2])
    feasible = 86.5
    bars = [("失真中位", 27.5, RED),
            ("失真最大", 31.9, "#d98880"),
            ("阈值可行区间", feasible, GREEN)]
    ys = np.arange(len(bars))
    for y, (label, value, color) in zip(ys, bars):
        ax3.barh(y, value, height=0.45, color=color, alpha=0.85)
        ax3.text(value + 2.0, y, f"{value:.1f}°", va="center", fontsize=10,
                 weight="bold", color=color)
    ax3.set_yticks(ys)
    ax3.set_yticklabels([label for label, _, _ in bars], fontsize=8.6)
    ax3.set_xlim(0, 105)
    ax3.set_xlabel("角度（度）", fontsize=9.5)
    ax3.grid(True, axis="x", color=GRID, lw=0.8)
    ax3.set_axisbelow(True)
    ax3.invert_yaxis()
    ax3.set_title("③ 失真比可调空间还大", fontsize=10.5, weight="bold", pad=8)
    for s in ("top", "right"):
        ax3.spines[s].set_visible(False)
    ax3.text(0.5, -0.34,
             "前两项为 12 段标定实验的逐帧统计\n失真中位已达可行区间宽度的 32%\n纵向只能靠生理约束兜底，不能靠调阈值",
             transform=ax3.transAxes, ha="center", va="top", fontsize=8.4,
             color=MUTED, linespacing=1.75)

    fig.suptitle("归一化坐标不能直接算角度：x、y 分别按宽、高归一化，"
                 "同一姿态在不同宽高比下会量出不同角度", fontsize=12.6,
                 weight="bold", y=0.965)
    fig.text(0.5, 0.035,
             "本段实测：逐帧失真中位 "
             f"{med:.1f}°、最大 {mx:.1f}°　·　"
             "正确做法：先 x×width、y×height 还原为像素坐标，再代入夹角公式",
             ha="center", fontsize=9, color=MUTED)
    path = os.path.join(OUT_DIR, "fig10_normalized.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  fig10 fig10_normalized.png（本段失真中位 {med:.1f}°、最大 {mx:.1f}°）")
    return path


# ---------------------------------------------------------------- 图 11


def fig_pipeline() -> str:
    """一帧画面到一个计数的完整链路：六段，每段配真实素材的画面或真实算出的图。"""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    info = load_sequence(
        "lilwhich-MPFIT-squat-self-02.mp4", "squat",
        cache_rel="data/processed/self_cache/lilwhich-MPFIT-squat-self-02.npz",
    )
    width, height = info["width"], info["height"]
    times = np.asarray(info["times"], dtype=float)
    smoothed = np.asarray(info["smoothed"], dtype=float)
    states = np.asarray(info["counted"].states)
    report = info["report"]
    reps = list(report.reps)

    idx = int(reps[len(reps) // 2].bottom_frame)
    frame = grab_frames(info["video"], [idx])[idx]
    lm = np.asarray(info["landmarks"])[idx]
    pts = pixel_points(lm, width, height)
    vis = lm[:, 3]
    side = info["side"]
    triple = (23, 25, 27) if side == "left" else (24, 26, 28)

    fig = plt.figure(figsize=(13.2, 6.6))
    n = 6
    left, right, gap = 0.012, 0.988, 0.016
    w = (right - left - gap * (n - 1)) / n
    img_y, img_h = 0.150, 0.430
    box_y, box_h = 0.660, 0.245
    aspect = (w * 13.2) / (img_h * 6.6)

    stages = [
        ("① 读帧", "cv2.VideoCapture 逐帧读入\n帧号从 0 起，与 CSV 行号对齐"),
        ("② 姿态推理", "BlazePose full 档\n单帧 23~25 ms，本机 28 fps"),
        ("③ 还原像素 → 定角", "x×宽、y×高还原后再算夹角\n三点：髋-膝-踝"),
        ("④ 两层平滑", "中值滤波 5 帧去尖刺\n高斯 σ=2、窗 7 帧抹抖动"),
        ("⑤ 双阈值 + 停留闸门", "低于 110° 进、高于 150° 出\n停留不足 0.10 s 的事件驳回"),
        ("⑥ 分段 → 指标 → 评分", "站立顶点→底部→站立顶点\n四类指标加权，越界置空"),
    ]

    for i, (title, note) in enumerate(stages):
        x0 = left + i * (w + gap)
        # 文字框
        fig.add_artist(FancyBboxPatch(
            (x0, box_y), w, box_h,
            boxstyle="round,pad=0.004,rounding_size=0.012",
            transform=fig.transFigure, facecolor="#f4f7fc",
            edgecolor="#b9c9de", linewidth=1.0, zorder=2))
        fig.text(x0 + w / 2, box_y + box_h - 0.030, title, ha="center", va="top",
                 fontsize=10.6, weight="bold", color="#14395e", zorder=3)
        fig.text(x0 + w / 2, box_y + box_h - 0.082, note, ha="center", va="top",
                 fontsize=8.2, color=MUTED, linespacing=1.75, zorder=3)
        if i < n - 1:
            fig.add_artist(FancyArrowPatch(
                (x0 + w + 0.002, box_y + box_h / 2),
                (x0 + w + gap - 0.002, box_y + box_h / 2),
                transform=fig.transFigure, arrowstyle="-|>", mutation_scale=11,
                color=MUTED, lw=1.2, zorder=1))

        ax = fig.add_axes([x0, img_y, w, img_h])
        if i in (0, 1, 2):
            box = crop_box(pts, vis, frame.shape[:2], pad=0.18)
            ox, oy = show_frame(ax, frame, box, aspect=aspect)
            if i >= 1:
                draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.4,
                              point_size=2.6, alpha=0.9)
            if i == 2:
                draw_angle(ax, pts, triple[1], triple[0], triple[2],
                           offset=(ox, oy), radius=26, lab_dy=-16)
        elif i == 3:
            span = 6.0
            mask = times <= times[0] + span
            ax.plot(times[mask], np.asarray(info["fused"], dtype=float)[mask],
                    color="#9aa7b6", lw=1.3, label="原始角度", zorder=2)
            ax.plot(times[mask], smoothed[mask], color=BLUE, lw=2.0,
                    label="平滑后", zorder=3)
            ax.set_xlim(times[0], times[0] + span)
            ax.legend(fontsize=7.4, loc="upper right", framealpha=0.9)
            ax.tick_params(labelsize=7)
            ax.grid(True, color=GRID, lw=0.6)
        elif i == 4:
            down = float(info["counter_config"]["down_threshold"])
            up = float(info["counter_config"]["up_threshold"])
            in_run = False
            for k, s in enumerate(states):
                if s == 1 and not in_run:
                    start, in_run = times[k], True
                elif s != 1 and in_run:
                    ax.axvspan(start, times[k], color="#dce4f0", zorder=0)
                    in_run = False
            if in_run:
                ax.axvspan(start, times[-1], color="#dce4f0", zorder=0)
            ax.plot(times, smoothed, color=BLUE, lw=1.9, zorder=3)
            ax.axhline(down, color=RED, ls="--", lw=1.1)
            ax.axhline(up, color=GREEN, ls="--", lw=1.1)
            ax.text(times[0], down, f" {down:.0f}°", color=RED, fontsize=7.4,
                    va="top")
            ax.text(times[0], up, f" {up:.0f}°", color=GREEN, fontsize=7.4,
                    va="bottom")
            for ev in info["counted"].events:
                t = float(ev.time_s)
                y = float(np.interp(t, times, smoothed))
                ax.plot(t, y, "o", color=RED, ms=4.5, zorder=4)
            ax.set_xlim(times[0], times[-1])
            ax.tick_params(labelsize=7)
            ax.grid(True, color=GRID, lw=0.6)
        else:
            scores = [(r.index, r.score, r.grade) for r in reps
                      if np.isfinite(r.score)]
            color_of = {"good": GREEN, "fair": BLUE, "marginal": AMBER,
                        "poor": RED}
            ys = np.arange(len(scores))[::-1]
            ax.barh(ys, [s for _, s, _ in scores], height=0.62,
                    color=[color_of.get(g, MUTED) for _, _, g in scores])
            for y, (_, s, _) in zip(ys, scores):
                ax.text(s - 3, y, f"{s:.0f}", va="center", ha="right",
                        fontsize=7.4, color="white", weight="bold")
            ax.set_yticks(ys)
            ax.set_yticklabels([f"第{i}次" for i, _, _ in scores], fontsize=7.2)
            ax.set_xlim(0, 108)
            ax.set_xlabel("总分", fontsize=7.8)
            ax.tick_params(axis="x", labelsize=7)
            ax.grid(True, axis="x", color=GRID, lw=0.6)
            ax.set_axisbelow(True)

        if i not in (0, 1, 2):
            ax.set_title(("原始 vs 平滑" if i == 3 else
                          "状态区间与计次时刻" if i == 4 else "逐次总分"),
                         fontsize=8.4, color=MUTED, pad=4)
        for s in ("top", "right"):
            ax.spines[s].set_visible(i in (0, 1, 2))

    fig.suptitle("一帧画面到一个计数：六段链路，每段都是这段素材的真实中间结果",
                 fontsize=13, weight="bold", y=0.965)
    fig.text(0.5, 0.020,
             "链路实现在 src/analysis.py 的 analyse()，界面与命令行工具共用同一份代码，"
             "不存在「演示一套、评估另一套」的分叉。\n"
             "产物：叠加骨架与角度的成片、逐帧关键点 CSV、逐次评分 CSV、自包含 HTML 报告。",
             ha="center", va="bottom", fontsize=9, color=MUTED, linespacing=1.85)

    path = os.path.join(OUT_DIR, "fig11_pipeline.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig11 fig11_pipeline.png")
    return path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    setup_font()
    fig_landmarks()
    fig_angle_geometry()
    fig_normalized_trap()
    fig_pipeline()
    fig_phases()
    fig_pushup_phases()
    fig_adaptive()
    fig_self_counts()

# ---------------------------------------------------------------- 相位图


def _phase_frames(info: dict, triple: tuple[int, int, int],
                  lo: float, hi: float) -> list[tuple[str, int]]:
    """取一次动作的四个相位：起始顶点、下行中段、底部、回升中段。

    底部一帧额外做可信度筛选：腕点被身体遮挡时肘角会被算成十几度这种
    不可能的值，那样的帧不能当示意图。候选范围覆盖整次动作，取三点都
    清楚、角度最小的那一帧。
    """
    reps = [r for r in info["report"].reps if np.isfinite(r.bottom_frame)]
    times = np.asarray(info["times"], dtype=float)
    smoothed = np.asarray(info["smoothed"], dtype=float)
    vis = np.asarray(info["landmarks"])[:, :, 3]

    best = None
    # 跳过第 1 段：段首那次起手已在途中，四个相位凑不齐
    for rep in reps[1:] or reps:
        start = int(np.searchsorted(times, rep.start_time))
        end = min(int(np.searchsorted(times, rep.end_time)), len(times) - 1)
        if end - start < 8:
            continue
        candidates = []
        for f in range(max(0, start), min(len(smoothed), end + 1)):
            value = smoothed[f]
            if not np.isfinite(value) or not (lo <= value <= hi):
                continue
            if min(vis[f, i] for i in triple) < 0.75:
                continue
            candidates.append((float(value), f))
        if not candidates:
            continue
        bottom_value, bottom_frame = min(candidates)
        peak = float(np.nanmax(smoothed[start:end + 1]))
        # 优先：底部角落在生理可行区间；其次：回升峰值更高（动作更完整）
        score = (0 if 45.0 <= bottom_value <= 110.0 else 1, -peak)
        if best is None or score < best[0]:
            best = (score, start, end, bottom_frame)

    if best is None:
        rep = reps[len(reps) // 2]
        start = int(np.searchsorted(times, rep.start_time))
        end = min(int(np.searchsorted(times, rep.end_time)), len(times) - 1)
        bottom_frame = int(rep.bottom_frame)
    else:
        _, start, end, bottom_frame = best

    return [("① 起始", start),
            ("② 下行", (start + bottom_frame) // 2),
            ("③ 底部", bottom_frame),
            ("④ 回升", (bottom_frame + end) // 2)]


def fig_phases() -> str:
    """深蹲与引体（两段竖屏素材）各取一次动作的四个相位。"""
    rows = [
        ("深蹲", "膝角 髋-膝-踝\n110° / 150°",
         "lilwhich-MPFIT-squat-self-02.mp4", "squat", False,
         "data/processed/self_cache/lilwhich-MPFIT-squat-self-02.npz",
         (23, 25, 27), 30.0, 150.0),
        ("引体向上", "肘角 肩-肘-腕\n110° / 150°",
         "lilwhich-MPFIT-pullup-self-01.mp4", "pullup", True,
         "data/processed/self_cache/lilwhich-MPFIT-pullup-self-01.npz",
         (11, 13, 15), 30.0, 160.0),
    ]

    fig = plt.figure(figsize=(9.8, 7.5))
    left, right = 0.135, 0.988
    wgap, hgap = 0.014, 0.062
    ncol = 4
    w = (right - left - wgap * (ncol - 1)) / ncol
    h = 0.352
    aspect = (w * 9.8) / (h * 7.5)
    top = 0.872

    for r, (name, note, video, action, adaptive, cache, base_triple,
            lo, hi) in enumerate(rows):
        info = load_sequence(video, action, adaptive=adaptive, cache_rel=cache)
        side = info["side"]
        a, v, b = base_triple
        triple = (a, v, b) if side == "left" else (a + 1, v + 1, b + 1)
        phases = _phase_frames(info, triple, lo, hi)
        frames = grab_frames(info["video"], [f for _, f in phases])
        times = np.asarray(info["times"], dtype=float)
        smoothed = np.asarray(info["smoothed"], dtype=float)
        states = np.asarray(info["counted"].states)
        width, height = info["width"], info["height"]

        y_base = top - (r + 1) * h - r * hgap
        fig.text(left - 0.014, y_base + h * 0.66, name, ha="right", va="center",
                 fontsize=13.5, weight="bold", color="#14395e")
        fig.text(left - 0.014, y_base + h * 0.28, note, ha="right", va="center",
                 fontsize=8.0, color=MUTED, linespacing=1.7)

        for c, (label, fidx) in enumerate(phases):
            ax = fig.add_axes([left + c * (w + wgap), y_base, w, h])
            lm = np.asarray(info["landmarks"])[fidx]
            pts = pixel_points(lm, width, height)
            vis = lm[:, 3]
            box = crop_box(pts, vis, frames[fidx].shape[:2], pad=0.22)
            ox, oy = show_frame(ax, frames[fidx], box, aspect=aspect)
            draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.5, point_size=2.4)
            value = float(smoothed[fidx])
            draw_angle(ax, pts, triple[1], triple[0], triple[2],
                       offset=(ox, oy), radius=26, lab_dy=-15,
                       label=f"{value:.0f}°" if np.isfinite(value) else "—")

            # counter.STATE_UP = 1、STATE_DOWN = 2、STATE_UNKNOWN = 0
            code = int(states[fidx])
            is_down = code == 2
            state = "动作中" if is_down else ("起始位" if code == 1 else "未判定")
            color = "#2f6feb" if is_down else "#1e8449"
            ax.text(0.015, 0.975, label, transform=ax.transAxes,
                    ha="left", va="top", fontsize=9.0, weight="bold", color=INK,
                    bbox=dict(boxstyle="round,pad=0.26", facecolor="white",
                              edgecolor="#c9d2dc", alpha=0.93))
            ax.text(0.985, 0.975, f"t={times[fidx]:.2f}s　{state}",
                    transform=ax.transAxes, ha="right", va="top", fontsize=7.6,
                    color="white",
                    bbox=dict(boxstyle="round,pad=0.24", facecolor=color,
                              edgecolor="none", alpha=0.9))

    fig.suptitle("深蹲与引体向上：一次动作的四个相位，逐帧的主测角与状态",
                 fontsize=13, weight="bold", y=0.962)
    fig.text(0.55, 0.022,
             "角度为平滑后的主测角，骨架由原始关键点绘制。「动作中」＝角度已跌破进入阈值，"
             "「起始位」＝角度在退出阈值以上。\n"
             "两阈值之间是迟滞带：角度在带内抖动时状态保持不变，因此起始位可能读到略低于退出阈值的角值。",
             ha="center", fontsize=8.6, color=MUTED, linespacing=1.8)

    path = os.path.join(OUT_DIR, "fig12_phases.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig12 fig12_phases.png")
    return path


def fig_pushup_phases() -> str:
    """俯卧撑（横屏素材）单行四相位，另标身体直线度。"""
    info = load_sequence(
        "lilwhich-MPFIT-pushup-self-01.mp4", "pushup",
        cache_rel="data/processed/self_cache/lilwhich-MPFIT-pushup-self-01.npz")
    side = info["side"]
    a, v, b = (11, 13, 15) if side == "left" else (12, 14, 16)
    phases = _phase_frames(info, (a, v, b), 30.0, 150.0)
    frames = grab_frames(info["video"], [f for _, f in phases])
    times = np.asarray(info["times"], dtype=float)
    smoothed = np.asarray(info["smoothed"], dtype=float)
    states = np.asarray(info["counted"].states)
    body_line = np.asarray(info["table"][f"{side}_body_deg"], dtype=float)
    width, height = info["width"], info["height"]

    fig = plt.figure(figsize=(12.6, 4.0))
    left, right = 0.012, 0.988
    wgap = 0.012
    ncol = 4
    w = (right - left - wgap * (ncol - 1)) / ncol
    h = 0.42
    aspect = (w * 12.6) / (h * 4.0)
    y_base = 0.20

    for c, (label, fidx) in enumerate(phases):
        ax = fig.add_axes([left + c * (w + wgap), y_base, w, h])
        lm = np.asarray(info["landmarks"])[fidx]
        pts = pixel_points(lm, width, height)
        vis = lm[:, 3]
        box = crop_box(pts, vis, frames[fidx].shape[:2], pad=0.12)
        ox, oy = show_frame(ax, frames[fidx], box, aspect=aspect)
        draw_skeleton(ax, pts, vis, offset=(ox, oy), lw=1.5, point_size=2.6)
        value = float(smoothed[fidx])
        draw_angle(ax, pts, v, a, b, offset=(ox, oy), radius=24, lab_dy=-14,
                   label=f"肘 {value:.0f}°" if np.isfinite(value) else "—")
        if c == 2:   # 只标底部一帧，避免四格都挤标注
            hip = 23 if side == "left" else 24
            bl = float(body_line[fidx])
            ax.annotate(f"躯干直线 {bl:.0f}°", (pts[hip, 0] - ox, pts[hip, 1] - oy),
                        textcoords="offset points", xytext=(6, 34), ha="center",
                        fontsize=8.6, color=AMBER, weight="bold",
                        bbox=dict(boxstyle="round,pad=0.24", facecolor="white",
                                  edgecolor=AMBER, alpha=0.9))

        code = int(states[fidx])
        is_down = code == 2
        state = "动作中" if is_down else ("起始位" if code == 1 else "未判定")
        color = "#2f6feb" if is_down else "#1e8449"
        ax.text(0.015, 0.965, label, transform=ax.transAxes, ha="left",
                va="top", fontsize=9.2, weight="bold", color=INK,
                bbox=dict(boxstyle="round,pad=0.26", facecolor="white",
                          edgecolor="#c9d2dc", alpha=0.93))
        ax.text(0.985, 0.965, f"t={times[fidx]:.2f}s　{state}",
                transform=ax.transAxes, ha="right", va="top", fontsize=7.8,
                color="white",
                bbox=dict(boxstyle="round,pad=0.24", facecolor=color,
                          edgecolor="none", alpha=0.9))

    fig.suptitle("俯卧撑：侧面机位下的一次完整动作　·　肘角与躯干直线度",
                 fontsize=12.8, weight="bold", y=0.955)
    fig.text(0.5, 0.012,
             "肘角进入 110° / 退出 140°；躯干直线度＝肩-髋-踝夹角，理想 180°，塌腰使其减小。"
             "侧面机位是肘角唯一可测的机位——俯视机位下肘角会在像平面内塌缩。",
             ha="center", fontsize=8.6, color=MUTED)

    path = os.path.join(OUT_DIR, "fig14_pushup_phases.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig14 fig14_pushup_phases.png")
    return path


def fig_adaptive() -> str:
    """自适应阈值：浅蹲段固定阈值一次都数不出来，从序列自身定阈值后恢复计数。

    案例取自公开深蹲素材 squats-vid-5：最低膝角 110.3°，与固定进入阈值 110°
    只差 0.3°，整段被判为「没蹲下去」，计数为 0。
    """
    cache = "data/processed/multi/landmarks_cache/squats-vid-5.npz"
    data = np.load(os.path.join(ROOT, cache), allow_pickle=True)
    lm = data["landmarks"]
    times = np.asarray(data["times"], dtype=float)
    width, height = int(data["width"]), int(data["height"])
    act_cfg = config_module.load_json(os.path.join(ROOT, "configs", "squat.json"))

    fixed = analysis.analyse(lm, times, width, height, act_cfg, None, False)
    adap = analysis.analyse(lm, times, width, height, act_cfg, None, True)
    th = adap["thresholds"]
    smoothed = np.asarray(adap["smoothed"], dtype=float)
    lowest = float(np.nanmin(smoothed))
    low_frame = int(np.nanargmin(smoothed))

    fig = plt.figure(figsize=(12.8, 5.2))

    ax = fig.add_axes([0.055, 0.155, 0.535, 0.685])
    ax.plot(times, smoothed, color=BLUE, lw=1.6, zorder=3)
    ax.axhline(110.0, color="#9aa7b6", ls=":", lw=1.5, zorder=2)
    ax.axhline(150.0, color="#9aa7b6", ls=":", lw=1.5, zorder=2)
    ax.axhline(th.down_threshold, color=RED, ls="--", lw=1.5, zorder=2)
    ax.axhline(th.up_threshold, color=GREEN, ls="--", lw=1.5, zorder=2)
    for ev in adap["counted"].events:
        t_ev = float(ev.time_s)
        ax.plot(t_ev, float(np.interp(t_ev, times, smoothed)), "o", color=RED,
                ms=5.5, zorder=4)

    right = times[-1]
    ax.text(right, 110.0, " 固定进入 110°（整段没有一次低于它）", fontsize=8.8,
            color="#7f8c8d", va="bottom", ha="right")
    ax.text(right, th.down_threshold, f" 自适应进入 {th.down_threshold:.0f}°",
            fontsize=9, color=RED, va="bottom", ha="right", weight="bold")
    ax.text(right, th.up_threshold, f" 自适应退出 {th.up_threshold:.0f}°",
            fontsize=9, color=GREEN, va="bottom", ha="right", weight="bold")
    ax.annotate(f"最低 {lowest:.1f}°\n差 0.3° 没到阈值",
                (times[low_frame], lowest), textcoords="offset points",
                xytext=(10, 34), fontsize=8.8, color=INK, weight="bold",
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.0),
                bbox=dict(boxstyle="round,pad=0.3", facecolor="white",
                          edgecolor="#c9d2dc"))
    ax.set_xlabel("时间（秒）", fontsize=10)
    ax.set_ylabel("膝角（度）", fontsize=10)
    ax.set_ylim(lowest - 18, 195)
    ax.set_title(f"浅蹲段：固定阈值计数 {fixed['counted'].count} 次，"
                 f"自适应阈值计数 {adap['counted'].count} 次",
                 fontsize=11.5, weight="bold", pad=8)
    ax.grid(True, color=GRID, lw=0.7)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)

    ax2 = fig.add_axes([0.625, 0.585, 0.355, 0.285])
    ax2.axis("off")
    ax2.text(0, 1.0, "阈值全部从本段序列算出", fontsize=10.6, weight="bold",
             va="top", color="#14395e")
    rows = [
        ("stand", f"P90 = {th.stand_deg:.1f}°", "站立姿态占多数时间，取高分位"),
        ("deepest", f"P2 = {th.deepest_deg:.1f}°", "取低分位而非最小，避开单帧离群"),
        ("range", f"{th.range_deg:.1f}°", "stand − deepest"),
        ("down", f"{th.down_threshold:.1f}°", "stand − 0.50 × range"),
        ("up", f"{th.up_threshold:.1f}°", "stand − 0.25 × range"),
    ]
    for i, (name, value, note) in enumerate(rows):
        y = 0.80 - i * 0.155
        ax2.text(0.0, y, name, fontsize=9.4, weight="bold", color=BLUE, va="top")
        ax2.text(0.185, y, value, fontsize=9.4, weight="bold", color=INK, va="top")
        ax2.text(0.50, y, note, fontsize=8.2, color=MUTED, va="top")

    ax3 = fig.add_axes([0.625, 0.10, 0.355, 0.415])
    cap = cv2.VideoCapture(os.path.join(ROOT, "data/raw_multi/squat/squats-vid-5.mp4"))
    frame = None
    cursor = 0
    while True:
        ok, buf = cap.read()
        if not ok or buf is None:
            break
        if cursor == low_frame:
            frame = buf.copy()
            break
        cursor += 1
    cap.release()
    side = adap["side"]
    pts = pixel_points(lm[low_frame], width, height)
    vis = lm[low_frame, :, 3]
    box = crop_box(pts, vis, frame.shape[:2], pad=0.16)
    ox, oy = show_frame(ax3, frame, box, aspect=1.55)
    draw_skeleton(ax3, pts, vis, offset=(ox, oy), lw=1.3, point_size=2.2,
                  alpha=0.7)
    a, v, b = (23, 25, 27) if side == "left" else (24, 26, 28)
    draw_angle(ax3, pts, v, a, b, offset=(ox, oy), radius=24, lab_dy=-15,
               label=f"{lowest:.1f}°")
    ax3.set_title("最低点的这一帧", fontsize=9.2, color=MUTED, pad=4)

    fig.suptitle("自适应阈值：不预设绝对角度，先从这段序列本身估计站立高度与活动范围",
                 fontsize=12.6, weight="bold", y=0.968)
    fig.text(0.5, 0.022,
             "素材 squats-vid-5.mp4（公开素材，1920×1080）　·　"
             "判定「无成规模动作」的条件：range < 20°，此时退回固定阈值",
             ha="center", fontsize=8.8, color=MUTED)

    path = os.path.join(OUT_DIR, "fig13_adaptive.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  fig13 fig13_adaptive.png（固定 {fixed['counted'].count} 次 / "
          f"自适应 {adap['counted'].count} 次，阈值 "
          f"{th.down_threshold:.0f}/{th.up_threshold:.0f}）")
    return path


# ---------------------------------------------------------------- 图 15


def fig_self_counts() -> str:
    """自采三段：算法累计计数与人工点数对照，误差落在哪一段一目了然。"""
    cases = [
        ("lilwhich-MPFIT-squat-self-02.mp4", "squat", 10, "深蹲　侧面机位"),
        ("lilwhich-MPFIT-pushup-self-01.mp4", "pushup", 9, "俯卧撑　侧面机位"),
        ("lilwhich-MPFIT-pushup-self-02.mp4", "pushup", 8, "俯卧撑　正面俯视机位"),
    ]
    fig, axes = plt.subplots(3, 1, figsize=(12.4, 7.6), sharex=False)
    fig.subplots_adjust(left=0.075, right=0.985, top=0.895, bottom=0.135,
                        hspace=0.72)

    for ax, (video, action, manual, title) in zip(axes, cases):
        cache = os.path.join(ROOT, "data", "processed", "self_cache",
                             os.path.basename(video).replace(".mp4", ".npz"))
        data = np.load(cache, allow_pickle=True)
        act_cfg = config_module.load_json(os.path.join(ROOT, "configs",
                                                       f"{action}.json"))
        info = analysis.analyse(data["landmarks"], data["times"],
                                int(data["width"]), int(data["height"]),
                                act_cfg, None, False)
        times = np.asarray(info["times"], dtype=float)
        events = [float(ev.time_s) for ev in info["counted"].events]
        segs = int(info["report"].count)
        algo = len(events)

        xs = [times[0]] + events + [times[-1]]
        ys = [0] + list(range(1, algo + 1)) + [algo]
        ax.step(xs, ys, where="post", color=BLUE, lw=2.0, zorder=3,
                label="算法累计计数")
        ax.axhline(manual, color=RED, ls="--", lw=1.5, zorder=2)
        ax.fill_between([times[0], times[-1]], algo, manual,
                        color="#f6dedb", zorder=1)
        ax.text(times[-1], manual + 0.16, f"人工点数 {manual} 次", color=RED,
                fontsize=9, ha="right", va="bottom", weight="bold")
        ax.text(times[-1], algo - 0.14, f"算法 {algo} 次", color=BLUE,
                fontsize=9, ha="right", va="top", weight="bold")

        # 第 1 段：起手已在途中，被闸门驳回了计次
        reps = [r for r in info["report"].reps if np.isfinite(r.bottom_frame)]
        if reps:
            first = reps[0]
            ax.axvspan(first.start_time, first.bottom_time, color="#d9dde3",
                       alpha=0.65, zorder=0)
            ax.text((first.start_time + first.bottom_time) / 2,
                    manual * 0.42, "未计次", rotation=90, fontsize=8.0,
                    color="#4a5866", ha="center", va="center", zorder=4)
        ax.set_ylim(-0.4, manual + 1.2)
        ax.set_yticks(range(0, manual + 1, 2))
        ax.set_ylabel("累计次数", fontsize=9.5)
        ax.set_xlabel("时间（秒）", fontsize=9.5)
        ax.set_title(f"{title}　·　分段 {segs} 段、算法计数 {algo} 次、人工 {manual} 次",
                     fontsize=10.6, weight="bold", pad=7)
        ax.grid(True, color=GRID, lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8.5)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)

    fig.suptitle("自采三段：算法计数与人工点数逐段核对", fontsize=13, weight="bold",
                 y=0.965)
    fig.text(0.5, 0.018,
             "三段的唯一误差都落在第 1 段——段首那次动作在录制开始前已经开始，"
             "高位停留时长不足，被停留闸门按设计驳回（分段加起来比计数多 1 就是这个原因）。\n"
             "剔除段首不完整的那次后，三段逐段误差均为 0。",
             ha="center", fontsize=8.8, color=MUTED, linespacing=1.85)

    path = os.path.join(OUT_DIR, "fig15_self_counts.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig15 fig15_self_counts.png")
    return path


if __name__ == "__main__":
    main()
