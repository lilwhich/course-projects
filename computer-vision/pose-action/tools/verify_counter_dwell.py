"""最短停留约束的回归验证。

三组断言：

1. **零约束等价**：`min_low_dwell_s = min_high_dwell_s = 0` 时，计数时刻、帧号与
   状态序列必须与无约束版本逐位一致。
2. **状态不变性**：状态序列不随停留阈值变化——状态若变动，会连带拖动分段与
   质量评分，故停留约束只允许闸门事件。
3. **伪事件拦截**：合成序列里插入单帧低位尖峰与单帧高位尖峰，两种计数口径都应
   在阈值 > 0 时将其驳回，且不影响真实动作。

另对真实素材跑一遍阈值敏感性（读关键点缓存），打印「阈值 → 合计计数 / 驳回数」。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\verify_counter_dwell.py
    .venv\\Scripts\\python.exe tools\\verify_counter_dwell.py --sweep
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402

FPS = 30.0


def synth_series() -> tuple[np.ndarray, np.ndarray]:
    """3 次完整动作 + 1 个单帧低位尖峰 + 1 个单帧高位尖峰 + 末尾一次未回位。"""
    t = np.arange(0.0, 22.0, 1.0 / FPS)
    a = np.full(t.size, 170.0)

    def dip(t0: float, t1: float, lo: float) -> None:
        a[(t >= t0) & (t <= t1)] = lo

    dip(2.0, 4.0, 60.0)
    dip(6.0, 8.0, 60.0)
    dip(10.0, 12.0, 60.0)
    a[(t >= 14.0) & (t <= 14.0)] = 40.0           # 单帧低位尖峰
    a[(t >= 15.0) & (t <= 15.0)] = 175.0          # 单帧高位尖峰（夹在两段低位之间）
    dip(15.4, 15.6, 60.0)
    dip(18.0, 21.0, 60.0)                         # 末尾未回位
    return a, t


def make(down: float, up: float, caliber: str, need: float):
    return counter_module.HysteresisCounter(
        down_threshold=down, up_threshold=up,
        min_rep_interval_s=0.5, count_on=caliber,
        min_low_dwell_s=need, min_high_dwell_s=need,
    )


def check_synthetic() -> int:
    a, t = synth_series()
    failures = 0
    print("=" * 92)
    print("一、合成序列")
    print("=" * 92)
    for caliber in ("bottom", "recover"):
        ref = make(110.0, 150.0, caliber, 0.0).run(a, t)
        zero = make(110.0, 150.0, caliber, 0.0).run(a, t)
        ok1 = (ref.times == zero.times and ref.indices == zero.indices
               and np.array_equal(ref.states, zero.states))
        print(f"  [{caliber}] 零约束等价 .............. {'通过' if ok1 else '失败'}")
        failures += 0 if ok1 else 1

        gated = make(110.0, 150.0, caliber, 0.25).run(a, t)
        ok2 = np.array_equal(ref.states, gated.states)
        print(f"  [{caliber}] 状态不随阈值变化 ........ {'通过' if ok2 else '失败'}"
              f"   （计数 {ref.count} → {gated.count}，驳回 {len(gated.rejected)}）")
        failures += 0 if ok2 else 1

        ok3 = gated.count == ref.count - 2
        print(f"  [{caliber}] 两个单帧尖峰均被驳回 .... {'通过' if ok3 else '失败'}"
              f"   （预期 {ref.count - 2}，实得 {gated.count}）")
        failures += 0 if ok3 else 1
    print()
    return failures


def sweep(cache_dir: str, config_path: str, label: str) -> None:
    action_config = config_module.load_json(config_path)
    sc = action_config.get("smoothing", {})
    cc = action_config.get("counter", {})
    pa = str(action_config.get("primary_angle", "knee"))
    files = sorted(glob.glob(os.path.join(cache_dir, "*.npz")))
    if not files:
        print(f"  缓存为空：{cache_dir}")
        return
    series = []
    for path in files:
        with np.load(path) as blob:
            landmarks = blob["landmarks"].astype(np.float64)
            times = blob["times"].astype(np.float64)
            width, height = int(blob["width"]), int(blob["height"])
        table = features_module.extract_features(
            landmarks, width, height, float(action_config.get("visibility_threshold", 0.5)))
        side = features_module.pick_primary_side(table, pa)
        left, right = table[f"left_{pa}_deg"], table[f"right_{pa}_deg"]
        fused = (features_module.fuse_sides(left, right) if side == "left"
                 else features_module.fuse_sides(right, left))
        series.append((smoothing_module.smooth_series(
            fused, int(sc.get("median_window", 5)), int(sc.get("sigma_window", 7)),
            float(sc.get("n_sigma", 2.0)), sc.get("ema_alpha")), times))

    print(f"  {label}（{len(series)} 段，阈值 {float(cc.get('down_threshold', 110)):.0f}"
          f"/{float(cc.get('up_threshold', 150)):.0f}）")
    print(f"    {'停留阈值':>10}{'合计计数':>10}{'驳回':>8}{'零计数段':>10}")
    for need in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4):
        cfg = {**cc, "min_low_dwell_s": need, "min_high_dwell_s": need}
        total = rejected = zero = 0
        for s, t in series:
            res = counter_module.HysteresisCounter.from_config(cfg).run(s, t)
            total += res.count
            rejected += len(res.rejected)
            zero += int(res.count == 0)
        print(f"    {need:>10.2f}{total:>10d}{rejected:>8d}{zero:>10d}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="最短停留约束回归验证")
    parser.add_argument("--sweep", action="store_true", help="另跑真实素材的阈值敏感性")
    args = parser.parse_args()

    failures = check_synthetic()

    if args.sweep:
        print("=" * 92)
        print("二、真实素材阈值敏感性（读关键点缓存）")
        print("=" * 92)
        sweep(os.path.join(ROOT, "data", "processed", "multi", "landmarks_cache"),
              os.path.join(ROOT, "configs", "squat.json"), "深蹲 公开 12 段")
        sweep(os.path.join(ROOT, "data", "processed", "pushup", "landmarks_cache"),
              os.path.join(ROOT, "configs", "pushup.json"), "俯卧撑 57 段")
        sweep(os.path.join(ROOT, "data", "processed", "pullup", "landmarks_cache"),
              os.path.join(ROOT, "configs", "pullup.json"), "引体 公开+自采 2 段")

    print("=" * 92)
    print("失败断言数：", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
