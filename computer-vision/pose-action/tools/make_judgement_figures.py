# -*- coding: utf-8 -*-
"""生成「三动作判定逻辑」图册，供答辩与老师查阅。

七张图，全部取自实测配置与真实素材：

  fig1  三动作判据一览（表格）
  fig2  深蹲：膝角曲线 + 双阈值 + 分段（自采段，固定阈值）
  fig3  俯卧撑：肘角曲线 + 双阈值 + 分段（pushup7.mp4）
  fig4  引体向上：肘角曲线 + 双阈值 + 分段（自采段，自适应阈值）
  fig5  双阈值状态机与两道停留闸门（流程）
  fig6  指标打分曲线与锚点（示意）
  fig7  三动作计数精度对照（柱状）

角度序列由 src/analysis.analyse() 现场算出，不是手画的示意值。

用法：
    .venv\\Scripts\\python.exe tools\\make_judgement_figures.py
产物：
    docs/figures/fig1_overview.png ... fig7_accuracy.png
    docs/figures/动作判定图册.html
"""
from __future__ import annotations

import os
import sys

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402
import numpy as np  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import analysis  # noqa: E402
import config as config_module  # noqa: E402

OUT_DIR = os.path.join(ROOT, "docs", "figures")

# 配色与界面同源，打印不失真
INK = "#1c2b3a"
MUTED = "#5b6b7c"
BLUE = "#2f6feb"
RED = "#c0392b"
GREEN = "#1e8449"
AMBER = "#b9770e"
GRID = "#dde3e9"
BAND = "#f2f6fb"


def setup_font() -> None:
    """Windows 自带中文字体，matplotlib 默认字体无中文字形会画成方块。"""
    win = os.environ.get("WINDIR", r"C:\Windows")
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf"):
        path = os.path.join(win, "Fonts", name)
        if os.path.isfile(path):
            font_manager.fontManager.addfont(path)
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 150
    plt.rcParams["savefig.dpi"] = 150
    plt.rcParams["axes.edgecolor"] = MUTED
    plt.rcParams["axes.labelcolor"] = INK
    plt.rcParams["text.color"] = INK
    plt.rcParams["xtick.color"] = MUTED
    plt.rcParams["ytick.color"] = MUTED


# ---------------------------------------------------------------- 图 1


def fig_overview() -> str:
    """三动作判据一览表。所有数字取自 configs/*.json。"""
    cols = ["动作", "主测角（三点）", "进入阈值", "退出阈值", "最短停留", "计次节流", "评分权重"]
    rows = [
        ["深蹲", "膝角 髋-膝-踝", "110°", "150°", "0.10 s", "0.50 s",
         "深度 0.40\n前倾 0.30 · 对称 0.30"],
        ["俯卧撑", "肘角 肩-肘-腕", "110°", "140°", "0.10 s", "0.50 s",
         "深度 0.35 · 直线 0.25\n对称 0.25 · 节奏 0.15"],
        ["引体向上", "肘角 肩-肘-腕", "110°", "150°", "0.25 s", "0.50 s",
         "幅度 0.35 · 直线 0.25\n对称 0.25 · 节奏 0.15"],
    ]

    fig, ax = plt.subplots(figsize=(11.2, 3.3))
    ax.axis("off")
    table = ax.table(cellText=rows, colLabels=cols, loc="center", cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 2.4)

    widths = [0.085, 0.155, 0.095, 0.095, 0.10, 0.095, 0.325]
    for (row, col), cell in table.get_celld().items():
        cell.set_edgecolor("#b9c2cc")
        cell.set_linewidth(0.8)
        cell.set_width(widths[col])
        if row == 0:
            cell.set_facecolor("#e8effa")
            cell.set_text_props(weight="bold", color="#14395e")
        elif col == 0:
            cell.set_facecolor("#f7f9fc")
            cell.set_text_props(weight="bold")
        else:
            cell.set_facecolor("#ffffff")

    ax.set_title("三个动作的计数判据（全部取自 configs/*.json，非估算）",
                 fontsize=13, weight="bold", pad=12)
    fig.text(0.5, 0.02,
             "进入阈值：角度低于此值判为「动作中」　·　退出阈值：角度高于此值判为「站直 / 撑直」\n"
             "两阈值之间为迟滞带，角度在其中抖动不计数　·　最短停留：穿越后须保持此时长才确认，用于拦掉脱手、起手等伪动作",
             ha="center", va="bottom", fontsize=8.8, color=MUTED, linespacing=1.7)

    path = os.path.join(OUT_DIR, "fig1_overview.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  fig1  {os.path.basename(path)}")
    return path


