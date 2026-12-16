"""动作分析引擎：一段视频 → 计数与逐次评分。

全项目唯一的分析链路实现在这里。界面层（src/gui/）与命令行脚本
（tools/verify_stage6.py）都从这里调用，避免两处各写一遍导致结果分叉。

链路：视频 → 关键点 → 关节角特征 → 平滑 → 计数 → 分段与评分。
指标由动作配置文件声明，本模块不含任何动作专属逻辑。
"""

from __future__ import annotations

import os
from typing import Callable

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np

import adaptive as adaptive_module
import counter as counter_module
import features as features_module
import pipeline as pipeline_module
import quality as quality_module
import smoothing as smoothing_module
from pose_estimator import PoseEstimator
from video_source import FileVideoSource

# 辅助序列来源：键名与配置里 metrics.<name>.series 对应
AUX_SINGLE = {"trunk_tilt": "trunk_tilt_deg"}

# 界面层回调：progress(已完成帧数, 总帧数)；should_cancel() 返回 True 表示请求终止
ProgressFn = Callable[[int, int], None]
CancelFn = Callable[[], bool]
# 逐帧回调：(带骨架的画面, 关键点或 None)。供界面显示分析进度，不影响分析结果。
FrameFn = Callable[[np.ndarray, np.ndarray | None], None]


# ---------------------------------------------------------------- 输入


def landmarks_from_video(path: str, pose_config: dict,
                         progress: ProgressFn | None = None,
                         should_cancel: CancelFn | None = None,
                         on_frame: FrameFn | None = None):
    """端到端跑一遍视频，返回 (times, landmarks, width, height)。

    progress 与 should_cancel 供界面层显示进度、响应取消；不传时行为与原实现一致。
    on_frame 每帧回调一次，传入已叠加骨架的画面——只用于显示，不参与计算。
    中途被取消时返回 None。
    """
    source = FileVideoSource(path)
    source.open()
    width, height, fps = source.width, source.height, source.fps
    total = source.frame_count
    estimator = PoseEstimator.from_config(pose_config)
    pipe = pipeline_module.PosePipeline(estimator, {"hud": False})

    times: list[float] = []
    stack: list[np.ndarray] = []
    blank = np.full((estimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
    cancelled = False
    try:
        index = 0
        while True:
            if should_cancel is not None and should_cancel():
                cancelled = True
                break
            ok, frame = source.read()
            if not ok or frame is None:
                break
            result = pipe.step(frame)
            times.append(index / fps)
            stack.append(result.landmarks if result.landmarks is not None else blank)
            if on_frame is not None:
                on_frame(result.frame, result.landmarks)
            index += 1
            if progress is not None and (index % 5 == 0 or index == total):
                progress(index, total)
    finally:
        source.release()
        estimator.close()
    if cancelled:
        return None
    return np.asarray(times), np.stack(stack), width, height


# ---------------------------------------------------------------- 分析


def build_aux(table: dict, side: str, names: list[str]) -> dict:
    """按指标声明的 series 名，从特征表取出辅助角序列。

    trunk_tilt 是单一序列（不分左右）；其余（body、hip 等）先取主测侧，
    主测侧无效处用另一侧补，与主测角的处理一致。
    """
    other = "right" if side == "left" else "left"
    aux: dict[str, np.ndarray] = {}
    for name in names:
        if name in AUX_SINGLE:
            aux[name] = table[AUX_SINGLE[name]]
        else:
            key = f"_{name}_deg"
            aux[name] = features_module.fuse_sides(
                table[f"{side}{key}"], table[f"{other}{key}"]
            )
    return aux


def aux_names_of(quality_config: dict) -> list[str]:
    metrics = (quality_config.get("metrics")
               or quality_module.DEFAULT_QUALITY_CONFIG["metrics"])
    names = {
        str(spec["series"]) for spec in metrics.values()
        if str(spec.get("kind", "")) == "deviation" and spec.get("series")
    }
    return sorted(names)


def analyse(landmarks, times, width, height, action_config: dict,
            depth_mode: str | None, adaptive: bool = False):
    """一条序列走完整链路，返回中间量字典供打印与绘图。"""
    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary_angle = str(action_config.get("primary_angle", "knee"))
    smoothing_config = dict(action_config.get("smoothing", {}))
    counter_config = dict(action_config.get("counter", {}))

    table = features_module.extract_features(landmarks, width, height, vis_min)
    side = features_module.pick_primary_side(table, primary_angle)
    left = table[f"left_{primary_angle}_deg"]
    right = table[f"right_{primary_angle}_deg"]
    fused = (features_module.fuse_sides(left, right) if side == "left"
             else features_module.fuse_sides(right, left))

    smoothed = smoothing_module.smooth_series(
        fused,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=smoothing_config.get("ema_alpha"),
    )

    thresholds = None
    if adaptive:
        thresholds = adaptive_module.suggest_from_config(
            smoothed, dict(counter_config.get("adaptive", {}))
        )
        if thresholds is None:
            print("  自适应阈值：本段活动范围过小，判定为无成规模动作，退回固定阈值")
        else:
            counter_config["down_threshold"] = thresholds.down_threshold
            counter_config["up_threshold"] = thresholds.up_threshold

    counted = counter_module.HysteresisCounter.from_config(counter_config).run(smoothed, times)

    quality_config = dict(action_config.get("quality", {}))
    if depth_mode:
        metrics = dict(quality_config.get("metrics", {}))
        depth = dict(metrics.get("depth", {}))
        depth["score_on"] = depth_mode
        metrics["depth"] = depth
        quality_config["metrics"] = metrics

    aux = build_aux(table, side, aux_names_of(quality_config))

    report = quality_module.analyze_reps(
        angle=smoothed,
        states=counted.states,
        times=times,
        sides=(left, right),
        aux=aux,
        view_ratio=features_module.body_plane_ratio(landmarks, width, height, vis_min),
        config=quality_config,
    )
    report.counter_count = int(counted.count)
    return {
        "table": table, "side": side, "fused": fused, "smoothed": smoothed,
        "counted": counted, "report": report, "times": times,
        "landmarks": landmarks, "width": width, "height": height, "vis_min": vis_min,
        "counter_config": counter_config, "thresholds": thresholds,
        "primary_angle": primary_angle,
        "depth_mode": report.config["metrics"]["depth"].get("score_on", "absolute"),
    }


def run_video(path: str, pose_config: dict, action_config: dict,
              depth_mode: str | None = None, adaptive: bool = False,
              progress: ProgressFn | None = None,
              should_cancel: CancelFn | None = None,
              on_frame: FrameFn | None = None):
    """一段视频走完整链路，返回 analyse() 的中间量字典；中途被取消时返回 None。"""
    loaded = landmarks_from_video(path, pose_config, progress, should_cancel, on_frame)
    if loaded is None:
        return None
    times, landmarks, width, height = loaded
    return analyse(landmarks, times, width, height, action_config, depth_mode, adaptive)
