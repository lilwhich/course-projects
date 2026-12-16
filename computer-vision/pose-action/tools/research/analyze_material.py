"""素材质量分析（临时脚本，非正式模块）。

用途：从阶段二导出的关键点 CSV 计算膝角曲线，判断公开素材里是否含有
足够清晰、可重复的深蹲周期——即素材能否作为计数实验的测试集。

技术要点（必须遵守，特征提取模块同理）：
    mediapipe 的 x、y 分别按图像宽、高归一化，同一条腿在竖屏与横屏素材里
    的归一化坐标尺度不同。直接拿归一化坐标算夹角，角度会随画面宽高比失真。
    正确做法是先还原为像素坐标（乘宽、乘高）或乘宽高比变为等比例坐标，
    再计算夹角。

用法：
    .venv\\Scripts\\python.exe tools\\research\\analyze_material.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import landmarks_io  # noqa: E402
import skeleton  # noqa: E402

VISIBILITY_MIN = 0.5


def angle_deg(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """三点夹角，b 为顶点。入参 (N,2)，返回 (N,) 角度（度）。"""
    u = a - b
    v = c - b
    nu = np.linalg.norm(u, axis=1)
    nv = np.linalg.norm(v, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = np.sum(u * v, axis=1) / (nu * nv)
    cosine = np.clip(cosine, -1.0, 1.0)
    return np.degrees(np.arccos(cosine))


def knee_angle_series(landmarks: np.ndarray, width: int, height: int, side: str) -> np.ndarray:
    """单侧膝角序列。landmarks (N,33,4) 归一化坐标 → 先还原像素再算角。"""
    if side == "left":
        hip, knee, ankle = skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE
    else:
        hip, knee, ankle = skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE, skeleton.RIGHT_ANKLE

    pts = landmarks[:, :, :2].astype(np.float64)
    pts[:, :, 0] *= width
    pts[:, :, 1] *= height

    visibility = landmarks[:, :, 3]
    valid = (
        (visibility[:, hip] > VISIBILITY_MIN)
        & (visibility[:, knee] > VISIBILITY_MIN)
        & (visibility[:, ankle] > VISIBILITY_MIN)
        & np.isfinite(pts[:, hip, 0])
        & np.isfinite(pts[:, knee, 0])
        & np.isfinite(pts[:, ankle, 0])
    )

    angles = angle_deg(pts[:, hip], pts[:, knee], pts[:, ankle])
    angles[~valid] = np.nan
    return angles


def median_filter_1d(values: np.ndarray, window: int = 5) -> np.ndarray:
    """滑窗中值，窗口内全为 NaN 时输出 NaN。"""
    if window < 3 or window % 2 == 0:
        raise ValueError("窗口须为不小于 3 的奇数")
    half = window // 2
    out = np.full_like(values, np.nan, dtype=np.float64)
    for i in range(values.size):
        lo, hi = max(0, i - half), min(values.size, i + half + 1)
        chunk = values[lo:hi]
        if np.all(np.isnan(chunk)):
            continue
        out[i] = np.nanmedian(chunk)
    return out


def count_cycles(angle: np.ndarray, low: float = 110.0, high: float = 150.0) -> tuple[int, list[int]]:
    """以双阈值迟滞统计「下蹲到底」次数。

    状态机雏形：角度高于 high 置为 up，低于 low 置为 down；
    仅在 up → down 的翻转时计数一次。进入与退出用不同阈值，
    避免角度在单一阈值附近抖动造成误计。
    """
    state = "unknown"
    count = 0
    bottoms: list[int] = []
    for i, value in enumerate(angle):
        if np.isnan(value):
            continue
        if value > high:
            state = "up"
        elif value < low and state == "up":
            state = "down"
            count += 1
            bottoms.append(i)
    return count, bottoms


def main() -> int:
    cases = [
        ("squat_sample", 1080, 1920),
        ("pushup_sample", 1280, 720),
        ("pullup_sample", 1080, 1920),
    ]
    csv_dir = os.path.join(ROOT, "data", "processed")
    out_dir = os.path.join(csv_dir, "preview")
    os.makedirs(out_dir, exist_ok=True)

    print("素材膝角分析（双阈值 110°/150° 迟滞计数）")
    print("-" * 66)
    for stem, width, height in cases:
        path = os.path.join(csv_dir, f"{stem}_landmarks.csv")
        if not os.path.isfile(path):
            print(f"{stem:<20} 缺少 CSV，跳过")
            continue
        frames, times, landmarks = landmarks_io.read_landmarks_csv(path)
        left = knee_angle_series(landmarks, width, height, "left")
        right = knee_angle_series(landmarks, width, height, "right")
        # 选有效帧更多的一侧作为主测腿
        main_side, series = ("left", left) if np.isfinite(left).sum() >= np.isfinite(right).sum() else ("right", right)
        smoothed = median_filter_1d(series, 5)
        valid = smoothed[np.isfinite(smoothed)]
        cycles, bottoms = count_cycles(smoothed)
        print(
            f"{stem:<20} {frames.size:>4}帧 主测腿={main_side:<5} "
            f"膝角 {valid.min():5.1f}° ~ {valid.max():5.1f}°  "
            f"有效 {np.isfinite(series).sum()}/{frames.size}  "
            f"下蹲计数={cycles}"
        )
        if bottoms:
            print(f"{'':<20} 谷值帧号 {bottoms}")

        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt

            fig, ax = plt.subplots(figsize=(11, 4.2), dpi=130)
            ax.plot(times, series, color="#9aa0a6", linewidth=1.2, label=f"raw ({main_side} knee)")
            ax.plot(times, smoothed, color="#0b8043", linewidth=2.0, label="median filter w=5")
            ax.axhline(150, color="#d93025", linestyle="--", linewidth=1.0, label="up threshold 150 deg")
            ax.axhline(110, color="#1a73e8", linestyle="--", linewidth=1.0, label="down threshold 110 deg")
            if bottoms:
                ax.scatter(times[bottoms], smoothed[bottoms], color="#d93025", zorder=5,
                           label=f"detected bottom x{len(bottoms)}")
            ax.set_xlabel("time (s)")
            ax.set_ylabel("knee angle (deg)")
            ax.set_title(f"{stem}  knee angle over time")
            ax.set_ylim(40, 190)
            ax.grid(alpha=0.25)
            ax.legend(fontsize=8, loc="lower right")
            fig.tight_layout()
            out_png = os.path.join(out_dir, f"{stem}_knee_angle.png")
            fig.savefig(out_png)
            plt.close(fig)
            print(f"{'':<20} 曲线图 {out_png}")
        except Exception as exc:  # noqa: BLE001
            print(f"{'':<20} 绘图失败：{exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
