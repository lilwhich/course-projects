# ══════════════════════════════════════════════════════════════════════════
#  第 5 讲 · 计数 —— counter.py
#
#  一句话：一条角度曲线进来，出去「做了几次」以及每次发生在哪一帧。
#
#  核心是一个**双阈值迟滞状态机**。理解它只要抓住一个问题：
#      为什么不能只用一个阈值？
#
#      角度在 110° 附近抖动时，单阈值会让状态反复翻转，
#      一次深蹲被数成三次。解决办法是把「开始」和「结束」分成两个阈值：
#
#          角度跌破 down_threshold（110°） → 进入 DOWN
#          角度回升超过 up_threshold（150°） → 回到 UP
#
#      两个阈值之间（110°~150°）叫**保持区**：落在里面什么都不做，状态不变。
#      抖动被这片缓冲区吃掉，不会产生多余计数。
#
#  状态只有三个：
#      UNKNOWN(0)  视频开头、或姿态丢失后尚未确定
#      UP(1)       站立/撑直
#      DOWN(2)     蹲底/撑底
#
#  读的顺序：
#      ① 三个数据类      RepEvent / CounterResult（结果的形状）
#      ② __init__        参数含义与合法性检查
#      ③ run()           ★ 全部逻辑在这里，一个 for 循环
# ══════════════════════════════════════════════════════════════════════════

