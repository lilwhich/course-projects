"""组内疲劳趋势：把一段里逐次动作的指标按顺序画成趋势线。

动机：单段平均分会把「越做越差」这个现象抹平。逐次指标按顺序排列后，若出现
单调漂移（深度变浅、单次变快、左右差变大），即组内疲劳或节奏失稳的信号。

对每条序列做一元线性拟合，给出斜率与皮尔逊相关系数；斜率与相关系数一并写入
汇总表，便于横向比较哪些段出现了明显漂移。

读的是 `tools/verify_stage6.py` 输出的逐次表（`*_reps.csv`），故换动作、换阈值
都不用改本脚本。文字一律英文——matplotlib 内置字体不含中文字形。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_fatigue_trend.py \\
        data/processed/self/squat_self_1_reps.csv \\
        data/processed/self/pullup_self_1_reps_adaptive.csv \\
        --out-dir data/processed/self
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402


def read_reps(path: str) -> tuple[str, dict[str, np.ndarray]]:
    with open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    name = rows[0]["source"] if rows else os.path.splitext(os.path.basename(path))[0]

    def column(key: str) -> np.ndarray:
        out = []
        for row in rows:
            raw = (row.get(key) or "").strip()
            try:
                out.append(float(raw))
            except ValueError:
                out.append(float("nan"))
        return np.asarray(out, dtype=np.float64)

    keys = list(rows[0].keys()) if rows else []
    primary_min = next((k for k in keys if k.startswith("min_") and k.endswith("_deg")), None)
    data = {"rep": column("rep")}
    for key in ("rep_duration_s", "symmetry_deg", "score", "bottom_dwell_s",
                "descent_s", "ascent_s", primary_min):
        if key and key in keys:
            data[key] = column(key)
    data["_primary_min"] = np.asarray([primary_min or "n/a"])
    # 已驳回的分段：不参与拟合，单独用叉号标出（列由 verify_stage6 写入）
    rej = column("rejected") if "rejected" in keys else np.zeros_like(data["rep"])
    data["_rejected"] = np.nan_to_num(rej, nan=0.0).astype(bool)
    return name, data


def fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """返回 (斜率, 相关系数)，数据不足时返回 (nan, nan)。"""
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return float("nan"), float("nan")
    xf, yf = x[ok], y[ok]
    if np.std(xf) < 1e-9 or np.std(yf) < 1e-9:
        return 0.0, float("nan")
    slope = float(np.polyfit(xf, yf, 1)[0])
    corr = float(np.corrcoef(xf, yf)[0, 1])
    return slope, corr


PANELS = (
    ("_primary_min", "range (deg)", "bottom range  (higher = deeper)", "#1a73e8"),
    ("rep_duration_s", "duration (s)", "rep duration", "#9334e6"),
    ("symmetry_deg", "L-R difference (deg)", "left-right difference  (lower = better)", "#f9ab00"),
    ("score", "score", "total score", "#0b8043"),
)


def main() -> int:
    parser = argparse.ArgumentParser(description="组内疲劳趋势")
    parser.add_argument("reps", nargs="+", help="逐次表 CSV（verify_stage6 输出）")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(args.out_dir, exist_ok=True)
    summary_rows = []

    for path in args.reps:
        name, data = read_reps(path)
        primary_min = str(data["_primary_min"][0])
        x = data["rep"]

        fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.2), dpi=130)
        axes = axes.ravel()
        for ax, (key, ylabel, title, colour) in zip(axes, PANELS):
            if key == "_primary_min":
                column = primary_min
                label = primary_min.replace("_deg", "")
            else:
                column, label = key, key
            if column not in data or not np.isfinite(data[column]).any():
                ax.axis("off")
                ax.set_title(f"{label}  (not available)", fontsize=9)
                continue
            y = data[column]
            rejected = data["_rejected"] if data["_rejected"].shape == y.shape \
                else np.zeros_like(y, dtype=bool)
            keep = np.isfinite(y) & ~rejected
            ax.plot(x[keep], y[keep], marker="o", markersize=5, linewidth=1.6, color=colour)
            if rejected.any():
                ax.plot(x[rejected & np.isfinite(y)], y[rejected & np.isfinite(y)],
                        linestyle="none", marker="x", markersize=7, markeredgewidth=1.8,
                        color="#d93025")
                ax.scatter(x, np.full_like(x, np.nan), s=0)  # 保持坐标范围
            if keep.sum() >= 3:
                xs = np.linspace(x[keep].min(), x[keep].max(), 50)
                coef = np.polyfit(x[keep], y[keep], 1)
                ax.plot(xs, np.polyval(coef, xs), linestyle="--", linewidth=1.2,
                        color="#202124", alpha=0.75)
            slope, corr = fit(x[keep], y[keep])
            txt = f"slope {slope:+.3f}/rep   r {corr:+.2f}" if np.isfinite(slope) \
                else "insufficient data"
            ax.set_title(f"{label}    {txt}", fontsize=9.5)
            ax.set_xlabel("rep index")
            ax.set_ylabel(ylabel)
            ax.grid(alpha=0.25)
            summary_rows.append({
                "clip": name, "metric": column, "reps": int(keep.sum()),
                "rejected_excluded": int(rejected.sum()) if rejected.shape == y.shape else 0,
                "slope_per_rep": round(slope, 4) if np.isfinite(slope) else "",
                "pearson_r": round(corr, 4) if np.isfinite(corr) else "",
                "first": round(float(y[keep][0]), 2) if keep.sum() else "",
                "last": round(float(y[keep][-1]), 2) if keep.sum() else "",
            })

        n_rej = int(data["_rejected"].sum())
        fig.suptitle(args.title or
                     f"{name}   within-set drift across {int(np.isfinite(x).sum())} reps"
                     + (f"   (red x = rejected by dwell, n={n_rej}, excluded from fit)"
                        if n_rej else "   (dashed = linear fit)"),
                     fontsize=11)
        fig.tight_layout()
        out = os.path.join(args.out_dir, f"{name}_fatigue.png")
        fig.savefig(out)
        plt.close(fig)
        print(f"{name:22s} {int(np.isfinite(x).sum()):3d} 次  → {out}")

    if summary_rows:
        out_csv = os.path.join(args.out_dir, "fatigue_slopes.csv")
        with open(out_csv, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(summary_rows[0].keys()))
            writer.writeheader()
            writer.writerows(summary_rows)
        print(f"\n斜率汇总：{out_csv}")
        head = f"{'素材':22s}{'指标':18s}{'斜率/次':>10}{'r':>8}"
        print(head)
        print("-" * len(head))
        for row in summary_rows:
            print(f"{row['clip']:22s}{row['metric']:18s}"
                  f"{str(row['slope_per_rep']):>10}{str(row['pearson_r']):>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
