"""多素材深蹲计数实验。

目的：检验阶段三的阈值与状态机在**跨人、跨机位、跨画幅**素材上的稳定性。
用到的 12 段深蹲视频来自公开训练集，拍摄者、机位、画幅互不相同，
与之前单段竖屏素材形成对照——单段素材上计数为 0 误差不能说明泛化能力。

两件事同时被检验：
  1. 计数是否稳定（自动计数与目视核对值比对，核对值由本脚本导出曲线图后人工确认）
  2. 归一化坐标直接算角度会失真这一铁律在横屏素材上的表现

运行：
    .venv\\Scripts\\python.exe tools\\research\\squat_multivideo.py             # 全部视频
    .venv\\Scripts\\python.exe tools\\research\\squat_multivideo.py --limit 3   # 只跑前 3 个
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import sys
import time

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import counter as counter_module  # noqa: E402
import features as features_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

DEFAULT_CONFIG = os.path.join(ROOT, "configs", "squat.json")
RAW_DIR = os.path.join(ROOT, "data", "raw_multi", "squat")
OUT_DIR = os.path.join(ROOT, "data", "processed", "multi")


def analyse(path: str, estimator: PoseEstimator, action_config: dict,
            pose_config: dict, cache_dir: str | None = None) -> dict:
    """跑一遍单个视频，返回统计字典。

    cache_dir 非空时把关键点序列落盘为 npz。阈值扫描等后续实验可直接读缓存，
    不必重复推理——单段视频推理耗时与视频长度成正比，缓存省下的是主要成本。
    """
    source = FileVideoSource(path)
    source.open()
    width, height, fps, total = source.width, source.height, source.fps, source.frame_count
    frames, times, stack = [], [], []
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)

    t0 = time.perf_counter()
    index = 0
    try:
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            landmarks = estimator.process(frame)
            frames.append(index)
            times.append(index / fps)
            stack.append(landmarks if landmarks is not None else blank)
            index += 1
    finally:
        source.release()
    elapsed = time.perf_counter() - t0

    frames = np.asarray(frames)
    times = np.asarray(times)
    landmarks = np.stack(stack)
    detected = int(np.isfinite(landmarks[:, :, :2]).all(axis=(1, 2)).sum())

    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        np.savez_compressed(
            os.path.join(cache_dir, os.path.splitext(os.path.basename(path))[0] + ".npz"),
            landmarks=landmarks.astype(np.float32), times=times.astype(np.float64),
            width=width, height=height, fps=fps, infer_fps=frames.size / max(elapsed, 1e-9),
        )

    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary_angle = str(action_config.get("primary_angle", "knee"))
    smoothing_config = dict(action_config.get("smoothing", {}))

    table = features_module.extract_features(landmarks, width, height, vis_min)
    side = features_module.pick_primary_side(table, primary_angle)
    left = table[f"left_{primary_angle}_deg"]
    right = table[f"right_{primary_angle}_deg"]
    fused = features_module.fuse_sides(left, right) if side == "left" \
        else features_module.fuse_sides(right, left)
    smoothed = smoothing_module.smooth_series(
        fused,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=smoothing_config.get("ema_alpha"),
    )

    counter_config = dict(action_config.get("counter", {}))
    counts = {}
    events = {}
    for mode in ("bottom", "recover"):
        cfg = dict(counter_config)
        cfg["count_on"] = mode
        result = counter_module.HysteresisCounter.from_config(cfg).run(smoothed, times)
        counts[mode] = result.count
        events[mode] = result.events

    # 同一序列在「归一化坐标直接算角度」下的对照：验证归一化坐标不可直接算角度
    naive = naive_angle_series(landmarks, side, primary_angle)

    return {
        "name": os.path.basename(path),
        "width": width, "height": height, "fps": fps,
        "frames": int(frames.size), "declared": int(total),
        "duration": float(times[-1]) if times.size else 0.0,
        "detected": detected,
        "infer_fps": frames.size / elapsed if elapsed > 0 else 0.0,
        "side": side,
        "min_raw": float(np.nanmin(fused)) if np.isfinite(fused).any() else float("nan"),
        "max_raw": float(np.nanmax(fused)) if np.isfinite(fused).any() else float("nan"),
        "min_smooth": float(np.nanmin(smoothed)) if np.isfinite(smoothed).any() else float("nan"),
        "max_smooth": float(np.nanmax(smoothed)) if np.isfinite(smoothed).any() else float("nan"),
        "count_bottom": counts["bottom"],
        "count_recover": counts["recover"],
        # 与 fused 逐帧对比：同一帧、同一侧，唯一差别是坐标是否还原为像素
        "naive_max_gap": float(np.nanmax(np.abs(fused - naive)))
        if np.isfinite(fused).any() and np.isfinite(naive).any() else float("nan"),
        "naive_mean_gap": float(np.nanmean(np.abs(fused - naive)))
        if np.isfinite(fused).any() and np.isfinite(naive).any() else float("nan"),
        "_times": times, "_fused": fused, "_smoothed": smoothed,
        "_events": events["bottom"],
    }


def naive_angle_series(landmarks: np.ndarray, side: str, angle: str) -> np.ndarray:
    """错误做法：不还原像素坐标，直接把归一化坐标代入夹角公式。

    x、y 分别按图像宽、高归一化，直接使用等于把画面横向压缩了 height/width 倍。
    与 fused 逐帧对比即可量出失真幅度。横竖屏素材的宽高比差距越大，失真越大。
    """
    pts = np.asarray(landmarks[..., :2], dtype=np.float64)
    shoulder, elbow, wrist, hip, knee, ankle, foot = features_module.MIRROR[side]
    joint = {"knee": (hip, knee, ankle), "hip": (shoulder, hip, knee),
             "ankle": (knee, ankle, foot), "elbow": (shoulder, elbow, wrist)}[angle]
    a, vertex, b = joint
    u = pts[:, a] - pts[:, vertex]
    v = pts[:, b] - pts[:, vertex]
    nu = np.linalg.norm(u, axis=-1)
    nv = np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = np.clip(np.sum(u * v, axis=-1) / (nu * nv), -1.0, 1.0)
    return np.degrees(np.arccos(cosine))


def plot_grid(rows: list[dict], path: str, up: float, down: float) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(rows)
    cols = 3
    lines = (n + cols - 1) // cols
    fig, axes = plt.subplots(lines, cols, figsize=(4.2 * cols, 2.5 * lines), dpi=130)
    axes = np.atleast_1d(axes).ravel()
    for ax, row in zip(axes, rows):
        ax.plot(row["_times"], row["_fused"], color="#bdc1c6", linewidth=0.8)
        ax.plot(row["_times"], row["_smoothed"], color="#0b8043", linewidth=1.5)
        ax.axhline(up, color="#d93025", linestyle="--", linewidth=0.8)
        ax.axhline(down, color="#1a73e8", linestyle="--", linewidth=0.8)
        for k, e in enumerate(row["_events"], start=1):
            ax.scatter([e.time_s], [e.angle_deg], color="#d93025", s=26, zorder=5)
            ax.annotate(str(k), (e.time_s, e.angle_deg), textcoords="offset points",
                        xytext=(0, 7), ha="center", fontsize=7, color="#d93025")
        ax.set_ylim(20, 200)
        ax.grid(alpha=0.22)
        ax.set_title(f"{row['name']}  reps={row['count_bottom']}", fontsize=9)
        ax.set_xlabel("time (s)", fontsize=8)
    for ax in axes[n:]:
        ax.axis("off")
    fig.suptitle("Squat knee angle and reps across 12 clips  "
                 "(gray=raw, green=smoothed, red=counted)", fontsize=11)
    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="多素材深蹲计数实验")
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--raw-dir", default=RAW_DIR)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--cache", default=os.path.join(OUT_DIR, "landmarks_cache"),
                        help="关键点 npz 缓存目录；置空字符串则关闭缓存")
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]
    counter_config = dict(action_config.get("counter", {}))

    videos = sorted(glob.glob(os.path.join(args.raw_dir, "*.mp4")))
    if args.limit:
        videos = videos[: args.limit]
    if not videos:
        print(f"未找到视频：{args.raw_dir}")
        return 1

    os.makedirs(args.out_dir, exist_ok=True)
    estimator = PoseEstimator.from_config(pose_config)

    rows = []
    print(f"{'视频':22s}{'画面':>11s}{'帧数':>7s}{'检出率':>8s}{'推理fps':>9s}"
          f"{'平滑区间':>16s}{'bottom':>8s}{'recover':>9s}")
    print("-" * 96)
    try:
        for path in videos:
            row = analyse(path, estimator, action_config, pose_config, args.cache or None)
            rows.append(row)
            rate = row["detected"] / max(row["frames"], 1) * 100
            print(f"{row['name']:22s}{row['width']}x{row['height']:<6d}{row['frames']:7d}"
                  f"{rate:7.1f}%{row['infer_fps']:9.1f}"
                  f"{row['min_smooth']:7.1f}~{row['max_smooth']:<7.1f}"
                  f"{row['count_bottom']:8d}{row['count_recover']:9d}")
    finally:
        estimator.close()

    png = os.path.join(args.out_dir, "squat_multivideo_grid.png")
    plot_grid(rows, png, float(counter_config["up_threshold"]),
              float(counter_config["down_threshold"]))

    # 汇总 CSV
    csv_path = os.path.join(args.out_dir, "squat_multivideo.csv")
    keys = [k for k in rows[0] if not k.startswith("_")]
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in keys})

    print("-" * 96)
    print(f"视频数 {len(rows)}  合计帧数 {sum(r['frames'] for r in rows)}  "
          f"合计时长 {sum(r['duration'] for r in rows)/60:.1f} 分钟")
    print(f"bottom 计数区间 {min(r['count_bottom'] for r in rows)}~"
          f"{max(r['count_bottom'] for r in rows)}；"
          f"recover 计数区间 {min(r['count_recover'] for r in rows)}~"
          f"{max(r['count_recover'] for r in rows)}")
    diffs = [abs(r["count_bottom"] - r["count_recover"]) for r in rows]
    print(f"两种口径不一致的视频数：{sum(d > 0 for d in diffs)}/{len(rows)}")
    naive_err = [r["naive_max_gap"] for r in rows]
    print(f"归一化坐标直接算角度的逐帧失真：最大 {np.nanmax(naive_err):.1f}°  "
          f"中位 {np.nanmedian(naive_err):.1f}°  （按宽高比 {rows[0]['width']}/"
          f"{rows[0]['height']} = {rows[0]['width']/rows[0]['height']:.2f} 推算）")
    print(f"\n输出：\n  汇总表 {csv_path}\n  曲线图 {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
