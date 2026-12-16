"""关键点置信度热力图。

把 33 个关键点的可见度（visibility）按时间为横轴画成热力图，回答一个问题：
**这段素材里，参与计算的部位在哪些时刻不可靠？**

用途有三：
  1. 解释质量分析里「某次被剔除」的物理原因——是动作不标准，还是关键点没测到；
  2. 分析新素材前先判断可用性（机位、遮挡、出画）；
  3. 报告里为「结论只在这些区间可信」提供依据。

图上同时标出：该动作实际参与计算的关键点（按配置的主测角推断）、姿态完全丢失
的帧、以及主测角序列（叠在最上方一条）。

文字一律英文——matplotlib 内置字体不含中文字形。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_confidence_heatmap.py \\
        --video data/raw/pullup_self_1.mp4 --cache data/processed/sample/landmarks_cache \\
        --config configs/pullup.json --out data/processed/self/pullup_self_1_confidence.png
    # 也可直接读阶段二导出的关键点 CSV
    .venv\\Scripts\\python.exe tools\\make_confidence_heatmap.py \\
        --csv data/processed/self/squat_self_1_landmarks.csv --config configs/squat.json ...
"""

from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import features as features_module  # noqa: E402
import landmarks_io  # noqa: E402
import skeleton  # noqa: E402
import smoothing as smoothing_module  # noqa: E402

# 主测角 → 参与计算的关键点（左、右各一列）
ANGLE_POINTS = {
    "knee": ((skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE),
             (skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE, skeleton.RIGHT_ANKLE)),
    "elbow": ((skeleton.LEFT_SHOULDER, skeleton.LEFT_ELBOW, skeleton.LEFT_WRIST),
              (skeleton.RIGHT_SHOULDER, skeleton.RIGHT_ELBOW, skeleton.RIGHT_WRIST)),
    "hip": ((skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_KNEE),
            (skeleton.RIGHT_SHOULDER, skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE)),
    "body": ((skeleton.LEFT_SHOULDER, skeleton.LEFT_HIP, skeleton.LEFT_ANKLE),
             (skeleton.RIGHT_SHOULDER, skeleton.RIGHT_HIP, skeleton.RIGHT_ANKLE)),
}
TRUNK_POINTS = (skeleton.LEFT_SHOULDER, skeleton.RIGHT_SHOULDER,
                skeleton.LEFT_HIP, skeleton.RIGHT_HIP)


