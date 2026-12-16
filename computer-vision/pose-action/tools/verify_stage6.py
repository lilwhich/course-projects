"""阶段六验证：动作质量分析与可视化。

在阶段三（特征 → 平滑 → 计数）之后接一段质量分解：把每次动作拆成
顶端起点 / 底部 / 顶端终点三个时刻，逐次给出各项指标与加权评分。
指标由动作配置文件声明，本脚本不含动作专属逻辑。

用法（项目根目录）：
    # 单段（默认配置 configs/squat.json）
    .venv\\Scripts\\python.exe tools\\verify_stage6.py data/raw/squat_sample.mp4
    # 换动作：改用该动作的配置
    .venv\\Scripts\\python.exe tools\\verify_stage6.py --config configs/pushup.json \\
        data/raw_multi/pushup/push-up_1.mp4
    # 深度改按活动幅度（ROM）口径评分
    .venv\\Scripts\\python.exe tools\\verify_stage6.py data/raw/squat_sample.mp4 --depth-mode rom
    # 批量：跑完目录下全部视频（mp4 与 mov），优先读关键点缓存
    .venv\\Scripts\\python.exe tools\\verify_stage6.py --batch data/raw_multi/squat \\
        --cache data/processed/multi/landmarks_cache

输入 CSV 时须同时存在对应源视频（CSV 不含画面尺寸，取宽高要用）。
"""

from __future__ import annotations

import argparse
import csv as csv_module
import glob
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
import landmarks_io  # noqa: E402
import pipeline as pipeline_module  # noqa: E402
import quality as quality_module  # noqa: E402
import smoothing as smoothing_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402
# 分析链路统一实现于 src/analysis.py，脚本与界面层共用，避免两处各写一遍
from analysis import analyse, aux_names_of, build_aux, landmarks_from_video  # noqa: E402

DEFAULT_CONFIG = os.path.join(ROOT, "configs", "squat.json")
DEFAULT_OUT = os.path.join(ROOT, "data", "processed", "quality")

GRADE_COLORS = {
    "good": "#0b8043",
    "fair": "#1a73e8",
    "marginal": "#f9ab00",
    "poor": "#d93025",
    "na": "#9aa0a6",
}
# 指标配色按声明顺序循环取用
METRIC_PALETTE = ["#1a73e8", "#f9ab00", "#9334e6", "#0b8043", "#d93025"]
# 中文短标签：仅用于终端表格与图例，缺失时回退为列名本身
VALUE_LABELS_ZH = {
    "min_knee_deg": "最低膝角", "stand_knee_deg": "站立膝角", "knee_rom_deg": "下降幅度",
    "trunk_lean_deg": "躯干前倾", "symmetry_deg": "左右差",
    "min_elbow_deg": "最低肘角", "stand_elbow_deg": "撑直肘角", "elbow_rom_deg": "屈肘幅度",
    "bodyline_deg": "身体偏直", "tempo_dev_s": "节奏偏离",
}


# ---------------------------------------------------------------- 输入


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="阶段六：动作质量分析与可视化")
    parser.add_argument("target", nargs="?", help="视频文件或关键点 CSV（单段模式）")
    parser.add_argument("--batch", default=None, help="目录，批量处理其中全部 mp4/mov")
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--cache", default=None, help="关键点 npz 缓存目录（批量模式优先读）")
    parser.add_argument("--exclude", default=None,
                        help="排除清单文件，每行一个文件基名（批量模式跳过，不修改素材）")
    parser.add_argument("--limit", type=int, default=None, help="批量模式只跑前 N 个")
    parser.add_argument("--depth-mode", choices=["absolute", "rom"], default=None,
                        help="深度评分口径：absolute 用绝对关节角，rom 用相对顶端的活动幅度")
    parser.add_argument("--adaptive", action="store_true",
                        help="阈值改由序列自身估计（src/adaptive.py），不用配置文件里的固定值")
    parser.add_argument("--out-dir", default=DEFAULT_OUT)
    return parser.parse_args()



