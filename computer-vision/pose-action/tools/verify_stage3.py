"""阶段三验证：关节角度特征 → 时序平滑 → 双阈值迟滞计数。

输入可以是原始视频（端到端跑一遍），也可以是阶段二导出的关键点 CSV
（跳过推理，便于快速调参）。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\verify_stage3.py data/raw/squat_sample.mp4
    .venv\\Scripts\\python.exe tools\\verify_stage3.py data/processed/squat_sample_landmarks.csv
    .venv\\Scripts\\python.exe tools\\verify_stage3.py data/raw/squat_sample.mp4 --expected 5
    .venv\\Scripts\\python.exe tools\\verify_stage3.py <CSV> --down 115 --up 155   # 临时调阈值

标定说明：--expected 为人工核对的真实次数。计数误差 = |算法计数 − 真实次数|。
"""

from __future__ import annotations

import argparse
import csv as csv_module
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import landmarks_io  # noqa: E402
import pipeline as pipeline_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

DEFAULT_CONFIG = os.path.join(ROOT, "configs", "squat.json")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="阶段三：特征 → 平滑 → 计数")
    parser.add_argument("target", help="视频文件或关键点 CSV")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="动作配置文件")
    parser.add_argument("--expected", type=int, default=None, help="人工核对的真实次数")
    parser.add_argument("--down", type=float, default=None, help="覆盖进入阈值 down_threshold")
    parser.add_argument("--up", type=float, default=None, help="覆盖退出阈值 up_threshold")
    parser.add_argument("--no-ema", action="store_true", help="判定层不做 EMA 平滑")
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "data", "processed"))
    return parser.parse_args()


