# ══════════════════════════════════════════════════════════════════════════
#  第 2 讲 · 平滑 —— smoothing.py
#
#  一句话：把「抖动」去掉，但不要把人真实的动作也一起抹平。
#
#  平滑分两层，这两层不能混为一谈，混了就会讲错：
#
#      第一层  角度层（本文件全部）—— 去掉逐帧估计的抖动与离群
#              中值滤波（窗 5）→ 均值 + σ 截断（窗 7）
#
#      第二层  判定层（EMA，可选）—— 抑制状态在阈值附近反复翻转
#              ema_alpha，默认关闭
#
#  为什么第一层是「中值 + 均值」两道，而不是直接平均？
#      直接平均会把单帧尖峰的能量摊到整个窗口里，尖峰变成一片虚高。
#      先用中值把尖峰直接删掉（中值对离群免疫），再平均，才干净。
#
#  为什么所有函数都要「NaN 感知」？
#      未检出的帧是 NaN。如果当成 0 参与平均，会把角度整体拉低，
#      于是「蹲得更深」——这是最坏的一类错误：它看起来像真的。
#      所以 NaN 既不参与统计，也不污染相邻帧。
#
#  读的顺序：median_filter → mean_sigma_clip_filter → ema_filter → smooth_series
# ══════════════════════════════════════════════════════════════════════════

"""时序平滑。

平滑分两层，不可混为一谈：
  1. 关键点 / 角度层——去掉逐帧估计的抖动与离群。用滑窗中值 + 均值
     （剔除偏离中位数超过 n 倍标准差的样本）。
  2. 判定结果层——抑制状态在阈值附近的反复翻转。用指数移动平均（EMA）。

所有函数均为 NaN 感知：未检出的帧不参与统计，也不把相邻帧的值污染。
"""

from __future__ import annotations

import warnings

import numpy as np


def _check_window(window: int) -> None:
    """窗口必须是「不小于 3 的奇数」。

    为什么强制奇数？
        奇数窗才有唯一中心，滤波后的值能对齐回原来的帧号。
        偶数窗的中心落在两帧之间，要么偏移半帧，要么得自己定义对齐规则——
        这两种都会让「帧号」这个全项目统一的锚点变得不可靠。

    为什么不允许 1？
        窗 1 等于不滤波，但会让人误以为「开了平滑」。宁可报错。
    """
    if window < 3 or window % 2 == 0:
        raise ValueError(f"窗口须为不小于 3 的奇数，收到 {window}")


def median_filter(values: np.ndarray, window: int = 5) -> np.ndarray:
    """滑窗中值。窗口内全为 NaN 时输出 NaN。

    为什么第一道用中值而不是均值？
        中值对离群值完全免疫：窗里五个数 [170, 171, 168, 40, 172]，
        中值是 170，那个 40（关键点突然跳错）被直接忽略。
        同样的窗取均值会变成 144——一次误检就把整段拉低 26°。

    边界处理用 np.pad(mode="edge")：把首尾值复制出去，
    这样输出长度与输入一致，帧号不用做偏移。
    （用 0 填充会在首尾造出假的大角度变化。）

    实现用 sliding_window_view：不复制数据，只改视图，长视频也不吃内存。
    """
    _check_window(window)
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return values.copy()

    half = window // 2
    padded = np.pad(values, half, mode="edge")           # 边界复制
    windows = np.lib.stride_tricks.sliding_window_view(padded, window)   # (N, window) 视图

    with warnings.catch_warnings():
        # 全 NaN 的窗会刷 "All-NaN slice encountered" 警告，结果本身是 NaN，无需提示
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(windows, axis=-1)


def mean_sigma_clip_filter(values: np.ndarray, window: int = 7, n_sigma: float = 2.0) -> np.ndarray:
    """滑窗均值，剔除偏离窗口中位数超过 n_sigma 倍标准差的样本。

    窗口内全为 NaN 时输出 NaN；样本数不足 2 时退化为中值。

    这一道干什么？
        中值滤波之后，残留的是「成片的抖动」而不是单点尖峰。
        这一道用均值把成片抖动压下去，但先做一次 σ 截断，
        把窗内仍然偏离的那一两个样本剔掉，再平均——否则均值还是会被带偏。

    为什么截断的基准用「窗口中位数」而不是「窗口均值」？
        均值本身会被离群值拉走，拿它当基准等于自己骗自己。
        中位数是稳健的，先由它定中心，再按 σ 划范围。

    这一步是逐点循环的（每帧一个小窗口），所以是全文件唯一有 for 的地方。
    窗 7 时每帧只算 7 个数，实测在 200 帧的素材上耗时可以忽略。
    """
    _check_window(window)
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return values.copy()

    half = window // 2
    padded = np.pad(values, half, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, window)

    out = np.full(values.shape, np.nan, dtype=np.float64)
    for i, win in enumerate(windows):
        good = win[np.isfinite(win)]          # 只取有效样本
        if good.size == 0:
            continue                          # 整窗无效 → 输出仍是 NaN
        if good.size < 2:
            out[i] = good[0]                  # 只有一个样本，没法算 σ，直接用它
            continue

        center = np.median(good)              # 稳健中心
        spread = np.std(good)
        if spread > 0:
            good = good[np.abs(good - center) <= n_sigma * spread]   # σ 截断
        out[i] = float(np.mean(good)) if good.size else float(center)
    return out


