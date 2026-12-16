# ══════════════════════════════════════════════════════════════════════════
#  配置层 —— config.py
#
#  一句话：所有可调参数都从 configs/*.json 读，代码里不硬编码阈值。
#
#  这个文件只有 58 行，但它是「加动作不改代码」这条结论的基础设施：
#      深蹲、俯卧撑、引体向上三个动作的差异，全部落在 JSON 里；
#      程序主体读配置，从不判断「现在做的是哪个动作」。
#
#  一句话能说清的收益：
#      做参数敏感性分析时，改 JSON 重跑即可，不用改源码、不用重新编译；
#      交给别人调参时，也只需要给他一个 JSON 文件。
#
#  代价（必须一起讲，否则是只讲好处）：
#      JSON 写错了不会在编辑时被发现，只会在运行时出错。
#      所以项目里另有一批验证脚本，改完配置要跑一遍回归。
# ══════════════════════════════════════════════════════════════════════════

"""参数加载。

所有可调参数放在 configs/*.json，代码内不硬编码阈值——
便于在实验章节做参数敏感性分析，也避免改一个数值要动源码。
"""

from __future__ import annotations

import json
import os

# 项目根目录：本文件位于 <root>/src/config.py，所以往上退两级。
# 注意：主代码讲解目录（主代码/）是副本，路径同样退两级到项目根，
# 因为它在根目录下、深度与 src/ 相同。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "configs")

# 姿态与绘制参数的默认值。
# 为什么留一份默认值在代码里？
#     JSON 缺字段时不会崩，缺哪项用默认补哪项——
#     配置文件可以只写「与默认不同」的项，改起来更短。
DEFAULT_POSE_CONFIG: dict = {
    "pose": {
        "model_complexity": 1,          # 0=lite / 1=full / 2=heavy
        "smooth_landmarks": True,
        "enable_segmentation": False,   # 开着会明显变慢，本项目不用
        "min_detection_confidence": 0.5,
        "min_tracking_confidence": 0.5,
    },
    "draw": {
        "visibility_threshold": 0.5,    # 低于这个可见度的关键点不画、不用
        "line_thickness": 3,
        "circle_radius": 4,
        "hud": True,                    # 画面角上是否显示帧号与耗时
    },
    "runtime": {
        "output_max_side": 1280,        # 输出视频长边上限
        "progress_every": 30,           # 每多少帧打一行进度
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并，override 覆盖 base；不改动入参。

    为什么不用 dict.update() 了事？
        update 是浅合并：配置里只写了 pose.model_complexity 时，
        整个 pose 段会被替换成只有一项的字典，其余默认值全丢。
        递归合并才能做到「只覆盖写了的那个键」。
    """
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)   # 两边都是字典 → 继续往下合
        else:
            out[key] = value                          # 否则直接覆盖
    return out


def load_json(path: str) -> dict:
    """读一个 JSON 文件。统一用 utf-8，配置文件里有中文标签。"""
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_pose_config(path: str | None = None) -> dict:
    """读取姿态配置；缺省读 configs/pose.json，缺失字段用内置默认值补齐。"""
    path = path or os.path.join(CONFIG_DIR, "pose.json")
    if not os.path.isfile(path):
        # 文件都不存在时，返回默认值的**深拷贝**。
        # 注意 json 序列化再反序列化这一手：它是最省事的深拷贝，
        # 避免调用方改了返回的字典、把模块级默认值也改掉。
        return json.loads(json.dumps(DEFAULT_POSE_CONFIG))
    return _deep_merge(DEFAULT_POSE_CONFIG, load_json(path))


# ══════════════════════════════════════════════════════════════════════════
#  配置文件长什么样（三个动作只有五处不同）
#
#  configs/squat.json 的骨架：
#      exercise            动作标识，与文件名一致
#      display_name        界面上显示的中文名
#      primary_angle       主测角：深蹲=knee，俯卧撑/引体=elbow
#      visibility_threshold 关键点可见度下限
#      counter             阈值、口径、停留约束、自适应参数
#      smoothing           平滑窗口
#      quality             指标声明、权重、等级门槛
#
#  ★ 一个必须知道的陷阱：
#      quality.metrics 与 quality.weights 两段是**整体替换**，
#      不与默认表求并集。
#      原因是求并集会让深蹲的指标（比如 trunk）渗进别的动作，
#      而那个动作的配置里根本没打算要这一项。
#      所以给新动作写配置时，metrics 段要把需要的项写全。
# ══════════════════════════════════════════════════════════════════════════
