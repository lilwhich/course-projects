# ══════════════════════════════════════════════════════════════════════════
#  第 8 讲 · 主入口 —— analysis.py
#
#  一句话：一段视频进来，出去两个结果——「做了几次」与「每一次多少分」。
#
#  这个文件只有三个函数，按调用顺序读：
#      ① landmarks_from_video()  视频 ──→ 关键点序列
#      ② analyse()               关键点 ──→ 计数 + 逐次评分   ← 主逻辑全在这里
#      ③ run_video()             把 ①② 接起来
#
#  被老师要求「打开主代码」时，直接翻到 analyse()。
#  那一个函数六十行，从角度一路走到评分，整条链路看得完。
#
#  设计上有一条贯穿全项目的原则：
#      分析链路**只有这一份实现**。界面（src/gui/）、命令行脚本（tools/）、
#      实时模块（src/realtime.py）都调这里，不各写一遍。
#      两处实现迟早算出不同结果，那是演示事故的根源。
# ══════════════════════════════════════════════════════════════════════════

"""动作分析引擎：一段视频 → 计数与逐次评分。

链路：视频 → 关键点 → 关节角特征 → 平滑 → 计数 → 分段与评分。
指标由动作配置文件声明，本模块不含任何动作专属逻辑。
"""

from __future__ import annotations

import os
from typing import Callable

# 把 TensorFlow / MediaPipe 的 C++ 日志压到只报错误。
# 必须在 import mediapipe 之前设，晚了不生效——它是在 import 时读这两个环境变量。
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np

# 下面这些是本项目自己的模块，全部是「扁平 import」——因为运行时把 src/ 加进了 sys.path。
import adaptive as adaptive_module
import counter as counter_module
import features as features_module
import pipeline as pipeline_module
import quality as quality_module
import smoothing as smoothing_module
from pose_estimator import PoseEstimator
from video_source import FileVideoSource

# ── 辅助序列来源表 ────────────────────────────────────────────────────────
# 配置里每个指标会声明它要读哪条序列（metrics.<名字>.series）。
# 这里把「指标里的名字」翻译成「特征表里的列名」。
#
# 为什么只有 trunk_tilt 一条？
#   它是单一序列（肩中点→髋中点，不分左右）。
#   其余如 body、hip 都是左右各一条，需要按主测侧融合，走下面的分支处理。
AUX_SINGLE = {"trunk_tilt": "trunk_tilt_deg"}


# ── 三个回调类型（供界面层用，不传就完全不影响分析）───────────────────────
ProgressFn = Callable[[int, int], None]   # 进度：(已完成帧数, 总帧数)
CancelFn = Callable[[], bool]             # 取消：返回 True 表示请求终止
FrameFn = Callable[[np.ndarray, np.ndarray | None], None]  # 逐帧：(带骨架的画面, 关键点)


# ══════════════════════════════════════════════════════════════════════════
#  ① 视频 → 关键点
# ══════════════════════════════════════════════════════════════════════════


def landmarks_from_video(path: str, pose_config: dict,
                         progress: ProgressFn | None = None,
                         should_cancel: CancelFn | None = None,
                         on_frame: FrameFn | None = None):
    """端到端跑一遍视频，返回 (times, landmarks, width, height)。

    参数
        path            视频路径（必须是 ASCII 文件名，Windows 下中文路径 cv2 读不了）
        pose_config     configs/pose.json 的字典：model_complexity 等
        progress        可选，每 5 帧回调一次，供界面画进度条
        should_cancel   可选，界面点「取消」时返回 True，这里就停下
        on_frame        可选，每帧回调一次（画面已叠好骨架）——**只用于显示**

    返回
        times       (N,)       每帧的时间戳（秒），第 i 帧 = i / fps
        landmarks   (N,33,4)   x、y、z、visibility；未检出人体的帧整行填 NaN
        width, height          视频宽高，后面算角度要用

    中途被取消时返回 None。

    为什么未检出帧要填 NaN 而不是 0？
        0 表示「坐标退化到图像原点」，是一个真实的坏值；NaN 表示「这一帧没有数据」。
        上层必须能区分这两件事——凑成 0 会让角度算成 0°，被当成「蹲到底了」。
    """
    source = FileVideoSource(path)
    source.open()
    width, height, fps = source.width, source.height, source.fps
    total = source.frame_count

    estimator = PoseEstimator.from_config(pose_config)
    # hud=False：这里是取数据，不需要画面角上的帧号与耗时。
    pipe = pipeline_module.PosePipeline(estimator, {"hud": False})

    times: list[float] = []
    stack: list[np.ndarray] = []          # 每帧一行 (33,4)，最后 np.stack 成三维数组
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
                break                      # 读到结尾

            result = pipe.step(frame)      # 推理 + 画骨架
            times.append(index / fps)      # 时刻由帧号反算，保证与源帧号严格对齐
            stack.append(result.landmarks if result.landmarks is not None else blank)

            # 显示回调放在计算之外：它只把画面交出去，不碰任何数据
            if on_frame is not None:
                on_frame(result.frame, result.landmarks)

            index += 1
            # 每 5 帧报一次进度，减少跨线程信号的数量
            if progress is not None and (index % 5 == 0 or index == total):
                progress(index, total)
    finally:
        # 无论正常结束、异常还是取消，都要释放文件句柄与 MediaPipe 实例
        source.release()
        estimator.close()

    if cancelled:
        return None
    return np.asarray(times), np.stack(stack), width, height


