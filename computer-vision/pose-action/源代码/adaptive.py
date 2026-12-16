# ══════════════════════════════════════════════════════════════════════════
#  第 4 讲 · 自适应阈值 —— adaptive.py
#
#  一句话：不预设「蹲到多少度算蹲下」，而是从这一段视频自己的角度范围里算。
#
#  ★ 为什么需要这个文件？用两组实测数字回答：
#
#      反例一（固定阈值太高，浅蹲漏计）
#          squats-vid-5 最低膝角 110.3°，只差 0.3° 没到 110° 阈值，
#          该段计数为 **0**。人明明蹲了，程序一次没数到。
#
#      反例二（把阈值调低，浅蹲的多计了）
#          阈值从 110° 提到 115°，12 段合计计数从 49 单调涨到 88。
#          提升的那部分不是新数出来的真动作，是把噪声翻转切成了假动作。
#
#      两个反例说明：没有任何一个固定的绝对角度能同时适配深蹲与浅蹲。
#      于是改成「按这一段的实际活动范围，按比例定阈值」。
#
#  公式（就三行，但每一行都有理由）：
#
#      stand   = 90 分位       站立姿态占录制时间的大部分
#      deepest = 2 分位        取分位不取最小值，避开单帧离群
#      range   = stand − deepest
#      down    = stand − 0.5 × range
#      up      = stand − 0.25 × range
#
#  读的顺序：就一个函数 suggest_thresholds()，九行。
# ══════════════════════════════════════════════════════════════════════════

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

# 五个参数的默认值。与 configs/<动作>.json 的 counter.adaptive 段一一对应，
# 配置文件里改哪一项，这里就覆盖哪一项。
DEFAULT_ADAPTIVE_CONFIG: dict = {
    "stand_percentile": 90.0,     # 站立位取 90 分位
    "deepest_percentile": 2.0,    # 最低点取 2 分位
    "down_fraction": 0.5,         # 进入阈值：从站立位往下走 50% 行程
    "up_fraction": 0.25,          # 退出阈值：往下走 25% 行程
    "min_range_deg": 20.0,        # 活动范围小于 20° 视为没有成规模动作
}


@dataclass(frozen=True)
class AdaptiveThresholds:
    """一次自适应估计的完整结果。

    除了两个阈值，还把 stand / deepest / range 一起带出来——
    出报告和排查问题时，最需要看的恰恰是这三个中间量：
    站立位估得对不对、活动范围够不够、阈值落在什么位置。
    """
    stand_deg: float
    deepest_deg: float
    range_deg: float
    down_threshold: float
    up_threshold: float

    def as_row(self) -> dict:
        """转成一行字典，方便写进 CSV。保留一位小数，便于人工核对。"""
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
    """由序列自身估计阈值。有效样本不足或活动范围过小时返回 None。

    参数
        values  主测角序列，**必须是平滑后的**——用原始值会把单帧尖峰
                当成「蹲得更深」，把 deepest 拉低、range 拉大，阈值随之失真

    返回 None 的两种情况，含义不同但处理相同（都退回固定阈值）：
        有效样本 < 10 帧      视频太短，估不出来
        range < min_range_deg  这段根本没做动作，不能凭空切出动作来
    """
    values = np.asarray(values, dtype=np.float64)
    good = values[np.isfinite(values)]        # 只统计有效帧
    if good.size < 10:
        return None

    # ── 站立位：取高分位，不取最大值 ──────────────────────────────────
    # 录制时站立占多数时间，所以高分位能稳定落到「站直」的位置。
    # 取最大值会被个别帧的过冲顶高，站直 175° 可能被估成 182°。
    stand = float(np.percentile(good, stand_percentile))

    # ── 最低点：取低分位，不取最小值 ──────────────────────────────────
    # 同理，最小值可能是单帧的估计错误。2 分位既接近最低，又抗离群。
    deepest = float(np.percentile(good, deepest_percentile))

    span = stand - deepest
    # 活动范围太小 → 这段没在动。硬算会得到一对很接近的阈值，
    # 于是姿态噪声在阈值附近来回穿越，切出一堆假动作。
    if not np.isfinite(span) or span < float(min_range_deg):
        return None

    # ── 两个阈值按行程比例定 ──────────────────────────────────────────
    # down 走 50%：蹲到大腿大致水平的位置，对应「确实蹲下去了」
    # up   走 25%：只要从底部起来一点就算起身，避免半蹲卡在 DOWN 状态出不来
    down = stand - float(down_fraction) * span
    up = stand - float(up_fraction) * span

    # 迟滞要求 down < up。若有人把两个比例配反了，这里兜一下底，
    # 用默认比例重算，而不是抛异常——因为这是配置笔误，不该让整段分析失败。
    if down >= up:
        down = stand - 0.5 * span
        up = stand - 0.25 * span
    return AdaptiveThresholds(stand, deepest, span, down, up)


def suggest_from_config(values: np.ndarray, config: dict | None) -> AdaptiveThresholds | None:
    """按配置字典求阈值；键名对应 configs/<动作>.json 的 counter.adaptive 段。

    先铺一份默认值，再用配置覆盖——所以配置文件里只需写与默认不同的项。
    """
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


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的「为什么」速答
#
#  Q：为什么分位数取 90 和 2，不是 95 和 5？
#  A：90 分位：假设站立时间占约三成以上，90 分位能稳定落在站立平台上。
#     2 分位：一段里真正的底部只占很少帧，取 2 分位而不是 5 分位，
#     是为了让 range 尽量接近真实行程，否则阈值会被压得偏高、浅蹲仍漏计。
#     两个数都是在 12 段素材上扫出来的，不是拍的。
#
#  Q：为什么 down 取 50%、up 取 25%？
#  A：50% 行程大致对应大腿水平——这是深蹲「合格深度」的通行判据。
#     up 放低到 25%，是因为起身时角度回升很快，
#     阈值定太高会让状态迟迟回不到 UP，下一次动作数不到。
#
#  Q：自适应一定比固定阈值好吗？
#  A：不是。它在「同一段内的深浅差异」上更好，但也有代价：
#     它假设这段素材里动作是主要活动，若素材夹杂大量其他动作（比如走动），
#     估计会偏。所以界面上保留开关，两种口径都跑得出来，
#     报告里两种结果都列。
# ══════════════════════════════════════════════════════════════════════════
