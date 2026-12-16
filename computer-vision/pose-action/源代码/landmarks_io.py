# ──────────────────────────────────────────────────────────────────────
#  支撑件 · landmarks_io.py —— 关键点序列的 CSV 落盘与回读
#
#  为什么需要它？
#    姿态估计是整条链路里最慢的一步（约占九成时间）。
#    调参时同一段视频要反复跑十几次，每次重新推理一遍太浪费。
#    所以第一次跑完就把关键点存成 CSV，之后调参直接读 CSV，
#    几秒钟就能出结果——批量回归能跑得动，全靠这一层。
#
#  格式：每帧一行，frame, time_s, 然后 33 个点的 x/y/z/vis，
#        共 2 + 33×4 = 134 列。
#  frame 一律 0 起，与源帧号、与输出视频的帧号三方对齐。
# ──────────────────────────────────────────────────────────────────────
"""关键点序列的 CSV 落盘与回读。

落盘格式：每帧一行，列为
    frame, time_s, <landmark>_x, <landmark>_y, <landmark>_z, <landmark>_vis, ...
共 2 + 33*4 = 134 列。

未检出的帧同样写一行，四元组留空字符串。理由：时序算法（状态机、
滤波）依赖帧的连续性，缺帧与空帧必须能区分——缺行代表丢帧，空列代表
该帧未检出人体。
"""

from __future__ import annotations

import csv
import os

import numpy as np

from skeleton import LANDMARK_NAMES, NUM_LANDMARKS

LANDMARK_COLUMNS: list[str] = [
    f"{name}_{suffix}"
    for name in LANDMARK_NAMES
    for suffix in ("x", "y", "z", "vis")
]
HEADER: list[str] = ["frame", "time_s"] + LANDMARK_COLUMNS


def open_writer(path: str):
    """打开 CSV 用于写入，返回 (file_handle, csv_writer)。用完需 close。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fh = open(path, "w", encoding="utf-8", newline="")
    writer = csv.writer(fh)
    writer.writerow(HEADER)
    return fh, writer


# 写一行。landmarks 为 None（未检出人体）时整行填 NaN，
# 不填 0——0 会被下游当成「坐标在图像原点」，是最坏的一类假数据。
def write_row(writer, frame_index: int, time_s: float, landmarks: np.ndarray | None) -> None:
    if landmarks is None:
        writer.writerow([frame_index, f"{time_s:.4f}"] + [""] * (NUM_LANDMARKS * 4))
        return
    flat = landmarks.reshape(-1)
    row = [frame_index, f"{time_s:.4f}"] + [f"{value:.6f}" for value in flat]
    writer.writerow(row)


# 读回 CSV，还原成与推理输出同形状的数组，
# 这样下游代码不用区分「数据是刚推理的」还是「从 CSV 读的」。
def read_landmarks_csv(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """读回关键点序列。

    返回 (frames, times, landmarks)：
        frames    (N,)   帧号
        times     (N,)   时间戳（秒）
        landmarks (N,33,4) 数组，未检出的帧该行全为 NaN
    """
    frames: list[int] = []
    times: list[float] = []
    data: list[list[float]] = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader, None)
        for row in reader:
            if not row:
                continue
            frames.append(int(float(row[0])))
            times.append(float(row[1]))
            values: list[float] = []
            for cell in row[2:]:
                values.append(float(cell) if cell != "" else np.nan)
            if len(values) < NUM_LANDMARKS * 4:
                values.extend([np.nan] * (NUM_LANDMARKS * 4 - len(values)))
            data.append(values)
    return (
        np.asarray(frames, dtype=np.int64),
        np.asarray(times, dtype=np.float64),
        np.asarray(data, dtype=np.float32).reshape(-1, NUM_LANDMARKS, 4),
    )
