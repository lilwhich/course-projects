"""模型档位基准测试（临时脚本，非正式模块）。

mediapipe Pose 的 model_complexity 取 0/1/2 分别对应 lite / full / heavy
三个网络规模。本脚本在同一素材上依次跑三档，测量模型加载耗时、单帧推理
耗时分布与关键点检出率，为报告提供「精度—速度」权衡的实测数据。

说明：检出率只是精度的粗代理指标（衡量「有没有检出人体」），
真正的姿态精度需要用带标注的数据计算关键点误差，留待实验章节。

用法：
    .venv\\Scripts\\python.exe tools\\research\\bench_models.py
    .venv\\Scripts\\python.exe tools\\research\\bench_models.py --max-frames 120
"""

from __future__ import annotations

import argparse
import os
import sys
import time

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

LEVEL_NAMES = {0: "lite", 1: "full", 2: "heavy"}


def bench_once(video: str, complexity: int, max_frames: int | None) -> dict:
    load_start = time.perf_counter()
    estimator = PoseEstimator(model_complexity=complexity)
    load_ms = (time.perf_counter() - load_start) * 1000.0

    source = FileVideoSource(video)
    source.open()
    total = source.frame_count

    infer_times: list[float] = []
    frames = 0
    detected = 0
    try:
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            t0 = time.perf_counter()
            landmarks = estimator.process(frame)
            infer_times.append((time.perf_counter() - t0) * 1000.0)
            frames += 1
            detected += int(landmarks is not None)
            if max_frames and frames >= max_frames:
                break
    finally:
        source.release()
        estimator.close()

    arr = np.asarray(infer_times, dtype=np.float64)
    return {
        "complexity": complexity,
        "level": LEVEL_NAMES[complexity],
        "load_ms": load_ms,
        "frames": frames,
        "source_frames": total,
        "detect_rate": detected / frames if frames else 0.0,
        "mean_ms": float(arr.mean()),
        "p50_ms": float(np.percentile(arr, 50)),
        "p95_ms": float(np.percentile(arr, 95)),
        "max_fps": 1000.0 / float(arr.mean()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="MediaPipe Pose 模型档位基准测试")
    parser.add_argument("--video", default=os.path.join(ROOT, "data", "raw", "squat_sample.mp4"))
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--repeat", type=int, default=1, help="每档重复轮数，取均值以降低抖动")
    args = parser.parse_args()

    print("=" * 82)
    print(f"模型档位基准测试  素材 {os.path.basename(args.video)}"
          f"  重复 {args.repeat} 轮")
    print("=" * 82)

    rows: list[dict] = []
    for complexity in (0, 1, 2):
        for round_index in range(args.repeat):
            stats = bench_once(args.video, complexity, args.max_frames)
            if round_index == 0:
                rows.append(stats)
            else:
                prev = rows[-1]
                prev["mean_ms"] = (prev["mean_ms"] * round_index + stats["mean_ms"]) / (round_index + 1)
                prev["p50_ms"] = (prev["p50_ms"] * round_index + stats["p50_ms"]) / (round_index + 1)
                prev["p95_ms"] = (prev["p95_ms"] * round_index + stats["p95_ms"]) / (round_index + 1)
                prev["load_ms"] = (prev["load_ms"] * round_index + stats["load_ms"]) / (round_index + 1)
            print(f"  {LEVEL_NAMES[complexity]:<6} 第 {round_index + 1} 轮  "
                  f"加载 {stats['load_ms']:7.1f} ms  "
                  f"推理均值 {stats['mean_ms']:6.1f} ms  "
                  f"检出率 {stats['detect_rate'] * 100:5.1f}%", flush=True)

    print("\n" + "=" * 82)
    header = f"{'档位':<8}{'模型加载':>10}{'推理均值':>10}{'中位数':>9}{'P95':>9}{'理论FPS':>10}{'检出率':>9}"
    print(header)
    print("-" * 82)
    for r in rows:
        print(f"{r['level']:<8}{r['load_ms']:>9.0f}ms{r['mean_ms']:>9.1f}ms"
              f"{r['p50_ms']:>8.1f}ms{r['p95_ms']:>8.1f}ms{r['max_fps']:>9.1f}{r['detect_rate'] * 100:>8.1f}%")
    print("-" * 82)
    if len(rows) >= 2:
        base = rows[0]["mean_ms"]
        for r in rows[1:]:
            print(f"  相对 lite：{r['level']:<6} 慢 {r['mean_ms'] / base:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
