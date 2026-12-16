"""跨源泛化失败的归因诊断。

实验 3 出现一组不对称结果：以 vinvinz 为训练源时，跨源准确率跌到 20% 附近
（四分类的随机水平为 25%）；而反方向（其他源训练、vinvinz 测试）达 81%~90%。

本脚本检验三个假设：

    H1 轴序    vinvinz 的 (x0, y0) 实际为 (y, x)，与另两源相反。
    H2 各向异性 vinvinz 的 x、y 按图像宽、高分别归一化，形态被压缩。
               验证方式：按宽高比 r 把 x 乘 r（或 y 除 r）还原后重测，
               若某 r 使准确率跳升，则假设成立。
    H3 姿态尺度 各源的姿态尺度定义不同（vinvinz 未提供 z），导致嵌入尺度不一致。

运行：.venv\\Scripts\\python.exe tools\\research\\diagnose_cross_source.py
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import dataset  # noqa: E402
import embedding  # noqa: E402

from sklearn.metrics import accuracy_score  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.svm import SVC  # noqa: E402

COMMON = ["squat_up", "squat_down", "pushup_up", "pushup_down"]


def transform(landmarks: np.ndarray, mode: str, ratio: float = 1.0) -> np.ndarray:
    """对坐标施加候选变换。返回 (N,33,3)。"""
    out = np.array(landmarks, dtype=np.float64, copy=True)
    if mode == "identity":
        return out
    if mode == "swap_xy":
        out[:, :, [0, 1]] = out[:, :, [1, 0]]
        return out
    if mode == "scale_x":            # x *= ratio，用于还原被宽归一化的横轴
        out[:, :, 0] *= ratio
        return out
    if mode == "scale_y":            # y *= ratio
        out[:, :, 1] *= ratio
        return out
    raise ValueError(mode)


def cross_accuracy(landmarks, labels, sources, train_src: str, test_src: str,
                   mode: str = "identity", ratio: float = 1.0) -> float:
    X = embedding.pose_embedding(landmarks)
    tr, te = sources == train_src, sources == test_src
    model = Pipeline([("s", StandardScaler()), ("c", SVC(C=10.0))])
    model.fit(X[tr], labels[tr])
    X_test = embedding.pose_embedding(transform(landmarks[te], mode, ratio))
    return accuracy_score(labels[te], model.predict(X_test))


def main() -> int:
    data = dataset.load_all("data/public_sets")
    keep = np.isin(data["labels"], COMMON)
    landmarks, labels, sources = (data["landmarks"][keep], data["labels"][keep],
                                  data["sources"][keep])
    print(f"共同四类样本 {keep.sum()} 例，来源 " +
          "  ".join(f"{s}={np.sum(sources == s)}" for s in sorted(set(sources))))

    # ---- 三个来源的嵌入向量逐维统计，看是否存在退化
    print("\n=== 各来源嵌入向量的离散程度（63 维标准差的中位数）===")
    for src in sorted(set(sources)):
        m = sources == src
        emb = embedding.pose_embedding(landmarks[m])
        per_dim = emb.std(axis=0)
        print(f"  {src:12s} 中位标准差 {np.median(per_dim):8.3f}   "
              f"最小值 {per_dim.min():8.3f}   最大/最小 {per_dim.max()/max(per_dim.min(),1e-9):10.1f}")

    # ---- H1：轴序
    print("\n=== H1 轴序假设（vinvinz → kaggle）===")
    for mode in ("identity", "swap_xy"):
        acc = cross_accuracy(landmarks, labels, sources, "vinvinz", "kaggle", mode)
        print(f"  {mode:12s} 准确率 {acc*100:6.2f}%")

    # ---- H2：各向异性，扫宽高比
    print("\n=== H2 各向异性假设：按宽高比还原后重测 ===")
    ratios = [0.3, 0.5, 9 / 16, 0.75, 1.0, 4 / 3, 16 / 9, 2.0, 3.0]
    print(f"{'宽高比 r':>10s}{'x*=r 后准确率':>16s}{'y*=r 后准确率':>16s}")
    for r in ratios:
        a = cross_accuracy(landmarks, labels, sources, "vinvinz", "kaggle", "scale_x", r)
        b = cross_accuracy(landmarks, labels, sources, "vinvinz", "kaggle", "scale_y", r)
        print(f"{r:10.3f}{a*100:15.2f}%{b*100:15.2f}%")

    # ---- 同一变换下，其余源之间的表现作为对照（应不受影响）
    print("\n=== 对照：同一变换施加于 kaggle → michistalin ===")
    for mode in ("identity", "swap_xy"):
        acc = cross_accuracy(landmarks, labels, sources, "kaggle", "michistalin", mode)
        print(f"  {mode:12s} 准确率 {acc*100:6.2f}%")

    # ---- H4：z 分量缺失
    # vinvinz 只提供 x、y 两个分量，加载时 z 补 0，其嵌入向量的所有 z 维度恒为常数。
    # 另两源含真实 z。若这是跨源失败的主因，则只保留 x、y 对应维度后应当改善。
    print("\n=== H4 z 分量缺失假设 ===")
    xy_idx = np.array([i for i in range(0, 63) if i % 3 != 2])

    def cross_acc_dim(train_src, test_src, dims) -> float:
        X = embedding.pose_embedding(landmarks)
        tr, te = sources == train_src, sources == test_src
        model = Pipeline([("s", StandardScaler()), ("c", SVC(C=10.0))])
        model.fit(X[tr][:, dims], labels[tr])
        return accuracy_score(labels[te], model.predict(X[te][:, dims]))

    print(f"{'训练源 → 测试源':28s}{'全 63 维':>12s}{'仅 x,y 42 维':>14s}")
    for train_src in sorted(set(sources)):
        for test_src in sorted(set(sources)):
            if train_src == test_src:
                continue
            a = cross_acc_dim(train_src, test_src, np.arange(63))
            b = cross_acc_dim(train_src, test_src, xy_idx)
            print(f"{train_src + ' → ' + test_src:28s}{a*100:11.2f}%{b*100:13.2f}%")

    # ---- H3：坐标取值范围
    print("\n=== 各来源 x、y 的取值范围 ===")
    for src in sorted(set(sources)):
        m = sources == src
        x, y = landmarks[m][:, :, 0], landmarks[m][:, :, 1]
        print(f"  {src:12s} x [{x.min():9.3f}, {x.max():9.3f}]  "
              f"y [{y.min():9.3f}, {y.max():9.3f}]  "
              f"x 跨度 {x.max()-x.min():9.3f}  y 跨度 {y.max()-y.min():9.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
