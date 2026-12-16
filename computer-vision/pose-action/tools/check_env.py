"""环境自检脚本：确认本项目依赖可用，且 MediaPipe 姿态模块能真正跑起来。

用法（在项目根目录 C:\\Users\\l\\Desktop\\mediapipe 下执行）：
    .venv\\Scripts\\python.exe tools\\check_env.py

判定标准：末行输出「环境自检通过」即为通过，退出码 0。
本脚本不读摄像头、不读视频文件，只做导入与空帧冒烟测试，可离线重复执行。
"""

from __future__ import annotations

import platform
import sys
import traceback

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def section(title: str) -> None:
    print("\n" + "=" * 46)
    print(title)
    print("=" * 46)


def main() -> int:
    section("① 解释器")
    print("python     :", sys.version.split()[0], platform.machine())
    print("executable :", sys.executable)
    print("in venv    :", sys.prefix != sys.base_prefix)

    section("② 依赖版本")
    try:
        import numpy as np
    except Exception:
        print("numpy      : 导入失败")
        traceback.print_exc()
        return 1
    print("numpy      :", np.__version__)

    try:
        import cv2
    except Exception:
        print("cv2        : 导入失败")
        traceback.print_exc()
        return 1
    print("opencv     :", cv2.__version__)
    build = cv2.getBuildInformation()
    has_ffmpeg = "FFMPEG:" in build and "YES" in build.split("FFMPEG:")[1][:40]
    print("FFMPEG 解码:", "支持" if has_ffmpeg else "不支持（离线读视频会受影响）")

    try:
        import mediapipe as mp
    except Exception:
        print("mediapipe  : 导入失败")
        traceback.print_exc()
        return 1
    print("mediapipe  :", mp.__version__)

    section("③ 旧版 solutions API")
    try:
        from mediapipe.python.solutions import pose as mp_pose
    except Exception:
        print("mp.solutions.pose : 不可用")
        traceback.print_exc()
        return 1
    print("mp.solutions.pose : 可用")

    section("④ 空帧冒烟测试（验证原生库与计算图能执行）")
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    try:
        with mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            smooth_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        ) as pose:
            result = pose.process(rgb)
    except Exception:
        print("计算图执行 : 失败")
        traceback.print_exc()
        return 1
    print("计算图执行 : 通过，无异常")
    print(
        "空帧关键点 :",
        "未检出（符合预期，全黑图像无人）"
        if result.pose_landmarks is None
        else f"意外检出 {len(result.pose_landmarks.landmark)} 点",
    )

    print("\n环境自检通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
