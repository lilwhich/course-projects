"""模型文件预置检查。

mediapipe 采用懒加载：某个模型档位首次被使用时，若本地缺少 .tflite 文件，
Pose() 初始化会**联网下载**（实测：lite 约 2.7 MB 耗时 2.2 s，
heavy 约 27 MB 耗时 5.0 s，full 随包附带无需下载）。
无网环境下这一步直接失败，且报错信息不指向「缺模型文件」，
排查成本高。正式运行与演示前先跑本脚本核对。

用法：
    .venv\\Scripts\\python.exe tools\\check_models.py
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

import mediapipe  # noqa: E402

# (相对 mediapipe/modules 的路径, 说明)
REQUIRED = [
    (os.path.join("pose_detection", "pose_detection.tflite"), "人体检测阶段（Pose 前半段）"),
    (os.path.join("pose_landmark", "pose_landmark_lite.tflite"), "model_complexity=0（lite）"),
    (os.path.join("pose_landmark", "pose_landmark_full.tflite"), "model_complexity=1（full，随包附带）"),
    (os.path.join("pose_landmark", "pose_landmark_heavy.tflite"), "model_complexity=2（heavy，按需下载）"),
]


def main() -> int:
    modules_dir = os.path.join(os.path.dirname(os.path.abspath(mediapipe.__file__)), "modules")
    print(f"mediapipe {mediapipe.__version__} 模型目录：{modules_dir}\n")

    missing: list[str] = []
    total_bytes = 0
    for relative, note in REQUIRED:
        path = os.path.join(modules_dir, relative)
        if os.path.isfile(path):
            size = os.path.getsize(path)
            total_bytes += size
            print(f"  [有] {relative:<44} {size / 1048576:6.1f} MB   {note}")
        else:
            missing.append(relative)
            print(f"  [缺] {relative:<44} {'--':>6}      {note}")

    print()
    if missing:
        print(f"缺少 {len(missing)} 个模型文件。首次联网运行对应档位时会自动下载，")
        print("联网状态下执行一次即可补齐；离线环境需预先拷贝到上述目录。")
        return 1

    print(f"模型齐备，合计 {total_bytes / 1048576:.1f} MB。断网环境下三个档位均可直接加载。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
