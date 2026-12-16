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
    if window < 3 or window % 2 == 0:
        raise ValueError(f"窗口须为不小于 3 的奇数，收到 {window}")


def median_filter(values: np.ndarray, window: int = 5) -> np.ndarray:
    """滑窗中值。窗口内全为 NaN 时输出 NaN。"""
    _check_window(window)
    values = np.asarray(values, dtype=np.float64)
    if values.size == 0:
        return values.copy()
    half = window // 2
    padded = np.pad(values, half, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, window)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(windows, axis=-1)


def mean_sigma_clip_filter(values: np.ndarray, window: int = 7, n_sigma: float = 2.0) -> np.ndarray:
    """滑窗均值，剔除偏离窗口中位数超过 n_sigma 倍标准差的样本。

    窗口内全为 NaN 时输出 NaN；样本数不足 2 时退化为中值。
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
        good = win[np.isfinite(win)]
        if good.size == 0:
            continue
        if good.size < 2:
            out[i] = good[0]
            continue
        center = np.median(good)
        spread = np.std(good)
        if spread > 0:
            good = good[np.abs(good - center) <= n_sigma * spread]
        out[i] = float(np.mean(good)) if good.size else float(center)
    return out


def ema_filter(values: np.ndarray, alpha: float = 0.35) -> np.ndarray:
    """指数移动平均。alpha 越大跟随越快；NaN 帧保持上一有效值。"""
    if not 0.0 < alpha <= 1.0:
        raise ValueError(f"alpha 须落在 (0,1]，收到 {alpha}")
    values = np.asarray(values, dtype=np.float64)
    out = np.full(values.shape, np.nan, dtype=np.float64)
    previous = np.nan
    for i, value in enumerate(values):
        if not np.isfinite(value):
            out[i] = previous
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
    """角度层平滑：中值去脉冲 → 均值去离群 →（可选）EMA 进一步抑制抖动。"""
    out = median_filter(values, median_window)
    out = mean_sigma_clip_filter(out, sigma_window, n_sigma)
    if ema_alpha is not None:
        out = ema_filter(out, ema_alpha)
    return out
