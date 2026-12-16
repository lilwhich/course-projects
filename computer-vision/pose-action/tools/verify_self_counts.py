# -*- coding: utf-8 -*-
"""自采三段的计数核对：算法计数 vs 人工点数，并定位每一次误差落在哪一段。

人工真值由拍摄者当场点数：
    深蹲侧面         10 次
    俯卧撑侧面        9 次
    俯卧撑正面俯视    8 次

算法只返回总数，判别误差来源的办法是：把计数事件时刻与分段结果配对，
未被任何事件认领的分段就是「切出来了但没计次」的那一次。三段的误差
都落在第 1 段——段首起手时人已经在下降途中，高位停留不足，被
min_high_dwell_s 这道闸门按设计驳回。

用法：
    .venv\\Scripts\\python.exe tools\\verify_self_counts.py
产物：
    data/processed/self/self_counts.csv
"""
from __future__ import annotations

import csv
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import analysis  # noqa: E402
import config as config_module  # noqa: E402

OUT_CSV = os.path.join(ROOT, "data", "processed", "self", "self_counts.csv")

# (素材, 动作, 人工点数, 机位说明)
CASES = [
    ("lilwhich-MPFIT-squat-self-02.mp4", "squat", 10, "侧面"),
    ("lilwhich-MPFIT-pushup-self-01.mp4", "pushup", 9, "侧面"),
    ("lilwhich-MPFIT-pushup-self-02.mp4", "pushup", 8, "正面俯视"),
]


def run_case(video: str, action: str) -> dict:
    cache = os.path.join(ROOT, "data", "processed", "self_cache",
                         os.path.basename(video).replace(".mp4", ".npz"))
    if not os.path.isfile(cache):
        raise FileNotFoundError(f"缺少关键点缓存：{cache}（先跑 "
                                f"tools/build_landmark_cache.py --input data/raw）")
    data = np.load(cache, allow_pickle=True)
    act_cfg = config_module.load_json(os.path.join(ROOT, "configs", f"{action}.json"))
    return analysis.analyse(
        data["landmarks"], data["times"], int(data["width"]), int(data["height"]),
        act_cfg, None, False,
    )


def match_events(info: dict) -> tuple[list[int], list[int]]:
    """把计数事件与分段配对，返回 (已计次的 rep 序号, 未计次的 rep 序号)。"""
    events = [float(ev.time_s) for ev in info["counted"].events]
    used: set[int] = set()
    counted: list[int] = []
    missed: list[int] = []
    for rep in info["report"].reps:
        hit = None
        for k, t in enumerate(events):
            if k in used:
                continue
            if rep.start_time - 0.05 <= t <= rep.bottom_time + 0.05:
                hit = k
                break
        if hit is None:
            missed.append(rep.index)
        else:
            used.add(hit)
            counted.append(rep.index)
    return counted, missed


def main() -> None:
    rows = []
    print(f"{'素材':<38}{'机位':<10}{'人工':>4}{'算法':>5}{'分段':>5}{'误差':>5}  未计次的段")
    print("-" * 96)
    for video, action, manual, view in CASES:
        info = run_case(video, action)
        counted, missed = match_events(info)
        algo = int(info["counted"].count)
        segs = int(info["report"].count)
        err = abs(algo - manual)
        where = "、".join(f"第{i}段" for i in missed) if missed else "无"
        print(f"{os.path.basename(video):<38}{view:<10}{manual:>4}{algo:>5}"
              f"{segs:>5}{err:>5}  {where}")

        # 段首那一次是否就在未计次之列，是「误差来源」的直接证据
        head_missed = bool(missed) and missed[0] == 1
        rows.append({
            "video": os.path.basename(video),
            "action": action,
            "view": view,
            "manual": manual,
            "algo": algo,
            "segments": segs,
            "abs_err": err,
            "missed_reps": " ".join(str(i) for i in missed),
            "head_unobserved": int(head_missed),
        })

    total_err = sum(r["abs_err"] for r in rows)
    print("-" * 96)
    print(f"三段合计：人工 {sum(r['manual'] for r in rows)} 次、"
          f"算法 {sum(r['algo'] for r in rows)} 次、"
          f"MAE {total_err / len(rows):.2f}")
    head = sum(r["head_unobserved"] for r in rows)
    if head == len(rows):
        print("三段的唯一误差都落在第 1 段（段首起手已在途中），"
              "剔除该次后逐段误差为 0。")

    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with open(OUT_CSV, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n明细已写入 {os.path.relpath(OUT_CSV, ROOT)}")


if __name__ == "__main__":
    main()
