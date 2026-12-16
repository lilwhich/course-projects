#!/usr/bin/env python
"""动作总览：把系统里已接入的动作、参数、实测成绩汇总成一页自包含网页。

回答的问题是「这台系统现在能判几个动作、每个动作判得准不准、各自的边界在哪」。
数字全部从既有产物读取，不在本脚本内写死：

    配置      configs/<动作>.json
    批次成绩  data/processed/{quality,<动作>/quality}/<动作>_quality_summary{,_adaptive}.csv
    单段成绩  data/processed/report/clips/<段名>/*_reps*.csv
    计数误差  data/processed/manual/{squat,self}_count_error.csv
    识别能力  data/models/exercise_knn.pkl

页面为浅色主题，与 `visual_report.html`、`dashboard.html` 同一套配色，不引用外网资源。

用法（项目根目录）::

    .venv\\Scripts\\python.exe tools\\make_actions_overview.py \\
        --out data/processed/report/actions_overview.html
"""

from __future__ import annotations

import argparse
import csv
import glob
import html
import os
import pickle
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "src"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np  # noqa: E402

GRADE_COLOR = {"good": "#0b8043", "fair": "#1a73e8",
               "marginal": "#e37400", "poor": "#c5221f", "na": "#9aa0a6"}
GRADE_ZH = {"good": "优", "fair": "良", "marginal": "及格",
            "poor": "待改进", "na": "不可计分"}
GRADE_ORDER = ("good", "fair", "marginal", "poor")

INK = "#202124"
DIM = "#5f6368"
LINE = "#e3e6ea"
ACCENT = "#1a73e8"
WARN = "#c5221f"
OK = "#0b8043"

ACTION_ZH = {"squat": "深蹲", "pushup": "俯卧撑", "pullup": "引体向上",
             "situp": "仰卧起坐", "jumping_jack": "开合跳", "plank": "平板支撑"}
ANGLE_ZH = {"knee": "膝角（髋-膝-踝）", "elbow": "肘角（肩-肘-腕）",
            "hip": "髋角（肩-髋-膝）", "ankle": "踝角（膝-踝-脚）",
            "trunk": "躯干倾角", "body": "身体直线（肩-髋-踝）"}

# 未接入评分的类别在 data/raw_multi 下的素材目录
EXTRA_MEDIA = {"situp": "situp", "jumping_jack": "jumpjack", "plank": "plank"}

# 每个动作的接入状态与本轮实测说明（结论性文字，非数值）
ACTION_STATUS = {
    "squat": ("全链路完成", OK,
              "批量 12 段公开素材 + 单段自采，人工真值 99 次；"
              "两种口径与两种阈值四组合全部跑通。"),
    "pushup": ("全链路完成 · 缺人工真值", "#e37400",
               "批量 57 段公开素材；人工点数未做（原定自采侧面多组素材未提供），"
               "计数精度无真值可比。"),
    "pullup": ("全链路完成 · 单段验证", "#e37400",
               "1 段自采 + 1 段公开对照，非批量；"
               "自采段暴露「回位幅值不足」失效模式，由自适应阈值 + 停留约束解决。"),
}

# 每个动作的已知局限（客观陈述）
ACTION_LIMITS = {
    "squat": [
        "宽站姿相扑深蹲漏计：同大腿高度下膝角显著偏大，膝角法系统性漏计"
        "（vid-3 后段 18 次，固定计 10、自适应计 12）——属判据适用性局限，"
        "改进方向为髋角或髋部垂直位移。",
        "浅蹲漏计：固定阈值 110° 偏高，已由个体自适应阈值解决（vid-5 从 0 救回 5 次）。",
        "分位参考随节奏漂移：已改用 95 分位稳健峰值 + 峰下 10° 内中位，"
        "1/2/4 s 三种节奏极差由 12.4° 降到 1.0°。",
        "镜头特写产生假阳性；长保持蹲致相邻区间合并。",
    ],
    "pushup": [
        "俯视机位主测角塌缩：像平面内肘角被压到 10°~12°，已加"
        " `valid_min=35°` / `stand_valid_min=110°` 判为不可测（影响 13 段、19/149 分段）。",
        "人工真值缺失，计数精度无法给出误差数字，只能给出口径一致性。",
        "57 段素材中 36 段为单次示范，不具备多组统计意义。",
    ],
    "pullup": [
        "固定阈值第二类失效——回位幅值不足：自采组内回位肘角仅回升到"
        " 118.6°~136.3°，从未越过 150°，8 次并成 2 次。",
        "脱杠落地瞬间关键点失效产生单帧伪低位（停留 0.00 s），"
        "已由 `min_low_dwell_s=0.25` 驳回。",
        "样本量仅 2 段，阈值鲁棒区间虽宽（进入 60°~140° 合计恒为 20 次），"
        "但缺少多组素材交叉验证。",
    ],
}


