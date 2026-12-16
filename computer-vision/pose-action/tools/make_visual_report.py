#!/usr/bin/env python
"""可视化报告：把各段素材的分析结果画成一页自包含网页。

与 `make_dashboard.py` 的分工：看板是「表」——把批量结果铺成可排序、可筛选的清单；
本报告是「图」——用角度曲线、逐次评分、等级构成、置信度热力、批量总览把结论画出来。
两者互补，都指向同一个交付目录。

全部图形为内联 SVG，页面不引用任何外网资源，离线双击即可打开。
角度曲线带交互游标：鼠标在图上移动，即显示该时刻的主测角与所处阶段。

数据全部来自 `configs/report_manifest.json` 与已有的分析产物，本脚本不重写链路，
逐段分析直接复用 `tools/verify_stage6.py` 的 `analyse()`。

用法（项目根目录）::

    .venv\\Scripts\\python.exe tools\\make_visual_report.py \\
        --manifest configs/report_manifest.json
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "src"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import skeleton as skeleton_module  # noqa: E402
import verify_stage6 as stage6  # noqa: E402

# ---------------------------------------------------------------- 样式常量

GRADE_COLOR = {"good": "#0b8043", "fair": "#1a73e8",
               "marginal": "#e37400", "poor": "#c5221f", "na": "#9aa0a6"}
GRADE_ZH = {"good": "优", "fair": "良", "marginal": "及格",
            "poor": "待改进", "na": "不可计分"}
GRADE_ORDER = ("good", "fair", "marginal", "poor")

INK = "#202124"
DIM = "#5f6368"
LINE = "#e3e6ea"
ACCENT = "#1a73e8"
REJECT = "#c5221f"

# 参与动作判读的关键点（画置信度热力时只看这些行，避免 33 行全铺）
HOTSPOT_JOINTS = [
    ("鼻", skeleton_module.NOSE),
    ("左肩", skeleton_module.LEFT_SHOULDER),
    ("右肩", skeleton_module.RIGHT_SHOULDER),
    ("左肘", skeleton_module.LEFT_ELBOW),
    ("右肘", skeleton_module.RIGHT_ELBOW),
    ("左腕", skeleton_module.LEFT_WRIST),
    ("右腕", skeleton_module.RIGHT_WRIST),
    ("左髋", skeleton_module.LEFT_HIP),
    ("右髋", skeleton_module.RIGHT_HIP),
    ("左膝", skeleton_module.LEFT_KNEE),
    ("右膝", skeleton_module.RIGHT_KNEE),
    ("左踝", skeleton_module.LEFT_ANKLE),
    ("右踝", skeleton_module.RIGHT_ANKLE),
]

ACTION_ZH = {"squat": "深蹲", "pushup": "俯卧撑", "pullup": "引体向上"}
SOURCE_ZH = {"self": "本人录制", "pub": "公开素材"}


def esc(text) -> str:
    return html.escape(str(text))


def short_name(name: str) -> str:
    """lilwhich-MPFIT-squat-self-01 -> squat-self-01，卡片上更好认。"""
    return name.replace("lilwhich-MPFIT-", "")


def meta_of(name: str) -> tuple[str, str]:
    """从素材名解析出（动作, 来源）。"""
    parts = short_name(name).split("-")
    action = parts[0] if parts else ""
    source = parts[1] if len(parts) > 1 else ""
    return ACTION_ZH.get(action, action), SOURCE_ZH.get(source, source)


def lerp_color(t: float, lo: tuple[int, int, int], hi: tuple[int, int, int]) -> str:
    """在两种 RGB 之间线性插值，t∈[0,1]。"""
    t = max(0.0, min(1.0, t))
    rgb = [round(lo[i] + (hi[i] - lo[i]) * t) for i in range(3)]
    return "#%02x%02x%02x" % tuple(rgb)


def nice_axis(lo: float, hi: float, want: int = 5) -> tuple[float, float, float]:
    """把纵轴范围扩到整齐刻度上，返回 (下界, 上界, 步长)。"""
    span = max(1e-6, hi - lo)
    raw = span / want
    mag = 10.0 ** math.floor(math.log10(raw))
    step = mag * 10
    for mult in (1, 2, 2.5, 5, 10):
        if raw <= mag * mult:
            step = mag * mult
            break
    return math.floor(lo / step) * step, math.ceil(hi / step) * step, step


def scale_of(v, a, b, c, d):
    if b == a:
        return (c + d) / 2.0
    return c + (max(a, min(b, v)) - a) / (b - a) * (d - c)


# ---------------------------------------------------------------- SVM 图形


def angle_chart(info: dict, chart_id: str, title: str,
                width: int = 1080, height: int = 300) -> str:
    """主测角随时间的曲线：阈值带 + 分段着色 + 底部标记 + 驳回标记 + 交互游标。"""
    times = np.asarray(info["times"], dtype=np.float64)
    values = np.asarray(info["smoothed"], dtype=np.float64)
    report = info["report"]
    counter_config = info["counter_config"]

    pad_l, pad_r, pad_t, pad_b = 52, 14, 24, 34
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return f'<div class="empty">「{esc(title)}」无有效角度序列</div>'
    y_lo, y_hi, y_step = nice_axis(float(np.nanmin(finite)), float(np.nanmax(finite)))
    t0, t1 = float(times[0]), float(times[-1])

    def sx(t: float) -> float:
        return scale_of(t, t0, t1, pad_l, pad_l + plot_w)

    def sy(v: float) -> float:
        return scale_of(v, y_lo, y_hi, pad_t + plot_h, pad_t)

    down_thr = float(counter_config.get("down_threshold", 110.0))
    up_thr = float(counter_config.get("up_threshold", 150.0))

    parts: list[str] = []
    parts.append(f'<svg viewBox="0 0 {width} {height}" width="100%" '
                 f'role="img" aria-label="{esc(title)} 角度曲线">')

    # 阈值带：下蹲区（< down）与站起区（> up）各铺一层淡色
    if y_lo < down_thr:
        y_a, y_b = sy(min(down_thr, y_hi)), sy(y_lo)
        parts.append(f'<rect x="{pad_l}" y="{y_a:.1f}" width="{plot_w}" '
                     f'height="{max(0.0, y_b - y_a):.1f}" fill="#f1f5fb"/>')
    if y_hi > up_thr:
        y_a, y_b = sy(y_hi), sy(max(up_thr, y_lo))
        parts.append(f'<rect x="{pad_l}" y="{y_a:.1f}" width="{plot_w}" '
                     f'height="{max(0.0, y_b - y_a):.1f}" fill="#f3faf5"/>')

    # 分段底纹（按等级着色）
    for rep in report.reps:
        if not np.isfinite(rep.start_time) or not np.isfinite(rep.end_time):
            continue
        x0, x1 = sx(rep.start_time), sx(rep.end_time)
        color = GRADE_COLOR.get(rep.grade, GRADE_COLOR["na"])
        parts.append(f'<rect x="{x0:.1f}" y="{pad_t}" width="{max(1.0, x1 - x0):.1f}" '
                     f'height="{plot_h}" fill="{color}" opacity="0.08"/>')

    # 网格与刻度
    v = y_lo
    while v <= y_hi + 1e-6:
        y = sy(v)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" '
                     f'y2="{y:.1f}" stroke="{LINE}" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-size="11" fill="{DIM}">{v:.0f}</text>')
        v += y_step
    step = max(1.0, round((t1 - t0) / 8.0))
    tick = t0
    while tick <= t1 + 1e-6:
        x = sx(tick)
        parts.append(f'<line x1="{x:.1f}" y1="{pad_t + plot_h}" x2="{x:.1f}" '
                     f'y2="{pad_t + plot_h + 4}" stroke="{LINE}"/>')
        parts.append(f'<text x="{x:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" '
                     f'font-size="11" fill="{DIM}">{tick:.0f}s</text>')
        tick += step

    # 阈值线
    for value, label, color in ((down_thr, "进入", "#b06000"), (up_thr, "退出", "#0b8043")):
        if y_lo <= value <= y_hi:
            y = sy(value)
            parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" '
                         f'y2="{y:.1f}" stroke="{color}" stroke-width="1.2" '
                         f'stroke-dasharray="5 4" opacity="0.85"/>')
            parts.append(f'<text x="{pad_l + plot_w - 2}" y="{y - 4:.1f}" '
                         f'text-anchor="end" font-size="10.5" fill="{color}">'
                         f'{label} {value:.0f}°</text>')

    # 曲线
    pts = []
    for t, v in zip(times, values):
        if np.isfinite(v):
            pts.append(f"{sx(float(t)):.1f},{sy(float(v)):.1f}")
    parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{ACCENT}" '
                 f'stroke-width="1.9" stroke-linejoin="round"/>')

    # 真实底部（分段模块给出的最低点）
    for rep in report.reps:
        if not np.isfinite(rep.bottom_time):
            continue
        idx = int(np.argmin(np.abs(times - rep.bottom_time)))
        if idx >= values.size or not np.isfinite(values[idx]):
            continue
        color = GRADE_COLOR.get(rep.grade, GRADE_COLOR["na"])
        parts.append(f'<circle cx="{sx(rep.bottom_time):.1f}" cy="{sy(float(values[idx])):.1f}" '
                     f'r="3.6" fill="#ffffff" stroke="{color}" stroke-width="2"/>')

    # 被驳回的伪翻转
    rejected = getattr(info["counted"], "rejected", []) or []
    for ev in rejected:
        x = sx(float(ev.time_s))
        parts.append(f'<line x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" '
                     f'y2="{pad_t + plot_h}" stroke="{REJECT}" stroke-width="1.4" '
                     f'stroke-dasharray="3 3" opacity="0.9"/>')
        parts.append(f'<text x="{x:.1f}" y="{pad_t + 12}" text-anchor="middle" '
                     f'font-size="13" fill="{REJECT}">✕</text>')

    # 交互游标
    parts.append(f'<line id="{chart_id}_cur" x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" '
                 f'y2="{pad_t + plot_h}" stroke="{INK}" stroke-width="1" opacity="0"/>')
    parts.append(f'<circle id="{chart_id}_dot" r="4" fill="{INK}" opacity="0"/>')
    parts.append(f'<rect id="{chart_id}_hit" x="{pad_l}" y="{pad_t}" width="{plot_w}" '
                 f'height="{plot_h}" fill="transparent" style="cursor:crosshair"/>')
    parts.append("</svg>")
    return "".join(parts)


def score_bars_chart(report, width: int = 1080) -> str:
    """逐次评分横条：每条一次动作，长度按分数，颜色按等级，驳回打叉。"""
    reps = [r for r in report.reps]
    if not reps:
        return '<div class="empty">无分段</div>'
    row_h, gap, label_w = 26, 6, 118
    height = len(reps) * (row_h + gap) + 20
    bar_max = width - label_w - 90
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="逐次评分">']
    for i, rep in enumerate(reps):
        y = 10 + i * (row_h + gap)
        parts.append(f'<text x="0" y="{y + row_h * 0.7:.0f}" font-size="12" '
                     f'fill="{DIM}">第 {rep.index} 次</text>')
        parts.append(f'<rect x="{label_w}" y="{y}" width="{bar_max}" height="{row_h}" '
                     f'rx="4" fill="#f1f3f6"/>')
        score = float(rep.score) if np.isfinite(rep.score) else float("nan")
        if np.isfinite(score):
            w = max(3.0, bar_max * max(0.0, min(100.0, score)) / 100.0)
            color = GRADE_COLOR.get(rep.grade, GRADE_COLOR["na"])
            parts.append(f'<rect x="{label_w}" y="{y}" width="{w:.1f}" height="{row_h}" '
                         f'rx="4" fill="{color}" opacity="0.9"/>')
            parts.append(f'<text x="{label_w + w + 8:.1f}" y="{y + row_h * 0.7:.0f}" '
                         f'font-size="12.5" font-weight="600" fill="{color}">{score:.1f}</text>')
            parts.append(f'<text x="{label_w + 10}" y="{y + row_h * 0.7:.0f}" font-size="11.5" '
                         f'fill="#ffffff">{GRADE_ZH.get(rep.grade, "")}</text>')
        else:
            parts.append(f'<text x="{label_w + 10}" y="{y + row_h * 0.7:.0f}" font-size="12" '
                         f'fill="{DIM}">不可计分（指标越界或不可测）</text>')
        if getattr(rep, "rejected", False):
            parts.append(f'<text x="{label_w - 12}" y="{y + row_h * 0.7:.0f}" '
                         f'text-anchor="end" font-size="13" fill="{REJECT}">✕</text>')
    parts.append("</svg>")
    return "".join(parts)


def donut_chart(counts: dict[str, int], size: int = 190) -> str:
    """等级构成环形图。"""
    total = sum(v for k, v in counts.items() if k in GRADE_ORDER and v)
    if not total:
        return '<div class="empty">无可计分的次</div>'
    r, stroke = 62, 22
    cx = cy = size / 2
    circ = 2 * 3.141592653589793 * r
    parts = [f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
             f'role="img" aria-label="等级构成">']
    offset = 0.0
    for key in GRADE_ORDER:
        value = counts.get(key, 0)
        if not value:
            continue
        frac = value / total
        dash = circ * frac
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
            f'stroke="{GRADE_COLOR[key]}" stroke-width="{stroke}" '
            f'stroke-dasharray="{dash:.2f} {circ - dash:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})" stroke-linecap="butt"/>')
        offset += dash
    parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="26" '
                 f'font-weight="700" fill="{INK}">{total}</text>')
    parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="11.5" '
                 f'fill="{DIM}">计分次数</text>')
    parts.append("</svg>")
    return "".join(parts)


def confidence_heatmap(landmarks: np.ndarray, vis_min: float, times: np.ndarray,
                       blocks: int = 84, cell: int = 11) -> str:
    """关键点置信度热力：行＝关键点，列＝时间块，颜色越深＝该时段可用帧越少。"""
    rows = len(HOTSPOT_JOINTS)
    frames = landmarks.shape[0]
    if frames == 0:
        return '<div class="empty">无关键点</div>'
    label_w = 42
    width = blocks * cell + label_w + 78
    height = rows * cell + 42
    vis = landmarks[..., 3]
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="关键点置信度热力">']
    parts.append(
        '<defs><linearGradient id="heatg" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#ce3f37"/>'
        '<stop offset="55%" stop-color="#f0a09a"/>'
        '<stop offset="100%" stop-color="#ffffff"/></linearGradient></defs>')
    edges = np.linspace(0, frames, blocks + 1).astype(int)
    for r, (label, idx) in enumerate(HOTSPOT_JOINTS):
        y = 18 + r * cell
        parts.append(f'<text x="{label_w - 6}" y="{y + cell * 0.74:.1f}" text-anchor="end" '
                     f'font-size="10.5" fill="{DIM}">{esc(label)}</text>')
        for c in range(blocks):
            a, b = edges[c], max(edges[c] + 1, edges[c + 1])
            col = vis[a:b, idx]
            share = float(np.mean(np.isfinite(col) & (col >= vis_min)))
            color = lerp_color(1.0 - share, (255, 255, 255), (206, 63, 55))
            x = label_w + c * cell
            parts.append(f'<rect x="{x}" y="{y}" width="{cell - 1}" '
                         f'height="{cell - 1}" fill="{color}"/>')
    t_first = float(times[0]) if times.size else 0.0
    t_last = float(times[-1]) if times.size else 0.0
    axis_y = 18 + rows * cell + 15
    parts.append(f'<text x="{label_w}" y="{axis_y}" font-size="10.5" '
                 f'fill="{DIM}">{t_first:.1f} s</text>')
    parts.append(f'<text x="{label_w + blocks * cell}" y="{axis_y}" text-anchor="end" '
                 f'font-size="10.5" fill="{DIM}">{t_last:.1f} s</text>')
    bar_x = label_w + blocks * cell + 16
    bar_w, bar_h = 44, 9
    bar_y = 18 + (rows * cell - bar_h) / 2.0
    parts.append(f'<rect x="{bar_x}" y="{bar_y:.1f}" width="{bar_w}" height="{bar_h}" '
                 f'rx="2" fill="url(#heatg)" stroke="{LINE}"/>')
    parts.append(f'<text x="{bar_x + bar_w / 2:.0f}" y="{bar_y - 5:.1f}" text-anchor="middle" '
                 f'font-size="10" fill="{DIM}">可用少</text>')
    parts.append(f'<text x="{bar_x + bar_w / 2:.0f}" y="{bar_y + bar_h + 13:.1f}" '
                 f'text-anchor="middle" font-size="10" fill="{DIM}">可用多</text>')
    parts.append("</svg>")
    return "".join(parts)


def nat_key(text: str) -> list:
    """自然序键：让 vid-2 排在 vid-10 前面。"""
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", text)]


def batch_bars(rows: list[dict], width: int = 1080, height: int = 260,
               field: str = "counted", score_field: str = "mean_score") -> str:
    """批量素材：每段一根计数条，其上叠一条均分折线；悬停显示素材名与数值。

    段数多时槽位变窄，标签自动退化为序号并稀疏显示，避免糊成一团。
    """
    if not rows:
        return '<div class="empty">无批量数据</div>'
    rows = sorted(rows, key=lambda r: nat_key(str(r.get("name", ""))))
    pad_l, pad_r, pad_t, pad_b = 46, 16, 24, 50
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    counts = [float(r.get(field) or 0) for r in rows]
    scores = [float(r[score_field]) if r.get(score_field) else float("nan") for r in rows]
    y_lo, y_hi, y_step = nice_axis(0.0, max(1.0, max(counts)))
    slot = plot_w / len(rows)
    bar_w = max(2.0, slot * 0.62)
    show_name = slot >= 36
    label_every = max(1, int(math.ceil(36.0 / slot)))
    # 同一批素材名往往共享长前缀（如 squats-vid-），只显示差异部分才分得清
    names = [os.path.splitext(str(r.get("name", "")))[0] for r in rows]
    prefix = os.path.commonprefix(names)
    if len(prefix) >= 4:
        names = [n[len(prefix):].lstrip("-_ ") or n for n in names]

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
             f'aria-label="批量素材计数">']
    v = y_lo
    while v <= y_hi + 1e-6:
        y = scale_of(v, y_lo, y_hi, pad_t + plot_h, pad_t)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" '
                     f'stroke="{LINE}"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                     f'font-size="10.5" fill="{DIM}">{v:.0f}</text>')
        v += y_step

    for i, (row, count) in enumerate(zip(rows, counts)):
        x = pad_l + i * slot + (slot - bar_w) / 2.0
        h = max(1.0, plot_h * (count - y_lo) / (y_hi - y_lo))
        y = pad_t + plot_h - h
        color = ACCENT if count > 0 else "#c8ccd2"
        title = f'{row.get("name", "")}：{count:.0f} 次'
        if np.isfinite(scores[i]):
            title += f'，均分 {scores[i]:.1f}'
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" '
                     f'rx="2" fill="{color}" opacity="0.85"'
                     f'><title>{esc(title)}</title></rect>')
        if i % label_every == 0:
            label = names[i][:12] if show_name else str(i + 1)
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{pad_t + plot_h + 14}" '
                         f'text-anchor="middle" font-size="9.5" fill="{DIM}">'
                         f'{esc(label)}</text>')

    line_pts = []
    for i, score in enumerate(scores):
        if not np.isfinite(score):
            continue
        x = pad_l + i * slot + slot / 2.0
        y = scale_of(score, 0, 100, pad_t + plot_h, pad_t)
        line_pts.append(f"{x:.1f},{y:.1f}")
    if len(line_pts) > 1:
        parts.append(f'<polyline points="{" ".join(line_pts)}" fill="none" stroke="#e37400" '
                     f'stroke-width="1.6" opacity="0.9"/>')
    for i, score in enumerate(scores):
        if not np.isfinite(score):
            continue
        x = pad_l + i * slot + slot / 2.0
        y = scale_of(score, 0, 100, pad_t + plot_h, pad_t)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.8" fill="#ffffff" '
                     f'stroke="#e37400" stroke-width="1.6"/>')
    parts.append(f'<text x="{pad_l}" y="{pad_t - 8}" font-size="10.5" fill="{DIM}">'
                 f'计数（次）</text>')
    parts.append(f'<text x="{pad_l + plot_w}" y="{pad_t - 8}" text-anchor="end" '
                 f'font-size="10.5" fill="#e37400">折线＝单段均分（0~100）</text>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------- 数据载入


def load_cache(cache_dir: str, name: str):
    path = os.path.join(cache_dir, f"{name}.npz")
    if not os.path.isfile(path):
        return None
    with np.load(path) as blob:
        return (blob["landmarks"].astype(np.float64),
                blob["times"].astype(np.float64),
                int(blob["width"]), int(blob["height"]))


def read_summary_rows(path: str) -> list[dict]:
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def analyse_clip(item: dict, plan: dict, out_dir: str) -> dict | None:
    cache_dir = os.path.join(ROOT, item["cache"]) if item.get("cache") else None
    name = item["name"]
    cached = load_cache(cache_dir, name) if cache_dir else None
    if cached is None:
        print(f"  跳过（无缓存）：{name}")
        return None
    landmarks, times, width, height = cached
    action_config = config_module.load_json(os.path.join(ROOT, item["config"]))
    info = stage6.analyse(landmarks, times, width, height, action_config,
                          None, bool(item.get("adaptive")))
    info["name"] = name
    info["adaptive"] = bool(item.get("adaptive"))
    info["action_config"] = action_config
    # 逐次表里的 rejected 列（计数器驳回的伪事件）
    reps_csv = os.path.join(out_dir, "clips", name,
                            f"{name}_reps{'_adaptive' if item.get('adaptive') else ''}.csv")
    rejected_times = set()
    for row in read_summary_rows(reps_csv):
        if str(row.get("rejected", "0")).strip() in ("1", "1.0"):
            try:
                rejected_times.add(round(float(row.get("bottom_s") or 0.0), 2))
            except ValueError:
                pass
    for rep in info["report"].reps:
        rep.rejected = round(float(rep.bottom_time), 2) in rejected_times
    return info


# ---------------------------------------------------------------- 页面拼装

CSS = """
:root{--line:#e3e6ea;--ink:#202124;--dim:#5f6368;--bg:#f7f8fa;--card:#fff;
      --accent:#1a73e8;--good:#0b8043;--fair:#1a73e8;--marginal:#e37400;--poor:#c5221f;}
*{box-sizing:border-box}
body{margin:0;padding:26px 30px 70px;background:var(--bg);color:var(--ink);
     font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto}
h1{font-size:23px;margin:0 0 6px;letter-spacing:.2px}
h2{font-size:16px;margin:0 0 4px}
h3{font-size:14px;margin:0 0 10px;color:var(--dim);font-weight:600}
.sub{color:var(--dim);font-size:12.5px}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;
        padding:18px 20px;margin-top:16px}
