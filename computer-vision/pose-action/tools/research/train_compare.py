"""传统机器学习分类器的对比实验。

四组实验，同一份流水线只换变量：

1. `model`      模型对比。固定特征与划分，比较 8 种分类器。
2. `feature`    特征消融。固定模型，比较原始坐标、归一化坐标、姿态嵌入。
3. `source`     跨源泛化。在某一来源上训练，在另一来源上测试。
4. `curve`      学习曲线。训练样本量对准确率的影响。

运行：
    .venv\\Scripts\\python.exe tools\\research\\train_compare.py --exp all

结果落盘 `data/processed/results/`，同名 CSV 与 PNG。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

import dataset  # noqa: E402
import embedding  # noqa: E402

from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_val_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix

RESULT_DIR = "data/processed/results"
SEED = 42
FOLDS = 5


def build_models() -> dict[str, object]:
    """分类器集合。需要距离度量的统一放进带标准化的流水线。"""
    def scaled(estimator):
        return Pipeline([("scaler", StandardScaler()), ("clf", estimator)])

    return {
        "kNN(k=1)": scaled(KNeighborsClassifier(n_neighbors=1)),
        "kNN(k=3)": scaled(KNeighborsClassifier(n_neighbors=3)),
        "kNN(k=5)": scaled(KNeighborsClassifier(n_neighbors=5)),
        "kNN(k=9)": scaled(KNeighborsClassifier(n_neighbors=9)),
        "SVM(RBF)": scaled(SVC(C=10.0, gamma="scale")),
        "SVM(linear)": scaled(SVC(kernel="linear", C=1.0)),
        "逻辑回归": scaled(LogisticRegression(max_iter=1000, C=1.0)),
        "MLP(64)": scaled(MLPClassifier(hidden_layer_sizes=(64,), max_iter=1200,
                                        random_state=SEED, early_stopping=False)),
        "随机森林": RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1),
        "梯度提升": HistGradientBoostingClassifier(random_state=SEED),
    }


def evaluate(X: np.ndarray, y: np.ndarray, models: dict[str, object],
             folds: int = FOLDS) -> list[dict]:
    """分层交叉验证。同时记录拟合与预测耗时。"""
    splitter = StratifiedKFold(n_splits=folds, shuffle=True, random_state=SEED)
    rows = []
    for name, model in models.items():
        t0 = time.perf_counter()
        scores = cross_val_score(model, X, y, cv=splitter, scoring="accuracy", n_jobs=1)
        t1 = time.perf_counter()
        preds = cross_val_predict(model, X, y, cv=splitter, n_jobs=1)
        t2 = time.perf_counter()
        rows.append({
            "模型": name,
            "准确率": scores.mean(),
            "准确率标准差": scores.std(),
            "宏F1": f1_score(y, preds, average="macro", zero_division=0),
            "每折毫秒": (t1 - t0) * 1000 / folds,
            "预测毫秒/样本": (t2 - t1) * 1000 / len(y),
            "_pred": preds,
        })
    return rows


# ---------------------------------------------------------------- 实验 1：模型对比

def exp_model(data: dict, out_dir: str) -> None:
    print("\n" + "=" * 78)
    print("实验 1：模型对比")
    print("=" * 78)

    subsets = {
        "kaggle_10cls": data["sources"] == "kaggle",
        "all_11cls": np.ones(len(data["labels"]), dtype=bool),
    }
    features = {"embedding_63d": "embedding", "coords_99d": "coords"}

    all_rows = []
    for sub_name, mask in subsets.items():
        for feat_name, mode in features.items():
            X = embedding.embedding_to_vector(data["landmarks"][mask], mode)
            y = data["labels"][mask]
            print(f"\n--- {sub_name} × {feat_name}：{X.shape[0]} 样本 / {len(set(y))} 类 ---")
            rows = evaluate(X, y, build_models())
            rows.sort(key=lambda r: -r["准确率"])
            print(f"{'模型':14s}{'准确率':>10s}{'标准差':>9s}{'宏F1':>9s}"
                  f"{'每折耗时':>11s}{'预测μs/样本':>13s}")
            for r in rows:
                print(f"{r['模型']:14s}{r['准确率']*100:9.2f}%{r['准确率标准差']*100:8.2f}%"
                      f"{r['宏F1']*100:8.2f}%{r['每折毫秒']:10.0f}ms"
                      f"{r['预测毫秒/样本']*1000:12.1f}")
            for r in rows:
                rec = {k: v for k, v in r.items() if not k.startswith("_")}
                rec.update({"子集": sub_name, "特征": feat_name, "样本数": int(X.shape[0])})
                all_rows.append(rec)

            best = max(rows, key=lambda r: r["准确率"])
            save_confusion(y, best["_pred"], f"{sub_name}_{feat_name}", out_dir)

    write_csv(os.path.join(out_dir, "exp1_model.csv"), all_rows)


# ---------------------------------------------------------------- 实验 2：特征消融

def exp_feature(data: dict, out_dir: str) -> None:
    print("\n" + "=" * 78)
    print("实验 2：特征消融（固定分类器，只换特征）")
    print("=" * 78)

    mask = np.ones(len(data["labels"]), dtype=bool)
    y = data["labels"][mask]
    models = {
        "kNN(k=5)": Pipeline([("scaler", StandardScaler()),
                              ("clf", KNeighborsClassifier(n_neighbors=5))]),
        "SVM(RBF)": Pipeline([("scaler", StandardScaler()),
                              ("clf", SVC(C=10.0))]),
        "随机森林": RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1),
    }
    modes = {
        "原始坐标99维": "coords_raw",
        "归一化坐标99维": "coords",
        "姿态嵌入63维": "embedding",
    }

    rows = []
    print(f"{'特征':20s}{'维度':>6s}" + "".join(f"{m:>12s}" for m in models))
    for feat_name, mode in modes.items():
        X = embedding.embedding_to_vector(data["landmarks"][mask], mode)
        line = f"{feat_name:20s}{X.shape[1]:6d}"
        for model_name, model in models.items():
            scores = cross_val_score(model, X, y, cv=StratifiedKFold(
                FOLDS, shuffle=True, random_state=SEED), scoring="accuracy", n_jobs=-1)
            line += f"{scores.mean()*100:11.2f}%"
            rows.append({"特征": feat_name, "维度": X.shape[1], "模型": model_name,
                         "准确率": scores.mean(), "标准差": scores.std()})
        print(line)
    write_csv(os.path.join(out_dir, "exp2_feature.csv"), rows)


# ---------------------------------------------------------------- 实验 3：跨源泛化

def exp_cross_source(data: dict, out_dir: str) -> None:
    print("\n" + "=" * 78)
    print("实验 3：跨源泛化（训练于 A 来源，测试于 B 来源）")
    print("=" * 78)

    # 只保留三个来源都有的四类，保证训练集与测试集类别集合一致
    common = {"squat_up", "squat_down", "pushup_up", "pushup_down"}
    keep = np.array([lab in common for lab in data["labels"]])
    landmarks, labels, sources = (data["landmarks"][keep], data["labels"][keep],
                                  data["sources"][keep])
    # vinvinz_new 与 vinvinz_test 合并为一个来源
    sources = np.where(np.char.startswith(sources.astype(str), "vinvinz"),
                       "vinvinz", sources)
    print(f"共同类别 {sorted(common)}，样本 {keep.sum()} 例")
    print("来源分布：" + "  ".join(
        f"{s}={np.sum(sources == s)}" for s in sorted(set(sources))))

    rows = []
    for mode, feat_name in (("embedding", "姿态嵌入63维"), ("coords_raw", "原始坐标99维")):
        print(f"\n--- 特征：{feat_name} ---")
        X = embedding.embedding_to_vector(landmarks, mode)
        print(f"{'训练源':12s}{'测试源':12s}{'样本':>7s}{'准确率':>10s}{'宏F1':>9s}")
        for train_src in sorted(set(sources)):
            for test_src in sorted(set(sources)):
                if train_src == test_src:
                    continue
                tr, te = sources == train_src, sources == test_src
                model = Pipeline([("scaler", StandardScaler()),
                                  ("clf", SVC(C=10.0))])
                model.fit(X[tr], labels[tr])
                pred = model.predict(X[te])
                acc = accuracy_score(labels[te], pred)
                f1 = f1_score(labels[te], pred, average="macro", zero_division=0)
                print(f"{train_src:12s}{test_src:12s}{te.sum():7d}{acc*100:9.2f}%{f1*100:8.2f}%")
                rows.append({"特征": feat_name, "训练源": train_src, "测试源": test_src,
                             "测试样本数": int(te.sum()), "准确率": acc, "宏F1": f1})
    write_csv(os.path.join(out_dir, "exp3_cross_source.csv"), rows)


# ---------------------------------------------------------------- 实验 4：学习曲线

def exp_curve(data: dict, out_dir: str) -> None:
    print("\n" + "=" * 78)
    print("实验 4：学习曲线（训练样本量 → 准确率）")
    print("=" * 78)

    X = embedding.embedding_to_vector(data["landmarks"], "embedding")
    y = data["labels"]
    rng = np.random.default_rng(SEED)
    folds = StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)

    sizes = [50, 100, 200, 400, 800, 1600, 2400, len(y)]
    models = {
        "kNN(k=5)": Pipeline([("scaler", StandardScaler()),
                              ("clf", KNeighborsClassifier(n_neighbors=5))]),
        "SVM(RBF)": Pipeline([("scaler", StandardScaler()), ("clf", SVC(C=10.0))]),
        "随机森林": RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=-1),
    }

    rows = []
    print(f"{'训练样本':>9s}" + "".join(f"{m:>12s}" for m in models))
    for size in sizes:
        if size >= len(y):
            idx = np.arange(len(y))
        else:
            idx = rng.choice(len(y), size=size, replace=False)
        line = f"{len(idx):9d}"
        for model_name, model in models.items():
            scores = cross_val_score(model, X[idx], y[idx], cv=folds,
                                     scoring="accuracy", n_jobs=-1)
            line += f"{scores.mean()*100:11.2f}%"
            rows.append({"训练样本数": int(len(idx)), "模型": model_name,
                         "准确率": scores.mean(), "标准差": scores.std()})
        print(line)
    write_csv(os.path.join(out_dir, "exp4_curve.csv"), rows)


# ---------------------------------------------------------------- 输出工具

def write_csv(path: str, rows: list[dict]) -> None:
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"  → {path}")


def save_confusion(y_true, y_pred, tag: str, out_dir: str) -> None:
    """混淆矩阵落盘 PNG。用 matplotlib 直接画，避免 seaborn 依赖。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = sorted(set(y_true))
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    # matplotlib 内置字体不含中文字形，图内文本一律英文
    fig, ax = plt.subplots(figsize=(8, 6.5))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(f"Confusion matrix - {tag}")
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j]:
                ax.text(j, i, str(cm[i, j]), ha="center", va="center", fontsize=7,
                        color="white" if cm[i, j] > cm.max() * 0.5 else "black")
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    path = os.path.join(out_dir, f"confusion_{tag}.png")
    os.makedirs(out_dir, exist_ok=True)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    print(f"  → {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="传统机器学习分类器对比实验")
    parser.add_argument("--exp", default="all",
                        choices=["all", "model", "feature", "source", "curve"])
    parser.add_argument("--root", default="data/public_sets")
    parser.add_argument("--out", default=RESULT_DIR)
    args = parser.parse_args()

    data = dataset.load_all(args.root)
    print(f"载入 {len(data['labels'])} 样本，{len(set(data['labels']))} 类，"
          f"{len(set(data['sources']))} 个来源")
    os.makedirs(args.out, exist_ok=True)

    if args.exp in ("all", "model"):
        exp_model(data, args.out)
    if args.exp in ("all", "feature"):
        exp_feature(data, args.out)
    if args.exp in ("all", "source"):
        exp_cross_source(data, args.out)
    if args.exp in ("all", "curve"):
        exp_curve(data, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
