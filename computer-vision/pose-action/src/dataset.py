"""公开姿态数据集的统一加载。

三个来源的原始格式互不相同，本模块把它们归一到同一种内存结构：

    landmarks : (N, 33, 3) float64  关键点坐标，缺失的 z 补 0
    labels    : (N,) str            规范化类别名，格式 "{动作}_{阶段}"
    sources   : (N,) str            样本来源标记，用于跨源实验与分组统计

已接入的来源：

| 目录 | 来源 | 样本 | 坐标空间 | 维度 |
|---|---|---|---|---|
| `public_sets/*.csv` | MichistaLin/mediapipe-Fitness-counter | 862 | 像素坐标 | x,y,z |
| `public_sets/exercise_recognition/` | Kaggle exercise-recognition | 1371 | 世界坐标 | x,y,z |
| `public_sets/vinvinz/` | vinvinz/…-Exercise-Counting-Classification | 1192 | 归一化坐标 | x,y |

三者的坐标空间互不兼容，这是本项目实测结论：像素坐标随分辨率变、世界坐标
以米为单位且原点在人体、归一化坐标按图像宽高分别缩放。因此跨源实验**只能**
使用平移与尺度无关的特征（见 `embedding.pose_embedding`），直接用原始坐标
必然失败。
"""

from __future__ import annotations

import csv
import os

import numpy as np

import skeleton

# 各来源的类别名规范化为 "{动作}_{阶段}"
MICHI_LABELS = {
    "squat_up": "squat_up", "squat_down": "squat_down",
    "push_up": "pushup_up", "push_down": "pushup_down",
    "pull_up": "pullup_up", "pull_down": "pullup_down",
}

KAGGLE_LABELS = {
    "squats_up": "squat_up", "squats_down": "squat_down",
    "pushups_up": "pushup_up", "pushups_down": "pushup_down",
    "pullups_up": "pullup_up", "pullups_down": "pullup_down",
    "situp_up": "situp_up", "situp_down": "situp_down",
    "jumping_jacks_up": "jumping_jack_up", "jumping_jacks_down": "jumping_jack_down",
}

# vinvinz 的数字标签 1~9，含义取自其 README
VINVINZ_LABELS = {
    "1": "situp_down", "2": "situp_up",
    "3": "pushup_down", "4": "pushup_up",
    "5": "plank",
    "6": "squat_up", "7": "squat_down",
    "8": "jumping_jack_up", "9": "jumping_jack_down",
}

ACTION_OF = lambda label: label.rsplit("_", 1)[0]  # noqa: E731
PHASE_OF = lambda label: label.rsplit("_", 1)[1]  # noqa: E731


def _read_csv(path: str) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _to_array(flat: list[str], dimensions: int) -> np.ndarray:
    """一维字符串序列 → (33, 3)。dimensions 为每点的分量数（3 或 2）。"""
    values = np.asarray(flat, dtype=np.float64)
    expected = skeleton.NUM_LANDMARKS * dimensions
    if values.size != expected:
        raise ValueError(f"期望 {expected} 个数值，收到 {values.size}")
    points = values.reshape(skeleton.NUM_LANDMARKS, dimensions)
    if dimensions == 2:
        points = np.concatenate([points, np.zeros((skeleton.NUM_LANDMARKS, 1))], axis=1)
    return points


def load_michistalin(root: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """加载 `data/public_sets/*.csv`。首列为图片名，无表头，99 列为 x,y,z。"""
    poses, labels = [], []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".csv"):
            continue
        key = name[:-4]
        if key not in MICHI_LABELS:
            continue
        _, rows = _read_csv(os.path.join(root, name))
        for row in rows:
            if len(row) != 1 + skeleton.NUM_LANDMARKS * 3:
                continue
            poses.append(_to_array(row[1:], 3))
            labels.append(MICHI_LABELS[key])
    n = len(poses)
    return (np.array(poses), np.array(labels), np.array(["michistalin"] * n))


