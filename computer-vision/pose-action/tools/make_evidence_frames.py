"""证据帧：把骨架叠加到指定时刻的画面上，并标出该帧的主测角。

用途：核实角度序列是否可信。当某段的角度取值范围可疑时，把该处的骨架
画出来目视比对——骨架贴合且角值与姿态一致，才可认定测量有效。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_evidence_frames.py \\
        --video data/raw/pullup_self_1.mp4 --times 0.0,1.4,2.2,11.8 \\
        --out data/processed/pullup/evidence --prefix pullup_self_1
"""

from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import features as features_module  # noqa: E402
import skeleton  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402
from video_source import FileVideoSource  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="生成证据帧（骨架叠加 + 角度标注）")
    parser.add_argument("--video", required=True)
    parser.add_argument("--times", required=True, help="时刻列表，逗号分隔（秒）")
    parser.add_argument("--out", required=True)
    parser.add_argument("--prefix", default=None, help="输出文件名前缀")
    parser.add_argument("--angle", default=None, help="标注的角度键（knee/elbow/hip/body），默认取配置")
    parser.add_argument("--config", default=None)
    args = parser.parse_args()

    angle_name = args.angle
    if angle_name is None:
        if args.config:
            angle_name = str(config_module.load_json(args.config).get("primary_angle", "knee"))
        else:
            angle_name = "knee"

    times = [float(x) for x in args.times.split(",") if x.strip()]
    pose_config = config_module.load_pose_config()["pose"]
    os.makedirs(args.out, exist_ok=True)
    prefix = args.prefix or os.path.splitext(os.path.basename(args.video))[0]

    source = FileVideoSource(args.video)
    source.open()
    fps, width, height = source.fps, source.width, source.height
    estimator = PoseEstimator.from_config(pose_config)

    want = sorted({int(round(t * fps)) for t in times})
    last = max(want) if want else 0
    index = 0
    written = []
    try:
        while index <= last:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            if index in want:
                landmarks = estimator.process(frame)
                canvas = frame.copy()
                if landmarks is not None:
                    canvas = skeleton.draw_pose(canvas, landmarks, visibility_threshold=0.5)
                    table = features_module.extract_features(
                        landmarks[None, ...], width, height, 0.5)
                    left = table[f"left_{angle_name}_deg"][0]
                    right = table[f"right_{angle_name}_deg"][0]
                    txt = f"L={left:.0f} R={right:.0f}" if np.isfinite(left) and np.isfinite(right) \
                        else "NA"
                    cv2.putText(canvas, f"t={index / fps:.2f}s  {angle_name}  {txt}",
                                (12, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2,
                                cv2.LINE_AA)
                out_path = os.path.join(
                    args.out, f"{prefix}_t{index / fps:.2f}s_f{index}.jpg")
                cv2.imwrite(out_path, canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
                written.append(out_path)
            index += 1
    finally:
        source.release()
        estimator.close()

    for path in written:
        print(path)
    print(f"共 {len(written)} 张")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