# ══════════════════════════════════════════════════════════════════════════
#  ② 关键点 → 计数与评分（主逻辑）
# ══════════════════════════════════════════════════════════════════════════


def build_aux(table: dict, side: str, names: list[str]) -> dict:
    """按指标声明的 series 名，从特征表取出辅助角序列。

    辅助序列是「除主测角以外还需要用到的角」。
    例如深蹲的躯干前倾、俯卧撑的身体直线度，都要单独取出来给评分用。

    两种取法：
        trunk_tilt  单一序列，不分左右，直接拿
        其他        左右各一条，先取主测侧，主测侧无效处用另一侧补
                    （与主测角的融合规则完全一致，避免两套规则打架）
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
    """扫描配置，列出所有「偏离型」指标需要哪些辅助序列。

    为什么要扫配置而不是写死？
        因为加动作时不允许改代码。俯卧撑要 body，深蹲要 trunk_tilt，
        这个差异必须由配置文件决定，不能写死在这个函数里。
    """
    metrics = (quality_config.get("metrics")
               or quality_module.DEFAULT_QUALITY_CONFIG["metrics"])
    names = {
        str(spec["series"]) for spec in metrics.values()
        if str(spec.get("kind", "")) == "deviation" and spec.get("series")
    }
    return sorted(names)


def analyse(landmarks, times, width, height, action_config: dict,
            depth_mode: str | None, adaptive: bool = False):
    """一条序列走完整链路，返回中间量字典供打印与绘图。

    ★ 这就是「主代码」的核心。整条链路七步，在这里一线串完。

    七步与对应模块：
        ① 特征提取   features.extract_features    关键点 → 各种关节角
        ② 选主测侧   features.pick_primary_side   侧拍时远侧肢体常被遮挡，取有效帧多的一侧
        ③ 平滑       smoothing.smooth_series      去抖动
        ④ 自适应阈值 adaptive.suggest_thresholds  可选，按本段活动范围重估阈值
        ⑤ 计数       counter.HysteresisCounter    双阈值迟滞状态机
        ⑥ 分段评分   quality.analyze_reps         每次动作单独打分
        ⑦ 返回汇总   字典，供上层打印、绘图、入库

    参数
        action_config  configs/<动作>.json 的内容，决定主测角、阈值、指标与权重
        depth_mode     "absolute" 或 "rom"，覆盖配置里下蹲深度指标的打分口径
        adaptive       是否启用个体自适应阈值
    """
    # ── 从配置里取四组参数 ────────────────────────────────────────────────
    # 注意：这四行是本函数**唯一**与「具体是哪个动作」相关的地方，
    # 而且读的都是配置值，不是动作名。全项目没有 if exercise == "squat" 这种分支。
    vis_min = float(action_config.get("visibility_threshold", 0.5))
    primary_angle = str(action_config.get("primary_angle", "knee"))  # 深蹲=knee，引体=elbow
    smoothing_config = dict(action_config.get("smoothing", {}))
    counter_config = dict(action_config.get("counter", {}))

    # ── 第 ① 步 特征提取 ─────────────────────────────────────────────────
    # 得到一张「特征表」：left_knee_deg、right_knee_deg、trunk_tilt_deg……
    # 每个值都是 (N,) 数组，无效帧是 NaN。
    table = features_module.extract_features(landmarks, width, height, vis_min)

    # ── 第 ② 步 选主测侧 ─────────────────────────────────────────────────
    # 侧拍时靠近镜头那侧看得清，远侧常被身体挡住。
    # 谁的有效帧多就用谁，另一侧只在它缺失时补位。
    side = features_module.pick_primary_side(table, primary_angle)
    left = table[f"left_{primary_angle}_deg"]
    right = table[f"right_{primary_angle}_deg"]
    fused = (features_module.fuse_sides(left, right) if side == "left"
             else features_module.fuse_sides(right, left))

    # ── 第 ③ 步 平滑 ─────────────────────────────────────────────────────
    # 中值（窗 5）先干掉单帧尖峰，均值 + σ 截断（窗 7）再去掉离群。
    # 平滑后的序列才是后面所有判断的依据——阈值标定、计数、分段
    # 都必须在平滑后做，用原始值一定会抖。
    smoothed = smoothing_module.smooth_series(
        fused,
        median_window=int(smoothing_config.get("median_window", 5)),
        sigma_window=int(smoothing_config.get("sigma_window", 7)),
        n_sigma=float(smoothing_config.get("n_sigma", 2.0)),
        ema_alpha=smoothing_config.get("ema_alpha"),
    )

    # ── 第 ④ 步 自适应阈值（可选）────────────────────────────────────────
    # 固定阈值假设「所有人蹲得一样深」，浅蹲段会一次都数不出来。
    # 自适应改为从本段序列自身估：站立位取 90 分位，最低点取 2 分位。
    thresholds = None
    if adaptive:
        thresholds = adaptive_module.suggest_from_config(
            smoothed, dict(counter_config.get("adaptive", {}))
        )
        if thresholds is None:
            # 活动范围不足 20°，说明本段根本没有成规模的动作。
            # 这时硬套自适应会把姿态噪声切成一堆假动作，故退回固定阈值。
            print("  自适应阈值：本段活动范围过小，判定为无成规模动作，退回固定阈值")
        else:
            counter_config["down_threshold"] = thresholds.down_threshold
            counter_config["up_threshold"] = thresholds.up_threshold

    # ── 第 ⑤ 步 计数 ─────────────────────────────────────────────────────
    # 双阈值迟滞状态机。必须同时传 values 与 times——
    # 最短停留约束的单位是秒，只传 values 的话帧号会被当成秒，约束静默失效。
    counted = counter_module.HysteresisCounter.from_config(counter_config).run(smoothed, times)

    # ── 第 ⑥ 步 分段与评分 ───────────────────────────────────────────────
    quality_config = dict(action_config.get("quality", {}))

    # depth_mode 是界面上的开关：按绝对角度打分，还是按下蹲幅度（ROM）打分。
    # 它只覆盖 depth 这一个指标的 score_on 字段，其他一概不动。
    if depth_mode:
        metrics = dict(quality_config.get("metrics", {}))
        depth = dict(metrics.get("depth", {}))
        depth["score_on"] = depth_mode
        metrics["depth"] = depth
        quality_config["metrics"] = metrics

    # 把评分要用、但计数不用的辅助角取出来（躯干倾角、身体直线度等）
    aux = build_aux(table, side, aux_names_of(quality_config))

    report = quality_module.analyze_reps(
        angle=smoothed,          # 主测角，必须是平滑后的
        states=counted.states,   # 状态序列，决定每一次动作的起止
        times=times,
        sides=(left, right),     # 左右两条原始角序列，算左右对称用
        aux=aux,
        view_ratio=features_module.body_plane_ratio(landmarks, width, height, vis_min),
        config=quality_config,
    )

    # 把计数器结果挂到报告上。
    # 注意：分段数 ≠ 计数。
    #   分段看的是状态序列里所有 down 区间；
    #   计数器还受起手保护与节流间隔约束。
    # 对外引用「做了几次」一律以计数器为准。
    report.counter_count = int(counted.count)

    # ── 第 ⑦ 步 返回 ─────────────────────────────────────────────────────
    # 返回中间量而不是只返回结论，是为了让上层能画曲线、导 CSV、做诊断。
    return {
        "table": table, "side": side, "fused": fused, "smoothed": smoothed,
        "counted": counted, "report": report, "times": times,
        "landmarks": landmarks, "width": width, "height": height, "vis_min": vis_min,
        "counter_config": counter_config, "thresholds": thresholds,
        "primary_angle": primary_angle,
        "depth_mode": report.config["metrics"]["depth"].get("score_on", "absolute"),
    }


# ══════════════════════════════════════════════════════════════════════════
#  ③ 串起来
# ══════════════════════════════════════════════════════════════════════════


def run_video(path: str, pose_config: dict, action_config: dict,
              depth_mode: str | None = None, adaptive: bool = False,
              progress: ProgressFn | None = None,
              should_cancel: CancelFn | None = None,
              on_frame: FrameFn | None = None):
    """一段视频走完整链路，返回 analyse() 的中间量字典；中途被取消时返回 None。

    这是对外的唯一入口。
        界面「单段分析」页    → 跑在后台线程里，靠 progress / on_frame 更新界面
        命令行 verify_stage6  → 不传回调，纯取结果
        批量脚本              → 循环调用
    三条路走的都是这里，所以结果一定一致。
    """
    loaded = landmarks_from_video(path, pose_config, progress, should_cancel, on_frame)
    if loaded is None:
        return None                       # 被取消
    times, landmarks, width, height = loaded
    return analyse(landmarks, times, width, height, action_config, depth_mode, adaptive)


# ══════════════════════════════════════════════════════════════════════════
#  一句话总结这个文件
#
#  它本身不算任何角度、不做任何判断，只负责「按顺序把六件事串起来」。
#  真正的算法在 features / smoothing / counter / adaptive / quality 五个文件里，
#  每个文件只干一件事，所以每个都不长。
#
#  这套拆分的好处：
#    · 要改平滑，只碰 smoothing.py，不会误伤计数
#    · 要加动作，只写 JSON，一个代码文件都不用动
#    · 要换姿态估计库，只替换 pose_estimator.py 这一个文件
# ══════════════════════════════════════════════════════════════════════════