# ---------------------------------------------------------------- 图 2~4


def run_one(video: str, action: str, adaptive: bool) -> dict:
    pose_cfg = config_module.load_pose_config()["pose"]
    act_cfg = config_module.load_json(os.path.join(ROOT, "configs", f"{action}.json"))
    path = os.path.join(ROOT, video)
    info = analysis.run_video(path, pose_cfg, act_cfg, adaptive=adaptive)
    info["action"] = act_cfg
    print(f"    {action:<7} {os.path.basename(video):<32} "
          f"计数 {info['counted'].count}  分段 {info['report'].count}")
    return info


def fig_angle_series(info: dict, title: str, subtitle: str, out_name: str) -> str:
    """角度曲线 + 双阈值带 + down 区间底纹 + 底部标记。"""
    times = np.asarray(info["times"], dtype=float)
    angle = np.asarray(info["smoothed"], dtype=float)
    states = np.asarray(info["counted"].states)
    down = float(info["counter_config"]["down_threshold"])
    up = float(info["counter_config"]["up_threshold"])

    fig, ax = plt.subplots(figsize=(11.2, 4.4))

    # down 区间底纹
    in_run = False
    for i, s in enumerate(states):
        if s == 1 and not in_run:
            start, in_run = times[i], True
        elif s != 1 and in_run:
            ax.axvspan(start, times[i], color="#eef2f7", zorder=0)
            in_run = False
    if in_run:
        ax.axvspan(start, times[-1], color="#eef2f7", zorder=0)

    # 迟滞带
    ax.axhspan(down, up, color=BAND, alpha=0.9, zorder=0)
    ax.axhline(down, color=RED, ls="--", lw=1.4, zorder=2)
    ax.axhline(up, color=GREEN, ls="--", lw=1.4, zorder=2)
    ax.text(times[-1], down, f" 进入阈值 {down:.0f}°", color=RED,
            va="center", ha="left", fontsize=9.5, weight="bold")
    ax.text(times[-1], up, f" 退出阈值 {up:.0f}°", color=GREEN,
            va="center", ha="left", fontsize=9.5, weight="bold")

    ax.plot(times, angle, color=BLUE, lw=1.9, zorder=3)

    # 底部与编号：以计数器事件为准。
    # 分段数不等于计次数——起手即在途中、低位停留不足、节流被拦的段都会切出分段
    # 却不计次。判据用事件时刻落在该段 [起点, 底部] 区间内来配对。
    report = info["report"]
    events = [float(ev.time_s) for ev in info["counted"].events]
    used: set[int] = set()
    order = 0
    for rep in report.reps:
        y = angle[rep.bottom_frame]
        hit = None
        for k, t in enumerate(events):
            if k not in used and rep.start_time - 0.05 <= t <= rep.bottom_time + 0.05:
                hit = k
                break
        if hit is None:
            ax.plot(rep.bottom_time, y, "o", mfc="white", mec="#8c98a4", ms=6,
                    mew=1.4, zorder=4)
            ax.annotate("未计次", (rep.bottom_time, y), textcoords="offset points",
                        xytext=(0, -17), ha="center", fontsize=8.2, color="#8c98a4")
        else:
            used.add(hit)
            order += 1
            ax.plot(rep.bottom_time, y, "o", color=RED, ms=6, zorder=4)
            ax.annotate(f"{order}", (rep.bottom_time, y), textcoords="offset points",
                        xytext=(0, -16), ha="center", fontsize=9.5,
                        color=RED, weight="bold")

    ax.set_xlabel("时间（秒）", fontsize=10.5)
    ax.set_ylabel("关节角度（度）", fontsize=10.5)
    ax.set_title(f"{title}\n{subtitle}", fontsize=13, weight="bold", pad=12, linespacing=1.6)
    ax.grid(True, color=GRID, lw=0.8, zorder=1)
    # 左右各留一点边，首段的标号才不会被裁掉
    span = times[-1] - times[0]
    ax.set_xlim(times[0] - span * 0.02, times[-1] + span * 0.02)
    ax.set_ylim(min(np.nanmin(angle) - 12, down - 20), max(np.nanmax(angle) + 12, up + 12))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    dwell = float(info["counter_config"].get("min_low_dwell_s", 0.0))
    fig.text(0.5, -0.10,
             "灰底为判定为「动作中」的区间　·　红点为被计数的次，数字为第几次\n"
             f"灰圈为已切出分段但未计次的次（起手即在途中、低位停留不足 {dwell:.2f} s、或与上一次间隔过近被节流拦下）",
             ha="center", fontsize=8.8, color=MUTED, linespacing=1.7)
    fig.tight_layout()

    path = os.path.join(OUT_DIR, out_name)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  {out_name.replace('.png', '')}  {os.path.basename(path)}")
    return path


