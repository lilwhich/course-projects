"""动作类型自动识别：给定视频，判定是深蹲 / 俯卧撑 / 引体向上中的哪一种。

两条独立判据并用，互相校正：

**判据一 · 规则（主）**：看整段里哪一路关节角的摆动最大。摆动最大的那一路
即为该动作的主测角：膝角 → 深蹲；肘角 → 支撑类或拉类，再由躯干相对竖直的倾角
区分——躯干近竖直（悬挂）为引体向上，躯干近水平（趴姿）为俯卧撑。
摆动幅度用 5~95 分位差，对个别帧的噪声稳健。

**判据二 · 机器学习（辅）**：逐帧算姿态嵌入，用训练好的 kNN 分类，取多数票。
单帧分类对「站姿类」不可靠（折外混淆矩阵显示 squat 与 jumping_jack 互相误判），
故只作辅助与仲裁，不单独作结论。

两者一致时直接给出结论；不一致时以规则为准并标注分歧。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\identify_exercise.py data/raw/squat_self_1.mp4
    .venv\\Scripts\\python.exe tools\\identify_exercise.py <视频> --cache <缓存目录> --json
"""

from __future__ import annotations

import argparse
import json as json_module
import os
import pickle
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import embedding as embedding_module  # noqa: E402
import features as features_module  # noqa: E402
import skeleton  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

DEFAULT_MODEL = os.path.join(ROOT, "data", "models", "exercise_knn.pkl")
VIS_MIN = 0.5
MIN_SWING_DEG = 40.0        # 主测角摆动超过该值才认为有可辨识的动作
KNEE_ACTION = "squat"
TILT_SPLIT_DEG = 45.0       # 躯干相对竖直的倾角分界：小于此为竖直（拉类）


def torso_from_vertical(landmarks: np.ndarray, width: int, height: int) -> float:
    """躯干矢量相对竖直方向的夹角中位数（度）。站立/悬挂近 0，趴姿近 90。"""
    pts = features_module.to_pixel_coords(landmarks, width, height)
    shoulder = (pts[:, skeleton.LEFT_SHOULDER] + pts[:, skeleton.RIGHT_SHOULDER]) / 2.0
    hip = (pts[:, skeleton.LEFT_HIP] + pts[:, skeleton.RIGHT_HIP]) / 2.0
    vec = shoulder - hip
    mask = features_module.valid_mask(
        landmarks,
        (skeleton.LEFT_SHOULDER, skeleton.RIGHT_SHOULDER,
         skeleton.LEFT_HIP, skeleton.RIGHT_HIP), VIS_MIN)
    if not mask.any():
        return float("nan")
    ang = np.degrees(np.arctan2(np.abs(vec[mask, 0]), np.abs(vec[mask, 1])))
    return float(np.median(ang))


def swing(series: np.ndarray) -> float:
    finite = series[np.isfinite(series)]
    if finite.size < 5:
        return 0.0
    return float(np.percentile(finite, 95) - np.percentile(finite, 5))


def load_landmarks(target: str, cache: str | None, pose_config: dict):
    if cache:
        stem = os.path.splitext(os.path.basename(target))[0]
        npz = os.path.join(cache, f"{stem}.npz")
        if os.path.isfile(npz):
            with np.load(npz) as blob:
                return (blob["landmarks"].astype(np.float64),
                        int(blob["width"]), int(blob["height"]), True)
    import pipeline as pipeline_module  # 延迟导入：无缓存时才需要姿态估计
    from pose_estimator import PoseEstimator

    source = FileVideoSource(target)
    source.open()
    width, height = source.width, source.height
    estimator = PoseEstimator.from_config(pose_config)
    pipe = pipeline_module.PosePipeline(estimator, {"hud": False})
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
    stack = []
    try:
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            result = pipe.step(frame)
            stack.append(result.landmarks if result.landmarks is not None else blank)
    finally:
        source.release()
        estimator.close()
    return np.stack(stack), width, height, False