def ema_filter(values: np.ndarray, alpha: float = 0.35) -> np.ndarray:
    """指数移动平均。alpha 越大跟随越快；NaN 帧保持上一有效值。

    这是「第二层」平滑——作用在判定结果上，不是角度上。
    默认不启用（配置里 ema_alpha: null）。

    为什么默认关？
        它有相位滞后：alpha 越小越平滑，也越晚跟上真实动作。
        深蹲一次只有 2~3 秒，滞后 0.2 秒就可能让阈值穿越时刻整体后移，
        反而把底部时刻估偏。中值 + 均值两道已经够用，所以默认不用它。

    NaN 帧的处理很关键：保持上一有效值，而不是输出 NaN。
        否则一段遮挡就会在曲线上开一个洞，后面的状态机要重新找状态。
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError(f"alpha 须落在 (0,1]，收到 {alpha}")
    values = np.asarray(values, dtype=np.float64)
    out = np.full(values.shape, np.nan, dtype=np.float64)
    previous = np.nan
    for i, value in enumerate(values):
        if not np.isfinite(value):
            out[i] = previous                 # 遮挡帧：延续上一个值
            continue
        previous = value if not np.isfinite(previous) else alpha * value + (1.0 - alpha) * previous
        out[i] = previous
    return out


def smooth_series(
    values: np.ndarray,
    median_window: int = 5,
    sigma_window: int = 7,
    n_sigma: float = 2.0,
    ema_alpha: float | None = None,
) -> np.ndarray:
    """角度层平滑：中值去脉冲 → 均值去离群 →（可选）EMA 进一步抑制抖动。

    这就是 analysis.analyse() 第 ③ 步调用的那个函数，参数全部来自
    configs/<动作>.json 的 smoothing 段。三个动作目前用同一组参数。

    ★ 为什么平滑必须放在计数之前？
      计数判的是「有没有穿越阈值」。原始角度的逐帧抖动幅度常有 5~10°，
      恰好等于迟滞区宽度，会让状态在阈值附近反复翻转。
      平滑之后抖动被压到 2~3°，迟滞区才真正起作用。
      阈值标定、计数、分段全部基于平滑后序列，这一点在项目里是硬规定。
    """
    out = median_filter(values, median_window)          # 第一道：去单帧尖峰
    out = mean_sigma_clip_filter(out, sigma_window, n_sigma)   # 第二道：压成片抖动
    if ema_alpha is not None:
        out = ema_filter(out, ema_alpha)                # 可选第三道
    return out


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的「为什么」速答
#
#  Q：为什么不直接用 scipy.signal.savgol_filter 或 butterworth？
#  A：可以用，而且效果不差。选这两道手写滤波的原因是透明度：
#     中值与 σ 截断每一步都能解释清楚「为什么这么设计」，
#     而滤波器的截止频率是个说不清的量——老师问「为什么截止在这」很难答。
#     另外本项目的诉求是「去尖峰 + 去离群」，不是频域整形，
#     这两道正好对症。
#
#  Q：窗口为什么是 5 和 7，不是 11、21？
#  A：窗口越大越平滑，但会抹掉真实的快速变化。
#     深蹲一次 2~3 秒、30 fps，约 60~90 帧；窗 5 只覆盖 0.17 秒，
#     对动作形状几乎没有影响，却能吃掉大部分单帧抖动。
#     窗再大就会开始把「起跳式的快速起身」抹圆，底部时刻跟着偏。
#
#  Q：平滑会不会把「做得快」的人误判成「没做完」？
#  A：会有一点。窗 5 中值在理想情况下会把极窄的谷底削浅几度。
#     实测自采段最低膝角 55.8°，人工目视约 52~55°，差距在可接受范围。
#     如果以后要研究「爆发式动作」，需要把窗调小重测，这一点写进局限。
# ══════════════════════════════════════════════════════════════════════════
