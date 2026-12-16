"""批处理 HTML 看板：把多段的批量结果汇总成一张可排序、可筛选的网页。

自包含：样式与脚本全部内联，网格图以 base64 嵌入，不引用任何外网资源，
离线双击即可打开。

输入是 `tools/verify_stage6.py` 批量模式产出的 `*_quality_summary.csv`，
故换动作、换素材都不用改本脚本；列名从表头动态推导。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_dashboard.py \\
        --summary data/processed/quality/squat_quality_summary.csv \\
        --reps-dir data/processed/quality/squat_reps \\
        --grid data/processed/quality/squat_quality_grid.png \\
        --summary data/processed/pushup/quality/pushup_quality_summary.csv \\
        --reps-dir data/processed/pushup/quality/pushup_reps \\
        --grid data/processed/pushup/quality/pushup_quality_grid.png \\
        --out data/processed/dashboard.html
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 列的中文显示名；缺失的列回退为列名本身
COLUMN_LABELS = {
    "name": "素材", "exercise": "动作", "plane_ratio": "髋宽/躯干长",
    "reps": "分段", "valid": "有效", "flagged": "可疑", "counted": "计数",
    "mean_score": "单段均分", "worst_rep": "最差次序", "worst_score": "最差分",
    "good": "优", "fair": "良", "marginal": "及格", "poor": "待改进",
    "rejected_reps": "已驳回",
}
METRIC_ZH = {"depth": "深度", "trunk": "躯干", "symmetry": "对称",
             "bodyline": "直线度", "rhythm": "节奏"}


def label_of(key: str) -> str:
    if key in COLUMN_LABELS:
        return COLUMN_LABELS[key]
    if key.startswith("mean_"):
        return "均" + METRIC_ZH.get(key[5:], key[5:])
    if key.endswith("_scored"):
        return ("计分·" + METRIC_ZH.get(key[:-7], key[:-7]))
    return key


def read_summary(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    stem = os.path.basename(path)
    for row in rows:
        row["_source"] = stem
        if not row.get("exercise"):
            row["exercise"] = stem.split("_")[0]
    return rows


def count_rejected(reps_dir: str, clip: str) -> str:
    path = os.path.join(reps_dir, f"{clip}.csv")
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    return str(sum(1 for r in rows if str(r.get("rejected", "0")).strip() in ("1", "1.0")))


def to_float(value) -> float | None:
    try:
        text = str(value).strip()
        return float(text) if text else None
    except ValueError:
        return None


def embed_image(path: str) -> str:
    if not path or not os.path.isfile(path):
        return ""
    with open(path, "rb") as fh:
        data = base64.b64encode(fh.read()).decode("ascii")
    return f"data:image/png;base64,{data}"


def main() -> int:
    parser = argparse.ArgumentParser(description="批处理 HTML 看板")
    parser.add_argument("--summary", action="append", required=True)
    parser.add_argument("--reps-dir", action="append", default=[])
    parser.add_argument("--grid", action="append", default=[])
    parser.add_argument("--out", required=True)
    parser.add_argument("--title", default="健身动作分析汇总看板")
    args = parser.parse_args()

    rows: list[dict] = []
    for path in args.summary:
        if os.path.isfile(path):
            rows.extend(read_summary(path))
        else:
            print(f"跳过（不存在）：{path}")
    if not rows:
        print("无可用汇总表")
        return 1

    # 已驳回次数：按同名的 reps 目录就近匹配
    for row in rows:
        for reps_dir in args.reps_dir:
            value = count_rejected(reps_dir, row["name"].rsplit(".", 1)[0])
            if value != "":
                row["rejected_reps"] = value
                break

    preferred = ["name", "exercise", "counted", "reps", "valid", "flagged",
                 "rejected_reps", "mean_score", "good", "fair", "marginal", "poor",
                 "worst_rep", "worst_score", "plane_ratio"]
    keys = [k for k in preferred if any(k in r for r in rows)]
    rest = sorted({k for r in rows for k in r
                   if not k.startswith("_") and k not in keys})
    columns = keys + rest

    exercises = sorted({str(r.get("exercise", "")) for r in rows if r.get("exercise")})
    total_counted = sum(int(to_float(r.get("counted")) or 0) for r in rows)
    scores = [to_float(r.get("mean_score")) for r in rows]
    scores = [s for s in scores if s is not None]
    mean_score = sum(scores) / len(scores) if scores else 0.0

    head_cells = "".join(
        f'<th data-key="{html.escape(k)}" class="'
        f'{"num" if any(to_float(r.get(k)) is not None for r in rows) else "txt"}">'
        f'{html.escape(label_of(k))}</th>' for k in columns)

    body = []
    for row in rows:
        cells = []
        for key in columns:
            value = row.get(key, "")
            text = html.escape(str(value))
            cls = "num" if to_float(value) is not None else "txt"
            if key == "mean_score":
                number = to_float(value)
                if number is not None:
                    color = ("#0b8043" if number >= 85 else "#1a73e8" if number >= 70
                             else "#b06000" if number >= 55 else "#c5221f")
                    text = f'<b style="color:{color}">{number:.1f}</b>'
            cells.append(f'<td class="{cls}">{text}</td>')
        body.append(f'<tr data-exercise="{html.escape(str(row.get("exercise", "")))}"'
                    f' data-text="{html.escape(" ".join(str(v) for v in row.values()).lower())}">'
                    + "".join(cells) + "</tr>")

    grids = []
    for path in args.grid:
        data_uri = embed_image(path)
        if data_uri:
            grids.append(f'<figure><figcaption>{html.escape(os.path.basename(path))}</figcaption>'
                         f'<img src="{data_uri}" alt="{html.escape(os.path.basename(path))}"></figure>')

    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(args.title)}</title>
<style>
 :root {{ --line:#e3e6ea; --ink:#202124; --dim:#5f6368; --bg:#f7f8fa; }}
 * {{ box-sizing:border-box; }}
 body {{ margin:0; padding:22px 26px 60px; background:var(--bg); color:var(--ink);
        font:14px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif; }}
 h1 {{ font-size:20px; margin:0 0 4px; }}
 .sub {{ color:var(--dim); font-size:12.5px; margin-bottom:16px; }}
 .cards {{ display:flex; gap:12px; flex-wrap:wrap; margin-bottom:18px; }}
 .card {{ background:#fff; border:1px solid var(--line); border-radius:10px;
          padding:12px 16px; min-width:150px; }}
 .card .k {{ color:var(--dim); font-size:12px; }}
 .card .v {{ font-size:21px; font-weight:600; margin-top:2px; }}
 .bar {{ display:flex; gap:10px; align-items:center; margin-bottom:10px; flex-wrap:wrap; }}
 select,input {{ padding:6px 9px; border:1px solid var(--line); border-radius:7px;
                 background:#fff; font:13px inherit; color:var(--ink); }}
 .wrap {{ background:#fff; border:1px solid var(--line); border-radius:10px;
          overflow:auto; max-height:70vh; }}
 table {{ border-collapse:collapse; width:100%; font-size:13px; }}
 th,td {{ padding:7px 10px; border-bottom:1px solid var(--line); white-space:nowrap; }}
 th {{ position:sticky; top:0; background:#eef1f5; cursor:pointer; user-select:none;
       font-weight:600; font-size:12.5px; }}
 th:hover {{ background:#e3e8ef; }}
 th::after {{ content:"↕"; color:#b6bcc4; margin-left:5px; font-size:11px; }}
 th.asc::after {{ content:"↑"; color:#1a73e8; }}
 th.desc::after {{ content:"↓"; color:#1a73e8; }}
 td.num {{ text-align:right; font-variant-numeric:tabular-nums; }}
 tbody tr:hover {{ background:#f3f7ff; }}
 figure {{ margin:18px 0 0; background:#fff; border:1px solid var(--line);
           border-radius:10px; padding:10px; }}
 figcaption {{ color:var(--dim); font-size:12px; margin-bottom:6px; }}
 figure img {{ width:100%; height:auto; display:block; }}
 .foot {{ color:var(--dim); font-size:12px; margin-top:16px; }}
</style></head><body>
<h1>{html.escape(args.title)}</h1>
<div class="sub">数据来自 verify_stage6 批量汇总表；点击表头排序，可按动作筛选或搜索素材名。</div>
<div class="cards">
  <div class="card"><div class="k">素材段数</div><div class="v">{len(rows)}</div></div>
  <div class="card"><div class="k">动作合计次数</div><div class="v">{total_counted}</div></div>
  <div class="card"><div class="k">单段均分（平均）</div><div class="v">{mean_score:.1f}</div></div>
  <div class="card"><div class="k">动作类型</div><div class="v">{html.escape("、".join(exercises) or "—")}</div></div>
</div>
<div class="bar">
  <label>动作
    <select id="fx"><option value="">全部</option>
      {"".join(f'<option value="{html.escape(e)}">{html.escape(e)}</option>' for e in exercises)}
    </select></label>
  <label>搜索 <input id="q" type="search" placeholder="素材名关键字" size="18"></label>
  <span id="shown" class="sub" style="margin:0"></span>
</div>
<div class="wrap"><table><thead><tr>{head_cells}</tr></thead><tbody>
{"".join(body)}
</tbody></table></div>
{"".join(grids)}
<div class="foot">共 {len(rows)} 段。计数以计数器口径为准；「分段」为质量模块按状态序列切出的区间数，
二者之差来自起手未观察到顶端的片段与停留时长不足被驳回的伪动作。</div>
<script>
const tbody = document.querySelector('tbody');
const rows = [...tbody.querySelectorAll('tr')];
const fx = document.getElementById('fx');
const q = document.getElementById('q');
const shown = document.getElementById('shown');
function apply() {{
  const e = fx.value, t = q.value.trim().toLowerCase();
  let n = 0;
  rows.forEach(r => {{
    const ok = (!e || r.dataset.exercise === e) && (!t || r.dataset.text.includes(t));
    r.style.display = ok ? '' : 'none';
    if (ok) n++;
  }});
  shown.textContent = '显示 ' + n + ' / ' + rows.length + ' 段';
}}
fx.addEventListener('change', apply); q.addEventListener('input', apply); apply();
let sortKey = null, asc = true;
document.querySelectorAll('th').forEach(th => th.addEventListener('click', () => {{
  const key = th.dataset.key;
  asc = (sortKey === key) ? !asc : true; sortKey = key;
  document.querySelectorAll('th').forEach(o => o.classList.remove('asc','desc'));
  th.classList.add(asc ? 'asc' : 'desc');
  const idx = [...th.parentNode.children].indexOf(th);
  const num = th.classList.contains('num');
  const sorted = [...rows].sort((a, b) => {{
    const x = a.children[idx].textContent.trim(), y = b.children[idx].textContent.trim();
    let v;
    if (num) {{
      const nx = parseFloat(x), ny = parseFloat(y);
      v = (isNaN(nx) ? -Infinity : nx) - (isNaN(ny) ? -Infinity : ny);
    }} else {{ v = x.localeCompare(y, 'zh'); }}
    return asc ? v : -v;
  }});
  sorted.forEach(r => tbody.appendChild(r));
}}));
</script></body></html>
"""
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"素材 {len(rows)} 段，动作合计 {total_counted} 次，列 {len(columns)} 个")
    print(f"嵌入网格图 {len(grids)} 张")
    print(f"输出：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