"""双阈值迟滞状态机计数。

单阈值在数值附近必然抖动：角度在 110° 上下反复穿越会把一次深蹲数成多次。
故进入与退出使用两个不同阈值，两阈值之间为保持区，状态不翻转：

    角度跌破 down_threshold  → 进入「下蹲」状态（count_on="bottom" 时计一次）
    角度回升超过 up_threshold → 回到「站起」状态（count_on="recover" 时计一次）

两种计数口径：
    bottom   在蹲到最低点时计数。蹲下必然要起，故对完整循环与「只蹲一半」
             都能计数；若视频在某次下蹲中途结束，该次不计。
    recover  在回到站起姿态时计数。语义上对应「完成一次」，视频末尾若停在
             底部则不计。报告需写明所选口径。

状态自 unknown 起步：首帧若已是蹲姿（角度低于 down_threshold），
状态直接置为 down 而不计数——该次下蹲的开始未被观测到，不计为完整一次。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# 三个状态常量。用整数而不是字符串，是为了能塞进 numpy 的 int8 数组——
# 一段十分钟的视频有 18000 帧，状态序列要能省内存。
STATE_UNKNOWN = 0
STATE_UP = 1
STATE_DOWN = 2
STATE_NAMES = {STATE_UNKNOWN: "unknown", STATE_UP: "up", STATE_DOWN: "down"}


# ══════════════════════════════════════════════════════════════════════════
#  ① 结果的形状
# ══════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class RepEvent:
    """一次计数事件。

    index     帧号（0 起，与源帧号一致）
    time_s    时刻（秒）
    angle_deg 触发那一帧的角度值
    trigger   触发方式：bottom / recover / 以及被驳回时的 xxx_dwell_rejected

    注意：这里的时刻是「首次穿越阈值」的时刻，**不是真实底部时刻**。
    真实底部由分段模块（quality.segment_reps）给出，两者会差零点几秒。
    引用「底部时刻」时一律取分段结果，不要取这里。
    """
    index: int
    time_s: float
    angle_deg: float
    trigger: str


@dataclass
class CounterResult:
    """计数结果。

    events    确认的事件（这才是「做了几次」）
    states    逐帧状态序列 (N,)，供分段与绘图
    rejected  被最短停留约束驳回的候选——只作诊断，不计入次数
    """
    events: list[RepEvent] = field(default_factory=list)
    states: np.ndarray | None = None
    count_on: str = "bottom"
    rejected: list[RepEvent] = field(default_factory=list)
    """被最短停留约束驳回的候选（供诊断，不计入 count）。"""

    @property
    def count(self) -> int:
        """总次数。对外引用「做了几次」一律用这个值。"""
        return len(self.events)

    @property
    def indices(self) -> list[int]:
        return [e.index for e in self.events]

    @property
    def times(self) -> list[float]:
        return [e.time_s for e in self.events]


# ══════════════════════════════════════════════════════════════════════════
#  ② 计数器
# ══════════════════════════════════════════════════════════════════════════


class HysteresisCounter:
    """双阈值迟滞状态机，可叠加最短停留约束。

    最短停留约束（`min_low_dwell_s` / `min_high_dwell_s`）：
        真实动作在低位（或高位）必然停留一段时间；起手、收手、脱杠、放下器械
        这类动作会在单帧上短暂穿越阈值，形成伪事件。实测引体自采段脱杠瞬间的
        伪低位只持续 0.00 s，而真实的 8 次均持续 0.53~0.70 s。
        故要求穿越后连续保持在同一侧达到该时长才确认事件，否则驳回。

    实现分两步，**只闸门事件，不改状态**——状态序列若变动，分段与质量评分
    会一并漂移，故状态转移保持无条件：

      1. 事件侧停留（look-ahead）：穿越当帧只登记候选，随后逐帧检查停留时长，
         达标才算一次；未达标前反向穿越即驳回。事件时刻与角值仍取穿越那一帧。
      2. 来源侧停留（即时可判）：一次真实的穿越，其**前一段相反方向的停留**
         也必须够长。低位伪穿越（脱杠、放下器械）之前的高位段通常很长，故这一条
         主要拦「单帧尖峰」——进入低位前若高位段过短，说明是抖出来的尖峰。

    两项约束均取 0 时，行为与无约束版本逐位一致（已在合成序列上断言）。

    ★ 这里最容易讲错的一点：
      闸门**只拦事件，不改 `states`**。
      如果为了「过滤噪声」把状态也改了，那么下游的分段起点、底部定位、
      逐次评分全都会跟着漂——计数是准了，分数已经不对了。
      所以状态转移无条件执行，闸门只管「这一次算不算数」。
    """

    def __init__(
        self,
        down_threshold: float,
        up_threshold: float,
        min_rep_interval_s: float = 0.5,
        count_on: str = "bottom",
        min_low_dwell_s: float = 0.0,
        min_high_dwell_s: float = 0.0,
    ) -> None:
        """
        down_threshold     进入下蹲的阈值（角度低于它算蹲下）
        up_threshold       回到站起的阈值（角度高于它算站起）
        min_rep_interval_s 两次计数之间的最小间隔，防抖动的最后一道保险
        count_on           "bottom" 蹲底计 / "recover" 起身计
        min_low_dwell_s    低位最短停留（秒）
        min_high_dwell_s   高位最短停留（秒）
        """
        # 两个阈值必须满足 down < up，否则迟滞区不存在，退化成单阈值
        if down_threshold >= up_threshold:
            raise ValueError(
                f"进入阈值须小于退出阈值（角度下降代表下蹲），"
                f"收到 down={down_threshold} up={up_threshold}"
            )
        if count_on not in ("bottom", "recover"):
            raise ValueError(f"count_on 只能是 bottom 或 recover，收到 {count_on}")

        self.down_threshold = float(down_threshold)
        self.up_threshold = float(up_threshold)
        self.min_rep_interval_s = float(min_rep_interval_s)
        self.count_on = count_on
        self.min_low_dwell_s = float(min_low_dwell_s)
        self.min_high_dwell_s = float(min_high_dwell_s)

    @classmethod
    def from_config(cls, config: dict) -> "HysteresisCounter":
        """从 configs/<动作>.json 的 counter 段构造。

        所有默认值都写在这里，配置里没写的字段就用默认——
        这样加动作时只需写与默认不同的那几项。
        """
        return cls(
            down_threshold=float(config.get("down_threshold", 110.0)),
            up_threshold=float(config.get("up_threshold", 150.0)),
            min_rep_interval_s=float(config.get("min_rep_interval_s", 0.5)),
            count_on=str(config.get("count_on", "bottom")),
            min_low_dwell_s=float(config.get("min_low_dwell_s", 0.0)),
            min_high_dwell_s=float(config.get("min_high_dwell_s", 0.0)),
        )

    # ──────────────────────────────────────────────────────────────────
    #  ③ 主循环 —— 全部逻辑
    # ──────────────────────────────────────────────────────────────────

    def run(self, values: np.ndarray, times: np.ndarray | None = None) -> CounterResult:
        """对整条角度序列跑一遍状态机。

        参数
            values  (N,) 主测角序列，**必须是平滑后的**
            times   (N,) 时间戳（秒）。停留阈值以秒为单位，缺了它会把帧号当秒

        返回
            CounterResult：events 是确认的次数，states 是逐帧状态
        """
        values = np.asarray(values, dtype=np.float64)

        # ── 时间轴缺失的后果，必须显式告警 ────────────────────────────────
        # 停留阈值单位是秒。若调用方不传 times，这里只能用帧号顶替。
        # 30 fps 下 0.25 s 会缩成 0.25 帧 → 约束形同不存在，而且不报错。
        # 这个坑真的踩过：阈值标定脚本漏传时间轴，结果「加了约束」和
        # 「没加约束」跑出一样的数，排查了半天。
        if times is None:
            if self.min_low_dwell_s > 0 or self.min_high_dwell_s > 0:
                import sys as _sys
                print(f"[counter] 警告：已设最短停留阈值"
                      f"（low={self.min_low_dwell_s}s, high={self.min_high_dwell_s}s）"
                      f"但未传入时间轴，帧号将被当作秒，约束基本失效。",
                      file=_sys.stderr)
            times = np.arange(values.size, dtype=np.float64)
        times = np.asarray(times, dtype=np.float64)

        result = CounterResult(count_on=self.count_on)
        result.states = np.full(values.size, STATE_UNKNOWN, dtype=np.int8)

        state = STATE_UNKNOWN
        last_rep_time = float("-inf")     # 上一次确认计数的时刻，用于节流
        low_run_start: float | None = None    # 进入低位（DOWN）的时刻
        high_run_start: float | None = None   # 进入高位（UP）的时刻

        # 挂起的候选：(触发帧号, 触发时刻, 触发角值, 需停留时长, 'low'/'high')
        # 「挂起」的意思是：先记下来，等看够了再决定算不算。
        pending: tuple[int, float, float, float, str] | None = None

        def confirm(pt: float, pi: int, pa: float) -> None:
            """确认一次计数。带节流：两次之间必须隔够 min_rep_interval_s。

            节流是最后一道保险。三重约束都过了的事件，如果离上一次太近
            （比如 0.1 秒内连出两次），那一定还是抖动，丢掉。
            """
            nonlocal last_rep_time
            if pt - last_rep_time >= self.min_rep_interval_s:
                result.events.append(RepEvent(pi, pt, pa, self.count_on))
                last_rep_time = pt

        def run_len(start: float | None, now: float) -> float:
            """从 start 到现在持续了多久。start 为 None（还没进过这一侧）视作无穷久。"""
            return float("inf") if start is None else now - start

        for i, value in enumerate(values):

            # ── 姿态丢失帧：状态保持不变，也不推进候选判定 ────────────────
            # 为什么「不推进」？
            #   停留时长按墙钟累计（用的是 times），姿态丢失的这段真实时间照样流走。
            #   所以这里只是不产生新判断，不是「暂停计时」。
            if not np.isfinite(value):
                result.states[i] = state
                continue

            now = float(times[i])
            low = value < self.down_threshold     # 这一帧算不算在低位
            high = value > self.up_threshold      # 这一帧算不算在高位
            # 注意：两个都是 False 时就是落进保持区，什么都不做——迟滞的核心

            # ── 第 1 步：先判定上一帧挂起的候选 ──────────────────────────
            # 两种结局：
            #   反向穿越了 → 说明刚才那次是短暂的伪穿越，驳回
            #   停留够久了 → 确认算一次
            if pending is not None:
                pi, pt, pa, need, side = pending
                maintained = (side == "low" and low) or (side == "high" and high)
                if not maintained:
                    result.rejected.append(RepEvent(pi, pt, pa, f"{side}_dwell_rejected"))
                    pending = None
                elif now - pt >= need:
                    confirm(pt, pi, pa)
                    pending = None

            # ── 第 2 步：状态转移（无条件执行）────────────────────────────
            # ★ 这里「无条件」是关键。哪怕这次事件后面会被闸门驳回，
            #   状态也要照常翻转，因为分段与评分依赖的是 states。
            if low and state != STATE_DOWN:
                # 来源侧闸门：进入低位之前，刚结束的高位段必须够长。
                # 若高位只停了一瞬就下来了，说明是抖出来的尖峰，不是真动作。
                source_ok = (self.min_high_dwell_s <= 0
                             or run_len(high_run_start, now) >= self.min_high_dwell_s)
                # 只有在「从 UP 下来」时才可能计一次；
                # 从 UNKNOWN 下来（视频开头就在蹲）不计——那次的起点没被看到。
                if state == STATE_UP and self.count_on == "bottom" and source_ok:
                    pending = (i, now, float(value), self.min_low_dwell_s, "low")
                state = STATE_DOWN
                low_run_start = now

            elif high and state != STATE_UP:
                # 对称的另一半：回到高位之前，低位必须停留够久。
                source_ok = (self.min_low_dwell_s <= 0
                             or run_len(low_run_start, now) >= self.min_low_dwell_s)
                if state == STATE_DOWN and self.count_on == "recover" and source_ok:
                    pending = (i, now, float(value), self.min_high_dwell_s, "high")
                state = STATE_UP
                high_run_start = now

            # ── 第 3 步：本帧刚登记的候选，当场判一次 ────────────────────
            # 目的是让 need=0（没设停留约束）时能立刻确认，
            # 这样加不加约束、只要阈值都取 0，行为与旧版逐位一致。
            if pending is not None:
                pi, pt, pa, need, _side = pending
                if now - pt >= need:
                    confirm(pt, pi, pa)
                    pending = None

            result.states[i] = state

        # ── 收尾：视频结束仍挂起的候选 ───────────────────────────────────
        # 停留时长按墙钟算到最后时刻。够久就补确认，不够就驳回。
        # 这样「最后半次没做完」不会被误算成一次。
        if pending is not None:
            pi, pt, pa, need, side = pending
            if float(times[-1]) - pt >= need:
                confirm(pt, pi, pa)
            else:
                result.rejected.append(RepEvent(pi, pt, pa, f"{side}_dwell_rejected"))

        return result


def count_reps(values: np.ndarray, times: np.ndarray | None = None, **kwargs) -> CounterResult:
    """便捷入口：直接用关键字参数构造计数器并跑一遍。

    脚本里做实验时用这个，省得写两行。正式链路（analysis.py）走 from_config。
    """
    return HysteresisCounter(**kwargs).run(values, times)


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的「为什么」速答
#
#  Q：为什么阈值是 110° 和 150°，而不是 90° 和 180°？
#  A：110° 是「蹲够深」的下限，150° 是「基本站直」的下限。
#     两者之间留 40° 的保持区，是实测调出来的：区间太小会多计，
#     太大则半蹲（最低只到 120°）会漏计。
#     深蹲的 down 阈值可行区间实测是 50.2°~136.7°，110° 落在很宽的安全区里。
#
#  Q：为什么不在蹲底那一刻计数（找局部最小值）？
#  A：找极值需要「向后看」，视频流里做不到，会引入延迟；
#     而且极值点对噪声极敏感。双阈值跨越是因果判定，实时也能用。
#
#  Q：为什么有两套计数口径？
#  A：「蹲到底算一次」与「站起来算一次」在语义上都对，但对「没做完的那一次」
#     结论相反。报告必须写明用的是哪一套，否则同一个视频能得出两个次数。
#     本项目三个动作都用 bottom。
#
#  Q：为什么分段数会比计数多？
#  A：分段看的是状态序列里所有 down 区间（包括视频开头就在蹲的那一段）；
#     计数器还要求「从 UP 下来」并且过两道时间闸门。
#     所以对外一律引用计数器的数，不引用分段数。
# ══════════════════════════════════════════════════════════════════════════
