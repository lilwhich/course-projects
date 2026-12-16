# -*- coding: utf-8 -*-
"""把 docs/figures 下的图汇总成一页可滚动的图册，供打印或答辩时逐张讲。

用法：
    .venv\\Scripts\\python.exe tools\\make_figure_book.py
产物：
    docs/figures/图册.html
"""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG_DIR = os.path.join(ROOT, "docs", "figures")

SECTIONS = [
    ("一、判定逻辑：三个动作各自怎么数、怎么评", [
        ("fig1_overview.png", "三个动作的计数判据一览",
         "主测角、进入/退出阈值、最短停留、计次节流、评分权重。数字全部取自 configs/*.json。"),
        ("fig2_squat.png", "深蹲：膝角曲线、双阈值与逐次分段",
         "灰底为「动作中」区间，红点是计数的次，灰圈是切出分段但未计次的次。"),
        ("fig3_pushup.png", "俯卧撑：肘角曲线、双阈值与逐次分段",
         "肘角进入 110°、退出 140°，同样按双阈值迟滞计数。"),
        ("fig4_pullup.png", "引体向上：肘角曲线与自适应阈值",
         "回位达不到固定阈值时，固定口径会漏计；自适应阈值按序列自身定标。"),
        ("fig5_statemachine.png", "双阈值状态机与两道停留闸门",
         "状态转移无条件执行，两道闸门只拦「事件」不改「状态」——改状态会拖动分段与评分。"),
        ("fig6_scoring.png", "指标打分曲线与锚点",
         "每项指标按锚点线性折算 0~100 分，再按权重加权；越界判不可测并置空，不置零。"),
        ("fig7_accuracy.png", "三个动作的计数精度对照",
         "人工点数 vs 固定阈值 vs 自适应阈值，标注 MAE。"),
    ]),
    ("二、原理与实现：一帧画面怎么变成一个计数", [
        ("fig8_landmarks.png", "一帧原图上的 33 个关键点",
         "每帧输出 33 组 (x, y, z, visibility)；本项目只用其中 14 个，红圈标出。"),
        ("fig9_angle.png", "三点定一角：向量内积 → arccos",
         "几何定义加三个动作各一帧真实画面，角度值当场算出。"),
        ("fig10_normalized.png", "归一化坐标不能直接算角度",
         "x、y 分别按宽、高归一化，直接代入夹角公式会随宽高比产生系统偏差。"),
        ("fig11_pipeline.png", "六段链路：一帧画面到一个计数",
         "读帧 → 姿态推理 → 还原像素定角 → 两层平滑 → 双阈值与闸门 → 分段评分。"),
        ("fig12_phases.png", "深蹲与引体：一次动作的四个相位",
         "起始、下行、底部、回升，逐帧的主测角与状态机状态。两段均为自采素材。"),
        ("fig13_adaptive.png", "自适应阈值：浅蹲段固定 0 次、自适应 5 次",
         "最低膝角 110.3°，与固定阈值 110° 只差 0.3°；阈值改从序列自身算，计数恢复。"),
        ("fig14_pushup_phases.png", "俯卧撑：侧面机位的一次完整动作",
         "肘角与躯干直线度（肩-髋-踝，理想 180°）；侧面是肘角唯一可测的机位。"),
        ("fig15_self_counts.png", "自采三段：算法计数与人工点数逐段核对",
         "灰带是第 1 段——起手已在途中，高位停留不足被闸门驳回；剔除后三段误差为 0。"),
    ]),
]


def main() -> None:
    blocks = []
    for title, items in SECTIONS:
        cards = []
        for name, caption, note in items:
            path = os.path.join(FIG_DIR, name)
            if not os.path.isfile(path):
                continue
            cards.append(
                f'<figure><figcaption><b>{caption}</b>'
                f'<span class="file">{name}</span></figcaption>'
                f'<img src="{name}" alt="{caption}">'
                f'<p class="note">{note}</p></figure>'
            )
        blocks.append(f'<h2>{title}</h2>\n' + "\n".join(cards))

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>健身动作识别 · 原理与判定图册</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 34px 40px 70px; background: #f7f9fc; color: #1c2b3a;
         font-family: "Microsoft YaHei", "PingFang SC", sans-serif; }}
  header {{ max-width: 1120px; margin: 0 auto 30px; }}
  h1 {{ font-size: 24px; margin: 0 0 8px; }}
  .sub {{ color: #5b6b7c; font-size: 13.5px; line-height: 1.9; }}
  .sub b {{ color: #14395e; }}
  h2 {{ max-width: 1120px; margin: 34px auto 16px; font-size: 17px; color: #14395e;
        border-left: 5px solid #2f6feb; padding-left: 12px; }}
  figure {{ max-width: 1120px; margin: 0 auto 26px; background: #fff; border: 1px solid #dde3e9;
            border-radius: 6px; padding: 14px 16px 16px; }}
  figcaption {{ font-size: 14px; color: #14395e; margin-bottom: 10px; }}
  .file {{ color: #97a4b2; font-size: 11.5px; font-weight: 400; margin-left: 8px;
           font-family: Consolas, monospace; }}
  img {{ width: 100%; display: block; border: 1px solid #eef2f6; border-radius: 3px; }}
  .note {{ margin: 10px 2px 0; font-size: 12.5px; color: #5b6b7c; line-height: 1.85; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    figure {{ border: none; page-break-inside: avoid; margin-bottom: 10mm; }}
    h2 {{ page-break-after: avoid; }}
  }}
</style></head><body>
<header>
  <h1>健身动作识别 · 原理与判定图册</h1>
  <div class="sub">
    深蹲 / 俯卧撑 / 引体向上　·　Python 3.12 + MediaPipe Pose 0.10.21 + OpenCV<br>
    全部图由程序从<b>真实素材</b>现场算出并绘制：角度曲线取自 src/analysis.py 的同一条分析链路，
    帧上标注取自该帧的原始关键点。图内数字与报告表格同源。
  </div>
</header>
{''.join(blocks)}
</body></html>"""

    path = os.path.join(FIG_DIR, "图册.html")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(html)
    total = sum(len(items) for _, items in SECTIONS)
    print(f"图册：{path}（{total} 张）")


if __name__ == "__main__":
    main()
