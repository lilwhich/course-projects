"""计数统计：把各段的计数结果、计次时刻、与人工真值的误差汇总成表。

对每段素材同时跑四种组合（两种计数口径 × 固定/自适应阈值），给出：
  · 计数与计次时刻
  · 相邻计次间隔的均值、标准差、最小/最大
  · 与人工真值的绝对误差、相对误差
并把逐次人工真值（底部时刻）与统计表分别落盘。

人工真值由 `--truth` 指定的 CSV 提供，列为 clip,rep,bottom_s。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\count_statistics.py \\
        --cache data/processed/sample/landmarks_cache \\
        --clip squat_self_1:configs/squat.json \\
        --clip pullup_self_1:configs/pullup.json \\
        --clip pullup_sample:configs/pullup.json \\
        --truth data/processed/manual/self_manual_truth.csv \\
        --out data/processed/manual/self_count_stats.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import adaptive as adaptive_module  # noqa: E402
import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402


def load_series(npz_path: str, action_config: dict):
    with np.load(npz_path) as blob:
        landmarks = blob["landmarks"].astype(np.float64)
        times = blob["times"].astype(np.float64)
        width, height = int(blob["width"]), int(blob["height"])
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
    return smoothed, times, side, primary


def interval_stats(moments: list[float]) -> dict:
    if len(moments) < 2:
        return {"iv_mean": float("nan"), "iv_std": float("nan"),
                "iv_min": float("nan"), "iv_max": float("nan")}
    d = np.diff(np.asarray(moments, dtype=np.float64))
    return {"iv_mean": float(d.mean()), "iv_std": float(d.std(ddof=1)) if d.size > 1 else 0.0,
            "iv_min": float(d.min()), "iv_max": float(d.max())}


def read_truth(path: str) -> dict[str, list[float]]:
    """读人工真值。status 以 rejected 开头的行不计入真值（如脱杠瞬间的伪翻转）。"""
    if not path or not os.path.isfile(path):
        return {}
    out: dict[str, list[float]] = {}
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if str(row.get("status", "accepted")).startswith("rejected"):
                continue
            out.setdefault(row["clip"], []).append(float(row["bottom_s"]))
    for key in out:
        out[key] = sorted(out[key])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="计数统计汇总")
    parser.add_argument("--cache", required=True)
    parser.add_argument("--clip", action="append", required=True,
                        help="段名:配置文件，可重复，例如 squat_self_1:configs/squat.json")
    parser.add_argument("--truth", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    truth = read_truth(args.truth)
    rows = []
    for spec in args.clip:
        name, config_path = spec.split(":", 1)
        action_config = config_module.load_json(config_path)
        npz = os.path.join(args.cache, f"{name}.npz")
        if not os.path.isfile(npz):
            print(f"缺少缓存：{npz}")
            continue
        smoothed, times, side, primary = load_series(npz, action_config)
        counter_config = dict(action_config.get("counter", {}))
        auto = adaptive_module.suggest_from_config(
            smoothed, dict(counter_config.get("adaptive", {})))

        variants = []
        for label, cfg in (("固定", dict(counter_config)),):
            variants.append((label, cfg))
        if auto is not None:
            cfg2 = dict(counter_config)
            cfg2["down_threshold"] = auto.down_threshold
            cfg2["up_threshold"] = auto.up_threshold
            variants.append(("自适应", cfg2))

        manual = truth.get(name, [])
        print("=" * 96)
        print(f"{name}   主测关节 {primary}   主测侧 {side}   "
              f"帧数 {times.size}   时长 {times[-1]:.2f}s")
        if manual:
            print(f"人工真值 {len(manual)} 次，底部时刻：" +
                  ", ".join(f"{v:.2f}" for v in manual))
        if auto is not None:
            print(f"自适应阈值：站立 {auto.stand_deg:.1f}°  最深 {auto.deepest_deg:.1f}°  "
                  f"范围 {auto.range_deg:.1f}°  →  下潜 < {auto.down_threshold:.0f}°  "
                  f"站起 > {auto.up_threshold:.0f}°")
        print("-" * 96)
        print(f"{'阈值':<8}{'口径':<10}{'计数':>5}{'绝对误差':>9}{'相对误差':>10}"
              f"{'间隔均值':>9}{'间隔std':>9}{'间隔min':>9}{'间隔max':>9}")
        print("-" * 96)
        for label, cfg in variants:
            for caliber in ("bottom", "recover"):
                c = dict(cfg)
                c["count_on"] = caliber
                res = counter_module.HysteresisCounter.from_config(c).run(smoothed, times)
                iv = interval_stats(list(res.times))
                err = (len(manual) - res.count) if manual else None
                rel = (err / len(manual) * 100.0) if manual and len(manual) else None
                print(f"{label:<8}{caliber:<10}{res.count:>5}"
                      f"{(f'{err:+d}' if err is not None else '--'):>9}"
                      f"{(f'{rel:+.1f}%' if rel is not None else '--'):>10}"
                      f"{iv['iv_mean']:>9.2f}{iv['iv_std']:>9.2f}"
                      f"{iv['iv_min']:>9.2f}{iv['iv_max']:>9.2f}")
                rows.append({
                    "clip": name, "exercise": action_config.get("exercise", ""),
                    "primary_angle": primary, "caliber": caliber, "threshold": label,
                    "down_threshold": round(float(c.get("down_threshold", 0.0)), 1),
                    "up_threshold": round(float(c.get("up_threshold", 0.0)), 1),
                    "count": res.count,
                    "manual": len(manual) if manual else "",
                    "err": err if err is not None else "",
                    "err_pct": round(rel, 1) if rel is not None else "",
                    "moments": ";".join(f"{v:.2f}" for v in res.times),
                    "iv_mean": round(iv["iv_mean"], 2) if np.isfinite(iv["iv_mean"]) else "",
                    "iv_std": round(iv["iv_std"], 2) if np.isfinite(iv["iv_std"]) else "",
                    "iv_min": round(iv["iv_min"], 2) if np.isfinite(iv["iv_min"]) else "",
                    "iv_max": round(iv["iv_max"], 2) if np.isfinite(iv["iv_max"]) else "",
                })
        print()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"输出：{args.out}")

    # 汇总
    print("=" * 96)
    for label in ("固定", "自适应"):
        for caliber in ("bottom", "recover"):
            sel = [r for r in rows if r["threshold"] == label and r["caliber"] == caliber
                   and r["err"] != ""]
            if not sel:
                continue
            errs = np.array([abs(float(r["err"])) for r in sel])
            tot_auto = sum(int(r["count"]) for r in sel)
            tot_man = sum(int(r["manual"]) for r in sel)
            zero = sum(1 for r in sel if r["count"] == 0)
            print(f"{label:<6}{caliber:<10}段数 {len(sel)}   合计计数 {tot_auto} / 人工 {tot_man}"
                  f"   逐段 MAE {errs.mean():.2f}   绝对误差为 0 的段数 "
                  f"{int((errs == 0).sum())}/{len(sel)}   零计数段 {zero}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
