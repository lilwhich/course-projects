"""规则判定器与机器学习判定器的同任务对照。

任务：判定深蹲处于「蹲下」还是「站起」姿态（二分类），样本取自三个公开来源的
`squat_up` 与 `squat_down` 两类，共 986 例。

两个判定器：

    规则法    膝角 = ∠(髋, 膝, 踝)，低于阈值判「蹲下」。阈值在训练折上扫描得到，
              故规则法也有一个可学习参数，与机器学习法在同一条件下比较。
    机器学习  归一化姿态嵌入 63 维 + 分类器。

对照的价值在于同一任务、同一划分、同一评价口径下直接比出差异，并把差异归因到
特征构造方式。附带验证一条既定结论：**各向异性坐标（x、y 按图像宽高分别归一化）
算出的膝角有失真**——三个来源中只有 vinvinz 属于此类，其规则法表现可用于定量说明。

运行：
    .venv\\Scripts\\python.exe tools\\research\\rule_vs_ml.py
"""

from __future__ import annotations

import argparse
import csv
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

import dataset  # noqa: E402
import embedding  # noqa: E402
import skeleton  # noqa: E402

from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.metrics import accuracy_score, f1_score  # noqa: E402
from sklearn.model_selection import StratifiedKFold  # noqa: E402
from sklearn.neighbors import KNeighborsClassifier  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.svm import SVC  # noqa: E402

TARGET = {"squat_down", "squat_up"}
POSITIVE = "squat_down"


def knee_angle_deg(landmarks: np.ndarray) -> np.ndarray:
    """左右膝角均值 (N,)，用输入自身的坐标直接计算。

    三个来源的坐标空间不同，此处**不做**像素还原——这正是要检验的变量。
    各向同性坐标（像素、米制世界坐标）下结果正确；各向异性坐标
    （x 除以宽、y 除以高）下结果失真。

    夹角计算对镜像变换不变，故各来源 y 轴朝向不一致（图像坐标 y 向下、
    世界坐标 y 向上）不影响结果，无需额外处理。
    """
    pts = np.asarray(landmarks, dtype=np.float64)[:, :, :2]
    angles = []
    for hip, knee, ankle in ((skeleton.LEFT_HIP, skeleton.LEFT_KNEE, skeleton.LEFT_ANKLE),
                             (skeleton.RIGHT_HIP, skeleton.RIGHT_KNEE, skeleton.RIGHT_ANKLE)):
        u = pts[:, hip] - pts[:, knee]
        v = pts[:, ankle] - pts[:, knee]
        nu = np.linalg.norm(u, axis=-1)
        nv = np.linalg.norm(v, axis=-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            cos = np.clip(np.sum(u * v, axis=-1) / (nu * nv), -1.0, 1.0)
        angles.append(np.degrees(np.arccos(cos)))
    return np.nanmean(np.stack(angles, axis=0), axis=0)


def best_threshold(train_angle: np.ndarray, train_y: np.ndarray,
                   grid: np.ndarray) -> tuple[float, float]:
    """在训练折上扫描阈值，返回 (阈值, 训练准确率)。低于阈值判为正类。"""
    best_t, best_acc = float(grid[0]), -1.0
    for t in grid:
        pred = (train_angle < t).astype(int)
        acc = (pred == train_y).mean()
        if acc > best_acc:
            best_t, best_acc = float(t), float(acc)
    return best_t, best_acc


def main() -> int:
    parser = argparse.ArgumentParser(description="规则法 vs 机器学习法")
    parser.add_argument("--root", default="data/public_sets")
    parser.add_argument("--out", default="data/processed/results")
    args = parser.parse_args()

    data = dataset.load_all(args.root)
    keep = np.isin(data["labels"], list(TARGET))
    landmarks = data["landmarks"][keep]
    labels = data["labels"][keep]
    sources = data["sources"][keep]
    y = (labels == POSITIVE).astype(int)
    print(f"样本 {len(y)} 例：{POSITIVE} {y.sum()} / squat_up {(1 - y).sum()}")

    angle = knee_angle_deg(landmarks)
    print(f"膝角范围 {np.nanmin(angle):.1f}° ~ {np.nanmax(angle):.1f}°")
    for src in sorted(set(sources)):
        m = sources == src
        print(f"  {src:14s} 膝角 {np.nanmin(angle[m]):6.1f}° ~ {np.nanmax(angle[m]):6.1f}°"
              f"   蹲下样本均值 {np.nanmean(angle[m & (y == 1)]):6.1f}°"
              f"   站起样本均值 {np.nanmean(angle[m & (y == 0)]):6.1f}°")

    features = embedding.pose_embedding(landmarks)
    ml_models = {
        "kNN(k=5)": Pipeline([("s", StandardScaler()), ("c", KNeighborsClassifier(5))]),
        "SVM(RBF)": Pipeline([("s", StandardScaler()), ("c", SVC(C=10.0))]),
        "随机森林": RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1),
    }

    grid = np.arange(60.0, 181.0, 1.0)
    folds = StratifiedKFold(5, shuffle=True, random_state=42)
    rows = []

    for scope in ["全部来源"] + sorted(set(sources)):
        mask = np.ones(len(y), dtype=bool) if scope == "全部来源" else (sources == scope)
        ys = y[mask]
        if len(set(ys)) < 2 or mask.sum() < 20:
            print(f"\n跳过 {scope}（样本 {mask.sum()} 例，不足以分层）")
            continue
        print(f"\n--- {scope}：{mask.sum()} 例 ---")
        accs_rule, preds_rule = [], np.zeros(len(ys), dtype=int)
        for tr, te in folds.split(np.zeros(len(ys)), ys):
            t, _ = best_threshold(angle[mask][tr], ys[tr], grid)
            preds_rule[te] = (angle[mask][te] < t).astype(int)
            accs_rule.append((preds_rule[te] == ys[te]).mean())
        rule_acc = float(np.mean(accs_rule))
        rule_f1 = f1_score(ys, preds_rule, average="macro", zero_division=0)
        print(f"{'规则法(膝角阈值)':22s}{rule_acc*100:9.2f}%{rule_f1*100:9.2f}%")
        rows.append({"范围": scope, "方法": "规则法(膝角阈值)",
                     "准确率": rule_acc, "宏F1": rule_f1})

        Xs = features[mask]
        for name, model in ml_models.items():
            preds = np.zeros(len(ys), dtype=int)
            for tr, te in folds.split(Xs, ys):
                model.fit(Xs[tr], ys[tr])
                preds[te] = model.predict(Xs[te])
            acc = accuracy_score(ys, preds)
            f1 = f1_score(ys, preds, average="macro", zero_division=0)
            print(f"{'姿态嵌入 + ' + name:22s}{acc*100:9.2f}%{f1*100:9.2f}%")
            rows.append({"范围": scope, "方法": f"姿态嵌入 + {name}",
                         "准确率": acc, "宏F1": f1})

    path = os.path.join(args.out, "exp5_rule_vs_ml.csv")
    os.makedirs(args.out, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=["范围", "方法", "准确率", "宏F1"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n→ {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