def main() -> int:
    parser = argparse.ArgumentParser(description="动作类型自动识别")
    parser.add_argument("target", help="视频文件")
    parser.add_argument("--cache", default=None, help="关键点缓存目录")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--json", action="store_true", help="以 JSON 输出（供其他脚本调用）")
    args = parser.parse_args()

    pose_config = config_module.load_pose_config()["pose"]
    landmarks, width, height, from_cache = load_landmarks(args.target, args.cache, pose_config)
    table = features_module.extract_features(landmarks, width, height, VIS_MIN)

    # ---- 判据一：规则
    swings = {}
    for name in ("knee", "hip", "ankle", "elbow", "body"):
        best = max(swing(table[f"left_{name}_deg"]), swing(table[f"right_{name}_deg"]))
        swings[name] = best
    dominant = max(swings, key=swings.get)
    tilt = torso_from_vertical(landmarks, width, height)

    rule_action, rule_note = None, ""
    if swings[dominant] < MIN_SWING_DEG:
        rule_note = f"最大摆动仅 {swings[dominant]:.1f}°，不足 {MIN_SWING_DEG:.0f}°，无成规模动作"
    elif dominant == "knee":
        rule_action = KNEE_ACTION
    elif dominant == "elbow":
        if np.isfinite(tilt) and tilt < TILT_SPLIT_DEG:
            rule_action = "pullup"
        else:
            rule_action = "pushup"
    else:
        rule_note = f"摆动最大的是 {dominant} 角，不在已支持的动作范围内"

    # ---- 判据二：kNN 多数票
    knn_vote, knn_conf, knn_hist = None, 0.0, {}
    if os.path.isfile(args.model):
        with open(args.model, "rb") as fh:
            bundle = pickle.load(fh)
        clf = bundle["model"]
        names = embedding_module.feature_names("embedding")
        idx = np.asarray([i for i, n in enumerate(names) if n.endswith(("_x", "_y"))])
        x = embedding_module.pose_embedding(landmarks)[:, idx]
        ok = np.isfinite(x).all(axis=1)
        if ok.sum() >= 5:
            pred = clf.predict(x[ok])
            labels, counts = np.unique(pred, return_counts=True)
            knn_hist = {str(l): int(c) for l, c in zip(labels, counts)}
            top = int(np.argmax(counts))
            knn_vote = str(labels[top])
            knn_conf = float(counts[top]) / float(counts.sum())

    verdict = rule_action or knn_vote
    agree = (rule_action is not None and knn_vote is not None and rule_action == knn_vote)
    supported = verdict in ("squat", "pushup", "pullup")
    config_path = os.path.join("configs", f"{verdict}.json") if supported else None

    if args.json:
        print(json_module.dumps({
            "video": args.target, "verdict": verdict,
            "rule_action": rule_action, "rule_note": rule_note,
            "knn_vote": knn_vote, "knn_confidence": round(knn_conf, 4),
            "knn_histogram": knn_hist, "agree": agree,
            "dominant_angle": dominant, "swings_deg": {k: round(v, 1) for k, v in swings.items()},
            "torso_from_vertical_deg": None if not np.isfinite(tilt) else round(tilt, 1),
            "config": config_path, "from_cache": from_cache,
        }, ensure_ascii=False, indent=2))
        return 0

    print("=" * 84)
    print(f"动作类型识别：{os.path.basename(args.target)}"
          f"（{'关键点缓存' if from_cache else '端到端推理'}，{landmarks.shape[0]} 帧）")
    print("=" * 84)
    print("判据一 · 规则（按主测角摆动）")
    for name, value in sorted(swings.items(), key=lambda kv: -kv[1]):
        mark = "  ← 最大" if name == dominant else ""
        print(f"    {name + ' 角':<8}{value:>8.1f}°{mark}")
    tilt_txt = "--" if not np.isfinite(tilt) else f"{tilt:.1f}°"
    print(f"    躯干相对竖直 {tilt_txt}（分界 {TILT_SPLIT_DEG:.0f}°，小于为竖直 → 拉类）")
    print(f"    → {'判定 ' + rule_action if rule_action else '未判定'}"
          + (f"（{rule_note}）" if rule_note else ""))
    print("判据二 · 机器学习（姿态嵌入 42 维 + kNN 多数票）")
    if knn_vote:
        hist = "  ".join(f"{k} {v}" for k, v in sorted(knn_hist.items(), key=lambda kv: -kv[1]))
        print(f"    → {knn_vote}（占 {knn_conf * 100:.1f}%）  分布：{hist}")
    else:
        print(f"    模型不可用或有效帧不足（{args.model}）")
    print("-" * 84)
    print(f"结论：{verdict}"
          + ("（两判据一致）" if agree else
             "（两判据不一致，以规则为准，机器学习仅作参考）" if rule_action and knn_vote else ""))
    if supported:
        print(f"建议配置：{config_path}")
    else:
        print("该动作不在已支持范围内（支持：深蹲 / 俯卧撑 / 引体向上）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
