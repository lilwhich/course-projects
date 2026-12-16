"""俯卧撑人工点数验证：两种阈值口径与人工真值对照。

输入：data/processed/manual/pushup_manual_counts.csv（人工点数，manual 列为真值）
输出：data/processed/manual/pushup_manual_compare.csv（含自适应口径）

用法：
    .venv\\Scripts\\python.exe tools\\verify_pushup_manual.py
"""

from __future__ import annotations

import csv
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import analysis  # noqa: E402
import config as config_module  # noqa: E402

MANUAL = os.path.join(ROOT, "data", "processed", "manual", "pushup_manual_counts.csv")
OUT = os.path.join(ROOT, "data", "processed", "manual", "pushup_manual_compare.csv")
VIDEO_DIR = os.path.join(ROOT, "data", "raw_multi", "pushup")


def main() -> int:
    pose_config = config_module.load_json(os.path.join(ROOT, "configs", "pose.json"))
    action_config = config_module.load_json(os.path.join(ROOT, "configs", "pushup.json"))

    with io.open(MANUAL, encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    out_rows = []
    for index, row in enumerate(rows, start=1):
        name = row["name"]
        manual = int(row["manual"])
        path = os.path.join(VIDEO_DIR, name)
        if not os.path.isfile(path):
            print(f"[{index}/{len(rows)}] 缺文件：{name}")
            continue

        fixed = analysis.run_video(path, pose_config, action_config, adaptive=False)
        adaptive = analysis.run_video(path, pose_config, action_config, adaptive=True)
        fixed_count = int(fixed["counted"].count)
        adaptive_count = int(adaptive["counted"].count)

        out_rows.append({
            "name": name,
            "manual": manual,
            "fixed": fixed_count,
            "fixed_diff": fixed_count - manual,
            "adaptive": adaptive_count,
            "adaptive_diff": adaptive_count - manual,
        })
        print(f"[{index}/{len(rows)}] {name:<18} 人工 {manual}　固定 {fixed_count}　自适应 {adaptive_count}")

    with io.open(OUT, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    print("\n=== 汇总 ===")
    print(f"{'口径':<12}{'合计':>6}{'与人工差':>10}{'MAE':>8}{'完全一致':>10}")
    manual_total = sum(r["manual"] for r in out_rows)
    for key, label in (("fixed", "固定阈值"), ("adaptive", "自适应阈值")):
        total = sum(r[key] for r in out_rows)
        abs_sum = sum(abs(r[f"{key}_diff"]) for r in out_rows)
        exact = sum(1 for r in out_rows if r[f"{key}_diff"] == 0)
        print(f"{label:<12}{total:>6}{total - manual_total:>10}"
              f"{abs_sum / len(out_rows):>8.2f}{exact}/{len(out_rows):>8}")
    print(f"{'人工真值':<12}{manual_total:>6}")
    print(f"\n已写出：{OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