def load_csv(path: str):
    frames, times, landmarks = landmarks_io.read_landmarks_csv(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.endswith("_landmarks"):
        stem = stem[: -len("_landmarks")]
    reference = os.path.join(ROOT, "data", "raw", f"{stem}.mp4")
    if not os.path.isfile(reference):
        # 尺寸只影响角度计算，热力图用不到；退回一个占位尺寸
        return times, landmarks, 1, 1
    from video_source import FileVideoSource
    source = FileVideoSource(reference)
    source.open()
    width, height = source.width, source.height
    source.release()
    return times, landmarks, width, height


def load_cache(cache_dir: str, stem: str):
    npz = os.path.join(cache_dir, f"{stem}.npz")
    if not os.path.isfile(npz):
        return None
    with np.load(npz) as blob:
        return (blob["times"].astype(np.float64), blob["landmarks"].astype(np.float64),
                int(blob["width"]), int(blob["height"]))


def main() -> int:
    parser = argparse.ArgumentParser(description="关键点置信度热力图")
    parser.add_argument("--csv", default=None, help="阶段二导出的关键点 CSV")
    parser.add_argument("--video", default=None, help="视频（配合 --cache 使用）")
    parser.add_argument("--cache", default=None)
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--vis-threshold", type=float, default=None,
                        help="可见度阈值，默认取配置的 visibility_threshold")
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    vis_min = float(args.vis_threshold if args.vis_threshold is not None
                    else action_config.get("visibility_threshold", 0.5))
    primary = str(action_config.get("primary_angle", "knee"))

    if args.csv:
        times, landmarks, width, height = load_csv(args.csv)
        name = os.path.splitext(os.path.basename(args.csv))[0].replace("_landmarks", "")
    elif args.video and args.cache:
        stem = os.path.splitext(os.path.basename(args.video))[0]
        loaded = load_cache(args.cache, stem)
        if loaded is None:
            print(f"缺少缓存 {os.path.join(args.cache, stem + '.npz')}")
            return 1
        times, landmarks, width, height = loaded
        name = stem
    else:
        print("需要 --csv，或同时给出 --video 与 --cache")
        return 1

    vis = landmarks[:, :, 3]                     # (N, 33)
    finite = np.isfinite(landmarks[:, :, :2]).all(axis=2)
    lost = ~finite                               # 姿态完全丢失的帧
    # 丢失帧没有可见度，置为 0 以便在热力图上显示为暗带
    vis = np.where(finite, vis, 0.0)

    # 主测角序列（叠在最上一条）
    smooth_cfg = dict(action_config.get("smoothing", {}))
    table = features_module.extract_features(landmarks, width, height, vis_min)
    side = features_module.pick_primary_side(table, primary)
    left, right = table[f"left_{primary}_deg"], table[f"right_{primary}_deg"]
    fused = (features_module.fuse_sides(left, right) if side == "left"
             else features_module.fuse_sides(right, left))
    smoothed = smoothing_module.smooth_series(
        fused, int(smooth_cfg.get("median_window", 5)),
        int(smooth_cfg.get("sigma_window", 7)), float(smooth_cfg.get("n_sigma", 2.0)),
        smooth_cfg.get("ema_alpha"))

    key_points = set(TRUNK_POINTS)
    for pair in ANGLE_POINTS.get(primary, ()):
        key_points.update(pair)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax0, ax1) = plt.subplots(
        2, 1, figsize=(13.0, 9.0), dpi=130, sharex=True,
        gridspec_kw={"height_ratios": [1.15, 5.4]})
    extent = [float(times[0]), float(times[-1]), skeleton.NUM_LANDMARKS - 0.5, -0.5]

    finite_angle = smoothed[np.isfinite(smoothed)]
    if finite_angle.size:
        ax0.plot(times, smoothed, color="#0b8043", linewidth=1.4)
        ax0.set_ylim(float(finite_angle.min()) - 10, float(finite_angle.max()) + 10)
    ax0.set_ylabel(f"{primary} angle (deg)")
    ax0.grid(alpha=0.25)
    ax0.set_title(f"{args.title or name}   keypoint visibility over time"
                  f"   (visibility threshold {vis_min:.2f}; scored side: {side})")

    im = ax1.imshow(vis.T, aspect="auto", origin="upper", extent=extent,
                    cmap="magma", vmin=0.0, vmax=1.0, interpolation="nearest")
    ax1.set_xlabel("time (s)")
    ax1.set_ylabel("landmark index")
    ax1.set_yticks(range(skeleton.NUM_LANDMARKS))
    ax1.set_yticklabels([f"{i} {n}" for i, n in enumerate(skeleton.LANDMARK_NAMES)],
                        fontsize=6.2)
    # 参与该动作计算的关键点：右侧加粗标记
    for index in sorted(key_points):
        ax1.text(extent[1] * 1.002, index, "◀", color="#1a73e8", fontsize=7,
                 va="center", ha="left", clip_on=False)
    lost_cols = np.where(lost.any(axis=1))[0]
    for index in lost_cols:
        ax1.axvline(float(times[index]), color="#00e5ff", linewidth=0.5, alpha=0.5)
    bar = fig.colorbar(im, ax=ax1, pad=0.02, fraction=0.028)
    bar.set_label("visibility", fontsize=8)

    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    fig.savefig(args.out)
    plt.close(fig)

    # ---- 统计
    frames_n = times.size
    below = (vis < vis_min)                       # (N,33)
    print("=" * 88)
    print(f"{name}   {frames_n} 帧   主测角 {primary}   主测侧 {side}   阈值 {vis_min:.2f}")
    print("=" * 88)
    print(f"姿态完全丢失帧：{int(lost.any(axis=1).sum())}")
    rate = below.mean(axis=0)
    order = np.argsort(-rate)
    print(f"\n{'关键点':<22}{'低于阈值帧占比':>16}{'是否参与计算':>14}")
    for index in order[:12]:
        used = "是" if int(index) in key_points else "—"
        print(f"{str(index) + ' ' + skeleton.LANDMARK_NAMES[index]:<22}"
              f"{rate[index] * 100:>15.1f}%{used:>14}")
    key_rate = float(np.mean([rate[i] for i in sorted(key_points)]))
    print(f"\n参与本动作计算的关键点（{len(key_points)} 个）平均低于阈值比例 "
          f"{key_rate * 100:.1f}%")
    worst = max(sorted(key_points), key=lambda i: rate[i])
    print(f"其中最差：{worst} {skeleton.LANDMARK_NAMES[worst]}  {rate[worst] * 100:.1f}%")
    print(f"\n输出：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
