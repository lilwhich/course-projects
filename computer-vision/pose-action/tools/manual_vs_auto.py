"""人工点数与自动计数的误差对照。

输入：
  data/processed/manual/squat_manual_truth.csv   人工点数真值
  data/processed/multi/adaptive_vs_fixed.csv     算法在固定与自适应阈值下的计数

输出：
  data/processed/manual/squat_count_error.csv    逐段误差表
  终端打印汇总（MAE、漏计/多计分解、相对误差）

误差定义：err = 人工 − 算法。正值表示算法漏计，负值表示算法多计。
人工真值分两档：full_squat（蹲到大腿接近水平或更低）、half_squat（明显下降但未蹲到底）。
manual_total 为两者之和。

用法：
  .venv\\Scripts\\python.exe tools\\manual_vs_auto.py
"""

import argparse
import csv
import os
import sys

import numpy as np

MANUAL_CSV = os.path.join("data", "processed", "manual", "squat_manual_truth.csv")
AUTO_CSV = os.path.join("data", "processed", "multi", "adaptive_vs_fixed.csv")
OUT_CSV = os.path.join("data", "processed", "manual", "squat_count_error.csv")


def read_csv(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def to_int(value, default=None):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def main() -> int:
    parser = argparse.ArgumentParser(description="人工点数 vs 自动计数 误差对照")
    parser.add_argument("--manual", default=MANUAL_CSV)
    parser.add_argument("--auto", default=AUTO_CSV)
    parser.add_argument("--out", default=OUT_CSV)
    args = parser.parse_args()

    for path in (args.manual, args.auto):
        if not os.path.exists(path):
            print(f"缺少输入：{path}")
            return 1

    manual = {row["name"]: row for row in read_csv(args.manual)}
    auto = {os.path.splitext(row["name"])[0]: row for row in read_csv(args.auto)}

    rows = []
    for name in sorted(auto):
        man = manual.get(name)
        if man is None:
            print(f"警告：{name} 无人工真值，跳过")
            continue
        fixed = to_int(auto[name].get("fixed_count"), 0)
        adaptive = to_int(auto[name].get("adaptive_count"), 0)
        full = to_int(man["full_squat"], 0)
        half = to_int(man["half_squat"], 0)
        total = to_int(man["manual_total"], full + half)
        rows.append({
            "name": name,
            "duration_s": float(man["duration_s"]),
            "manual_full": full,
            "manual_half": half,
            "manual_total": total,
            "auto_fixed": fixed,
            "auto_adaptive": adaptive,
            "err_fixed": total - fixed,
            "err_adaptive": total - adaptive,
            "confidence": man.get("confidence", ""),
        })

    if not rows:
        print("无可对照的段落")
        return 1

    print("人工点数与自动计数对照（err = 人工 − 算法，正值=漏计，负值=多计）")
    print("=" * 104)
    print(f"{'视频':16s}{'时长':>7s}{'完整':>6s}{'半蹲':>6s}{'人工':>6s}"
          f"{'固定':>6s}{'自适应':>8s}{'固定误差':>10s}{'自适应误差':>12s}   置信度")
    print("-" * 104)
    for r in rows:
        print(f"{r['name']:16s}{r['duration_s']:7.1f}{r['manual_full']:6d}"
              f"{r['manual_half']:6d}{r['manual_total']:6d}"
              f"{r['auto_fixed']:6d}{r['auto_adaptive']:8d}"
              f"{r['err_fixed']:+10d}{r['err_adaptive']:+12d}   {r['confidence']}")
    print("-" * 104)

    man_total = sum(r["manual_total"] for r in rows)
    man_full = sum(r["manual_full"] for r in rows)
    man_half = sum(r["manual_half"] for r in rows)
    fix_total = sum(r["auto_fixed"] for r in rows)
    adp_total = sum(r["auto_adaptive"] for r in rows)
    err_fix = [abs(r["err_fixed"]) for r in rows]
    err_adp = [abs(r["err_adaptive"]) for r in rows]

    print(f"人工合计 {man_total} 次（完整 {man_full} + 半蹲 {man_half}）"
          f"   固定阈值 {fix_total} 次   自适应阈值 {adp_total} 次")
    print(f"整体偏差：固定 {fix_total - man_total:+d}（{(fix_total - man_total) / man_total * 100:+.1f}%）"
          f"   自适应 {adp_total - man_total:+d}（{(adp_total - man_total) / man_total * 100:+.1f}%）")
    print(f"逐段平均绝对误差 MAE：固定 {np.mean(err_fix):.2f} 次/段"
          f"   自适应 {np.mean(err_adp):.2f} 次/段")
    print(f"逐段误差完全为 0 的段数：固定 {sum(1 for r in rows if r['err_fixed'] == 0)}"
          f"   自适应 {sum(1 for r in rows if r['err_adaptive'] == 0)}")

    under_fix = sum(r["err_fixed"] for r in rows if r["err_fixed"] > 0)
    over_fix = -sum(r["err_fixed"] for r in rows if r["err_fixed"] < 0)
    under_adp = sum(r["err_adaptive"] for r in rows if r["err_adaptive"] > 0)
    over_adp = -sum(r["err_adaptive"] for r in rows if r["err_adaptive"] < 0)
    print(f"误差分解：固定 漏计 {under_fix} 次 / 多计 {over_fix} 次"
          f"   自适应 漏计 {under_adp} 次 / 多计 {over_adp} 次")

    hi = [r for r in rows if r["confidence"] == "high"]
    if hi:
        h_fix = sum(abs(r["err_fixed"]) for r in hi)
        h_adp = sum(abs(r["err_adaptive"]) for r in hi)
        h_man = sum(r["manual_total"] for r in hi)
        print(f"仅高置信段（{len(hi)} 段，人工 {h_man} 次）："
              f"固定 MAE {h_fix / len(hi):.2f}   自适应 MAE {h_adp / len(hi):.2f}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n输出：{args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
