"""阈值标定：由素材自身的角度分布反推可行的进入/退出阈值区间。

对某个动作的全部素材，先算出各段平滑后的主测角序列，再回答三个问题：

    1. 顶端姿态与底部姿态的角度分布各是多少（决定阈值可行区间的上下界）。
    2. 进入阈值在多大范围内变化时计数稳定（鲁棒区间）。
    3. 个体自适应阈值的取值分布，与固定阈值差多少。

只读关键点缓存，不跑姿态推理。缓存由 tools/build_landmark_cache.py 生成。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\research\\threshold_calibrate.py \\
        --config configs/pushup.json \\
        --cache-dir data/processed/pushup/landmarks_cache \\
        --out-dir data/processed/pushup
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import adaptive as adaptive_module  # noqa: E402
import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402


def load_series(cache_dir: str, action_config: dict) -> tuple:
    """读出全部缓存的主测角序列。返回 (names, series_list, times_list)。

    **时间轴必须一并取出并传入计数器**：新增的最短停留约束以秒为单位，
    若按默认的「帧号当时间」，停留阈值会被当成帧数，约束形同失效。
    """
    files = sorted(glob.glob(os.path.join(cache_dir, "*.npz")))
    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary = str(action_config.get("primary_angle", "knee"))
    smooth_cfg = dict(action_config.get("smoothing", {}))
    names, series, times_list = [], [], []
    for path in files:
        with np.load(path) as blob:
            landmarks = blob["landmarks"].astype(np.float64)
            width, height = int(blob["width"]), int(blob["height"])
            frames_time = blob["times"].astype(np.float64)
        table = features_module.extract_features(landmarks, width, height, vis_min)
        side = features_module.pick_primary_side(table, primary)
        left, right = table[f"left_{primary}_deg"], table[f"right_{primary}_deg"]
        fused = (features_module.fuse_sides(left, right) if side == "left"
                 else features_module.fuse_sides(right, left))
        smoothed = smoothing_module.smooth_series(
            fused,
            median_window=int(smooth_cfg.get("median_window", 5)),
            sigma_window=int(smooth_cfg.get("sigma_window", 7)),
            n_sigma=float(smooth_cfg.get("n_sigma", 2.0)),
            ema_alpha=smooth_cfg.get("ema_alpha"),
        )
        names.append(os.path.splitext(os.path.basename(path))[0])
        series.append(smoothed)
        times_list.append(frames_time)
    return names, series, times_list


def count_with(config: dict, series: np.ndarray, down: float, up: float,
               times: np.ndarray | None = None) -> int:
    cfg = dict(config)
    cfg["down_threshold"] = float(down)
    cfg["up_threshold"] = float(up)
    return counter_module.HysteresisCounter.from_config(cfg).run(series, times).count


def main() -> int:
    parser = argparse.ArgumentParser(description="阈值标定")
    parser.add_argument("--config", required=True)
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--down-range", default="60,150,5",
                        help="扫描范围 起,止,步长（度）")
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    counter_config = dict(action_config.get("counter", {}))
    adaptive_cfg = dict(counter_config.get("adaptive", {}))
    primary = str(action_config.get("primary_angle", "knee"))

    names, series, times_list = load_series(args.cache_dir, action_config)
    if not names:
        print(f"缓存为空：{args.cache_dir}\n请先运行 tools/build_landmark_cache.py")
        return 1

    lo, hi, step = (float(x) for x in args.down_range.split(","))
    fixed_up_guess = float(counter_config.get("up_threshold", 150.0))
    # 进入阈值必须严格小于退出阈值（角度下降代表动作进入底部），否则状态机拒收
    hi = min(hi, fixed_up_guess - 5.0)
    down_grid = [float(t) for t in np.arange(lo, hi + 1e-9, step)]

    print(f"载入 {len(names)} 段素材，主测关节 {primary}，扫描进入阈值 "
          f"{lo:.0f}~{hi:.0f}° 步长 {step:.0f}°")
    print("=" * 104)

    # ---- 各段的顶端与底部角度分布，决定阈值可行区间的上下界
    tops = np.array([float(np.nanpercentile(s, 90)) for s in series])
    bottoms = np.array([float(np.nanmin(s)) for s in series])
    print(f"{'素材':28s}{'顶端(90分位)':>14s}{'底部(最小值)':>14s}{'活动范围':>10s}")
    print("-" * 104)
    for n, t, b in sorted(zip(names, tops, bottoms), key=lambda x: x[2]):
        print(f"{n:28s}{t:>13.1f}°{b:>13.1f}°{t - b:>9.1f}°")
    print("-" * 104)
    print(f"顶端角度 中位 {np.median(tops):.1f}°  最小 {tops.min():.1f}°  最大 {tops.max():.1f}°")
    print(f"底部角度 中位 {np.median(bottoms):.1f}°  最小 {bottoms.min():.1f}°  最大 {bottoms.max():.1f}°")
    print(f"活动范围 中位 {np.median(tops - bottoms):.1f}°  最小 {(tops - bottoms).min():.1f}°")

    # ---- 自适应阈值
    adaptive = [adaptive_module.suggest_from_config(s, adaptive_cfg) for s in series]
    ok = [a for a in adaptive if a is not None]
    if ok:
        d = np.array([a.down_threshold for a in ok])
        u = np.array([a.up_threshold for a in ok])
        print(f"\n自适应阈值可用于 {len(ok)}/{len(names)} 段："
              f"进入 {d.min():.0f}~{d.max():.0f}°（中位 {np.median(d):.0f}°）  "
              f"退出 {u.min():.0f}~{u.max():.0f}°（中位 {np.median(u):.0f}°）")
        skipped = [n for n, a in zip(names, adaptive) if a is None]
        if skipped:
            print(f"  活动范围过小、判定为无成规模动作而跳过 {len(skipped)} 段：{skipped}")

    # ---- 扫描
    fixed_down = float(counter_config.get("down_threshold", 110.0))
    fixed_up = float(counter_config.get("up_threshold", 150.0))
    print(f"\n固定阈值基线：进入 {fixed_down:.0f}°  退出 {fixed_up:.0f}°")
    print("=" * 104)
    fixed_counts = [count_with(counter_config, s, fixed_down, fixed_up, t)
                    for s, t in zip(series, times_list)]
    adaptive_counts = [
        count_with(counter_config, s, a.down_threshold, a.up_threshold, t) if a else None
        for s, a, t in zip(series, adaptive, times_list)
    ]

    print(f"{'进入阈值':>8s}{'合计计数':>10s}{'零计数段':>10s}{'较上行变化':>12s}{'变化段数':>10s}")
    print("-" * 104)
    rows = []
    prev_total = None
    for t in down_grid:
        counts = [count_with(counter_config, s, t, fixed_up, ts)
                  for s, ts in zip(series, times_list)]
        total = int(sum(counts))
        zero = int(sum(c == 0 for c in counts))
        delta = "" if prev_total is None else total - prev_total
        changed = "" if prev_total is None else sum(
            1 for c, p in zip(counts, rows[-1]["counts"]) if c != p)
        print(f"{t:8.0f}{total:10d}{zero:10d}{str(delta):>12s}{str(changed):>10s}")
        prev_total = total
        rows.append({"down_threshold": t, "total": total, "zero_clips": zero,
                     "counts": counts})

    # ---- 与固定基线对比
    print("-" * 104)
    print(f"固定阈值合计 {sum(fixed_counts)} 次（零计数 {sum(c == 0 for c in fixed_counts)} 段）")
    zero_fixed = [n for n, c in zip(names, fixed_counts) if c == 0]
    if zero_fixed:
        print(f"  固定阈值下计数为 0 的段：{zero_fixed}")
    valid_adaptive = [c for c in adaptive_counts if c is not None]
    print(f"自适应阈值合计 {sum(valid_adaptive)} 次"
          f"（零计数 {sum(c == 0 for c in valid_adaptive)} 段，"
          f"跳过 {len(adaptive_counts) - len(valid_adaptive)} 段）")
    skipped_zero = [n for n, c in zip(names, adaptive_counts) if c == 0]
    if skipped_zero:
        print(f"  自适应阈值下计数仍为 0 的段：{skipped_zero}")

    # ---- 落盘
    os.makedirs(args.out_dir, exist_ok=True)
    sweep_path = os.path.join(args.out_dir, "threshold_sweep.csv")
    with open(sweep_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["down_threshold", "total", "zero_clips"] + names)
        for row in rows:
            writer.writerow([row["down_threshold"], row["total"], row["zero_clips"]]
                            + row["counts"])

    dist_path = os.path.join(args.out_dir, "clip_angle_distribution.csv")
    with open(dist_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["clip", "top_p90_deg", "bottom_min_deg", "range_deg",
                         "adaptive_down", "adaptive_up", "fixed_count", "adaptive_count"])
        for n, t, b, a, fc, ac in zip(names, tops, bottoms, adaptive,
                                      fixed_counts, adaptive_counts):
            writer.writerow([
                n, round(t, 2), round(b, 2), round(t - b, 2),
                round(a.down_threshold, 1) if a else "",
                round(a.up_threshold, 1) if a else "",
                fc, ac if ac is not None else "",
            ])

    print(f"\n输出：\n  阈值扫描矩阵 {sweep_path}\n  各段角度分布 {dist_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