# ---------------------------------------------------------------- 图 5


def fig_state_machine() -> str:
    """双阈值状态机与两道闸门的流程。"""
    fig, ax = plt.subplots(figsize=(11.2, 6.0))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 58)
    ax.axis("off")

    def box(x, y, w, h, text, face="#eef3fb", edge=BLUE, size=9.5, weight="normal"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.9,rounding_size=2",
                                    facecolor=face, edgecolor=edge, lw=1.3, zorder=2))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
                fontsize=size, color=INK, weight=weight, zorder=3, linespacing=1.5)

    def arrow(x1, y1, x2, y2, text="", color=MUTED, ls="-", side="above"):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2),
                                     arrowstyle="-|>", mutation_scale=13,
                                     color=color, lw=1.3, linestyle=ls, zorder=1))
        if not text:
            return
        if side == "right":
            # 竖箭头：文字放右侧，避免压住箭杆与上下两个框
            ax.text(max(x1, x2) + 2.2, (y1 + y2) / 2, text, ha="left", va="center",
                    fontsize=8.8, color=color)
        else:
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 1.8, text, ha="center",
                    va="bottom", fontsize=8.8, color=color)

    ax.text(50, 54, "双阈值迟滞状态机与两道停留闸门", ha="center",
            fontsize=14, weight="bold")

    # 顶行
    box(2, 42, 20, 8, "角度序列\n（平滑后）")
    box(29, 42, 21, 8, "阈值判定\n< 110° 低位 / > 150° 高位")
    box(57, 42, 19, 8, "状态转移\nUP / DOWN 互转（无条件）")
    box(82, 42, 16, 8, "待确认\n候选事件")

    arrow(22, 46, 29, 46)
    arrow(50, 46, 57, 46)
    arrow(76, 46, 82, 46)

    # 闸门分支
    box(78, 26, 24, 9, "两道停留闸门\n事件侧 ≥0.10 s\n来源侧 ≥0.10 s", face="#fdf3e3", edge=AMBER, size=9)
    arrow(90, 42, 90, 35, "检查停留", side="right")

    box(46, 26, 26, 9, "确认一次\n计次时刻 = 穿越那一帧的角度", face="#eaf6ee", edge=GREEN, size=9)
    arrow(78, 30.5, 72, 30.5)

    box(78, 12, 24, 8, "驳回\n（脱手、起手、镜头抖）", face="#fdecea", edge=RED, size=9)
    arrow(90, 26, 90, 20, "未保持", color=RED, ls="--", side="right")

    # 下游
    box(2, 26, 22, 9, "动作分段\n站立顶点 → 底部 → 站立顶点\n（起点取 up 区间内角度最大处）", size=8.8)
    arrow(46, 30.5, 24, 30.5)
    box(2, 12, 22, 8, "评分\n四类指标加权，越界置空", size=9)
    arrow(13, 26, 13, 20)

    # 底部说明
    ax.text(50, 4.2,
            "关键设计：状态转移无条件执行，两道闸门只拦「事件」不改「状态」。\n"
            "状态序列一旦变动，分段与评分基线会整体漂移；阈值为 0 时与无约束版本逐位一致。",
            ha="center", fontsize=9, color=MUTED, linespacing=1.8)

    path = os.path.join(OUT_DIR, "fig5_statemachine.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig5  fig5_statemachine.png")
    return path


# ---------------------------------------------------------------- 图 6