def load_kaggle(root: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """加载 Kaggle exercise-recognition。landmarks.csv 有表头，标签在 labels.csv。"""
    landmark_path = os.path.join(root, "landmarks.csv")
    label_path = os.path.join(root, "labels.csv")
    _, rows = _read_csv(landmark_path)          # 首列为 pose_id
    _, lrows = _read_csv(label_path)
    label_by_id = {r[0]: r[1] for r in lrows}

    poses, labels = [], []
    for row in rows:
        pose_name = label_by_id.get(row[0])
        if pose_name not in KAGGLE_LABELS:
            continue
        poses.append(_to_array(row[1:], 3))
        labels.append(KAGGLE_LABELS[pose_name])
    n = len(poses)
    return (np.array(poses), np.array(labels), np.array(["kaggle"] * n))


def load_vinvinz(root: str, which: str = "new") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """加载 vinvinz 数据集。首列为数字标签，其后 66 列为 x,y。

    两个文件的来源标记统一为 "vinvinz"：实测 test_dataset.csv 的 565 行中有
    442 行与 newdataset.csv 逐字节重复，二者不是互斥的划分，不能当作两个来源。
    """
    filename = "newdataset.csv" if which == "new" else "test_dataset.csv"
    header, rows = _read_csv(os.path.join(root, filename))
    poses, labels = [], []
    for row in rows:
        key = row[0].split(".")[0]
        if key not in VINVINZ_LABELS:
            continue
        poses.append(_to_array(row[1:], 2))
        labels.append(VINVINZ_LABELS[key])
    n = len(poses)
    return (np.array(poses), np.array(labels), np.array(["vinvinz"] * n))


def deduplicate(landmarks: np.ndarray, labels: np.ndarray, sources: np.ndarray
                ) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """按「坐标逐字节相同 + 标签相同」去重，保留首次出现者。

    必要性：公开数据集中存在重复样本。vinvinz 的 newdataset 与 test_dataset
    有 442 行完全重复。若不去重，合并训练时同一帧会同时进入训练折与验证折，
    交叉验证准确率被高估。
    """
    seen: set[tuple[str, bytes]] = set()
    keep: list[int] = []
    for i in range(len(labels)):
        key = (str(labels[i]), np.ascontiguousarray(landmarks[i]).tobytes())
        if key in seen:
            continue
        seen.add(key)
        keep.append(i)
    index = np.asarray(keep, dtype=np.int64)
    removed = len(labels) - index.size
    return landmarks[index], labels[index], sources[index], removed


def load_all(public_sets_root: str, dedup: bool = True) -> dict[str, np.ndarray]:
    """合并全部来源，返回统一的字典。

    键：landmarks (N,33,3)、labels (N,)、sources (N,)、removed_duplicates (int)。
    """
    parts = [
        load_michistalin(public_sets_root),
        load_kaggle(os.path.join(public_sets_root, "exercise_recognition")),
        load_vinvinz(os.path.join(public_sets_root, "vinvinz"), "new"),
        load_vinvinz(os.path.join(public_sets_root, "vinvinz"), "test"),
    ]
    landmarks = np.concatenate([p[0] for p in parts], axis=0)
    labels = np.concatenate([p[1] for p in parts], axis=0)
    sources = np.concatenate([p[2] for p in parts], axis=0)
    removed = 0
    if dedup:
        landmarks, labels, sources, removed = deduplicate(landmarks, labels, sources)
    return {
        "landmarks": landmarks,
        "labels": labels,
        "sources": sources,
        "removed_duplicates": removed,
    }


def summarize(data: dict[str, np.ndarray]) -> str:
    """人读的规模摘要。"""
    lines = []
    labels, sources = data["labels"], data["sources"]
    lines.append(f"样本总数 {len(labels)}"
                 + (f"（已去除重复样本 {data.get('removed_duplicates', 0)} 例）"
                    if data.get("removed_duplicates") else ""))
    lines.append("按来源：")
    for src in sorted(set(sources)):
        mask = sources == src
        lines.append(f"  {src:14s} {mask.sum():5d} 例  {len(set(labels[mask]))} 类")
    lines.append("按类别：")
    for label in sorted(set(labels)):
        lines.append(f"  {label:20s} {(labels == label).sum():5d}")
    lines.append("按坐标空间（x 的绝对值中位数，判断尺度）：")
    for src in sorted(set(sources)):
        mask = sources == src
        x = np.abs(data["landmarks"][mask][:, :, 0])
        lines.append(f"  {src:14s} |x| 中位数 = {np.median(x):10.3f}")
    return "\n".join(lines)
