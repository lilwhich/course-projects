"""多素材下的阈值敏感性扫描。

背景：12 段深蹲视频中有 1 段（squats-vid-5）平滑后最低膝角为 110.3°，而当前
进入阈值为 110°，仅差 0.3° 未触发，计数为 0。这说明固定阈值对「站立高度不同、
下蹲深度不同、机位不同」的素材存在系统性风险。

本脚本读 `data/processed/multi/landmarks_cache/` 下的关键点缓存（由
`squat_multivideo.py` 落盘），对进入阈值做扫描，输出计数矩阵，用于回答两个问题：

    1. 计数结果在多大范围内对阈值不敏感（即鲁棒区间有多宽）。
    2. 阈值放宽到多少才能让浅蹲视频也被计入，代价是何种误报风险。

运行：.venv\\Scripts\\python.exe tools\\research\\squat_threshold_sweep.py
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402


def series_from_cache(path: str, action_config: dict) -> np.ndarray:
    """从缓存读出关键点，算平滑后的主测侧膝角序列。"""
    blob = np.load(path)
    landmarks = blob["landmarks"].astype(np.float64)
    width, height = int(blob["width"]), int(blob["height"])
    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary_angle = str(action_config.get("primary_angle", "knee"))
    smoothing_config = dict(action_config.get("smoothing", {}))

    table = features_module.extract_features(landmarks, width, height, vis_min)
    side = features_module.pick_primary_side(table, primary_angle)
    left = table[f"left_{primary_angle}_deg"]
    right = table[f"right_{primary_angle}_deg"]
    fused = features_module.fuse_sides(left, right) if side == "left" \
        else features_module.fuse_sides(right, left)
    return smoothing_module.smooth_series(
        fused,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=smoothing_config.get("ema_alpha"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="多素材阈值敏感性扫描")
    parser.add_argument("--config", default=os.path.join(ROOT, "configs", "squat.json"))
    parser.add_argument("--cache-dir",
                        default=os.path.join(ROOT, "data", "processed", "multi",
                                             "landmarks_cache"))
    parser.add_argument("--out", default=os.path.join(ROOT, "data", "processed", "multi"))
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    counter_config = dict(action_config.get("counter", {}))
    up_threshold = float(counter_config.get("up_threshold", 150.0))

    files = sorted(glob.glob(os.path.join(args.cache_dir, "*.npz")))
    if not files:
        print(f"缓存为空：{args.cache_dir}\n请先运行 tools/research/squat_multivideo.py")
        return 1

    names, series = [], []
    for path in files:
        names.append(os.path.splitext(os.path.basename(path))[0])
        series.append(series_from_cache(path, action_config))
    mins = np.array([np.nanmin(s) for s in series])
    print(f"载入 {len(names)} 段视频的关键点缓存，站起阈值固定为 {up_threshold:.0f}°\n")
    print("各段平滑后最低膝角：")
    for n, m in zip(names, mins):
        print(f"  {n:20s} {m:7.1f}°")
    print(f"  最低者 {mins.min():.1f}°  最高者 {mins.max():.1f}°\n")

    thresholds = list(range(95, 140, 5))
    rows = []
    print(f"{'进入阈值':>8s}" + "".join(f"{n.replace('squats-vid-','v'):>5s}" for n in names)
          + f"{'合计':>7s}{'零计数':>8s}")
    print("-" * (8 + 5 * len(names) + 15))
    for t in thresholds:
        counts = []
        for s in series:
            cfg = dict(counter_config)
            cfg["down_threshold"] = float(t)
            cfg["up_threshold"] = up_threshold
            counts.append(counter_module.HysteresisCounter.from_config(cfg).run(s).count)
        zero = sum(c == 0 for c in counts)
        print(f"{t:8d}" + "".join(f"{c:5d}" for c in counts)
              + f"{sum(counts):7d}{zero:8d}")
        rows.append({"进入阈值": t, **{n: c for n, c in zip(names, counts)},
                     "合计": sum(counts), "零计数视频数": zero})

    out = os.path.join(args.out, "squat_threshold_sweep.csv")
    os.makedirs(args.out, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("-" * (8 + 5 * len(names) + 15))
    print("\n读数：")
    print("  · 「零计数」列为 0 的阈值区间即算法对该素材集合的鲁棒区间。")
    print("  · 阈值越低越宽容，浅蹲也能计入，但同时越接近其他动作的低位角度，")
    print("    误报风险上升（对照 thresholds_sweep 对俯卧撑的扫描）。")
    print(f"\n→ {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
