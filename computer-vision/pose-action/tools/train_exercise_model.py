"""训练动作类型识别模型（姿态嵌入 + kNN），落盘供 identify_exercise.py 使用。

任务定义与阶段四的分类实验不同：阶段四做的是「动作_阶段」11 类（含上/下两个
阶段），这里只做**动作级 6 类**（squat / pushup / pullup / situp / jumping_jack /
plank），因为自动选配置只需要知道是哪种动作。

特征取姿态嵌入 63 维中的 **x、y 两轴（42 维）**，丢弃 z。依据是项目已核实的
跨源结论：vinvinz 数据集只有 x、y，z 恒为零；训练与测试的坐标分量集合不一致时
跨源准确率会跌到随机水平（阶段四 13.3）。自采视频是第四种坐标空间（归一化图像
坐标），鲁棒性优先于同源准确率。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\train_exercise_model.py
    .venv\\Scripts\\python.exe tools\\train_exercise_model.py --k 5 --out data/models/exercise_knn.pkl
"""

from __future__ import annotations

import argparse
import os
import pickle
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import dataset as dataset_module  # noqa: E402
import embedding as embedding_module  # noqa: E402

# 支持自动加载配置的动作
SUPPORTED = {"squat": "configs/squat.json",
             "pushup": "configs/pushup.json",
             "pullup": "configs/pullup.json"}


def xy_indices() -> np.ndarray:
    """姿态嵌入中 x、y 两轴的下标（每对 3 个分量取前两个）。"""
    names = embedding_module.feature_names("embedding")
    return np.asarray([i for i, n in enumerate(names) if n.endswith(("_x", "_y"))],
                      dtype=np.int64)


def build_features(landmarks: np.ndarray) -> np.ndarray:
    emb = embedding_module.pose_embedding(landmarks)
    return emb[:, xy_indices()]


def main() -> int:
    parser = argparse.ArgumentParser(description="训练动作类型识别模型")
    parser.add_argument("--public-sets", default=os.path.join(ROOT, "data", "public_sets"))
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--out", default=os.path.join(ROOT, "data", "models", "exercise_knn.pkl"))
    args = parser.parse_args()

    from sklearn.model_selection import StratifiedKFold
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.metrics import accuracy_score, confusion_matrix

    data = dataset_module.load_all(args.public_sets, dedup=True)
    actions = np.asarray([dataset_module.ACTION_OF(x) for x in data["labels"]])
    print(dataset_module.summarize(data))
    print(f"\n动作级类别：{sorted(set(actions))}   合计 {len(actions)} 例")

    x_all = build_features(data["landmarks"]).astype(np.float64)
    ok = np.isfinite(x_all).all(axis=1)
    x_all, y_all = x_all[ok], actions[ok]
    print(f"特征 {x_all.shape[1]} 维（姿态嵌入的 x、y 两轴），可用样本 {x_all.shape[0]}")

    # 交叉验证：k 的选取。同时累积折外预测，用于有意义的混淆矩阵
    # （k=1 在训练集上恒为对角阵，拿训练集画混淆矩阵没有信息量）
    print(f"\n{'k':>4}{'准确率':>10}")
    best_k, best_acc = args.k, -1.0
    oof_by_k: dict[int, np.ndarray] = {}
    for k in (1, 3, 5, 7, 11):
        skf = StratifiedKFold(n_splits=args.folds, shuffle=True, random_state=0)
        scores = []
        oof = np.empty(y_all.shape, dtype=object)
        for tr, te in skf.split(x_all, y_all):
            clf = KNeighborsClassifier(n_neighbors=k, weights="distance")
            clf.fit(x_all[tr], y_all[tr])
            pred = clf.predict(x_all[te])
            oof[te] = pred
            scores.append(accuracy_score(y_all[te], pred))
        acc = float(np.mean(scores))
        print(f"{k:>4}{acc:>10.4f}")
        oof_by_k[k] = oof
        if acc > best_acc:
            best_k, best_acc = k, acc

    print(f"\n选定 k = {best_k}（{args.folds} 折准确率 {best_acc:.4f}）")
    clf = KNeighborsClassifier(n_neighbors=best_k, weights="distance")
    clf.fit(x_all, y_all)

    labels = sorted(set(y_all))
    cm = confusion_matrix(y_all, np.asarray(oof_by_k[best_k], dtype=str), labels=labels)
    print(f"\n折外混淆矩阵（k={best_k}，行=真值，列=折外预测）——这是泛化指标：")
    print("           " + "".join(f"{n[:7]:>8}" for n in labels))
    for name, row in zip(labels, cm):
        print(f"{name:>10} " + "".join(f"{v:>8d}" for v in row))
    per_class = cm.diagonal() / np.maximum(cm.sum(axis=1), 1)
    print("  各类召回：" + "  ".join(f"{n[:7]} {v:.3f}" for n, v in zip(labels, per_class)))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "wb") as fh:
        pickle.dump({
            "model": clf, "k": best_k, "cv_accuracy": best_acc,
            "labels": labels, "supported": SUPPORTED,
            "feature": "pose_embedding_xy42",
            "n_samples": int(x_all.shape[0]),
        }, fh)
    print(f"\n输出：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