def landmarks_from_video(path: str, pose_config: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
    source = FileVideoSource(path)
    source.open()
    width, height, fps = source.width, source.height, source.fps
    estimator = PoseEstimator.from_config(pose_config)
    pipe = pipeline_module.PosePipeline(estimator, {"hud": False})

    frames: list[int] = []
    times: list[float] = []
    stack: list[np.ndarray] = []
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
    try:
        index = 0
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            result = pipe.step(frame)
            frames.append(index)
            times.append(index / fps)
            stack.append(result.landmarks if result.landmarks is not None else blank)
            index += 1
    finally:
        source.release()
        estimator.close()
    return (np.asarray(frames), np.asarray(times), np.stack(stack), width, height)


def landmarks_from_csv(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
    frames, times, landmarks = landmarks_io.read_landmarks_csv(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.endswith("_landmarks"):
        stem = stem[: -len("_landmarks")]
    reference = os.path.join(ROOT, "data", "raw", f"{stem}.mp4")
    if not os.path.isfile(reference):
        raise FileNotFoundError(
            f"关键点 CSV 里不含画面尺寸，需源视频 {reference} 以取宽高。\n"
            "请把对应源视频放回 data/raw/，或直接以视频为输入重跑。"
        )
    source = FileVideoSource(reference)
    source.open()
    width, height = source.width, source.height
    source.release()
    return frames, times, landmarks, width, height


def save_feature_csv(path: str, frames: np.ndarray, times: np.ndarray,
                     feature_table: dict[str, np.ndarray]) -> None:
    columns = list(feature_table.keys())
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv_module.writer(fh)
        writer.writerow(["frame", "time_s"] + columns)
        for i in range(frames.size):
            row = [int(frames[i]), f"{times[i]:.4f}"]
            for key in columns:
                value = feature_table[key][i]
                row.append("" if not np.isfinite(value) else f"{value:.4f}")
            writer.writerow(row)


def plot_result(path: str, times: np.ndarray, raw: np.ndarray, smoothed: np.ndarray,
                states: np.ndarray, events: list, up_threshold: float, down_threshold: float,
                title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12, 6.4), dpi=130, sharex=True,
        gridspec_kw={"height_ratios": [3, 1]},
    )
    ax1.plot(times, raw, color="#bdc1c6", linewidth=1.1, label="knee angle (raw)")
    ax1.plot(times, smoothed, color="#0b8043", linewidth=2.0, label="smoothed")
    ax1.axhline(up_threshold, color="#d93025", linestyle="--", linewidth=1.0,
                label=f"up threshold {up_threshold:.0f} deg")
    ax1.axhline(down_threshold, color="#1a73e8", linestyle="--", linewidth=1.0,
                label=f"down threshold {down_threshold:.0f} deg")
    if events:
        ax1.scatter([e.time_s for e in events], [e.angle_deg for e in events],
                    color="#d93025", s=42, zorder=5, label=f"rep counted x{len(events)}")
    for k, e in enumerate(events, start=1):
        ax1.annotate(str(k), (e.time_s, e.angle_deg), textcoords="offset points",
                     xytext=(0, 10), ha="center", fontsize=8, color="#d93025")
    ax1.set_ylabel("angle (deg)")
    ax1.set_ylim(30, 200)
    ax1.grid(alpha=0.25)
    ax1.legend(fontsize=8, loc="lower right")
    ax1.set_title(title)

    ax2.step(times, states, where="post", color="#1a73e8", linewidth=1.6)
    ax2.set_yticks([0, 1, 2])
    ax2.set_yticklabels(["unknown", "up", "down"])
    ax2.set_xlabel("time (s)")
    ax2.set_ylabel("state")
    ax2.grid(alpha=0.25)

    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    args = parse_args()
    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]

    counter_config = dict(action_config.get("counter", {}))
    if args.down is not None:
        counter_config["down_threshold"] = args.down
    if args.up is not None:
        counter_config["up_threshold"] = args.up
    smoothing_config = dict(action_config.get("smoothing", {}))
    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary_angle = str(action_config.get("primary_angle", "knee"))

    target = args.target
    stem = os.path.splitext(os.path.basename(target))[0]
    if stem.endswith("_landmarks"):
        stem = stem[: -len("_landmarks")]

    print("=" * 78)
    print(f"阶段三验证：特征 → 平滑 → 计数   [{action_config.get('display_name', stem)}]")
    print("=" * 78)

    if target.lower().endswith(".csv"):
        print(f"输入：关键点 CSV {target}")
        frames, times, landmarks, width, height = landmarks_from_csv(target)
    else:
        print(f"输入：视频 {target}（端到端，含姿态推理）")
        frames, times, landmarks, width, height = landmarks_from_video(target, pose_config)
    print(f"帧数 {frames.size}   画面 {width}x{height}   时长 {times[-1]:.1f}s" if frames.size else "无帧")

    table = features_module.extract_features(landmarks, width, height, vis_min)
    side = features_module.pick_primary_side(table, primary_angle)
    print(f"\n主测侧：{side}（该侧{primary_angle}角有效帧更多）")

    left = table[f"left_{primary_angle}_deg"]
    right = table[f"right_{primary_angle}_deg"]
    fused = features_module.fuse_sides(left, right) if side == "left" else features_module.fuse_sides(right, left)
    table[f"{primary_angle}_deg"] = fused

    smoothed = smoothing_module.smooth_series(
        fused,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=None if args.no_ema else smoothing_config.get("ema_alpha"),
    )
    table[f"{primary_angle}_smoothed_deg"] = smoothed
    valid = int(np.isfinite(smoothed).sum())
    print(f"角度有效帧 {valid}/{frames.size}；原始范围 "
          f"{np.nanmin(fused):.1f}°~{np.nanmax(fused):.1f}°，平滑后 "
          f"{np.nanmin(smoothed):.1f}°~{np.nanmax(smoothed):.1f}°")

    # 两种计数口径各跑一遍，便于在报告里说明差异
    results = {}
    for mode in ("bottom", "recover"):
        cfg = dict(counter_config)
        cfg["count_on"] = mode
        results[mode] = counter_module.HysteresisCounter.from_config(cfg).run(smoothed, times)

    primary = results[counter_config.get("count_on", "bottom")]
    table["state"] = primary.states.astype(np.float64)

    out_csv = os.path.join(args.out_dir, f"{stem}_features.csv")
    save_feature_csv(out_csv, frames, times, table)

    out_png = os.path.join(args.out_dir, "preview", f"{stem}_stage3.png")
    plot_result(
        out_png, times, fused, smoothed, primary.states, primary.events,
        float(counter_config["up_threshold"]), float(counter_config["down_threshold"]),
        f"{stem}  knee angle, hysteresis counting (count_on={counter_config.get('count_on', 'bottom')})",
    )

    print(f"\n阈值：下蹲 < {counter_config['down_threshold']:.0f}°  站起 > {counter_config['up_threshold']:.0f}°  "
          f"最小间隔 {counter_config.get('min_rep_interval_s', 0.5)}s")
    print(f"{'口径':<12}{'计数':>6}   计次时刻(s)")
    print("-" * 78)
    for mode, result in results.items():
        moments = ", ".join(f"{t:.2f}" for t in result.times)
        print(f"{mode:<12}{result.count:>6}   {moments}")

    if args.expected is not None:
        print("-" * 78)
        for mode, result in results.items():
            print(f"口径 {mode:<8} 算法 {result.count} 次 / 人工核对 {args.expected} 次  "
                  f"绝对误差 {abs(result.count - args.expected)}")

    print(f"\n输出：\n  特征表 {out_csv}\n  曲线图 {out_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
