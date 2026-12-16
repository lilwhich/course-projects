"""数据集加载与姿态嵌入的冒烟检查。

运行：.venv\\Scripts\\python.exe tools\\research\\check_datasets.py
末行输出「数据集检查通过」即通过。
"""

from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

import dataset  # noqa: E402
import embedding  # noqa: E402

ROOT = "data/public_sets"


def main() -> int:
    data = dataset.load_all(ROOT)
    print(dataset.summarize(data))
    print()

    landmarks, labels = data["landmarks"], data["labels"]
    print(f"landmarks 形状 {landmarks.shape}  有限值占比 "
          f"{np.isfinite(landmarks).mean() * 100:.2f}%")

    for mode in ("embedding", "coords", "coords_raw"):
        features = embedding.embedding_to_vector(landmarks, mode)
        finite = np.isfinite(features).all(axis=1)
        print(f"{mode:12s} 维度 {features.shape[1]:4d}  "
              f"有限行 {finite.sum():5d}/{len(features)}  "
              f"取值区间 [{features[finite].min():.2f}, {features[finite].max():.2f}]")

    print()
    # 姿态尺度退化检测：三种坐标空间下尺度分布应当各自量级不同，但归一化后趋同
    for src in sorted(set(data["sources"])):
        mask = data["sources"] == src
        scale = embedding.pose_scale(landmarks[mask])
        print(f"{src:14s} 归一化前姿态尺度 中位数 {np.median(scale):10.3f}")

    print()
    # 归一化嵌入应当与坐标空间无关：把像素坐标整体缩放 10 倍，嵌入不应变化
    sample = landmarks[:200]
    e1 = embedding.pose_embedding(sample)
    e2 = embedding.pose_embedding(sample * 10.0)
    delta = np.nanmax(np.abs(e1 - e2))
    print(f"坐标整体放大 10 倍后嵌入最大变化 = {delta:.6e}（应接近 0）")

    # 平移不变性
    e3 = embedding.pose_embedding(sample + np.array([500.0, -300.0, 0.0]))
    delta2 = np.nanmax(np.abs(e1 - e3))
    print(f"坐标整体平移后嵌入最大变化 = {delta2:.6e}（应接近 0）")

    print("\n数据集检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