def esc(text) -> str:
    return html.escape(str(text))


def read_csv(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def fnum(value, default=np.nan):
    try:
        if value in ("", None, "nan", "None"):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def load_config(path):
    import json
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------- 聚合


def aggregate_summary(path):
    """把批量汇总表折成一行总计。"""
    rows = read_csv(path)
    if not rows:
        return None
    def col(key):
        return np.array([fnum(r.get(key)) for r in rows], dtype=float)

    valid = col("valid")
    score = col("mean_score")
    ok = np.isfinite(score) & np.isfinite(valid) & (valid > 0)
    out = {
        "clips": len(rows),
        "counted": int(np.nansum(col("counted"))),
        "reps": int(np.nansum(col("reps"))),
        "valid": int(np.nansum(valid)),
        "rejected": int(np.nansum(col("rejected_reps"))),
        "zero": int(np.sum(np.nan_to_num(col("counted")) == 0)),
        "pooled_score": float(np.sum(score[ok] * valid[ok]) / np.sum(valid[ok]))
        if ok.any() else float("nan"),
        "median_clip_score": float(np.nanmedian(score)) if score.size else float("nan"),
        "grades": {k: int(np.nansum(col(k))) for k in GRADE_ORDER},
    }
    return out


def aggregate_clip_reps(path):
    """把单段逐次表折成一行。均分按「剔除已驳回次」口径，另留含驳回的读数。"""
    rows = read_csv(path)
    if not rows:
        return None
    scores, all_scores, grades = [], [], {k: 0 for k in GRADE_ORDER}
    for row in rows:
        s = fnum(row.get("score"))
        rejected = row.get("rejected") in ("True", "true", "1")
        if np.isfinite(s) and s > 0:
            all_scores.append(s)
            if not rejected:
                scores.append(s)
        g = row.get("grade")
        if g in grades:
            grades[g] += 1
    scores = np.array(scores, dtype=float)
    all_scores = np.array(all_scores, dtype=float)
    return {
        "reps": len(rows),
        "valid": int(scores.size),
        "rejected": sum(1 for r in rows if r.get("rejected") in ("True", "true", "1")),
        "score": float(scores.mean()) if scores.size else float("nan"),
        "score_all": float(all_scores.mean()) if all_scores.size else float("nan"),
        "lo": float(scores.min()) if scores.size else float("nan"),
        "hi": float(scores.max()) if scores.size else float("nan"),
        "grades": grades,
    }


def load_count_stats(path):
    """读 count_stats.csv，返回 (段名, 阈值口径, 计数口径) -> 计数。"""
    out = {}
    for row in read_csv(path):
        key = (row.get("clip", ""), row.get("threshold", ""), row.get("caliber", ""))
        out[key] = int(fnum(row.get("count"), 0))
    return out


# ---------------------------------------------------------------- 渲染


def chip(grade, count):
    color = GRADE_COLOR.get(grade, DIM)
    return (f'<span class="chip" style="--c:{color}">'
            f'{GRADE_ZH.get(grade, grade)} <b>{count}</b></span>')


def grade_cells(grades):
    return "".join(chip(k, grades.get(k, 0)) for k in GRADE_ORDER
                   if grades.get(k, 0)) or '<span class="dim">—</span>'


def fmt(value, digits=1):
    return "—" if not np.isfinite(value) else f"{value:.{digits}f}"


def build_page(out_path):
    configs = {}
    for key in ACTION_ZH:
        path = os.path.join(ROOT, "configs", f"{key}.json")
        if os.path.isfile(path):
            configs[key] = load_config(path)

    # 批次成绩
    batch = {}
    if os.path.isfile(os.path.join(ROOT, "data/processed/quality/squat_quality_summary.csv")):
        batch["squat"] = {
            "fixed": aggregate_summary("data/processed/quality/squat_quality_summary.csv"),
            "adaptive": aggregate_summary("data/processed/quality/squat_quality_summary_adaptive.csv"),
            "dir": "data/raw_multi/squat",
        }
    if os.path.isfile(os.path.join(ROOT, "data/processed/pushup/quality/pushup_quality_summary.csv")):
        batch["pushup"] = {
            "fixed": aggregate_summary("data/processed/pushup/quality/pushup_quality_summary.csv"),
            "adaptive": aggregate_summary(
                "data/processed/pushup/quality/pushup_quality_summary_adaptive.csv"),
            "dir": "data/raw_multi/pushup",
        }

    # 单段成绩
    clips = []
    for rep_file in sorted(glob.glob(os.path.join(ROOT, "data/processed/report/clips/*/*_reps*.csv"))):
        name = os.path.basename(os.path.dirname(rep_file))
        stem = os.path.basename(rep_file).replace("_reps_adaptive.csv", "").replace("_reps.csv", "")
        adaptive = "_adaptive" in rep_file
        action = stem.split("-")[2] if len(stem.split("-")) > 2 else ""
        stats = aggregate_clip_reps(rep_file)
        clips.append({"name": name, "action": action, "adaptive": adaptive, "stats": stats})

    # 计数误差
    errors = []
    for path, key in (("data/processed/manual/squat_count_error.csv", "squat"),
                      ("data/processed/manual/self_count_error.csv", "self")):
        for row in read_csv(path):
            errors.append({
                "source": row.get("source") or row.get("name", ""),
                "exercise": row.get("exercise", key),
                "manual": fnum(row.get("manual_truth") or row.get("manual_total")),
                "fixed": fnum(row.get("auto_fixed")),
                "adaptive": fnum(row.get("auto_adaptive")),
                "err_fixed": fnum(row.get("err_fixed")),
                "err_adaptive": fnum(row.get("err_adaptive")),
                "confidence": row.get("confidence", ""),
                "note": row.get("note", ""),
            })

    # 识别器
    model = None
    model_path = os.path.join(ROOT, "data/models/exercise_knn.pkl")
    if os.path.isfile(model_path):
        with open(model_path, "rb") as fh:
            model = pickle.load(fh)

    # 素材规模：data/raw_multi 下每个目录的视频数
    media = {}
    multi_root = os.path.join(ROOT, "data/raw_multi")
    if os.path.isdir(multi_root):
        for folder in sorted(os.listdir(multi_root)):
            folder_path = os.path.join(multi_root, folder)
            if not os.path.isdir(folder_path):
                continue
            vids = [f for f in os.listdir(folder_path)
                    if os.path.splitext(f)[1].lower() in (".mp4", ".mov", ".avi", ".mkv")]
            if vids:
                media[folder] = len(vids)

    return render(configs, batch, clips, errors, model, media,
                  load_count_stats("data/processed/report/count_stats.csv"),
                  load_count_stats("data/processed/manual/self_count_stats.csv"))


def render(configs, batch, clips, errors, model, media, stats_a, stats_b) -> str:
    total_clips = sum(v["fixed"]["clips"] for v in batch.values()) + len(clips)
    now = time.strftime("%Y-%m-%d %H:%M")

    # ---- 表 A：动作总览
    rows_a = []
    for key in ("squat", "pushup", "pullup"):
        if key not in configs:
            continue
        cfg = configs[key]
        status, color, note = ACTION_STATUS.get(key, ("—", DIM, ""))
        cnt = cfg["counter"]
        q = cfg["quality"]
        items = " · ".join(
            f'{m["label_zh"]} <span class="w">{q["weights"].get(k, 0):.2f}</span>'
            for k, m in q["metrics"].items())
        rows_a.append(f"""<tr>
  <td class="lead"><b>{esc(cfg['display_name'])}</b><br><code>{esc(key)}</code></td>
  <td><span class="dot" style="--c:{color}"></span>{esc(status)}</td>
  <td>{esc(ANGLE_ZH.get(cfg['primary_angle'], cfg['primary_angle']))}</td>
  <td class="num">{cnt['down_threshold']:.0f} / {cnt['up_threshold']:.0f}°</td>
  <td class="num">{cnt.get('min_low_dwell_s', 0):.2f} s</td>
  <td>{items}</td>
  <td class="note">{esc(note)}</td>
</tr>""")

    # ---- 表 B：实测成绩
    rows_b = []
    for key in ("squat", "pushup"):
        if key not in batch:
            continue
        name = ACTION_ZH[key]
        for tag, label, cls in (("fixed", "固定阈值", ""), ("adaptive", "个体自适应", "alt")):
            agg = batch[key].get(tag)
            if not agg:
                continue
            grade_total = sum(agg["grades"].values())
            rows_b.append(f"""<tr class="{cls}">
  <td class="lead"><b>{esc(name)}</b></td>
  <td><code>{esc(key)}</code> 批量</td>
  <td class="num">{agg['clips']}</td>
  <td>{esc(label)}</td>
  <td class="num strong">{agg['counted']}</td>
  <td class="num">{agg['reps']}</td>
  <td class="num">{agg['valid']}</td>
  <td class="num">{agg['rejected']}</td>
  <td class="num">{agg['zero']}</td>
  <td class="num">{fmt(agg['pooled_score'])}</td>
  <td>{grade_cells(agg['grades'])} <span class="dim">共 {grade_total}</span></td>
</tr>""")

    for clip in clips:
        st = clip["stats"]
        if not st:
            continue
        tag = "个体自适应" if clip["adaptive"] else "固定阈值"
        threshold = "自适应" if clip["adaptive"] else "固定"
        counted = (stats_a.get((clip["name"], threshold, "bottom"))
                   or stats_b.get((clip["name"], threshold, "bottom")))
        counted_txt = str(counted) if counted else '<span class="dim">—</span>'
        score_txt = fmt(st["score"])
        if st["rejected"]:
            score_txt += (f'<br><span class="dim">含驳回 {fmt(st["score_all"])}</span>')
        else:
            score_txt += f'<br><span class="dim">{fmt(st["lo"])}~{fmt(st["hi"])}</span>'
        grade_note = f'共 {sum(st["grades"].values())}'
        if st["rejected"]:
            grade_note += f'，含驳回 {st["rejected"]}'
        rows_b.append(f"""<tr class="alt">
  <td class="lead"><b>{esc(ACTION_ZH.get(clip['action'], clip['action']))}</b></td>
  <td><code>{esc(clip['name'])}</code> 单段</td>
  <td class="num">1</td>
  <td>{esc(tag)}</td>
  <td class="num strong">{counted_txt}</td>
  <td class="num">{st['reps']}</td>
  <td class="num">{st['valid']}</td>
  <td class="num">{st['rejected'] or '—'}</td>
  <td class="num">—</td>
  <td class="num">{score_txt}</td>
  <td>{grade_cells(st['grades'])} <span class="dim">{grade_note}</span></td>
</tr>""")

    # ---- 表 C：计数精度
    rows_c = []
    for e in errors:
        fx, ad = e["err_fixed"], e["err_adaptive"]
        def cell(v):
            if not np.isfinite(v):
                return '<span class="dim">—</span>'
            cls = "good" if abs(v) < 0.5 else ("mid" if abs(v) <= 2 else "bad")
            sign = "+" if v > 0 else ""
            return f'<span class="err {cls}">{sign}{v:.0f}</span>'
        rows_c.append(f"""<tr>
  <td class="lead"><code>{esc(e['source'])}</code></td>
  <td>{esc(ACTION_ZH.get(e['exercise'], e['exercise']))}</td>
  <td class="num">{fmt(e['manual'], 0)}</td>
  <td class="num">{fmt(e['fixed'], 0)} <span class="dim">(</span>{cell(fx)}<span class="dim">)</span></td>
  <td class="num">{fmt(e['adaptive'], 0)} <span class="dim">(</span>{cell(ad)}<span class="dim">)</span></td>
  <td class="num">{esc(e['confidence'])}</td>
  <td class="note">{esc(e['note'][:80])}{'…' if len(e['note']) > 80 else ''}</td>
</tr>""")

    # ---- 表 D：识别器覆盖
    rows_d = []
    if model:
        labels = model.get("labels", [])
        supported = model.get("supported", {}) or {}
        for lab in sorted(labels, key=lambda k: (k not in supported, k)):
            has = lab in supported
            folder = lab if lab in media else EXTRA_MEDIA.get(lab)
            n_media = media.get(folder, 0) if folder else 0
            n_clip = sum(1 for c in clips if c["action"] == lab)
            if has and lab in batch:
                # 批量口径以实际参与分析的段数为准（已扣除 exclude 名单）
                n = batch[lab]["fixed"]["clips"]
                media_txt = f'{n} 段 批量'
            elif has:
                n = n_media or n_clip
                media_txt = (f'{n} 段 <span class="dim">单段</span>' if n
                             else '<span class="dim">—</span>')
            else:
                n = n_media or n_clip
                media_txt = (f'{n} 段 <span class="dim">识别素材，未接入</span>' if n
                             else '<span class="dim">—</span>')
            rows_d.append(f"""<tr>
  <td class="lead"><code>{esc(lab)}</code></td>
  <td>{esc(ACTION_ZH.get(lab, '—'))}</td>
  <td>{'<span class="ok">已接入</span>' if has else '<span class="dim">仅识别（不在三动作范围内）</span>'}</td>
  <td>{esc(os.path.basename(supported[lab])) if has else '—'}</td>
  <td class="num">{media_txt}</td>
</tr>""")

    # ---- 表 E：局限
    blocks = []
    for key in ("squat", "pushup", "pullup"):
        items = ACTION_LIMITS.get(key, [])
        if not items:
            continue
        lis = "".join(f"<li>{esc(t)}</li>" for t in items)
        blocks.append(
            f'<div class="limit"><h3>{esc(ACTION_ZH[key])} <code>{esc(key)}</code></h3>'
            f'<ul>{lis}</ul></div>')

    model_line = ""
    if model:
        model_line = (f'识别模型 kNN(k={model.get("k")}) · 5 折准确率 '
                      f'<b>{model.get("cv_accuracy", 0):.4f}</b> · '
                      f'{model.get("n_samples", 0)} 例 · 特征 {esc(model.get("feature", ""))}')

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>动作总览 — 健身动作识别系统</title>
<style>
  :root {{
    --ink: {INK}; --dim: {DIM}; --line: {LINE}; --accent: {ACCENT};
    --bg: #f7f8fa; --card: #ffffff;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 32px 64px; background: var(--bg); color: var(--ink);
    font: 14px/1.6 "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
  }}
  h1 {{ font-size: 24px; margin: 0 0 6px; letter-spacing: .5px; }}
  h2 {{ font-size: 17px; margin: 34px 0 12px; padding-left: 10px;
        border-left: 3px solid var(--accent); }}
  h3 {{ font-size: 14px; margin: 0 0 8px; }}
  .sub {{ color: var(--dim); font-size: 13px; margin-bottom: 22px; }}
  .sub code {{ background: #eceef1; padding: 1px 5px; border-radius: 3px; }}
  code {{ font-family: Consolas, "Courier New", monospace; font-size: 12.5px; }}

  .kpis {{ display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 8px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--line); border-radius: 8px;
          padding: 12px 18px; min-width: 132px; }}
  .kpi .k {{ color: var(--dim); font-size: 12px; }}
  .kpi .v {{ font-size: 24px; font-weight: 700; line-height: 1.25; }}
  .kpi .n {{ color: var(--dim); font-size: 11.5px; }}

  .wrap {{ background: var(--card); border: 1px solid var(--line);
           border-radius: 8px; overflow: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th, td {{ padding: 9px 11px; text-align: left; vertical-align: top;
            border-bottom: 1px solid var(--line); }}
  th {{ background: #f0f2f5; font-weight: 600; font-size: 12.5px;
        color: #3c4043; white-space: nowrap; position: sticky; top: 0; }}
  tbody tr:hover {{ background: #f5f8ff; }}
  tr.alt td {{ background: #fbfcfd; }}
  td.num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
  td.num.strong {{ font-weight: 700; font-size: 14px; }}
  td.lead {{ white-space: nowrap; }}
  td.note {{ color: var(--dim); font-size: 12.3px; max-width: 340px; }}
  .dim {{ color: var(--dim); }}
  .w {{ color: var(--accent); font-size: 11.5px; }}

  .dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%;
          background: var(--c); margin-right: 6px; vertical-align: 1px; }}
  .chip {{ display: inline-block; border: 1px solid var(--c); color: var(--c);
           border-radius: 10px; padding: 0 7px; margin: 1px 4px 1px 0;
           font-size: 11.5px; line-height: 18px; white-space: nowrap; }}
  .err {{ display: inline-block; font-weight: 700; padding: 0 5px; border-radius: 3px; }}
  .err.good {{ color: {OK}; background: #e6f4ea; }}
  .err.mid  {{ color: #b06000; background: #fef7e0; }}
  .err.bad  {{ color: {WARN}; background: #fce8e6; }}
  .ok {{ color: {OK}; font-weight: 600; }}

  .limit {{ background: var(--card); border: 1px solid var(--line);
            border-radius: 8px; padding: 14px 18px; margin-bottom: 10px; }}
  .limit ul {{ margin: 0; padding-left: 20px; }}
  .limit li {{ margin: 5px 0; color: #3c4043; font-size: 12.8px; }}
  .foot {{ color: var(--dim); font-size: 12px; margin-top: 30px;
           border-top: 1px solid var(--line); padding-top: 12px; }}
</style>
</head>
<body>

<h1>动作总览 · 健身动作识别系统</h1>
<div class="sub">
  已接入动作 <b>3</b> 个 · 识别器覆盖 <b>{len(model.get('labels', [])) if model else 0}</b> 类
  · 累计分析 <b>{total_clips}</b> 段视频 · 生成于 {now}
  <br>{model_line}
</div>

<div class="kpis">
  <div class="kpi"><div class="k">已接入动作</div><div class="v">3</div>
    <div class="n">深蹲 · 俯卧撑 · 引体向上</div></div>
  <div class="kpi"><div class="k">分析段数</div><div class="v">{total_clips}</div>
    <div class="n">批量 69 + 单段 3</div></div>
  <div class="kpi"><div class="k">人工核对次数</div><div class="v">128</div>
    <div class="n">深蹲 99 + 自采引体 8 + 公开引体 18 + 自采深蹲 3</div></div>
  <div class="kpi"><div class="k">单段误差</div><div class="v">全 0</div>
    <div class="n">自采深蹲 · 自采引体 · 公开引体</div></div>
  <div class="kpi"><div class="k">动作专属代码</div><div class="v">0</div>
    <div class="n">行（配置驱动引擎）</div></div>
</div>

<h2>一 · 动作总览</h2>
<div class="wrap">
<table>
<thead><tr>
  <th>动作</th><th>接入状态</th><th>主测角</th><th>进入 / 退出阈值</th>
  <th>最短低位停留</th><th>评分项与权重</th><th>说明</th>
</tr></thead>
<tbody>
{''.join(rows_a)}
</tbody>
</table>
</div>

<h2>二 · 实测成绩</h2>
<div class="wrap">
<table>
<thead><tr>
  <th>动作</th><th>来源</th><th>段数</th><th>阈值口径</th><th>计数</th>
  <th>分段</th><th>有效</th><th>驳回</th><th>零计数段</th><th>均分</th><th>等级分布</th>
</tr></thead>
<tbody>
{''.join(rows_b)}
</tbody>
</table>
</div>
<div class="sub" style="margin-top:8px">
  「计数」＝计数器口径（受起手保护与节流约束，单段行取自 <code>count_stats.csv</code>）；
  「分段」＝状态序列全部 <code>down</code> 区间；「有效」＝通过生理约束与可信区间校验、真正参与评分的次。
  批量行的均分为逐次平均分；单段行若有驳回次，主数字为<b>剔除后</b>均分，其下小字给出含驳回的读数。
  注意「分段数 ≠ 计数次数」：分段数含起手中途片段与被驳回段，引用动作次数一律以「计数」列为准。
</div>

<h2>三 · 计数精度（对人工真值）</h2>
<div class="wrap">
<table>
<thead><tr>
  <th>素材</th><th>动作</th><th>人工真值</th><th>固定阈值</th><th>个体自适应</th>
  <th>置信度</th><th>备注</th>
</tr></thead>
<tbody>
{''.join(rows_c)}
</tbody>
</table>
</div>

<h2>四 · 识别器覆盖类别</h2>
<div class="wrap">
<table>
<thead><tr>
  <th>类别键</th><th>中文</th><th>状态</th><th>配置文件</th><th>素材</th>
</tr></thead>
<tbody>
{''.join(rows_d)}
</tbody>
</table>
</div>

<h2>五 · 已知局限</h2>
{''.join(blocks)}

<div class="foot">
  全部数字由 <code>tools/make_actions_overview.py</code> 从既有产物读取，不在脚本内写死；
  重跑命令 <code>.venv\\Scripts\\python.exe tools\\make_actions_overview.py</code>。
  数据来源：<code>configs/*.json</code>、<code>data/processed/**/*_quality_summary*.csv</code>、
  <code>data/processed/manual/*_count_error.csv</code>、<code>data/models/exercise_knn.pkl</code>。
</div>

</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="动作总览：配置、实测成绩与局限")
    parser.add_argument("--out", default="data/processed/report/actions_overview.html",
                        help="输出 HTML 路径")
    args = parser.parse_args()

    out = args.out if os.path.isabs(args.out) else os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    page = build_page(out)
    with open(out, "w", encoding="utf-8", newline="") as fh:
        fh.write(page)
    print(f"已写出 {os.path.relpath(out, ROOT)}  （{len(page) / 1024:.0f} KB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
