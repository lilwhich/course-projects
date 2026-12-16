"""参数加载。

所有可调参数放在 configs/*.json，代码内不硬编码阈值——
便于在实验章节做参数敏感性分析，也避免改一个数值要动源码。
"""

from __future__ import annotations

import json
import os

# 项目根目录：本文件位于 <root>/src/config.py
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "configs")

DEFAULT_POSE_CONFIG: dict = {
    "pose": {
        "model_complexity": 1,
        "smooth_landmarks": True,
        "enable_segmentation": False,
        "min_detection_confidence": 0.5,
        "min_tracking_confidence": 0.5,
    },
    "draw": {
        "visibility_threshold": 0.5,
        "line_thickness": 3,
        "circle_radius": 4,
        "hud": True,
    },
    "runtime": {
        "output_max_side": 1280,
        "progress_every": 30,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并，override 覆盖 base；不改动入参。"""
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_pose_config(path: str | None = None) -> dict:
    """读取姿态配置；缺省读 configs/pose.json，缺失字段用内置默认值补齐。"""
    path = path or os.path.join(CONFIG_DIR, "pose.json")
    if not os.path.isfile(path):
        return json.loads(json.dumps(DEFAULT_POSE_CONFIG))
    return _deep_merge(DEFAULT_POSE_CONFIG, load_json(path))
