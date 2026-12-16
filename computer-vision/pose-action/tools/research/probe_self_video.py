"""自采素材体检：全角度统计，用于客观判定动作类型与机位。

不做任何动作假设：把膝 / 髋 / 踝 / 肘 / 身体直线度 / 躯干倾角全部算出来，
报出各自的取值范围与有效帧数。哪一路角度出现大幅周期摆动，即为该动作的
主测角。同时给出关键点检出率与髋宽/躯干长比值（机位诊断量）。

用法：
    .venv\\Scripts\\python.exe tools\\research\\probe_self_video.py <视频> [<视频> ...]
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import features as features_module  # noqa: E402
import pipeline as pipeline_module  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402


def run(path: str, pose_config: dict):
    source = FileVideoSource(path)
    source.open()
    fps, width, height = source.fps, source.width, source.height
    estimator = PoseEstimator.from_config(pose_config)
    pipe = pipeline_module.PosePipeline(estimator, {"hud": False})

    times, stack, detected = [], [], 0
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
    try:
        index = 0
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            result = pipe.step(frame)
            times.append(index / fps)
            if result.landmarks is not None:
                detected += 1
                stack.append(result.landmarks)
            else:
                stack.append(blank)
            index += 1
    finally:
        source.release()
        estimator.close()

    landmarks = np.stack(stack)
    table = features_module.extract_features(landmarks, width, height, 0.5)

    print("=" * 96)
    print(f"{os.path.basename(path)}   {width}x{height}   {fps:.2f} fps   "
          f"{len(times)} 帧   {times[-1]:.2f}s   检出 {detected}/{len(times)} "
          f"= {100.0 * detected / max(len(times), 1):.1f}%")
    print("=" * 96)

    ratio = features_module.body_plane_ratio(landmarks, width, height, 0.5)
    ratio_txt = f"{ratio:.3f}" if np.isfinite(ratio) else "--"
    print(f"髋宽/躯干长 {ratio_txt}（诊断量，非判据）")
    print()
    print(f"{'角度':<16}{'有效帧':>8}{'5分位':>9}{'中位':>9}{'95分位':>9}"
          f"{'极差':>9}{'摆动':>9}")
    print("-" * 96)

    for side in ("left", "right"):
        for name in ("knee", "hip", "ankle", "elbow", "body"):
            col = f"{side}_{name}_deg"
            v = table[col]
            f = v[np.isfinite(v)]
            if f.size < 5:
                print(f"{col:<16}{f.size:>8}   样本不足")
                continue
            # 摆动幅度：5~95 分位差，对噪声稳健
            swing = np.percentile(f, 95) - np.percentile(f, 5)
            print(f"{col:<16}{f.size:>8}{np.percentile(f, 5):>9.1f}"
                  f"{np.median(f):>9.1f}{np.percentile(f, 95):>9.1f}"
                  f"{f.max() - f.min():>9.1f}{swing:>9.1f}")

    col = "trunk_tilt_deg"
    v = table[col]
    f = v[np.isfinite(v)]
    if f.size >= 5:
        swing = np.percentile(np.abs(f), 95) - np.percentile(np.abs(f), 5)
        print(f"{col:<16}{f.size:>8}{np.percentile(f, 5):>9.1f}"
              f"{np.median(f):>9.1f}{np.percentile(f, 95):>9.1f}"
              f"{f.max() - f.min():>9.1f}{swing:>9.1f}")

    print()
    return {
        "path": path, "times": times, "landmarks": landmarks,
        "width": width, "height": height, "table": table,
    }


def main() -> int:
    targets = sys.argv[1:]
    if not targets:
        print(__doc__)
        return 1
    pose_config = config_module.load_pose_config()["pose"]
    for target in targets:
        run(target, pose_config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