def fig_scoring() -> str:
    """指标打分曲线：锚点决定满分与零分。"""
    fig, axes = plt.subplots(1, 3, figsize=(11.2, 3.5))

    panels = [
        ("下蹲深度（深蹲·主测）", np.linspace(40, 130, 200), 60, 110,
         "膝角最小处", "锚点 60° → 100 分\n110° → 0 分\n（越深越好）"),
        ("躯干前倾（深蹲·偏离类）", np.linspace(0, 100, 200), 40, 75,
         "前倾角（相对竖直）", "0~40° → 100 分\n75° 以上 → 0 分\n>90° 判不可测，置空"),
        ("左右对称（偏离类）", np.linspace(0, 60, 200), 5, 25,
         "左右角差", "≤5° → 100 分\n25° 以上 → 0 分\n>60° 判不可测，置空"),
    ]

    for ax, (title, x, best, worst, xlabel, note) in zip(axes, panels):
        # 第一项是「越小越好」，其余两项也是偏离量越小越好
        score = np.clip((worst - x) / (worst - best), 0, 1) * 100
        ax.plot(x, score, color=BLUE, lw=2.2)
        ax.axvline(best, color=GREEN, ls=":", lw=1.2)
        ax.axvline(worst, color=RED, ls=":", lw=1.2)
        ax.fill_between(x, 0, score, color=BAND, alpha=0.8)
        ax.set_title(title, fontsize=10.5, weight="bold", pad=8)
        ax.set_xlabel(xlabel, fontsize=9.5)
        ax.set_ylim(-6, 106)
        ax.grid(True, color=GRID, lw=0.7)
        ax.text(0.96, 0.42, note, transform=ax.transAxes, ha="right", va="top",
                fontsize=8.6, color=MUTED, linespacing=1.6,
                bbox=dict(boxstyle="round,pad=0.4", facecolor="white",
                          edgecolor=GRID, alpha=0.95))
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("该项得分", fontsize=9.5)

    fig.suptitle("评分方式：每项指标按锚点线性折算 0~100，再按权重加权", fontsize=13, weight="bold")
    fig.text(0.5, -0.16,
             "置信度阈值：85 分以上「优」、70 分以上「良」、55 分以上「及格」，以下「待改进」\n"
             "「无信息量不计分」：某项在各次上近似恒定（如侧面机位下的左右差）则剔除，权重在剩余项上重新归一化",
             ha="center", fontsize=8.8, color=MUTED, linespacing=1.7)
    fig.tight_layout()

    path = os.path.join(OUT_DIR, "fig6_scoring.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig6  fig6_scoring.png")
    return path


# ---------------------------------------------------------------- 图 7