.grid{display:flex;gap:14px;flex-wrap:wrap}
.kpi{flex:1 1 168px;background:var(--card);border:1px solid var(--line);
     border-radius:12px;padding:14px 16px}
.kpi .k{color:var(--dim);font-size:12px}
.kpi .v{font-size:25px;font-weight:700;margin-top:3px;letter-spacing:.3px}
.kpi .n{color:var(--dim);font-size:11.5px;margin-top:3px}
.clipcard{flex:1 1 300px;background:#fff;border:1px solid var(--line);border-radius:12px;
          padding:14px 16px;border-left:4px solid var(--accent)}
.clipcard.self{border-left-color:#0b8043}
.clipcard .nm{font-size:13px;font-weight:600;word-break:break-all}
.clipcard .tags{margin:6px 0 8px}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:20px;
     background:#eef1f6;color:var(--dim);margin-right:5px}
.tag.self{background:#e7f4ec;color:#0b8043}
.big{font-size:29px;font-weight:700;line-height:1.1}
.big span{font-size:12.5px;font-weight:400;color:var(--dim);margin-left:4px}
.mini{display:flex;gap:14px;margin-top:7px;font-size:12px;color:var(--dim);flex-wrap:wrap}
.mini b{color:var(--ink);font-weight:600}
.chart{margin-top:6px}
.chart .cap{font-size:12.5px;color:var(--dim);margin:12px 0 4px;display:flex;
            justify-content:space-between;gap:12px;flex-wrap:wrap}
.hoverbox{position:relative}
.tip{position:absolute;pointer-events:none;background:#202124;color:#fff;
     font-size:11.5px;padding:3px 8px;border-radius:6px;opacity:0;transition:opacity .1s;
     white-space:nowrap;transform:translate(-50%,-140%);z-index:5}
.two{display:flex;gap:20px;flex-wrap:wrap;align-items:center}
.legend{display:flex;flex-direction:column;gap:6px;font-size:12.5px;color:var(--dim)}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:7px}
.legend b{color:var(--ink)}
.empty{color:var(--dim);font-size:12.5px;padding:14px 0}
.foot{color:var(--dim);font-size:12px;margin-top:18px;line-height:1.7}
.ruler{height:1px;background:var(--line);margin:16px 0}
"""

JS = """
const DATA = window.__CHARTDATA__ || {};
document.querySelectorAll('.hoverbox').forEach(box => {
  const id = box.dataset.chart;
  const d = DATA[id];
  if (!d) return;
  const svg = box.querySelector('svg');
  const cur = box.querySelector('.cursorline');
  const dot = box.querySelector('.cursordot');
  const tip = box.querySelector('.tip');
  const hit = box.querySelector('.hitarea');
  if (!svg || !hit) return;
  const rect = () => svg.getBoundingClientRect();
  const move = ev => {
    const r = rect();
    const px = (ev.clientX - r.left) / r.width * d.viewW;
    const py = (ev.clientY - r.top) / r.height * d.viewH;
    if (px < d.padL || px > d.padL + d.plotW) return;
    const frac = (px - d.padL) / d.plotW;
    let best = 0, bestd = 1e9;
    for (let i = 0; i < d.xs.length; i++) {
      const dd = Math.abs(d.xs[i] - frac);
      if (dd < bestd) { bestd = dd; best = i; }
    }
    const x = d.padL + d.xs[best] * d.plotW;
    const y = d.ys[best];
    if (cur) { cur.setAttribute('x1', x); cur.setAttribute('x2', x); cur.style.opacity = 1; }
    if (dot && y !== null) {
      dot.setAttribute('cx', x); dot.setAttribute('cy', y); dot.style.opacity = 1;
    }
    if (tip) {
      tip.style.opacity = 1;
      tip.style.left = (x / d.viewW * 100) + '%';
      tip.style.top = (y !== null ? y / d.viewH * 100 : 0.5) + '%';
      tip.textContent = d.times[best].toFixed(2) + ' s　' +
        (d.vals[best] === null ? '--' : d.vals[best].toFixed(1) + '°') +
        (d.state[best] ? '　' + d.state[best] : '');
    }
  };
  box.addEventListener('mousemove', move);
  box.addEventListener('mouseleave', () => {
    if (cur) cur.style.opacity = 0;
    if (dot) dot.style.opacity = 0;
    if (tip) tip.style.opacity = 0;
  });
});
"""


def chart_payload(info: dict, chart_id: str) -> dict:
    times = np.asarray(info["times"], dtype=np.float64)
    values = np.asarray(info["smoothed"], dtype=np.float64)
    report = info["report"]
    counter_config = info["counter_config"]
    pad_l, pad_r, pad_t, pad_b = 52, 14, 24, 34
    plot_w = 1080 - pad_l - pad_r
    plot_h = 300 - pad_t - pad_b
    finite = values[np.isfinite(values)]
    y_lo, y_hi, _step = nice_axis(float(np.nanmin(finite)), float(np.nanmax(finite)))
    t0, t1 = float(times[0]), float(times[-1])
    down_thr = float(counter_config.get("down_threshold", 110.0))
    up_thr = float(counter_config.get("up_threshold", 150.0))
    xs, ys, vals, state = [], [], [], []
    for t, v in zip(times, values):
        xs.append(round(scale_of(float(t), t0, t1, 0.0, 1.0), 5))
        if np.isfinite(v):
            ys.append(round(scale_of(float(v), y_lo, y_hi, pad_t + plot_h, pad_t), 1))
            vals.append(round(float(v), 1))
            state.append("下蹲位" if v < down_thr else ("站起位" if v > up_thr else "过渡"))
        else:
            ys.append(None)
            vals.append(None)
            state.append("姿态丢失")
    return {"viewW": 1080, "viewH": 300, "padL": pad_l, "plotW": plot_w,
            "xs": xs, "ys": ys, "vals": vals, "state": state,
            "times": [round(float(t), 3) for t in times]}


def build_clip_section(info: dict, index: int) -> str:
    name = info["name"]
    chart_id = f"chart{index}"
    report = info["report"]
    action_zh, source_zh = meta_of(name)
    summary = report.summary()
    frames = int(info["times"].size)
    duration = float(info["times"][-1]) if frames else 0.0
    fps = frames / duration if duration > 0 else 0.0
    counted = report.counter_count if report.counter_count is not None else summary["reps"]
    reject_n = sum(1 for r in report.reps if getattr(r, "rejected", False))
    grade_counts = report.summary()["grade_counts"]
    scores = [float(r.score) for r in report.reps if np.isfinite(r.score)]
    mean_score = float(np.mean(scores)) if scores else float("nan")
    kept_scores = [float(r.score) for r in report.reps
                   if np.isfinite(r.score) and not getattr(r, "rejected", False)]
    thresholds = info.get("thresholds")
    thr_txt = (f"{thresholds.down_threshold:.0f}° / {thresholds.up_threshold:.0f}°"
               if thresholds is not None
               else f"{info['counter_config'].get('down_threshold', 0):.0f}° / "
                    f"{info['counter_config'].get('up_threshold', 0):.0f}°")
    mode_txt = "自适应" if thresholds is not None else "固定"
    primary = ACTION_ZH.get(str(info["action_config"].get("exercise", "")), "")
    primary_label = {"knee": "膝角", "elbow": "肘角"}.get(info["primary_angle"], info["primary_angle"])
    vis = np.asarray(info["landmarks"])[..., 3]
    bad_share = float(np.mean(~(vis >= info["vis_min"]))) * 100.0

    payload = chart_payload(info, chart_id)
    chart_svg = angle_chart(info, chart_id, name)
    # 给 SVG 里的游标元素加上便于 JS 定位的类名
    chart_svg = (chart_svg
                 .replace(f'id="{chart_id}_cur"', f'id="{chart_id}_cur" class="cursorline"')
                 .replace(f'id="{chart_id}_dot"', f'id="{chart_id}_dot" class="cursordot"')
                 .replace(f'id="{chart_id}_hit"', f'id="{chart_id}_hit" class="hitarea"'))

    bars = score_bars_chart(report)
    donut = donut_chart(grade_counts)
    legend_rows = "".join(
        f'<div><i style="background:{GRADE_COLOR[k]}"></i>{GRADE_ZH[k]} '
        f'<b>{grade_counts.get(k, 0)}</b> 次</div>'
        for k in GRADE_ORDER)
    heat = confidence_heatmap(np.asarray(info["landmarks"]), info["vis_min"],
                              np.asarray(info["times"], dtype=np.float64))

    return f"""
<section id="clip{index}">
  <h2>{esc(name)}</h2>
  <div class="sub">{esc(primary)} · {esc(action_zh)} · {esc(source_zh)} ·
    主测 {esc(primary_label)} · {mode_txt}阈值 {esc(thr_txt)} · 计数口径 {esc(info['counter_config'].get('count_on','bottom'))}</div>
  <div class="grid" style="margin:14px 0 4px">
    <div class="kpi"><div class="k">检测到次数</div><div class="v">{counted}</div>
      <div class="n">分段 {summary['reps']} · 计分 {summary['valid']} · 伪翻转驳回 {reject_n}</div></div>
    <div class="kpi"><div class="k">单次均分</div><div class="v">{'' if not np.isfinite(mean_score) else f'{mean_score:.1f}'}</div>
      <div class="n">{f"剔除驳回后 {np.mean(kept_scores):.1f}" if reject_n and kept_scores else f"区间 {min(scores):.1f}~{max(scores):.1f}"}</div></div>
    <div class="kpi"><div class="k">关键点可用率</div><div class="v">{100 - bad_share:.1f}%</div>
      <div class="n">{frames} 帧 / {duration:.2f} s / {fps:.1f} fps</div></div>
  </div>

  <div class="chart">
    <div class="cap"><span>主测角随时间变化（虚线为阈值，色带为分段按等级着色，圆点为真实底部，✕ 为被驳回的伪翻转）</span>
      <span>鼠标悬停读数</span></div>
    <div class="hoverbox" data-chart="{chart_id}">
      {chart_svg}
      <div class="tip"></div>
    </div>
  </div>

  <div class="ruler"></div>
  <div class="two">
    <div style="flex:1 1 560px">
      <h3>逐次评分</h3>
      {bars}
    </div>
    <div style="flex:0 0 auto">
      <h3>等级构成</h3>
      <div class="two" style="gap:14px">{donut}
        <div class="legend">{legend_rows}</div></div>
    </div>
  </div>

  <div class="ruler"></div>
  <h3>关键点置信度热力（行＝关键点，列＝时间；颜色越深＝该时段可用帧越少）</h3>
  {heat}
</section>
"""


def build_batch_section(name: str, rows: list[dict]) -> str:
    if not rows:
        return ""
    counts = [float(r.get("counted") or 0) for r in rows]
    scores = [float(r["mean_score"]) for r in rows if r.get("mean_score")]
    zero = sum(1 for c in counts if c == 0)
    total = int(sum(counts))
    mean_score = float(np.mean(scores)) if scores else float("nan")
    action_zh = ACTION_ZH.get(name, name)
    return f"""
<section id="batch-{esc(name)}">
  <h2>批量素材 · {esc(action_zh)}（<code>{esc(name)}</code>）</h2>
  <div class="sub">{len(rows)} 段素材，合计计数 {total} 次，零计数 {zero} 段，
    单段均分中位 {np.median(scores) if scores else float('nan'):.1f}</div>
  <div class="chart">
    <div class="cap"><span>逐段计数（柱）与单段均分（折线）</span><span>横轴为素材名</span></div>
    {batch_bars(rows)}
  </div>
</section>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="可视化报告")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    with open(args.manifest, encoding="utf-8") as fh:
        plan = json.load(fh)
    out_dir = os.path.join(ROOT, plan["out_dir"])
    out_path = args.out or os.path.join(out_dir, "visual_report.html")
    title = args.title or "健身动作识别 · 可视化分析报告"

    print("逐段分析：")
    clips = []
    for item in plan.get("clips", []):
        info = analyse_clip(item, plan, out_dir)
        if info is not None:
            clips.append(info)
            print(f"  {item['name']}：计数 {info['report'].counter_count}，"
                  f"分段 {info['report'].summary()['reps']}")

    clip_sections = "".join(build_clip_section(info, i) for i, info in enumerate(clips))

    batch_sections = ""
    for item in plan.get("batches", []):
        rows = read_summary_rows(os.path.join(out_dir, "batches", item["name"],
                                              f"{item['name']}_quality_summary.csv"))
        batch_sections += build_batch_section(item["name"], rows)

    # 概览卡
    cards = []
    total_counted = 0
    all_scores = []
    for info in clips:
        report = info["report"]
        counted = report.counter_count or 0
        total_counted += counted
        scores = [float(r.score) for r in report.reps if np.isfinite(r.score)]
        all_scores.extend(scores)
        action_zh, source_zh = meta_of(info["name"])
        cls = "self" if "self" in info["name"] else ""
        frames = int(info["times"].size)
        dur = float(info["times"][-1]) if frames else 0.0
        cards.append(f"""
      <div class="clipcard {cls}">
        <div class="nm">{esc(info['name'])}</div>
        <div class="tags"><span class="tag {cls}">{esc(action_zh)}</span>
          <span class="tag">{esc(source_zh)}</span>
          <span class="tag">{'自适应阈值' if info.get('adaptive') else '固定阈值'}</span></div>
        <div class="big">{counted}<span>次</span></div>
        <div class="mini"><span>均分 <b>{np.mean(scores):.1f}</b></span>
          <span>关键点可用 <b>{100 - float(np.mean(~(np.asarray(info['landmarks'])[...,3] >= info['vis_min'])))*100:.1f}%</b></span>
          <span><b>{dur:.2f}</b> s</span>
          <span><b>{frames / dur if dur else 0:.0f}</b> fps</span></div>
      </div>""")

    payload = {f"chart{i}": chart_payload(info, f"chart{i}") for i, info in enumerate(clips)}
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style></head><body><div class="wrap">
<h1>{esc(title)}</h1>
<div class="sub">素材 {len(clips)} 段 · 合计 {total_counted} 次 · 单次平均 {np.mean(all_scores) if all_scores else 0:.1f} 分 ·
  图形全部内联 SVG，无外网依赖，可离线打开</div>

