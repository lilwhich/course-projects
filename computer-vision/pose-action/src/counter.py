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

STATE_UNKNOWN = 0
STATE_UP = 1
STATE_DOWN = 2
STATE_NAMES = {STATE_UNKNOWN: "unknown", STATE_UP: "up", STATE_DOWN: "down"}


@dataclass(frozen=True)
class RepEvent:
    index: int
    time_s: float
    angle_deg: float
    trigger: str


@dataclass
class CounterResult:
    events: list[RepEvent] = field(default_factory=list)
    states: np.ndarray | None = None
    count_on: str = "bottom"
    rejected: list[RepEvent] = field(default_factory=list)
    """被最短停留约束驳回的候选（供诊断，不计入 count）。"""

    @property
    def count(self) -> int:
        return len(self.events)

    @property
    def indices(self) -> list[int]:
        return [e.index for e in self.events]

    @property
    def times(self) -> list[float]:
        return [e.time_s for e in self.events]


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
        return cls(
            down_threshold=float(config.get("down_threshold", 110.0)),
            up_threshold=float(config.get("up_threshold", 150.0)),
            min_rep_interval_s=float(config.get("min_rep_interval_s", 0.5)),
            count_on=str(config.get("count_on", "bottom")),
            min_low_dwell_s=float(config.get("min_low_dwell_s", 0.0)),
            min_high_dwell_s=float(config.get("min_high_dwell_s", 0.0)),
        )

    def run(self, values: np.ndarray, times: np.ndarray | None = None) -> CounterResult:
        values = np.asarray(values, dtype=np.float64)
        if times is None:
            # 停留阈值以秒为单位。若调用方不传时间轴，帧号会被当成秒，
            # 30 fps 下 0.25 s 缩成 0.25 帧，约束形同失效且不报错——
            # 故此处显式告警（阈值未设时无影响，不打扰）。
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
        last_rep_time = float("-inf")
        low_run_start: float | None = None   # 进入低位（down）的时刻
        high_run_start: float | None = None  # 进入高位（up）的时刻

        # 挂起的候选：(触发帧号, 触发时刻, 触发角值, 需停留时长, 'low'/'high')
        pending: tuple[int, float, float, float, str] | None = None

        def confirm(pt: float, pi: int, pa: float) -> None:
            nonlocal last_rep_time
            if pt - last_rep_time >= self.min_rep_interval_s:
                result.events.append(RepEvent(pi, pt, pa, self.count_on))
                last_rep_time = pt

        def run_len(start: float | None, now: float) -> float:
            return float("inf") if start is None else now - start

        for i, value in enumerate(values):
            if not np.isfinite(value):
                # 姿态丢失帧：不推进候选判定（停留按墙钟累计），状态保持不变
                result.states[i] = state
                continue

            now = float(times[i])
            low = value < self.down_threshold
            high = value > self.up_threshold

            # 1) 先判定既有候选：反向穿越即驳回，停留达标即确认
            if pending is not None:
                pi, pt, pa, need, side = pending
                maintained = (side == "low" and low) or (side == "high" and high)
                if not maintained:
                    result.rejected.append(RepEvent(pi, pt, pa, f"{side}_dwell_rejected"))
                    pending = None
                elif now - pt >= need:
                    confirm(pt, pi, pa)
                    pending = None

            # 2) 状态转移（无条件），并按「事件侧 + 来源侧」两道闸门登记候选
            if low and state != STATE_DOWN:
                # 来源侧：进入低位前，刚结束的高位段须够长（否则是抖出来的尖峰）
                source_ok = (self.min_high_dwell_s <= 0
                             or run_len(high_run_start, now) >= self.min_high_dwell_s)
                if state == STATE_UP and self.count_on == "bottom" and source_ok:
                    pending = (i, now, float(value), self.min_low_dwell_s, "low")
                state = STATE_DOWN
                low_run_start = now
            elif high and state != STATE_UP:
                # 来源侧：回到高位前，刚结束的低位段须够长（否则是短暂的伪低位）
                source_ok = (self.min_low_dwell_s <= 0
                             or run_len(low_run_start, now) >= self.min_low_dwell_s)
                if state == STATE_DOWN and self.count_on == "recover" and source_ok:
                    pending = (i, now, float(value), self.min_high_dwell_s, "high")
                state = STATE_UP
                high_run_start = now

            # 3) 本帧新登记的候选即时判定（need=0 时立即确认，与无约束版逐位一致）
            if pending is not None:
                pi, pt, pa, need, _side = pending
                if now - pt >= need:
                    confirm(pt, pi, pa)
                    pending = None

            result.states[i] = state

        # 视频结束时仍挂起的候选：停留按墙钟累计，达标则补确认，未达标则驳回
        if pending is not None:
            pi, pt, pa, need, side = pending
            if float(times[-1]) - pt >= need:
                confirm(pt, pi, pa)
            else:
                result.rejected.append(RepEvent(pi, pt, pa, f"{side}_dwell_rejected"))

        return result


def count_reps(values: np.ndarray, times: np.ndarray | None = None, **kwargs) -> CounterResult:
    """便捷入口：直接用关键字参数构造计数器并跑一遍。"""
    return HysteresisCounter(**kwargs).run(values, times)
