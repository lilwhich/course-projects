"""固定阈值与个体自适应阈值的对照实验。

要回答的问题：固定绝对角度阈值（当前 110°/150°）在跨人、跨俯仰深度的
素材上是否够用，换成由序列自身估计的自适应阈值后计数与质量评分怎么变。

两个口径在**同一条平滑序列**上跑同一个状态机，唯一差别是阈值来源：
    fixed     configs/<动作>.json 里的 counter 段，人工标定
    adaptive  src/adaptive.py 从序列的高/低分位估计

评价维度：
    · 计数一致性：两种口径在同一段上算出多少次
    · 覆盖：固定阈值下计不到数的段（浅蹲漏计），自适应是否补上
    · 稳定性：自适应阈值下计数是否随素材无端膨胀

运行（项目根目录）：
    .venv\\Scripts\\python.exe tools\\research\\adaptive_vs_fixed.py
    .venv\\Scripts\\python.exe tools\\research\\adaptive_vs_fixed.py --limit 3
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import adaptive as adaptive_module  # noqa: E402
import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import quality as quality_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

DEFAULT_CONFIG = os.path.join(ROOT, "configs", "squat.json")
RAW_DIR = os.path.join(ROOT, "data", "raw_multi", "squat")
CACHE_DIR = os.path.join(ROOT, "data", "processed", "multi", "landmarks_cache")
OUT_DIR = os.path.join(ROOT, "data", "processed", "multi")


def load_series(path: str, action_config: dict, pose_config: dict, cache_dir: str | None):
    """取一条素材的平滑主测角序列与辅助序列。优先读 npz 缓存。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    cache = os.path.join(cache_dir, f"{stem}.npz") if cache_dir else None
    if cache and os.path.isfile(cache):
        with np.load(cache) as data:
            landmarks = data["landmarks"].astype(np.float32)
            times = data["times"].astype(np.float64)
            width, height = int(data["width"]), int(data["height"])
        estimator = None
    else:
        source = FileVideoSource(path)
        source.open()
        width, height, fps = source.width, source.height, source.fps
        estimator = PoseEstimator.from_config(pose_config)
        stack, times_list = [], []
        blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
        try:
            index = 0
            while True:
                ok, frame = source.read()
                if not ok or frame is None:
                    break
                lm = estimator.process(frame)
                stack.append(lm if lm is not None else blank)
                times_list.append(index / fps)
                index += 1
        finally:
            source.release()
            estimator.close()
        landmarks = np.stack(stack)
        times = np.asarray(times_list)

    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary = str(action_config.get("primary_angle", "knee"))
    smooth_cfg = dict(action_config.get("smoothing", {}))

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
    return {
        "name": os.path.basename(path), "smoothed": smoothed, "times": times,
        "table": table, "side": side, "primary": primary,
        "landmarks": landmarks, "width": width, "height": height, "vis_min": vis_min,
    }


def run_case(series: dict, action_config: dict, down: float, up: float):
    """用给定阈值跑一遍计数与质量分析。"""
    counter_cfg = dict(action_config.get("counter", {}))
    counter_cfg["down_threshold"] = float(down)
    counter_cfg["up_threshold"] = float(up)
    counted = counter_module.HysteresisCounter.from_config(counter_cfg).run(
        series["smoothed"], series["times"]
    )
    quality_cfg = dict(action_config.get("quality", {}))
    metrics = quality_cfg.get("metrics") or quality_module.DEFAULT_QUALITY_CONFIG["metrics"]
    aux_names = {str(s.get("series")) for s in metrics.values()
                 if str(s.get("kind", "")) == "deviation" and s.get("series")}
    other = "right" if series["side"] == "left" else "left"
    aux = {}
    for name in aux_names:
        if name == "trunk_tilt":
            aux[name] = series["table"]["trunk_tilt_deg"]
        else:
            aux[name] = features_module.fuse_sides(
                series["table"][f"{series['side']}_{name}_deg"],
                series["table"][f"{other}_{name}_deg"],
            )
    report = quality_module.analyze_reps(
        angle=series["smoothed"],
        states=counted.states,
        times=series["times"],
        sides=(series["table"][f"left_{series['primary']}_deg"],
               series["table"][f"right_{series['primary']}_deg"]),
        aux=aux,
        view_ratio=features_module.body_plane_ratio(
            series["landmarks"], series["width"], series["height"], series["vis_min"]
        ),
        config=quality_cfg,
    )
    return counted, report


def count_at_fraction(series: dict, action_config: dict, fraction: float,
                      adaptive_cfg: dict) -> int | None:
    """固定 up_fraction = fraction/2，只变 down_fraction，看计数是否稳定。"""
    cfg = dict(adaptive_cfg)
    cfg["down_fraction"] = fraction
    cfg["up_fraction"] = fraction / 2.0
    thresholds = adaptive_module.suggest_from_config(series["smoothed"], cfg)
    if thresholds is None:
        return None
    counted, _ = run_case(series, action_config,
                          thresholds.down_threshold, thresholds.up_threshold)
    return counted.count


