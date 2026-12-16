"""阈值敏感性分析（实验脚本）。

固定退出阈值，扫描进入阈值 down_threshold，观察三个动作各自的计数变化。
预期：深蹲计数在相当宽的区间内保持稳定，非深蹲动作则在阈值抬高后出现误报。
扫描结果用于确定进入阈值的合理区间，并作为报告「参数敏感性」一节的数据。

用法：
    .venv\\Scripts\\python.exe tools\\research\\threshold_sweep.py
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import landmarks_io  # noqa: E402
import smoothing as smoothing_module  # noqa: E402

CASES = [
    ("squat_sample", 5),
    ("pushup_sample", 0),
    ("pullup_sample", 0),
]
SWEEP = list(range(80, 146, 5))


def probe_size(path: str) -> tuple[int, int]:
    cap = cv2.VideoCapture(path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return width, height


def load_primary_angle(stem: str, visibility_min: float = 0.5) -> np.ndarray:
    csv_path = os.path.join(ROOT, "data", "processed", f"{stem}_landmarks.csv")
    frames, times, landmarks = landmarks_io.read_landmarks_csv(csv_path)
    width, height = probe_size(os.path.join(ROOT, "data", "raw", f"{stem}.mp4"))
    table = features_module.extract_features(landmarks, width, height, visibility_min)
    side = features_module.pick_primary_side(table, "knee")
    left, right = table["left_knee_deg"], table["right_knee_deg"]
    fused = features_module.fuse_sides(left, right) if side == "left" else features_module.fuse_sides(right, left)
    return smoothing_module.smooth_series(fused, 5, 7, 2.0, None)


def main() -> int:
    series = {stem: load_primary_angle(stem) for stem, _ in CASES}

    print("进入阈值扫描（退出阈值固定 150°，口径 count_on=bottom）")
    print("-" * 62)
    header = f"{'down阈值':>10}" + "".join(f"{stem.split('_')[0]:>12}" for stem, _ in CASES)
    print(header + f"{'误报':>8}")
    print("-" * 62)
    for down in SWEEP:
        counts = []
        for stem, _ in CASES:
            result = counter_module.HysteresisCounter(
                down_threshold=float(down), up_threshold=150.0,
                min_rep_interval_s=0.5, count_on="bottom",
            ).run(series[stem])
            counts.append(result.count)
        false_positive = counts[1] + counts[2]
        print(f"{down:>10}" + "".join(f"{c:>12}" for c in counts) + f"{false_positive:>8}")

    print("-" * 62)
    print("真值：" + "  ".join(f"{os.path.basename(s)}={g}" for s, g in CASES))

    print("\n各素材平滑后膝角极值（决定阈值可行区间）：")
    for stem, _ in CASES:
        values = series[stem][np.isfinite(series[stem])]
        print(f"  {stem:<18} {values.min():6.1f}° ~ {values.max():6.1f}°")

    squat_min = float(np.nanmin(series["squat_sample"]))
    others_min = min(float(np.nanmin(series["pushup_sample"])), float(np.nanmin(series["pullup_sample"])))
    print(f"\n  → 要让膝角规则只对深蹲触发，down_threshold 需落在 "
          f"({squat_min:.1f}°, {others_min:.1f}°) 区间内。")
    print(f"     当前配置 110.0°：距深蹲最低点 {110.0 - squat_min:.1f}°，"
          f"距最近的非深蹲边界 {others_min - 110.0:.1f}°。")

    print("\n注：上表 pushup 列在 80°~145° 全程为 0，并非因阈值任意可取，而是该素材的")
    print("    低位仅出现在开头 4 帧——状态机要求「先站起、再蹲下」的翻转才计数，")
    print("    开头的低姿态被记为 unknown，不构成一次下蹲。判定阈值应以上面的极值")
    print("    区间为准，不可依赖单一素材的零误报。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
