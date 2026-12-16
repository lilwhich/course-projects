# ══════════════════════════════════════════════════════════════════════════
#  第 7 讲 · 分段与评分 —— quality.py
#
#  一句话：把「做了几次」的每一段单独切出来，给每一次打分、定等级。
#
#  这个文件是全项目最长的（七百多行），但真正要讲透的只有四件事：
#
#      ① 怎么切出「一次动作」          → segment_reps()
#      ② 每个指标怎么变成 0~100 分      → _score_linear() 线性映射
#      ③ 哪些指标不该计分              → decide_informative()
#      ④ 总分怎么算、不可测怎么办        → _finalize_score()
#
#  四类指标（由配置声明，代码里没有动作判断）：
#      primary    主测指标，必测。深蹲的「下蹲深度」就属这类。
#                 它不可测时，这一次动作整体不参与统计——因为底部定位本身不可信。
#      deviation  偏离型：某个角偏离理想值多少（躯干前倾偏离 0°、身体直线度偏离 180°）
#      sides      左右对称：两侧主测角的差
#      timing     节奏：一次动作用了多久
#
#  两个必须一起讲的规则：
#
#      「无信息量不计分」
#          某项在所有次上几乎恒定 → 剔除，权重在剩余项上重新归一化。
#          否则它给每次打同一个分，白白把总分抬高。
#          局限：它只能发现「测不出差异」，发现不了「测出的值是错的」。
#
#      「置空而非置零」
#          主测项越出可信区间 → 值与分数一并置空。
#          置零等于给满分 0 分？不，置零在加权时等于「这一项不扣分」，
#          等于白送分。所以必须置空。
#
#  读的顺序：RepSegment → segment_reps → 打分函数 → analyze_reps
# ══════════════════════════════════════════════════════════════════════════
"""单次动作的质量评估（配置驱动的指标引擎）。

模块本身不绑定任何动作。指标由动作配置文件（`configs/<动作>.json` 的
`quality.metrics` 段）声明，引擎按声明取值、打分、加权。

输入是阶段三的产物：平滑后的主测角序列 + 双阈值状态机的状态序列，
外加用于评测的辅助角度序列。输出是「每一次动作」的分解指标与加权评分。

分段原则：以状态序列里 `down` 的连续区间为锚。每次动作必然形成一段
连续的低角度区间，区间内角度最小处是底部。区间的两侧是 `up` 状态，
在两侧各自的 `up` 区间内取角度最大处，即该次动作前后的**顶端姿态**
（深蹲为站立顶点，俯卧撑为撑直顶点）。
于是一次动作的三个时刻是：顶端 start → 底部 bottom → 顶端 end。

不把「角度刚跌破下蹲阈值」那一帧当作动作起点，理由：该帧人已经在
下降途中，角度已接近阈值，用它作顶端参考会系统性偏低。实测合成序列
（170° 顶端收到 90°）里，用阈值穿越帧得到的顶端参考是 141°，
用顶端顶点得到的是 170°。

分段只依赖 states，与计数口径（bottom / recover）和计数节流无关，
因此同一段视频的分解结果不随口径切换而改变。

指标口径（名称由配置声明，此处给出语义）
    <min>    底部最小角。语义随动作变化：深蹲为膝角（越小蹲得越深），
             俯卧撑为肘角（越小撑得越低）。
    <rom>    顶端参考角减底部最小角，即本次动作的活动幅度。
             个体自适应口径——同一绝对角度，肢体长度与柔韧不同的人
             实际幅度不同，差值不受此影响。
    <dev>    姿态偏离参考值的幅度，恒为「越小越好」。
             深蹲取躯干偏离竖直（参考 0°）；
             俯卧撑取身体偏离直线（参考 180°，塌腰与撅臀都会使其减小）。
    <sym>    底部左右同名关节角之差。
    <tempo>  单次动作时长偏离约定节奏带的距离。

指标的适用条件（重要）
    单目单机位下，某些指标彼此互斥，实测 12 段深蹲素材：
      · 侧面机位——偏离竖直的分量落在像平面内，躯干前倾可测；
        但远侧髋、膝被近侧遮挡，左右差不可测。
      · 正面机位——左右两侧对称展开，左右差可测；
        但躯干前倾只沿光轴方向发生，在像平面内几乎为零。
    正面机位片段躯干前倾仅 0.1°~3.3°，侧面机位片段为 14°~49°，
    其中 2 段左右差完全不可用。

    曾尝试用关键点几何自动判定机位（髋宽/躯干长），**失败**，原因有三：
      1. 部分素材在同一段视频内切换机位。vid-3 在 25 s 处为纯侧面，
         在 40 s 处为正面；vid-7 同样。按整段取中位数得到的机位标签无意义。
      2. 比值分母用躯干长，而深蹲到底时躯干前倾使其在像平面内缩短，
         比值被抬高，实测同一段内该比值在 0.04~0.80 之间跳变。
      3. mediapipe 的 z 分量不可用于此判据：纯侧视角下左右髋的 z 差仅 0.009，
         与 x 差 0.053 相比不占优。

    故不按机位自动剔除指标，改用一条不依赖机位推断的规则：
    **某项在所有次上的取值若接近恒定，则它对区分各次动作没有信息量，
    不计入加权和，权重在剩余项上重新归一化。**
    主测指标（深度）恒计分；其余项在配置里各自声明判据。
    这样正面机位片段不会因躯干恒为 0° 而白拿满分。

评分：每项线性映射到 0~100，锚点（满分值、零分值）写在配置里，
不在代码内硬编码。加权求和，权重同样来自配置。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

import counter as counter_module

# 参数默认值。动作配置文件里的 "quality" 段按同名键覆盖（深层合并）。
# ══════════════════════════════════════════════════════════════════════════
#  默认配置表
#
#  这是「没有配置文件时」的兜底值。三个动作的 configs/*.json 都只写
#  与这里不同的项——但要注意：metrics 与 weights 两段是**整体替换**，
#  不是合并。这一点在 config.py 的注释里也写了，是本项目最容易踩的坑。
#
#  为什么权重是 0.4 / 0.3 / 0.3？
#      深度是本项目的核心诉求（蹲没蹲够），给最高；
#      姿态与对称各占三成，属于「同等重要的附加检查」。
#      这组数是按「训练上哪个问题更致命」定的，不是拟合出来的。
#
#  grade_bands 的四个等级：
#      85 分以上「优」、70 以上「良」、55 以上「及格」，以下「待改进」。
#      门槛是按实测分数分布划的——自采深蹲段 98.5 落在优，
#      公开素材里动作变形的段会落进 60~75 区间。
# ══════════════════════════════════════════════════════════════════════════
DEFAULT_QUALITY_CONFIG: dict = {
    # 指标权重。键须与 metrics 中的键一致，缺省按 0 处理。
    "weights": {"depth": 0.4, "trunk": 0.3, "symmetry": 0.3},
    # 指标声明。顺序即输出列顺序，故配置文件里应保持稳定书写顺序。
    "metrics": {
        # 主测指标：恒计分，其余项均为可选
        "depth": {
            "label_zh": "下蹲深度",
            "kind": "primary",
            "score_on": "absolute",  # absolute 用 min 值，rom 用幅度值
            "columns": {"min": "min_knee_deg", "stand": "stand_knee_deg",
                        "rom": "knee_rom_deg"},
            "anchors": {"absolute": [60.0, 110.0], "rom": [100.0, 50.0]},
        },
        "trunk": {
            "label_zh": "躯干前倾",
            "kind": "deviation",
            "series": "trunk_tilt",   # 取自 analyze_reps 的 aux 参数
            "reference": 0.0,         # 偏离该值即为缺陷
            "column": "trunk_lean_deg",
            "anchors": [40.0, 75.0],
            # 解剖学可信上限：深蹲到底时躯干不会弯过水平（90°）。
            # 超出即判为关键点估计失败，该项置空而不参与评分——
            # 置零等于给满分。实测素材中曾出现 147° 的失败值。
            "valid_max": 90.0,
            "informative": {"kind": "median_min", "threshold": 8.0},
        },
        "symmetry": {
            "label_zh": "左右对称",
            "kind": "sides",
            "column": "symmetry_deg",
            "anchors": [5.0, 25.0],
            "valid_max": 60.0,        # 左右膝角差不会超过 60°
            "informative": {"kind": "share", "threshold": 0.5},
        },
    },
    "stand_window_s": 0.5,     # 取顶端参考角的时间窗（以顶端顶点为中心）
    "stand_ref_percentile": 95.0,  # 窗口内稳健峰值分位
    "stand_tolerance_deg": 10.0,   # 峰值下方该容差内的样本视为顶端平台
    "bottom_window_s": 0.15,   # 取底部指标的时间窗（底部前后各取一侧）
    "min_rep_duration_s": 0.6,  # 短于此值的一次动作标为可疑，不计入汇总
    "max_rep_duration_s": 15.0,  # 长于此值的一次动作标为可疑
    # 等级门槛，从高到低；低于最后一档为 poor
    "grade_bands": [[85.0, "good"], [70.0, "fair"], [55.0, "marginal"]],
}

# 等级代码 → 中文。界面与报告显示中文，数据表里存英文代码，
# 这样后续改叫法不用动数据。
GRADE_LABELS_ZH = {
    "good": "优",
    "fair": "良",
    "marginal": "及格",
    "poor": "待改进",
    "na": "无法评定",
}


# ---------------------------------------------------------------- 分段


@dataclass(frozen=True)
# ══════════════════════════════════════════════════════════════════════════
#  分段的产物：一次动作的三个时刻
#
#  start ──────► bottom ──────► end
#  （站立顶点）      （最低点）      （站立顶点）
#
#  ★ 这里有个必须讲清楚的区别：
#      counter.py 里的「计次时刻」是**首次穿越阈值**那一帧；
#      RepSegment.bottom_time 才是**真实最低点**。
#      两者实测差 0.24~0.57 秒（引体约 0.24~0.30 s，深蹲约 0.57 s）。
#      报告里引用「底部时刻」一律取这里的值。
# ══════════════════════════════════════════════════════════════════════════
class RepSegment:
    """一次动作的三个时刻。帧号 0 起，与源帧号一致。

    start/end 为两侧顶端顶点（该次动作的起止姿态），bottom 为底部。
    start_observed 为假表示之前无 up 区间（视频从中途开始）；
    partial 为真表示之后无 up 区间（视频停在底部，该次未完成）。
    """

    index: int
    start_frame: int
    bottom_frame: int
    end_frame: int
    start_time: float
    bottom_time: float
    end_time: float
    start_observed: bool
    partial: bool


def _fps_from_times(times: np.ndarray) -> float:
    """由时间戳反推帧率。相邻间隔取中位，避免个别异常帧拉偏。"""
    if times.size < 2:
        return 30.0
    step = np.median(np.diff(times))
    return float(1.0 / step) if step > 0 else 30.0


def _runs_of(states: np.ndarray, state: int) -> list[tuple[int, int]]:
    """连续同状态区间的 [起, 止] 列表（闭区间）。"""
    runs: list[tuple[int, int]] = []
    n = states.size
    i = 0
    while i < n:
        if states[i] == state:
            j = i
            while j + 1 < n and states[j + 1] == state:
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    return runs


def _peak_frame(angle: np.ndarray, lo: int, hi: int) -> int | None:
    """[lo,hi] 内角度最大的帧；全为 NaN 返回 None。"""
    if hi < lo:
        return None
    window = angle[lo : hi + 1]
    if not np.isfinite(window).any():
        return None
    return lo + int(np.nanargmax(window))


# ──────────────────────────────────────────────────────────────────────
#  切分动作次数
#
#  规则一句话：一次动作 = 一段连续的 down 区间，向两侧延伸到相邻 up 区间
#  里角度最大的那一帧。
#
#  ★ 为什么起点取「up 区间内角度最大处」，而不是「刚跌破阈值那一帧」？
#      刚跌破阈值的那一帧，人已经在下蹲了。
#      如果起点取那里，这次动作的「站立参考角」就会偏低，
#      于是下降幅度（ROM）被算小、深度分虚高。
#      取 up 区间内的峰值，才是真正的站立顶点。
#
#  ★ 为什么用整段 up 区间的峰值，而不是固定前后 N 帧？
#      动作节奏因人而异。固定窗口在快节奏下会取到下降段，在慢节奏下会取到
#      站立平台之外。用「区间内最大」自适应节奏，实测 1s/2s/4s 三种节奏下
#      顶端参考稳定在 164~166°，极差 1.0°。
#
#  另外两个字段：
#      start_observed=False  说明视频从中途开始，这次动作没有看到起点
#      partial=True          说明视频停在底部，这次动作没做完
#      这两类在汇总时会区别对待。
# ──────────────────────────────────────────────────────────────────────
def segment_reps(
    states: np.ndarray,
    times: np.ndarray,
    angle: np.ndarray,
) -> list[RepSegment]:
    """切分动作次数。

    一次动作 = 一段连续的 down 状态区间，向两侧延伸到相邻的 up 区间顶部。
    区间内角度最小处为底部，两侧 up 区间内角度最大处为顶端顶点。
    整段无有效角度的 down 区间不产出分段。
    """
    states = np.asarray(states)
    times = np.asarray(times, dtype=np.float64)
    angle = np.asarray(angle, dtype=np.float64)

    down_runs = _runs_of(states, counter_module.STATE_DOWN)
    up_runs = _runs_of(states, counter_module.STATE_UP)

    segments: list[RepSegment] = []
    for a, b in down_runs:
        window = angle[a : b + 1]
        if not np.isfinite(window).any():
            continue  # 整段无有效角度，无法定位底部
        bottom = a + int(np.nanargmin(window))

        # 本 down 区间之前/之后的最近一个 up 区间
        previous_up = None
        for run in up_runs:
            if run[1] < a:
                previous_up = run
            else:
                break
        following_up = None
        for run in up_runs:
            if run[0] > b:
                following_up = run
                break

        start = a
        if previous_up is not None:
            peak = _peak_frame(angle, previous_up[0], previous_up[1])
            if peak is not None:
                start = peak

        end = b
        if following_up is not None:
            peak = _peak_frame(angle, following_up[0], following_up[1])
            if peak is not None:
                end = peak

        segments.append(
            RepSegment(
                index=len(segments) + 1,
                start_frame=int(start),
                bottom_frame=int(bottom),
                end_frame=int(end),
                start_time=float(times[start]),
                bottom_time=float(times[bottom]),
                end_time=float(times[end]),
                start_observed=previous_up is not None,
                partial=following_up is None,
            )
        )
    return segments


# ---------------------------------------------------------------- 结果容器


@dataclass
class RepQuality:
    """单次动作的指标与评分。

    不可用的指标为 NaN，不存在「值为 0」的情况。两类剔除要分清：
      · 超出可信范围 → 判为估计失败，值与得分一并置 NaN，并在 flags 里
        留下原因（如 depth_invalid），以免把失败值当实测值引用；
      · 本段内无区分力 → 值保留、仅得分置 NaN，供人工查阅时对照。
    """

    index: int
    start_time: float
    bottom_time: float
    end_time: float
    bottom_frame: int
    values: dict = field(default_factory=dict)   # 列名 -> 实测值
    scores: dict = field(default_factory=dict)   # 指标名 -> 得分
    timings: dict = field(default_factory=dict)  # 节奏量
    score: float = float("nan")
    grade: str = "na"
    flags: tuple = ()

    @property
    def valid(self) -> bool:
        """无可疑标记，且总分可算。汇总统计只纳入有效次。"""
        return not self.flags and bool(np.isfinite(self.score))

    def as_row(self, config: dict | None = None) -> dict:
        """展平为可写 CSV 的一行。列顺序：时刻 → 节奏 → 各指标值 → 各指标得分。"""
        cfg = _merge_config(config)
        metrics = cfg["metrics"]

        def num(value, nd=3):
            return round(float(value), nd) if np.isfinite(value) else ""

        row: dict = {
            "rep": self.index,
            "start_s": num(self.start_time),
            "bottom_s": num(self.bottom_time),
            "end_s": num(self.end_time),
            "bottom_frame": self.bottom_frame,
        }
        for key in ("rep_duration_s", "descent_s", "ascent_s", "bottom_dwell_s"):
            row[key] = num(self.timings.get(key, float("nan")))
        for name, spec in metrics.items():
            for key in _value_keys(spec):
                row[key] = num(self.values.get(key, float("nan")))
            row[f"score_{name}"] = num(self.scores.get(name, float("nan")), 1)
        row["score"] = num(self.score, 1)
        row["grade"] = self.grade
        row["flags"] = "|".join(self.flags)
        return row


@dataclass
class QualityReport:
    reps: list = field(default_factory=list)
    weights: dict = field(default_factory=dict)
    config: dict = field(default_factory=dict)
    view_ratio: float = float("nan")   # 诊断量，不参与评分
    informative: dict = field(default_factory=dict)  # 各项是否计入加权和
    # 计数器给出的次数。分段数由状态序列的 down 区间枚举得到，与计数器的
    # 次数并不相等：计数器不认「起手即在途中」的首次翻转（unknown→down），
    # 而分段会把它切出来并标记 start_unobserved。差额应等于 start_unobserved
    # 的次数。引用「动作次数」时以本字段为准。
    counter_count: int | None = None

    @property
    def count(self) -> int:
        return len(self.reps)

    @property
    def metrics(self) -> dict:
        return self.config.get("metrics", {})

    def labels(self) -> dict:
        return {name: str(spec.get("label_zh", name))
                for name, spec in self.metrics.items()}

    @property
    def valid_reps(self) -> list:
        return [r for r in self.reps if r.valid]

    @property
    def effective_weights(self) -> dict:
        """剔除无信息量项与零权重项后、在剩余项上重新归一化的权重。

        只统计本动作声明过的指标——权重表里出现未声明的键时忽略，
        否则配置合并的残留会让「计分项」清单与实际参与加权的项不符。
        """
        used = {
            k: float(w) for k, w in self.weights.items()
            if k in self.metrics
            and bool(self.informative.get(k, True)) and float(w) > 0
        }
        total = sum(used.values())
        return {k: v / total for k, v in used.items()} if total > 0 else {}

    def _mean(self, attr: str, valid_only: bool = True) -> float:
        source = self.valid_reps if valid_only else self.reps
        values = [getattr(r, attr) for r in source]
        good = [v for v in values if np.isfinite(v)]
        return float(np.mean(good)) if good else float("nan")

    def mean_value(self, key: str) -> float:
        """某指标实测值在有效次上的均值。"""
        values = [r.values.get(key, float("nan")) for r in self.valid_reps]
        good = [v for v in values if np.isfinite(v)]
        return float(np.mean(good)) if good else float("nan")

    def finite_count(self, name: str) -> int:
        """某指标在有效次中有实测值的次数。"""
        spec = self.metrics.get(name, {})
        keys = [k for k in _value_keys(spec)]
        count = 0
        for rep in self.valid_reps:
            values = [rep.values.get(k, float("nan")) for k in keys]
            if any(np.isfinite(v) for v in values):
                count += 1
        return count

    def primary_keys(self) -> dict:
        """主测指标的三个列名：min / stand / rom。"""
        return dict(self.metrics.get("depth", {}).get("columns", {}))

    @property
    def mean_score(self) -> float:
        return self._mean("score")

    def grade_counts(self) -> dict:
        counts: dict = {}
        for rep in self.valid_reps:
            counts[rep.grade] = counts.get(rep.grade, 0) + 1
        return counts

    def worst(self):
        scored = [r for r in self.valid_reps if np.isfinite(r.score)]
        return min(scored, key=lambda r: r.score) if scored else None

    def summary(self) -> dict:
        worst = self.worst()
        metric_keys = {name: _value_keys(spec) for name, spec in self.metrics.items()}
        return {
            "reps": self.count,
            "valid": len(self.valid_reps),
            "flagged": self.count - len(self.valid_reps),
            "mean_score": self.mean_score,
            "mean_values": {k: self.mean_value(k) for keys in metric_keys.values()
                            for k in keys},
            "finite_counts": {name: self.finite_count(name) for name in self.metrics},
            "worst_rep": worst.index if worst else None,
            "worst_score": worst.score if worst else float("nan"),
            "grade_counts": self.grade_counts(),
            "view_ratio": self.view_ratio,
            "informative": dict(self.informative),
            "effective_weights": self.effective_weights,
            "labels": self.labels(),
        }


# ---------------------------------------------------------------- 打分


# ══════════════════════════════════════════════════════════════════════════
#  打分：把「一个物理量」变成「0~100 分」
#
#  全部指标最终都归约成同一个方向：**越小越好**。
#      下蹲深度     转成「离目标深度的差距」
#      躯干前倾     转成「偏离竖直多少度」
#      左右对称     转成「两侧差多少度」
#      节奏         转成「离理想区间多远」
#  这样加权求和时方向一致，不会出现「有的项越大越好、有的越小越好」。
#
#  映射方式：两点线性。
#      value == best  → 100 分
#      value == worst → 0 分
#      中间线性插值，超出两端截断在 0~100
#
#  为什么用线性而不是指数/分段曲线？
#      线性最容易被解释，也最容易被老师追问时讲清楚：
#      「60° 满分，110° 零分，中间按比例」——一句话说完。
#      换成 S 形曲线，参数多两个，说服力并不会增加。
# ══════════════════════════════════════════════════════════════════════════
def _score_linear(value: float, best: float, worst: float) -> float:
    """线性打分：value 等于 best 得 100，等于 worst 得 0，超出则截断。"""
    if not np.isfinite(value):
        return float("nan")
    if best == worst:
        return 100.0 if value == best else 0.0
    ratio = (value - best) / (worst - best)  # best 处为 0，worst 处为 1
    return float(np.clip(1.0 - ratio, 0.0, 1.0) * 100.0)


def _band_deviation(value: float, low: float, high: float) -> float:
    """值落在 [low, high] 内偏离为 0，否则为到最近边界的距离。"""
    if not np.isfinite(value):
        return float("nan")
    if value < low:
        return float(low - value)
    if value > high:
        return float(value - high)
    return 0.0


def _grade(score: float, bands: list) -> str:
    if not np.isfinite(score):
        return "na"
    for threshold, label in bands:
        if score >= float(threshold):
            return str(label)
    return "poor"


def _median_in_window(
    series: np.ndarray, center: int, half_frames: int, lo: int, hi: int
) -> float:
    """在 [center-half, center+half] ∩ [lo, hi] 内取有限值中位数；无有效值返回 NaN。"""
    a = max(lo, center - half_frames)
    b = min(hi, center + half_frames)
    if b < a:
        return float("nan")
    window = series[a : b + 1]
    good = window[np.isfinite(window)]
    return float(np.median(good)) if good.size else float("nan")


def _top_reference(
    angle: np.ndarray, center: int, half_frames: int,
    ref_percentile: float, tolerance: float,
) -> float:
    """顶端参考角（深蹲的站立角、俯卧撑的撑直角）。

    顶点附近既有顶端平台，也有下降与上升段（角度偏低），还有个别噪声尖峰。
    做法：窗口内先取高分位作稳健峰值，再取落在峰值下方 tolerance 以内的
    样本的中位数。直接取最大值会被尖峰顶高，取中位数会被下降段压低，
    取固定分位数则随动作节奏漂移——实测合成序列在 1 s / 2 s / 4 s 三种
    节奏下，该法给出的顶端参考稳定在 164°~166°，取 80 分位则从 153°
    漂到 166°。
    """
    a = max(0, center - half_frames)
    b = min(angle.size - 1, center + half_frames)
    if b < a:
        return float("nan")
    good = angle[a : b + 1]
    good = good[np.isfinite(good)]
    if good.size == 0:
        return float("nan")
    reference = float(np.percentile(good, ref_percentile))
    plateau = good[good >= reference - tolerance]
    return float(np.median(plateau)) if plateau.size else reference


# ---------------------------------------------------------------- 配置

_VALUE_KEY_FALLBACK = {"primary": ("min", "stand", "rom")}


def _value_keys(spec: dict) -> tuple:
    """某指标会产生哪些实测值列。"""
    kind = str(spec.get("kind", ""))
    if kind == "primary":
        return tuple(spec.get("columns", {}).values())
    column = spec.get("column")
    return (column,) if column else ()


def _merge_config(override: dict | None) -> dict:
    """递归合并：缺省键保留默认值，字典逐层合并，列表整体替换。

    例外：`weights` 与 `metrics` 两段整体替换，不与默认表求并集。
    默认表里的指标名属于深蹲（depth、trunk、symmetry），若与另一动作的
    声明求并集，会把深蹲的指标名与权重带进该动作。因此动作配置文件里的
    metrics 须写全每个指标的声明，weights 须写全参与加权的指标。
    """
    def merge(base, over):
        out = {}
        for key, value in base.items():
            out[key] = merge(value, {}) if isinstance(value, dict) else value
        for key, value in (over or {}).items():
            if key in ("metrics", "weights") and isinstance(value, dict):
                out[key] = {
                    name: merge({}, spec) if isinstance(spec, dict) else spec
                    for name, spec in value.items()
                }
            elif isinstance(value, dict) and isinstance(out.get(key), dict):
                out[key] = merge(out[key], value)
            else:
                out[key] = value
        return out

    return merge(DEFAULT_QUALITY_CONFIG, override or {})


# ══════════════════════════════════════════════════════════════════════════
#  「无信息量不计分」——本项目一个有意思的设计
#
#  问题：某一项在所有次上取值几乎一样（比如侧拍时机位决定了左右差恒为 0），
#        那么它给每一次都打同一个分。这不但不能区分好坏，
#        还会把总分整体抬高（因为那项往往是满分）。
#
#  两种判据，由配置逐项声明：
#      median_min  各次取值的中位数低于阈值 → 不计分
#                  用于「缺陷幅度」型：正常机位下它恒接近 0，说明测不出来
#      share       有效次数占比低于阈值 → 不计分
#                  用于对称项：侧拍时远侧被遮挡，多数次不可用
#
#  ★ 必须一起讲的局限（老师很可能追问这里）：
#      这条规则只能发现「测不出差异」，**发现不了「测出的值是错的」**。
#      如果某一项被系统性投影失真污染，它反而会「有变化」，
#      于是被判为有信息量、照样计分，而分数是错的。
#      所以主测指标另加了生理约束上下界（见配置里的 valid_max），
#      越界直接判失败、置空。
# ══════════════════════════════════════════════════════════════════════════
def decide_informative(reps: list, config: dict) -> dict:
    """判断各项在本段内是否有区分力。

    某一项若在所有次上取值接近恒定，则它给每一次都打同一个分，
    既不能区分动作好坏，还会把总分整体抬高。判据由配置逐项声明：

      median_min  各次取值的中位数低于 threshold 时不计分。
                  用于「缺陷幅度」型指标——正常机位下取值恒接近 0，
                  说明该缺陷在本段内测不出来。
      share       有效次数占比低于 threshold 时不计分。
                  用于对称项——侧面机位下远侧肢体被遮挡，多数次不可用。
      无 informative 声明的指标恒计分（主测指标属此类）。

    判定只用未标记可疑的次——可疑次已被排除在均值之外，
    再让它左右「有无信息量」的结论则前后不一致。
    """
    informative: dict = {}
    sample = [r for r in reps if not r.flags] or reps

    for name, spec in config["metrics"].items():
        rule = spec.get("informative")
        if not rule:
            informative[name] = True
            continue
        keys = _value_keys(spec)
        values = [r.values.get(k, float("nan")) for r in sample for k in keys]
        values = [v for v in values if np.isfinite(v)]

        kind = str(rule.get("kind", ""))
        threshold = float(rule.get("threshold", 0.0))
        if kind == "median_min":
            informative[name] = bool(values and float(np.median(values)) >= threshold)
        elif kind == "share":
            share = len(values) / len(sample) if sample else 0.0
            informative[name] = share >= threshold
        else:
            informative[name] = True
    return informative


# ──────────────────────────────────────────────────────────────────────
#  总分：按「保留项」重新归一化权重后加权求和
#
#  为什么要重新归一化？
#      某几项被判为无信息量后，如果还按原始权重求和，总分会被系统性拉低。
#      正确做法是把剔除项的权重去掉，在剩下的项上重新分配。
#      例：三项 0.4/0.3/0.3，剔掉对称后变成 0.4/0.7 与 0.3/0.7。
#
#  ★ required 的语义：主测指标不可测时，这一次动作整体作废（返回 NaN）。
#      理由：主测角失真意味着底部定位都不可信，
#      这时候用剩下两项凑一个分数出来，比不给分更糟——
#      它看起来像个真结果。
# ──────────────────────────────────────────────────────────────────────
def _finalize_score(rep: RepQuality, weights: dict, informative: dict,
                    required: set) -> float:
    """按保留项重新归一化权重后求加权和。

    required 中的指标若不可测，则本次动作不参与统计——主测角失真意味着
    这次动作的底部定位本身不可信，用剩余项凑出一个分数会造成误读。
    """
    for name in required:
        if not np.isfinite(rep.scores.get(name, float("nan"))):
            return float("nan")
    used = {
        k: float(weights.get(k, 0.0))
        for k, v in rep.scores.items()
        if np.isfinite(v) and informative.get(k, True) and float(weights.get(k, 0.0)) > 0
    }
    total = sum(used.values())
    if total <= 0:
        return float("nan")
    return float(sum(rep.scores[k] * w for k, w in used.items()) / total)


# ---------------------------------------------------------------- 主入口


# ══════════════════════════════════════════════════════════════════════════
#  主入口：一整段序列 → 逐次质量报告
#
#  参数里有两个容易传错的：
#      angle   必须是**平滑后**的主测角。传原始值会让底部定位抖动，
#              进而让下降幅度、深度分全部失真。
#      sides   (左, 右) 两条**原始**主测角序列。对称性要用两侧各自的值，
#              不能拿融合后的序列算——融合后只剩一侧了。
#              所以这里传的是原始序列，不是平滑序列，这是有意的。
#
#  返回 QualityReport：里面除了每一次的分数，还带着
#      权重表、配置快照、机位比值、以及「哪些项被剔除」的记录。
#      带配置快照是为了可追溯——同一份代码、不同配置跑出来的结果，
#      事后要能说清当时用的是哪组参数。
# ══════════════════════════════════════════════════════════════════════════
def analyze_reps(
    angle: np.ndarray,
    states: np.ndarray,
    times: np.ndarray,
    sides: tuple | None = None,
    aux: dict | None = None,
    view_ratio: float | None = None,
    config: dict | None = None,
) -> QualityReport:
    """对一整段序列做逐次动作的质量分解。

    参数
        angle       主测角序列，须为平滑后的值（原始值抖动会污染底部定位）
        states      双阈值状态机输出的状态序列，长度与 angle 一致
        times       时间戳（秒）
        sides       (左, 右) 两条主测角序列，用于对称性；缺省则不做对称性评分
        aux         辅助角序列字典，键名对应指标声明里的 "series"。
                    深蹲传 {"trunk_tilt": 躯干倾角}（偏离竖直，参考 0°），
                    俯卧撑传 {"body": 肩-髋-踝夹角}（偏离直线，参考 180°）。
                    缺省则不计算对应指标。
        view_ratio  髋宽/躯干长（features.body_plane_ratio），仅作诊断量输出
        config      覆盖默认参数的字典（对应 configs/<动作>.json 的 quality 段）
    """
    cfg = _merge_config(config)
    weights = dict(cfg["weights"])
    metrics = cfg["metrics"]
    times = np.asarray(times, dtype=np.float64)
    angle = np.asarray(angle, dtype=np.float64)
    states = np.asarray(states)
    ratio = float("nan") if view_ratio is None else float(view_ratio)
    aux = {k: np.asarray(v, dtype=np.float64) for k, v in (aux or {}).items()}

    segments = segment_reps(states, times, angle)
    if not segments:
        return QualityReport([], weights, cfg, ratio, {k: k == "depth" for k in metrics})

    fps = _fps_from_times(times)
    half_stand = max(1, int(round(float(cfg["stand_window_s"]) * fps)))
    stand_ref_pct = float(cfg.get("stand_ref_percentile", 95.0))
    stand_tol = float(cfg.get("stand_tolerance_deg", 10.0))
    half_bottom = max(0, int(round(float(cfg["bottom_window_s"]) * fps)))
    min_duration = float(cfg.get("min_rep_duration_s", 0.6))
    max_duration = float(cfg.get("max_rep_duration_s", 15.0))

    left = right = None
    if sides is not None:
        left = np.asarray(sides[0], dtype=np.float64)
        right = np.asarray(sides[1], dtype=np.float64)

    primary = dict(metrics.get("depth", {}))
    primary_columns = dict(primary.get("columns", {}))
    primary_mode = str(primary.get("score_on", "absolute")).lower()
    primary_anchors = dict(primary.get("anchors", {}))

    def pick_anchors(spec: dict) -> tuple:
        anchors = spec.get("anchors", [0.0, 1.0])
        if isinstance(anchors, dict):  # 主测指标按口径分档
            anchors = anchors.get(primary_mode, list(anchors.values())[0])
        return float(anchors[0]), float(anchors[1])

    reps: list = []
    for seg in segments:
        a, b, bottom = seg.start_frame, seg.end_frame, seg.bottom_frame
        values: dict = {}
        scores: dict = {}

        # ---- 主测指标：底部最小角、顶端参考角、活动幅度
        window = angle[a : b + 1]
        finite = window[np.isfinite(window)]
        min_value = float(finite.min()) if finite.size else float("nan")
        top = _top_reference(angle, seg.start_frame, half_stand, stand_ref_pct, stand_tol)
        rom = (top - min_value) if (np.isfinite(top) and np.isfinite(min_value)) else float("nan")

        # 可信区间。主测角也可能整体失真——俯卧撑的俯视机位下，肘角在像平面
        # 内塌缩（实测真实约 90° 的动作测得 10°~12°）。此时底部最小角与顶端
        # 参考角同时失真，故两者都设下界；任一越界即判本次不可测。
        min_bound = primary.get("valid_min")
        top_bound = primary.get("stand_valid_min")
        depth_invalid = False
        if min_bound is not None and np.isfinite(min_value) and min_value < float(min_bound):
            depth_invalid = True
        if top_bound is not None and np.isfinite(top) and top < float(top_bound):
            depth_invalid = True
        if depth_invalid:
            min_value = top = rom = float("nan")

        values[primary_columns.get("min", "min_deg")] = min_value
        values[primary_columns.get("stand", "stand_deg")] = top
        values[primary_columns.get("rom", "rom_deg")] = rom
        depth_metric = rom if primary_mode == "rom" else min_value
        best, worst = pick_anchors(primary)
        scores["depth"] = _score_linear(depth_metric, best, worst)

        # ---- 节奏量（始终输出，是否计分由是否有对应指标声明决定）
        duration = seg.end_time - seg.start_time
        timings = {
            "rep_duration_s": duration,
            "descent_s": seg.bottom_time - seg.start_time,
            "ascent_s": seg.end_time - seg.bottom_time,
            "bottom_dwell_s": (b - a) / fps,  # 角度处于下阈以下的总时长
        }

        # ---- 其余指标，逐个按声明取值
        for name, spec in metrics.items():
            if name == "depth":
                continue
            kind = str(spec.get("kind", ""))
            best, worst = pick_anchors(spec)
            value = float("nan")

            if kind == "deviation":
                series = aux.get(str(spec.get("series", "")))
                if series is not None:
                    deviation = np.abs(series - float(spec.get("reference", 0.0)))
                    value = _median_in_window(deviation, bottom, half_bottom, a, b)
            elif kind == "sides":
                if left is not None and right is not None:
                    both = np.isfinite(left) & np.isfinite(right)
                    lo = max(a, bottom - half_bottom)
                    hi = min(b, bottom + half_bottom)
                    diff = np.where(both[lo : hi + 1],
                                    np.abs(left[lo : hi + 1] - right[lo : hi + 1]),
                                    np.nan)
                    good = diff[np.isfinite(diff)]
                    value = float(np.median(good)) if good.size else float("nan")
            elif kind == "timing":
                raw = timings.get(str(spec.get("name", "rep_duration_s")), float("nan"))
                band = spec.get("band")
                value = (_band_deviation(raw, float(band[0]), float(band[1]))
                         if band else raw)

            # 超出解剖学可信范围即判为估计失败，置空；评分时该项自动被剔除
            valid_max = spec.get("valid_max")
            if valid_max is not None and np.isfinite(value) and value > float(valid_max):
                value = float("nan")

            column = spec.get("column")
            if column:
                values[column] = value
            scores[name] = _score_linear(value, best, worst)

        flags: list = []
        if duration < min_duration:
            flags.append("short")
        if duration > max_duration:
            flags.append("long")
        if seg.partial:
            flags.append("partial")
        if not seg.start_observed:
            flags.append("start_unobserved")
        if depth_invalid:
            flags.append("depth_invalid")

        reps.append(
            RepQuality(
                index=seg.index,
                start_time=seg.start_time,
                bottom_time=seg.bottom_time,
                end_time=seg.end_time,
                bottom_frame=seg.bottom_frame,
                values=values,
                scores=scores,
                timings=timings,
                score=float("nan"),  # 待收尾按保留项重算
                grade="na",
                flags=tuple(flags),
            )
        )

    informative = decide_informative(reps, cfg)
    required = {name for name, spec in metrics.items()
                if bool(spec.get("required", spec.get("kind") == "primary"))}
    for rep in reps:
        rep.score = _finalize_score(rep, weights, informative, required)
        rep.grade = _grade(rep.score, cfg["grade_bands"])

    return QualityReport(reps, weights, cfg, ratio, informative)
