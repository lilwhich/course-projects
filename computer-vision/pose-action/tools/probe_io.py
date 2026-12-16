"""临时探针：验证摄像头采集与视频文件解码两条通道是否可用。"""

from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import cv2  # noqa: E402


def probe_camera() -> None:
    print("--- 摄像头 ---")
    for index in (0, 1):
        cap = None
        try:
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            if not cap.isOpened():
                print(f"index {index} : 打不开")
                continue
            ok, frame = cap.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                print(f"index {index} : 可用，单帧 {w}x{h}")
            else:
                print(f"index {index} : 已打开但读不到帧（可能被占用或缺权限）")
        except Exception as exc:  # noqa: BLE001
            print(f"index {index} : 异常 -> {exc}")
        finally:
            if cap is not None:
                cap.release()


def probe_video(path: str) -> None:
    print("--- 视频文件 ---")
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print("打开失败:", path)
        return
    fps = cap.get(cv2.CAP_PROP_FPS)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    count = 0
    while True:
        ok, _ = cap.read()
        if not ok:
            break
        count += 1
    cap.release()
    print(f"分辨率 {w}x{h} | 元数据帧数 {total} | 实际读出 {count} 帧 | 标称 {fps:.1f} FPS")


if __name__ == "__main__":
    probe_camera()
    if len(sys.argv) > 1:
        probe_video(sys.argv[1])