def main() -> int:
    parser = argparse.ArgumentParser(description="固定阈值 vs 自适应阈值")
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--raw-dir", default=RAW_DIR)
    parser.add_argument("--cache", default=CACHE_DIR)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out-dir", default=OUT_DIR)
    parser.add_argument("--fractions", default="0.4,0.5,0.6,0.7",
                        help="自适应比例扫描点，逗号分隔")
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]
    counter_cfg = dict(action_config.get("counter", {}))
    adaptive_cfg = dict(counter_cfg.get("adaptive", {}))
    fractions = [float(x) for x in args.fractions.split(",") if x.strip()]

    videos = sorted(glob.glob(os.path.join(args.raw_dir, "*.mp4")))
    if args.limit:
        videos = videos[: args.limit]
    if not videos:
        print(f"未找到视频：{args.raw_dir}")
        return 1

    fixed_down = float(counter_cfg["down_threshold"])
    fixed_up = float(counter_cfg["up_threshold"])

    rows = []
    print(f"固定阈值：下蹲 < {fixed_down:.0f}°  站起 > {fixed_up:.0f}°")
    header = (f"{'视频':22s}{'站立':>6s}{'最低':>6s}{'范围':>6s}"
              f"{'自适下蹲':>9s}{'自适站起':>9s}{'固定':>6s}{'自适':>6s}"
              + "".join(f"{'f=' + f'{f:.1f}':>8s}" for f in fractions)
              + f"{'固定均分':>9s}{'自适均分':>9s}")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    for path in videos:
        series = load_series(path, action_config, pose_config, args.cache or None)
        thresholds = adaptive_module.suggest_from_config(series["smoothed"], adaptive_cfg)

        fixed_count, fixed_report = run_case(series, action_config, fixed_down, fixed_up)
        if thresholds is None:
            adaptive_count, adaptive_report = None, None
        else:
            adaptive_count, adaptive_report = run_case(
                series, action_config, thresholds.down_threshold, thresholds.up_threshold
            )

        sweep = [count_at_fraction(series, action_config, f, adaptive_cfg) for f in fractions]

        def score_of(report):
            return f"{report.mean_score:.1f}" if report and np.isfinite(report.mean_score) else "--"

        def txt(value, fmt="d"):
            if value is None:
                return "--"
            return f"{value:.0f}" if fmt == "d" else f"{value:.1f}"

        print(f"{series['name']:22s}"
              f"{txt(thresholds.stand_deg if thresholds else None):>6s}"
              f"{txt(thresholds.deepest_deg if thresholds else None):>6s}"
              f"{txt(thresholds.range_deg if thresholds else None):>6s}"
              f"{txt(thresholds.down_threshold if thresholds else None):>9s}"
              f"{txt(thresholds.up_threshold if thresholds else None):>9s}"
              f"{fixed_count.count:>6d}"
              f"{(adaptive_count.count if adaptive_count else 0):>6d}"
              + "".join(f"{txt(v):>8s}" for v in sweep)
              + f"{score_of(fixed_report):>9s}{score_of(adaptive_report):>9s}")

        rows.append({
            "name": series["name"],
            "stand_deg": round(thresholds.stand_deg, 1) if thresholds else "",
            "deepest_deg": round(thresholds.deepest_deg, 1) if thresholds else "",
            "range_deg": round(thresholds.range_deg, 1) if thresholds else "",
            "adaptive_down": round(thresholds.down_threshold, 1) if thresholds else "",
            "adaptive_up": round(thresholds.up_threshold, 1) if thresholds else "",
            "fixed_down": fixed_down, "fixed_up": fixed_up,
            "fixed_count": fixed_count.count,
            "adaptive_count": adaptive_count.count if adaptive_count else "",
            **{f"count_f{f:.1f}": ("" if v is None else v) for f, v in zip(fractions, sweep)},
            "fixed_mean_score": round(fixed_report.mean_score, 2)
            if np.isfinite(fixed_report.mean_score) else "",
            "adaptive_mean_score": round(adaptive_report.mean_score, 2)
            if adaptive_report and np.isfinite(adaptive_report.mean_score) else "",
        })

    print("-" * len(header))
    fixed_total = sum(r["fixed_count"] for r in rows)
    adaptive_total = sum(r["adaptive_count"] for r in rows if r["adaptive_count"] != "")
    zero_fixed = [r["name"] for r in rows if r["fixed_count"] == 0]
    zero_adaptive = [r["name"] for r in rows
                     if r["adaptive_count"] != "" and r["adaptive_count"] == 0]
    skipped = [r["name"] for r in rows if r["adaptive_count"] == ""]
    print(f"合计计数：固定 {fixed_total}   自适应 {adaptive_total}")
    print(f"固定阈值下计数为 0 的段：{zero_fixed if zero_fixed else '无'}")
    print(f"自适应阈值下计数为 0 的段：{zero_adaptive if zero_adaptive else '无'}")
    print(f"自适应判定为「无成规模动作」而跳过的段：{skipped if skipped else '无'}")
    increased = [r["name"] for r in rows
                 if r["adaptive_count"] != "" and r["adaptive_count"] > r["fixed_count"]]
    decreased = [r["name"] for r in rows
                 if r["adaptive_count"] != "" and r["adaptive_count"] < r["fixed_count"]]
    print(f"自适应使计数增加的段：{len(increased)} 段 {increased if increased else ''}")
    print(f"自适应使计数减少的段：{len(decreased)} 段 {decreased if decreased else ''}")

    # 比例敏感性：同一段在不同 down_fraction 下的计数极差
    spreads = {}
    for r in rows:
        values = [r[f"count_f{f:.1f}"] for f in fractions if r[f"count_f{f:.1f}"] != ""]
        spreads[r["name"]] = (max(values) - min(values)) if values else None
    finite_spreads = [v for v in spreads.values() if v is not None]
    if finite_spreads:
        print(f"\n比例敏感性（down_fraction 在 {fractions} 之间变动时的计数极差）："
              f"中位 {np.median(finite_spreads):.0f} 次，最大 {max(finite_spreads)} 次")
        worst = [k for k, v in spreads.items() if v == max(finite_spreads)]
        print(f"  极差最大的段：{worst}")

    os.makedirs(args.out_dir, exist_ok=True)
    csv_path = os.path.join(args.out_dir, "adaptive_vs_fixed.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n输出：\n  对照表 {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