<section>
  <h2>素材概览</h2>
  <div class="grid" style="margin-top:12px">{"".join(cards)}</div>
</section>

{clip_sections}
{batch_sections}

<div class="foot">
  <b>读图提示</b>：① 角度曲线的纵轴是主测角，虚线为进入/退出阈值，色带底纹为一次动作区间、颜色即该次等级；
  ② 圆点是分段模块给出的<b>真实底部</b>，与计数器「首次越阈」的计次时刻不是同一事件；
  ③ 被驳回的伪翻转（低位停留时长不足）在图上标 ✕；
  ④ 置信度热力里颜色越深表示该时段关键点可用帧越少，抓杠、遮挡、出画都会在此留下暗带。<br>
  数据来自 <code>configs/report_manifest.json</code> 所列素材，逐段分析复用 <code>tools/verify_stage6.py</code> 的
  <code>analyse()</code>，本页不重写链路。
</div>
</div>
<script>window.__CHARTDATA__ = {json.dumps(payload, ensure_ascii=False)};</script>
<script>{JS}</script>
</body></html>
"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    size_kb = os.path.getsize(out_path) / 1024.0
    print(f"\n输出：{out_path}（{size_kb:.0f} KB）")
    print(f"含曲线 {len(clips)} 张、批量区块 {sum(1 for _ in plan.get('batches', []))} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