def fig_accuracy() -> str:
    """三动作计数精度对照。数字来自既有验证与人工点数。"""
    groups = [
        "深蹲\n12 段 · 人工 99 次\nMAE 3.42 → 2.17",
        "俯卧撑\n14 段 · 人工 60 次\nMAE 0.36 → 0.29",
        "引体向上\n自采段 · 人工 8 次\nMAE 6.00 → 0.00",
    ]
    manual = [99, 60, 8]
    fixed = [62, 57, 2]
    adaptive = [81, 56, 8]

    x = np.arange(len(groups))
    w = 0.26

    fig, ax = plt.subplots(figsize=(11.2, 4.8))
    b1 = ax.bar(x - w, manual, w, label="人工点数（真值）", color="#95a5a6")
    b2 = ax.bar(x, fixed, w, label="固定阈值", color=RED)
    b3 = ax.bar(x + w, adaptive, w, label="自适应阈值", color=GREEN)

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.2, f"{h:.0f}",
                    ha="center", fontsize=10, weight="bold", color=INK)

    ax.set_xticks(x)
    ax.set_xticklabels(groups, fontsize=9.8, linespacing=1.6)
    ax.set_ylabel("计数（次）", fontsize=10.5)
    ax.set_ylim(0, 112)
    ax.set_title("三个动作的计数精度：人工真值 vs 两种阈值口径", fontsize=13, weight="bold", pad=12)
    ax.legend(loc="upper right", fontsize=9.5, framealpha=0.95)
    ax.grid(True, axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.text(0.5, -0.06,
             "MAE ＝ 每段计数绝对误差的平均（固定阈值 → 自适应阈值）　·　"
             "引体固定阈值只数出 2 次，因回位未达 150° 阈值",
             ha="center", fontsize=8.8, color=MUTED)
    fig.tight_layout()

    path = os.path.join(OUT_DIR, "fig7_accuracy.png")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("  fig7  fig7_accuracy.png")
    return path


# ---------------------------------------------------------------- 图册 HTML


def make_catalog(items: list[tuple[str, str]]) -> str:
    cards = []
    for title, name in items:
        cards.append(
            f'<figure><figcaption>{title}</figcaption>'
            f'<img src="{name}" alt="{title}"></figure>'
        )
    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>动作判定图册</title>
<style>
  body {{ margin: 0; padding: 28px 32px 60px; background: #fff; color: #1c2b3a;
         font-family: "Microsoft YaHei", "PingFang SC", sans-serif; }}
  h1 {{ font-size: 22px; margin: 0 0 6px; }}
  .sub {{ color: #5b6b7c; font-size: 13px; margin-bottom: 26px; }}
  figure {{ margin: 0 0 34px; }}
  figcaption {{ font-size: 13px; color: #14395e; font-weight: 600; margin-bottom: 8px;
                border-left: 4px solid #2f6feb; padding-left: 9px; }}
  img {{ width: 100%; max-width: 1080px; border: 1px solid #dde3e9; border-radius: 4px;
         display: block; }}
  @media print {{ body {{ padding: 0; }} figure {{ page-break-inside: avoid; }} }}
</style></head><body>
<h1>三动作判定逻辑 · 图册</h1>
<div class="sub">深蹲 / 俯卧撑 / 引体向上　·　全部数字取自 configs/*.json 与实测素材</div>
{''.join(cards)}
</body></html>"""
    path = os.path.join(OUT_DIR, "动作判定图册.html")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(html)
    return path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    setup_font()

    print("生成图 1 / 5 / 6 / 7（不依赖素材）")
    fig_overview()
    fig_state_machine()
    fig_scoring()
    fig_accuracy()

    print("生成图 2~4（跑真实素材取角度序列）")
    squat = run_one("lilwhich-MPFIT-squat-self-02.mp4", "squat", adaptive=False)
    fig_angle_series(
        squat,
        "深蹲：膝角与双阈值（固定阈值）",
        f"自采段 · 计数 {squat['counted'].count} 次 · 主测侧 {squat['side']} · "
        f"进入 110° / 退出 150°",
        "fig2_squat.png",
    )

    pushup = run_one("lilwhich-MPFIT-pushup-self-01.mp4", "pushup", adaptive=False)
    fig_angle_series(
        pushup,
        "俯卧撑：肘角与双阈值（固定阈值）",
        f"自采段 · 计数 {pushup['counted'].count} 次 · 主测侧 {pushup['side']} · "
        f"进入 110° / 退出 140°",
        "fig3_pushup.png",
    )

    pullup = run_one("lilwhich-MPFIT-pullup-self-01.mp4", "pullup", adaptive=True)
    fig_angle_series(
        pullup,
        "引体向上：肘角与自适应双阈值",
        f"自采段 · 计数 {pullup['counted'].count} 次（人工 8 次）· 主测侧 {pullup['side']} · "
        f"自适应阈值 {pullup['counter_config']['down_threshold']:.0f}° / "
        f"{pullup['counter_config']['up_threshold']:.0f}°",
        "fig4_pullup.png",
    )

    items = [
        ("图 1　三个动作的计数判据一览", "fig1_overview.png"),
        ("图 2　深蹲：膝角曲线、双阈值与逐次分段", "fig2_squat.png"),
        ("图 3　俯卧撑：肘角曲线、双阈值与逐次分段", "fig3_pushup.png"),
        ("图 4　引体向上：肘角曲线与自适应阈值", "fig4_pullup.png"),
        ("图 5　双阈值状态机与两道停留闸门", "fig5_statemachine.png"),
        ("图 6　指标打分曲线与锚点", "fig6_scoring.png"),
        ("图 7　三个动作的计数精度对照", "fig7_accuracy.png"),
    ]
    catalog = make_catalog(items)
    print(f"\n图册：{catalog}")
    print(f"共 7 张图，目录：{OUT_DIR}")


if __name__ == "__main__":
    main()
