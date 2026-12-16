"""阶段二验证：视频源 → 姿态估计 → 骨架叠加 的最小闭环。

本阶段只做「能看见骨架」，不算角度、不写计数、不碰 GUI 与数据库。
目的有二：确认整条链路通；实测单帧推理耗时，给出 FPS 上限的实测依据。

用法（在项目根目录）：
    .venv\\Scripts\\python.exe tools\\verify_stage2.py                      # 跑 data/raw 下全部 mp4
    .venv\\Scripts\\python.exe tools\\verify_stage2.py data/raw/squat_sample.mp4
    .venv\\Scripts\\python.exe tools\\verify_stage2.py --max-frames 60      # 快速冒烟
    .venv\\Scripts\\python.exe tools\\verify_stage2.py --model-complexity 0 # 换模型档位
    .venv\\Scripts\\python.exe tools\\verify_stage2.py 0                    # 摄像头实时（按 q 退出由 GUI 阶段实现）
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

# 抑制 mediapipe/glog 的 INFO 噪声，须在 import 之前设置
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import config as config_module  # noqa: E402
import pipeline as pipeline_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import open_video_source  # noqa: E402

# 动作优先级：深蹲优先，故按此顺序处理
PRIORITY_KEYWORDS = ["squat", "bench", "pushup", "pullup"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="阶段二最小闭环验证")
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="视频文件路径、或摄像头序号（如 0）；缺省则跑 data/raw 下全部 mp4",
    )
    parser.add_argument("--max-frames", type=int, default=None, help="最多处理帧数，便于快速冒烟")
    parser.add_argument("--model-complexity", type=int, default=None, choices=[0, 1, 2],
                        help="0=lite 1=full 2=heavy，覆盖配置文件")
    parser.add_argument("--config", default=None, help="姿态配置文件路径")
    parser.add_argument("--out-dir", default=os.path.join(ROOT, "data", "processed"),
                        help="输出目录")
    parser.add_argument("--no-hud", action="store_true", help="不在画面上叠加状态栏")
    parser.add_argument("--no-csv", action="store_true", help="不导出关键点 CSV")
    return parser.parse_args()


def collect_targets(target: str | None) -> list[str]:
    if target is not None:
        return [target]
    raw_dir = os.path.join(ROOT, "data", "raw")
    files = [p for p in glob.glob(os.path.join(raw_dir, "*.mp4")) if os.path.isfile(p)]

    def sort_key(path: str) -> tuple[int, str]:
        name = os.path.basename(path).lower()
        rank = next((i for i, kw in enumerate(PRIORITY_KEYWORDS) if kw in name), len(PRIORITY_KEYWORDS))
        return rank, name

    return sorted(files, key=sort_key)


def main() -> int:
    args = parse_args()

    config = config_module.load_pose_config(args.config)
    if args.model_complexity is not None:
        config["pose"]["model_complexity"] = args.model_complexity
    if args.no_hud:
        config["draw"]["hud"] = False

    targets = collect_targets(args.target)
    if not targets:
        print(f"未找到可处理的视频，请先放入 {os.path.join(ROOT, 'data', 'raw')}")
        return 1

    print("=" * 78)
    print("阶段二验证：视频源 → 姿态估计 → 骨架叠加")
    print(f"mediapipe Pose  model_complexity = {config['pose']['model_complexity']}"
          f"   smooth = {config['pose']['smooth_landmarks']}")
    print(f"输出目录 {args.out_dir}")
    print("=" * 78)

    summary: list[dict] = []
    estimator = PoseEstimator.from_config(config["pose"])
    try:
        pipe = pipeline_module.PosePipeline(estimator, config["draw"])
        for target in targets:
            source = open_video_source(target)
            source.open()
            print(f"\n[{source.name}] {source.width}x{source.height} "
                  f"{source.fps:.2f}fps 共 {source.frame_count or '?'} 帧")
            stem = os.path.splitext(os.path.basename(getattr(source, "path", source.name)))[0]
            out_video = os.path.join(args.out_dir, f"{stem}_pose.mp4")
            out_csv = None if args.no_csv else os.path.join(args.out_dir, f"{stem}_landmarks.csv")

            stats = pipe.run_to_video(
                source,
                out_video=out_video,
                out_csv=out_csv,
                max_frames=args.max_frames,
                output_max_side=config["runtime"]["output_max_side"],
                progress_every=config["runtime"]["progress_every"],
            )
            source.release()
            summary.append(stats)
    finally:
        estimator.close()

    print("\n" + "=" * 78)
    print("统计汇总")
    print("=" * 78)
    header = f"{'源':<24}{'帧数':>6}{'检出率':>9}{'推理均值':>10}{'P95':>9}{'吞吐':>9}"
    print(header)
    print("-" * 78)
    for s in summary:
        print(f"{s['source']:<24}{s['frames']:>6}{s['detect_rate'] * 100:>8.1f}%"
              f"{s['infer_mean_ms']:>9.1f}ms{s['infer_p95_ms']:>8.1f}ms{s['throughput_fps']:>8.1f}fps")
    if summary:
        total_frames = sum(s["frames"] for s in summary)
        total_time = sum(s["elapsed_s"] for s in summary)
        print("-" * 78)
        print(f"合计 {total_frames} 帧，耗时 {total_time:.1f}s，"
              f"端到端 {total_frames / total_time:.1f} fps")
    print("\n输出文件：")
    for s in summary:
        print(f"  视频 {s['out_video']}")
        if s["out_csv"]:
            print(f"  关键点 {s['out_csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
