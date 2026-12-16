"""关键点缓存批量生成。

对目录下全部 mp4/mov 跑一遍姿态推理，把关键点序列落盘为 npz，供
计数、质量分析、人工点数复核共用。缓存命中即跳过，可反复执行。

缓存格式与 tools/research/squat_multivideo.py 一致：
    landmarks (N,33,4) float32 / times (N,) float64 / width / height / fps / infer_fps

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\build_landmark_cache.py \\
        --input data/raw_multi/pushup \\
        --cache data/processed/pushup/landmarks_cache \\
        --exclude data/processed/pushup/exclude.txt

--exclude 指向一个文本文件，每行一个文件基名（不含扩展名），# 开头为注释。
未被排除的文件才会推理。
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
import time

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402


def read_exclude(path: str | None) -> set:
    """读排除清单。空行与 # 开头行忽略。"""
    if not path or not os.path.isfile(path):
        return set()
    names = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                names.add(line)
    return names


def collect_videos(directory: str) -> list:
    found = glob.glob(os.path.join(directory, "*.mp4")) + \
        glob.glob(os.path.join(directory, "*.mov"))
    return sorted(found)


def build_one(path: str, cache_dir: str, pose_config: dict) -> dict:
    """跑一段视频并落盘缓存，返回统计信息。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    npz = os.path.join(cache_dir, f"{stem}.npz")

    source = FileVideoSource(path)
    source.open()
    width, height, fps = source.width, source.height, source.fps
    estimator = PoseEstimator.from_config(pose_config)

    times: list = []
    stack: list = []
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
    index = 0
    t0 = time.perf_counter()
    try:
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            result = estimator.process(frame)
            times.append(index / fps)
            stack.append(result if result is not None else blank)
            index += 1
    finally:
        source.release()
        estimator.close()
    elapsed = time.perf_counter() - t0

    landmarks = np.stack(stack)
    detected = int(np.isfinite(landmarks[:, :, :2]).all(axis=(1, 2)).sum())
    os.makedirs(cache_dir, exist_ok=True)
    np.savez_compressed(
        npz,
        landmarks=landmarks.astype(np.float32), times=np.asarray(times, dtype=np.float64),
        width=width, height=height, fps=fps,
        infer_fps=landmarks.shape[0] / max(elapsed, 1e-9),
    )
    return {
        "frames": int(landmarks.shape[0]), "detected": detected,
        "fps": float(fps), "size": f"{width}x{height}",
        "infer_fps": float(landmarks.shape[0] / max(elapsed, 1e-9)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="关键点缓存批量生成")
    parser.add_argument("--input", required=True, help="素材目录")
    parser.add_argument("--cache", required=True, help="npz 缓存输出目录")
    parser.add_argument("--exclude", default=None, help="排除清单文件（每行一个基名）")
    parser.add_argument("--force", action="store_true", help="已有缓存也重算")
    parser.add_argument("--model-complexity", type=int, default=None,
                        help="覆盖 configs/pose.json 的档位（0/1/2）")
    args = parser.parse_args()

    pose_config = config_module.load_pose_config()["pose"]
    if args.model_complexity is not None:
        pose_config["model_complexity"] = int(args.model_complexity)

    excluded = read_exclude(args.exclude)
    videos = collect_videos(args.input)
    if not videos:
        print(f"未找到视频：{args.input}")
        return 1

    print(f"素材目录 {args.input}")
    print(f"缓存目录 {args.cache}")
    print(f"候选 {len(videos)} 段，排除清单 {len(excluded)} 个基名")
    print("=" * 100)
    print(f"{'文件':32s}{'帧数':>7s}{'检出率':>9s}{'推理帧率':>10s}{'时长':>8s}  状态")
    print("-" * 100)

    done = skipped = excluded_n = failed = 0
    tot_frames = tot_detected = 0
    for path in videos:
        stem = os.path.splitext(os.path.basename(path))[0]
        if stem in excluded:
            print(f"{stem:32s}{'':>7s}{'':>9s}{'':>10s}{'':>8s}  排除")
            excluded_n += 1
            continue
        npz = os.path.join(args.cache, f"{stem}.npz")
        if os.path.isfile(npz) and not args.force:
            with np.load(npz) as data:
                n = int(data["landmarks"].shape[0])
                det = int(np.isfinite(data["landmarks"][:, :, :2]).all(axis=(1, 2)).sum())
                fps = float(data["fps"])
            print(f"{stem:32s}{n:>7d}{100.0 * det / max(n, 1):>8.1f}%{'':>10s}"
                  f"{n / max(fps, 1e-9):>7.1f}s  缓存命中")
            skipped += 1
            tot_frames += n
            tot_detected += det
            continue
        info = build_one(path, args.cache, pose_config)
        n, det = info["frames"], info["detected"]
        print(f"{stem:32s}{n:>7d}{100.0 * det / max(n, 1):>8.1f}%"
              f"{info['infer_fps']:>9.1f}f/s{n / max(info['fps'], 1e-9):>7.1f}s  完成")
        done += 1
        tot_frames += n
        tot_detected += det

    print("-" * 100)
    print(f"新算 {done} 段，缓存命中 {skipped} 段，排除 {excluded_n} 段，失败 {failed} 段")
    if tot_frames:
        print(f"合计 {tot_frames} 帧，关键点检出 {100.0 * tot_detected / tot_frames:.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
