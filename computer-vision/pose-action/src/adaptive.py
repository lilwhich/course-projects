"""个体自适应阈值。

固定绝对阈值无法适配不同人的下蹲深度。实测证据（12 段公开深蹲素材）：
    · squats-vid-5 最低膝角 110.3°，仅差 0.3° 未过 110° 阈值，计数为 0；
    · 阈值提到 115° 后 12 段全部有计数，但合计计数从 49 单调升到 88，
      浅蹲被多计——阈值每降一档就多切出一批噪声翻转。

自适应做法：不预设绝对角度，先从序列自身估计站立姿态与活动范围，
再按比例定阈值。

    stand   取高分位（默认 90 分位）。录制中站立姿态占多数时间。
    deepest 取低分位（默认 2 分位）。取分位而非最小值，避开单帧离群。
    range   = stand − deepest
    down    = stand − down_fraction × range
    up      = stand − up_fraction  × range

实测该式在深蹲素材上复现了人工标定的阈值：vid-1（站立 177°、最低 41°、
范围 136°）给出 down 109° / up 143°，与人工的 110° / 150° 相差 1° 与 7°。
在浅蹲素材 vid-5（站立 177°、最低 110°）上给出 down 143° / up 160°，
使该段由 0 次变为有计数。

范围过小时（range < min_range_deg）判定为「本段没有成规模的动作」，
返回 None——避免在纯站立素材上把姿态噪声切成一堆假动作。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DEFAULT_ADAPTIVE_CONFIG: dict = {
    "stand_percentile": 90.0,
    "deepest_percentile": 2.0,
    "down_fraction": 0.5,
    "up_fraction": 0.25,
    "min_range_deg": 20.0,
}


@dataclass(frozen=True)
class AdaptiveThresholds:
    stand_deg: float
    deepest_deg: float
    range_deg: float
    down_threshold: float
    up_threshold: float

    def as_row(self) -> dict:
        return {
            "stand_deg": round(self.stand_deg, 1),
            "deepest_deg": round(self.deepest_deg, 1),
            "range_deg": round(self.range_deg, 1),
            "down": round(self.down_threshold, 1),
            "up": round(self.up_threshold, 1),
        }


def suggest_thresholds(
    values: np.ndarray,
    stand_percentile: float = 90.0,
    deepest_percentile: float = 2.0,
    down_fraction: float = 0.5,
    up_fraction: float = 0.25,
    min_range_deg: float = 20.0,
) -> AdaptiveThresholds | None:
    """由序列自身估计阈值。有效样本不足或活动范围过小时返回 None。"""
    values = np.asarray(values, dtype=np.float64)
    good = values[np.isfinite(values)]
    if good.size < 10:
        return None

    stand = float(np.percentile(good, stand_percentile))
    deepest = float(np.percentile(good, deepest_percentile))
    span = stand - deepest
    if not np.isfinite(span) or span < float(min_range_deg):
        return None

    down = stand - float(down_fraction) * span
    up = stand - float(up_fraction) * span
    # 迟滞要求 down < up；比例须满足 down_fraction > up_fraction
    if down >= up:
        down = stand - 0.5 * span
        up = stand - 0.25 * span
    return AdaptiveThresholds(stand, deepest, span, down, up)


def suggest_from_config(values: np.ndarray, config: dict | None) -> AdaptiveThresholds | None:
    """按配置字典求阈值；键名对应 configs/<动作>.json 的 counter.adaptive 段。"""
    cfg = dict(DEFAULT_ADAPTIVE_CONFIG)
    cfg.update(config or {})
    return suggest_thresholds(
        values,
        stand_percentile=float(cfg["stand_percentile"]),
        deepest_percentile=float(cfg["deepest_percentile"]),
        down_fraction=float(cfg["down_fraction"]),
        up_fraction=float(cfg["up_fraction"]),
        min_range_deg=float(cfg["min_range_deg"]),
    )
