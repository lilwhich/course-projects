"""生成关键对照的混淆矩阵图。

只拟合少量分类器，用于报告插图。全套模型对比见 `train_compare.py`。

运行：.venv\\Scripts\\python.exe tools\\research\\make_confusions.py
"""

from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import dataset  # noqa: E402
import embedding  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.metrics import confusion_matrix  # noqa: E402
from sklearn.model_selection import StratifiedKFold, cross_val_predict  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.svm import SVC  # noqa: E402

OUT = "data/processed/results"


def draw(y_true, y_pred, tag: str, title: str, normalize: bool = False) -> None:
    labels = sorted(set(y_true))
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    if normalize:
        cm = cm.astype(float) / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(9, 7.2))
    im = ax.imshow(cm, cmap="Blues", vmin=0, vmax=cm.max())
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(title, fontsize=10)
    for i in range(len(labels)):
        for j in range(len(labels)):
            value = cm[i, j]
            if value:
                text = f"{value:.2f}" if normalize else str(int(value))
                ax.text(j, i, text, ha="center", va="center", fontsize=7,
                        color="white" if value > cm.max() * 0.55 else "black")
    fig.colorbar(im, ax=ax, shrink=0.82)
    fig.tight_layout()
    path = os.path.join(OUT, f"cm_{tag}.png")
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(path, dpi=140)
    plt.close(fig)
    print(f"  → {path}")


def main() -> int:
    data = dataset.load_all("data/public_sets")
    y_all = data["labels"]
    X_all = embedding.pose_embedding(data["landmarks"])
    folds = StratifiedKFold(5, shuffle=True, random_state=42)

    print("全量 11 类 · 姿态嵌入 63 维 · 随机森林")
    rf = RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1)
    pred = cross_val_predict(rf, X_all, y_all, cv=folds, n_jobs=-1)
    draw(y_all, pred, "all11_rf", "Full set, 11 classes, pose embedding, random forest")
    draw(y_all, pred, "all11_rf_norm", "Full set, 11 classes, pose embedding, random forest (row-normalised)", True)

    print("全量 11 类 · 原始坐标 99 维 · SVM(RBF)")
    X_raw = embedding.raw_coordinates(data["landmarks"], normalize=False)
    svm = Pipeline([("s", StandardScaler()), ("c", SVC(C=10.0))])
    pred_raw = cross_val_predict(svm, X_raw, y_all, cv=folds, n_jobs=-1)
    draw(y_all, pred_raw, "all11_svm_rawcoords",
         "Full set, 11 classes, RAW coordinates, SVM(RBF)")

    print("全量 11 类 · 姿态嵌入 63 维 · SVM(RBF)")
    pred_svm = cross_val_predict(svm, X_all, y_all, cv=folds, n_jobs=-1)
    draw(y_all, pred_svm, "all11_svm_embedding",
         "Full set, 11 classes, pose embedding, SVM(RBF)")

    # 深蹲二分类：阶段判定任务，与规则法对照
    keep = np.isin(y_all, ["squat_up", "squat_down"])
    y2 = (y_all[keep] == "squat_down").astype(int)
    print("深蹲上下二分类 · 姿态嵌入 63 维 · 随机森林")
    pred2 = cross_val_predict(RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1),
                              X_all[keep], y2, cv=folds, n_jobs=-1)
    draw(y2, pred2, "squat_binary_rf",
         "Squat up/down, pose embedding, random forest (0=up, 1=down)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