def landmarks_from_csv(path: str):
    frames, times, landmarks = landmarks_io.read_landmarks_csv(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    if stem.endswith("_landmarks"):
        stem = stem[: -len("_landmarks")]
    reference = os.path.join(ROOT, "data", "raw", f"{stem}.mp4")
    if not os.path.isfile(reference):
        raise FileNotFoundError(
            f"关键点 CSV 不含画面尺寸，需源视频 {reference} 提供宽高。\n"
            "请把源视频放回 data/raw/，或直接以视频为输入。"
        )
    source = FileVideoSource(reference)
    source.open()
    width, height = source.width, source.height
    source.release()
    return times, landmarks, width, height


def load_cached(path: str, cache_dir: str):
    """读 npz 缓存；命中返回 (times, landmarks, width, height)，未命中返回 None。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    npz = os.path.join(cache_dir, f"{stem}.npz")
    if not os.path.isfile(npz):
        return None
    with np.load(npz) as data:
        return (
            data["times"].astype(np.float64),
            data["landmarks"].astype(np.float32),
            int(data["width"]),
            int(data["height"]),
        )


def collect_videos(directory: str, exclude: str | None = None) -> list[str]:
    """目录下的全部 mp4 与 mov（俯卧撑素材含 mov，故不能只扫 mp4）。

    exclude 为排除清单文件路径，每行一个文件基名（不含扩展名），
    # 开头为注释。用于剔除素材中的重复件，不修改素材本身。
    """
    found = glob.glob(os.path.join(directory, "*.mp4")) + \
        glob.glob(os.path.join(directory, "*.mov"))
    videos = sorted(found)
    if not exclude:
        return videos
    names = set()
    if os.path.isfile(exclude):
        with open(exclude, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    names.add(line)
    return [v for v in videos
            if os.path.splitext(os.path.basename(v))[0] not in names]


# ---------------------------------------------------------------- 分析




# ---------------------------------------------------------------- 输出


def _fmt(value, width=10, nd=1):
    return f"{value:{width}.{nd}f}" if np.isfinite(value) else f"{'--':>{width}}"


def print_report(name: str, info: dict) -> None:
    report = info["report"]
    counter_config = info["counter_config"]
    metrics = report.metrics
    labels = report.labels()
    pkeys = report.primary_keys()
    value_keys = list(pkeys.values())
    other = [(k, s) for k, s in metrics.items() if k != "depth"]

    scored = "、".join(labels.get(k, k) for k in report.effective_weights)
    ratio_txt = f"{report.view_ratio:.3f}" if np.isfinite(report.view_ratio) else "--"
    print(f"\n{'=' * 110}")
    print(f"{name}   主测关节 {info['primary_angle']}   主测侧 {info['side']}"
          f"   计数 {report.count} 次（口径 {counter_config.get('count_on', 'bottom')}）"
          f"   深度口径 {info['depth_mode']}")
    print(f"髋宽/躯干长 {ratio_txt}（诊断量）   计分项：{scored}")
    thresholds = info.get("thresholds")
    if thresholds is not None:
        print(f"阈值（自适应）：站立 {thresholds.stand_deg:.0f}°  最低 {thresholds.deepest_deg:.0f}°"
              f"  范围 {thresholds.range_deg:.0f}°"
              f"  →  下蹲 < {thresholds.down_threshold:.0f}°  站起 > {thresholds.up_threshold:.0f}°")
    else:
        print(f"阈值（固定）：下蹲 < {float(counter_config.get('down_threshold', 110)):.0f}°"
              f"  站起 > {float(counter_config.get('up_threshold', 150)):.0f}°")
    for key, spec in other:
        if report.informative.get(key, True):
            continue
        rule = spec.get("informative", {})
        reason = ("各次取值接近恒定" if rule.get("kind") == "median_min"
                  else "多数次不可用")
        print(f"  · {labels.get(key, key)}：{reason}，该项无区分力，不计分")
    print("=" * 110)

    head = f"{'#':>3}{'底部时刻':>10}"
    for key in value_keys:
        head += f"{VALUE_LABELS_ZH.get(key, key):>12}"
    for key, _ in other:
        head += f"{VALUE_LABELS_ZH.get(metrics[key].get('column', key), key):>12}"
    head += f"{'单次时长':>10}{'下蹲':>7}{'站起':>7}{'停留':>7}"
    for key in metrics:
        head += f"{labels.get(key, key):>8}"
    head += f"{'总分':>7}{'等级':>8}{'标记':>16}"
    print(head)
    print("-" * 110)
    for rep in report.reps:
        line = f"{rep.index:>3}{_fmt(rep.bottom_time, 10, 2)}"
        for key in value_keys:
            line += _fmt(rep.values.get(key, float("nan")), 12)
        for key, _ in other:
            line += _fmt(rep.values.get(metrics[key].get("column", ""), float("nan")), 12)
        line += _fmt(rep.timings.get("rep_duration_s", float("nan")), 10, 2)
        line += _fmt(rep.timings.get("descent_s", float("nan")), 7, 2)
        line += _fmt(rep.timings.get("ascent_s", float("nan")), 7, 2)
        line += _fmt(rep.timings.get("bottom_dwell_s", float("nan")), 7, 2)
        for key in metrics:
            line += _fmt(rep.scores.get(key, float("nan")), 8, 0)
        line += _fmt(rep.score, 7, 1)
        line += f"{quality_module.GRADE_LABELS_ZH.get(rep.grade, rep.grade):>8}"
        line += f"{','.join(rep.flags):>16}"
        print(line)

    summary = report.summary()
    print("-" * 110)
    counted_txt = ("--" if report.counter_count is None else str(report.counter_count))
    print(f"分段 {summary['reps']} 次（有效 {summary['valid']}，可疑 {summary['flagged']}）"
          f"   计数 {counted_txt} 次（口径 {counter_config.get('count_on', 'bottom')}）"
          f"   平均分 {summary['mean_score']:.1f}")
    start_unobserved = sum(1 for r in report.reps if "start_unobserved" in r.flags)
    if report.counter_count is not None and report.counter_count != summary["reps"]:
        print(f"   分段数比计数多 {summary['reps'] - report.counter_count} 次，"
              f"等于 start_unobserved 分段数 {start_unobserved}"
              f"（视频从动作途中开始，计数器不认首次翻转，该分段已剔出统计）")
    for key, spec in metrics.items():
        col = spec.get("column") if spec.get("kind") != "primary" else pkeys.get("min")
        value = summary["mean_values"].get(col, float("nan"))
        if not np.isfinite(value):
            continue
        tag = "" if report.informative.get(key, True) else "（不计分，仅供参考）"
        print(f"   平均{VALUE_LABELS_ZH.get(col, col)} {value:.1f}"
              f"   可用 {summary['finite_counts'].get(key, 0)}/{summary['valid']} 次{tag}")
    if summary["worst_rep"]:
        print(f"最差一次：第 {summary['worst_rep']} 次，{summary['worst_score']:.1f} 分")
    order = ["good", "fair", "marginal", "poor", "na"]
    bands = "   ".join(
        f"{quality_module.GRADE_LABELS_ZH[k]} {v}"
        for k, v in sorted(summary["grade_counts"].items(),
                           key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
    )
    print(f"等级分布：{bands}")


def write_rep_csv(path: str, name: str, info: dict) -> None:
    report = info["report"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ratio = "" if not np.isfinite(report.view_ratio) else round(report.view_ratio, 4)
    # 被最短停留约束驳回的计次候选：其时刻附近的分段标 rejected=1。
    # 分段由状态序列切出，不感知计数的驳回，故按时刻就近匹配（容差 0.25 s）。
    rejected_times = [e.time_s for e in list(getattr(info["counted"], "rejected", []))]

    def is_rejected(bottom_time: float) -> int:
        if not np.isfinite(bottom_time):
            return 0
        return int(any(abs(bottom_time - rt) <= 0.25 for rt in rejected_times))

    rows = []
    for rep in report.reps:
        row = {"source": name, "plane_ratio": ratio, **rep.as_row(report.config)}
        row["rejected"] = is_rejected(rep.bottom_time)
        rows.append(row)
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv_module.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _metric_colors(report) -> dict:
    return {name: METRIC_PALETTE[i % len(METRIC_PALETTE)]
            for i, name in enumerate(report.metrics)}


def _primary_min(rep, pkeys) -> float:
    return rep.values.get(pkeys.get("min", ""), float("nan"))


def plot_single(path: str, name: str, info: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    report = info["report"]
    ts = np.asarray(info["times"], dtype=np.float64)
    smoothed, fused = info["smoothed"], info["fused"]
    if ts.size != smoothed.size:
        ts = np.arange(smoothed.size, dtype=np.float64)

    counter_config = info["counter_config"]
    up = float(counter_config.get("up_threshold", 150.0))
    down = float(counter_config.get("down_threshold", 110.0))
    pkeys = report.primary_keys()
    angle_name = info["primary_angle"]

    finite = smoothed[np.isfinite(smoothed)]
    lo = float(np.nanmin(finite)) - 15.0 if finite.size else 0.0
    hi = float(np.nanmax(finite)) + 15.0 if finite.size else 200.0

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12.5, 7.0), dpi=130, sharex=True,
        gridspec_kw={"height_ratios": [3, 1.6]},
    )
    ax1.plot(ts, fused, color="#bdc1c6", linewidth=1.0, label=f"{angle_name} angle (raw)")
    ax1.plot(ts, smoothed, color="#0b8043", linewidth=1.9, label="smoothed")
    ax1.axhline(up, color="#d93025", linestyle="--", linewidth=0.9)
    ax1.axhline(down, color="#1a73e8", linestyle="--", linewidth=0.9)
    for rep in report.reps:
        ax1.axvspan(rep.start_time, rep.end_time, color="#1a73e8", alpha=0.055)
        if not np.isfinite(rep.score):
            continue
        y = _primary_min(rep, pkeys)
        marker = "x" if rep.flags else "o"
        ax1.scatter([rep.bottom_time], [y], marker=marker,
                    color=GRADE_COLORS.get(rep.grade, "#333"), s=46, zorder=5)
        ax1.annotate(f"{rep.index}\n{rep.score:.0f}", (rep.bottom_time, y),
                     textcoords="offset points", xytext=(0, 11), ha="center",
                     fontsize=7.5, color=GRADE_COLORS.get(rep.grade, "#333"))
    ax1.set_ylim(lo, hi)
    ax1.set_ylabel(f"{angle_name} angle (deg)")
    ax1.grid(alpha=0.25)
    ax1.legend(fontsize=8, loc="lower right")
    ratio_txt = f"{report.view_ratio:.3f}" if np.isfinite(report.view_ratio) else "--"
    scored = " + ".join(report.effective_weights.keys())
    ax1.set_title(f"{name}   rep segmentation and per-rep score   "
                  f"(hip/torso {ratio_txt}; scored: {scored}; depth by {info['depth_mode']})")

    reps = report.reps
    if reps:
        xs = np.arange(len(reps))
        bottom = np.zeros(len(reps))
        weights = report.effective_weights  # 剔除无区分力项后重新归一化的权重
        colors = _metric_colors(report)
        for key in weights:
            vals = np.array([r.scores.get(key, float("nan")) for r in reps], dtype=np.float64)
            vals = np.where(np.isfinite(vals), vals, 0.0) * float(weights[key])
            ax2.bar(xs, vals, bottom=bottom, width=0.62, color=colors.get(key, "#888"),
                    label=f"{key} (w={weights[key]:.2f})")
            bottom += vals
        for i, rep in enumerate(reps):
            label = f"{rep.score:.0f}" if np.isfinite(rep.score) else "--"
            if rep.flags:
                label += "*"
            ax2.text(i, bottom[i] + 1.8, label, ha="center", fontsize=7.5,
                     color="#d93025" if rep.flags else "#202124")
        ax2.set_xticks(xs)
        ax2.set_xticklabels([str(r.index) for r in reps])
        ax2.set_ylim(0, 112)
        ax2.set_xlabel("rep index  (* = flagged: short / long / partial / start_unobserved)")
        ax2.set_ylabel("weighted score")
        ax2.grid(alpha=0.25, axis="y")
        ax2.legend(fontsize=7.5, ncol=3, loc="upper right")

    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def plot_batch(path: str, rows: list[dict], title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(rows)
    cols = 3
    lines = (n + cols - 1) // cols
    fig, axes = plt.subplots(lines, cols, figsize=(4.4 * cols, 2.6 * lines), dpi=130)
    axes = np.atleast_1d(axes).ravel()
    for ax, row in zip(axes, rows):
        report = row["report"]
        pkeys = report.primary_keys()
        ax.plot(np.asarray(row["times"], dtype=np.float64), row["smoothed"],
                color="#0b8043", linewidth=1.3)
        ax.axhline(float(row["counter_config"].get("down_threshold", 110.0)),
                   color="#1a73e8", linestyle="--", linewidth=0.8)
        for rep in report.reps:
            ax.axvspan(rep.start_time, rep.end_time, color="#1a73e8", alpha=0.06)
            if not np.isfinite(rep.score):
                continue
            marker = "x" if rep.flags else "o"
            ax.scatter([rep.bottom_time], [_primary_min(rep, pkeys)], marker=marker,
                       color=GRADE_COLORS.get(rep.grade, "#333"), s=26, zorder=5)
        finite = row["smoothed"][np.isfinite(row["smoothed"])]
        if finite.size:
            ax.set_ylim(float(finite.min()) - 15.0, float(finite.max()) + 15.0)
        ax.grid(alpha=0.22)
        mean_score = report.mean_score
        title_txt = f"{row['name']}  reps={len(report.reps)}"
        title_txt += f"  mean={mean_score:.0f}" if np.isfinite(mean_score) else "  mean=--"
        ax.set_title(title_txt, fontsize=9)
        ax.set_xlabel("time (s)", fontsize=8)
    for ax in axes[n:]:
        ax.axis("off")
    fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def write_batch_csv(path: str, rows: list[dict]) -> None:
    """汇总表。列名从指标声明推导，故换动作无需改本函数。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    sample = rows[0]["report"]
    metric_names = list(sample.metrics)
    keys = ["name", "plane_ratio", "reps", "valid", "flagged", "counted",
            "rejected_reps", "mean_score"]
    for name in metric_names:
        keys += [f"{name}_scored", f"mean_{name}"]
    keys += ["good", "fair", "marginal", "poor", "worst_rep", "worst_score"]

    def num(value, nd=2):
        return round(float(value), nd) if np.isfinite(value) else ""

    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv_module.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            report = row["report"]
            s = report.summary()
            bands = s["grade_counts"]
            record = {
                "name": row["name"],
                "plane_ratio": num(s["view_ratio"], 3),
                "reps": s["reps"],
                "valid": s["valid"],
                "flagged": s["flagged"],
                "counted": report.counter_count if report.counter_count is not None else "",
                "rejected_reps": len(list(getattr(row.get("counted"), "rejected", []))),
                "mean_score": num(s["mean_score"]),
                "good": bands.get("good", 0), "fair": bands.get("fair", 0),
                "marginal": bands.get("marginal", 0), "poor": bands.get("poor", 0),
                "worst_rep": s["worst_rep"] if s["worst_rep"] else "",
                "worst_score": num(s["worst_score"]),
            }
            for name, spec in report.metrics.items():
                record[f"{name}_scored"] = int(bool(s["informative"].get(name, True)))
                col = (spec.get("column") if spec.get("kind") != "primary"
                       else report.primary_keys().get("min"))
                record[f"mean_{name}"] = num(s["mean_values"].get(col, float("nan")))
            writer.writerow(record)


# ---------------------------------------------------------------- 主流程


def main() -> int:
    args = parse_args()
    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]
    os.makedirs(args.out_dir, exist_ok=True)

    if args.batch:
        videos = collect_videos(args.batch, args.exclude)
        if args.limit:
            videos = videos[: args.limit]
        if not videos:
            print(f"未找到视频：{args.batch}")
            return 1

        stem = os.path.basename(os.path.normpath(args.batch))
        rows = []
        for path in videos:
            cached = load_cached(path, args.cache) if args.cache else None
            if cached is not None:
                times, landmarks, width, height = cached
            else:
                times, landmarks, width, height = landmarks_from_video(path, pose_config)
            info = analyse(landmarks, times, width, height, action_config,
                           args.depth_mode, args.adaptive)
            name = os.path.basename(path)
            info["name"] = name
            rows.append(info)
            print_report(name, info)
            # 批量模式也逐段落一份逐次表，供疲劳趋势与看板复用
            write_rep_csv(
                os.path.join(args.out_dir, f"{stem}_reps",
                             f"{os.path.splitext(name)[0]}.csv"),
                os.path.splitext(name)[0], info)
        mode_tag = "_adaptive" if args.adaptive else ""
        png = os.path.join(args.out_dir, f"{stem}_quality_grid{mode_tag}.png")
        csv_path = os.path.join(args.out_dir, f"{stem}_quality_summary{mode_tag}.csv")
        plot_batch(png, rows,
                   f"Per-rep scores across {stem} clips  "
                   f"(green = smoothed {action_config.get('primary_angle', 'joint')} angle; "
                   f"marker colour = grade; x = flagged rep)")
        write_batch_csv(csv_path, rows)

        scores = [r["report"].mean_score for r in rows]
        finite_scores = [s for s in scores if np.isfinite(s)]
        total_reps = sum(len(r["report"].reps) for r in rows)
        total_counted = sum(int(r["report"].counter_count or 0) for r in rows)
        valid_reps = [rep for r in rows for rep in r["report"].valid_reps]
        print(f"\n{'=' * 110}")
        print(f"批量汇总：视频 {len(rows)} 段，动作合计 {total_counted} 次"
              f"   分段 {total_reps} 次（有效 {len(valid_reps)}，"
              f"可疑 {total_reps - len(valid_reps)}）")
        if total_reps != total_counted:
            print(f"  分段数与计数之差 {total_reps - total_counted}，"
                  f"来自起手未观察到顶端的片段（start_unobserved）")
        if finite_scores:
            print(f"单段平均分 {min(finite_scores):.1f} ~ {max(finite_scores):.1f}"
                  f"（中位 {np.median(finite_scores):.1f}）")
        all_scores = [rep.score for rep in valid_reps if np.isfinite(rep.score)]
        if all_scores:
            print(f"逐次平均分 {np.mean(all_scores):.1f}（{len(all_scores)} 次有效）")
        pkeys = rows[0]["report"].primary_keys()
        key = pkeys.get("min")
        depths = [rep.values.get(key, float("nan")) for rep in valid_reps]
        depths = [d for d in depths if np.isfinite(d)]
        if depths:
            print(f"{VALUE_LABELS_ZH.get(key, key)}分布 {min(depths):.1f}° ~ {max(depths):.1f}°"
                  f"（中位 {np.median(depths):.1f}°）")
        from collections import Counter
        scored_sets = Counter(
            "+".join(sorted(r["report"].effective_weights)) for r in rows
        )
        print("计分项组合分布：" + "、".join(f"{k} {v} 段" for k, v in scored_sets.items()))
        print(f"\n输出：\n  汇总表 {csv_path}\n  网格图 {png}")
        return 0

    if not args.target:
        print("需要给出目标文件，或用 --batch <目录>")
        return 1

    target = args.target
    stem = os.path.splitext(os.path.basename(target))[0]
    if stem.endswith("_landmarks"):
        stem = stem[: -len("_landmarks")]
    print("=" * 110)
    print(f"阶段六验证：动作质量分析与可视化   [{action_config.get('display_name', stem)}]")
    print("=" * 110)

    if target.lower().endswith(".csv"):
        print(f"输入：关键点 CSV {target}")
        times, landmarks, width, height = landmarks_from_csv(target)
    else:
        print(f"输入：视频 {target}（端到端，含姿态推理）")
        times, landmarks, width, height = landmarks_from_video(target, pose_config)
    print(f"帧数 {times.size}   画面 {width}x{height}   时长 {times[-1]:.1f}s"
          if times.size else "无帧")

    info = analyse(landmarks, times, width, height, action_config,
                   args.depth_mode, args.adaptive)
    print_report(stem, info)

    mode_tag = "_adaptive" if args.adaptive else ""
    out_csv = os.path.join(args.out_dir, f"{stem}_reps{mode_tag}.csv")
    out_png = os.path.join(args.out_dir, f"{stem}_quality{mode_tag}.png")
    write_rep_csv(out_csv, stem, info)
    plot_single(out_png, stem, info)

    print(f"\n输出：\n  逐次表 {out_csv}\n  曲线图 {out_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
