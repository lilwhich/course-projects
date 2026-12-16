"""生成人工点数表（本地 HTML），边看视频边填次数。

设计要点：
  · 提交前**不显示**算法计数，避免先入为主；
  · 每段视频内嵌播放器，可倍速、逐帧（浏览器支持时）；
  · 提交后给出逐段差值、总误差与平均绝对误差，并支持一键复制为 CSV。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_count_sheet.py --action pushup --min-count 3
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUMMARY = {
    "squat": "data/processed/report/batches/squat/squat_quality_summary.csv",
    "pushup": "data/processed/report/batches/pushup/pushup_quality_summary.csv",
}
VIDEO_DIR = {"squat": "data/raw_multi/squat", "pushup": "data/raw_multi/pushup"}
TITLE = {"squat": "深蹲", "pushup": "俯卧撑"}

# 非健身素材、屏幕录制或重复片段，默认剔除
# pushup8(flipped).mov 与 pushup8.mp4 为同一段素材（直接比对平均像素差 3.36），保留 mp4
DEFAULT_EXCLUDE = {
    "pushup": ["pushup10 test.mp4", "pushup8(flipped).mov"],
    "squat": [],
}


def _num(value, default=float("nan")) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _video_info(path: str) -> float:
    """返回视频时长（秒）。读不到返回 0。"""
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()
        if fps > 0 and frames > 0:
            return float(frames) / float(fps)
    except Exception:
        pass
    return 0.0


def _plane_label(ratio: float) -> str:
    if ratio < 0.35:
        return "侧面机位"
    if ratio < 0.9:
        return "斜侧机位"
    return "正面机位"


def load_rows(summary_path: str, video_dir: str, min_count: int, exclude: list[str]):
    rows = []
    with io.open(summary_path, encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            name = row.get("name", "")
            if name in exclude:
                continue
            count = int(_num(row.get("counted"), 0))
            if count < min_count:
                continue
            path = os.path.join(ROOT, video_dir, name)
            if not os.path.isfile(path):
                print(f"  跳过（文件不存在）：{name}")
                continue
            plane = _num(row.get("plane_ratio"), 0.0)
            rows.append({
                "name": name,
                "count": count,
                "plane": round(plane, 2),
                "plane_label": _plane_label(plane),
                "seconds": round(_video_info(path), 1),
            })
    rows.sort(key=lambda r: (-r["count"], r["name"]))
    return rows


def build_html(action: str, rows: list[dict]) -> str:
    items = []
    for row in rows:
        items.append({
            "name": row["name"],
            "count": row["count"],
            "plane_label": row["plane_label"],
            "seconds": row["seconds"],
            "src": "./" + urllib.parse.quote(row["name"]),
        })
    title = html.escape(f"{TITLE.get(action, action)}人工点数表")
    payload = json.dumps(items, ensure_ascii=False)
    return TEMPLATE.replace("__TITLE__", title).replace("__ITEMS__", payload)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", default="pushup", choices=sorted(SUMMARY))
    parser.add_argument("--min-count", type=int, default=3)
    parser.add_argument("--exclude", nargs="*", default=None)
    args = parser.parse_args()

    summary_path = os.path.join(ROOT, SUMMARY[args.action])
    video_dir = VIDEO_DIR[args.action]
    exclude = DEFAULT_EXCLUDE.get(args.action, []) if args.exclude is None else args.exclude

    rows = load_rows(summary_path, video_dir, args.min_count, exclude)
    if not rows:
        print("没有符合条件的素材")
        return 1

    out_path = os.path.join(ROOT, video_dir, "_点数表.html")
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(build_html(args.action, rows))

    total = sum(r["count"] for r in rows)
    print(f"段数 {len(rows)}，算法计数合计 {total} 次")
    print(f"已生成：{out_path}")
    print("用浏览器打开该文件，逐段填人工次数后点「提交」即可。")
    return 0


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>__TITLE__</title>
<style>
  :root{--bg:#f6f8fa;--card:#fff;--ink:#1f2328;--muted:#656d76;--line:#d0d7de;
        --primary:#2f6feb;--ok:#1a7f37;--bad:#cf222e;}
  *{box-sizing:border-box}
  body{margin:0;padding:24px;background:var(--bg);color:var(--ink);
       font:14px/1.6 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}
  h1{font-size:20px;margin:0 0 6px}
  .hint{color:var(--muted);margin:0 0 18px}
  .row{background:var(--card);border:1px solid var(--line);border-radius:8px;
       padding:12px 14px;margin-bottom:12px;display:flex;gap:16px;align-items:flex-start}
  .vwrap{flex:none;width:320px}
  video{width:320px;height:200px;background:#000;border-radius:6px;display:block}
  .speeds{display:flex;gap:6px;align-items:center;margin-top:6px;color:var(--muted);font-size:12px}
  .speeds button{padding:2px 8px;font-size:12px}
  .speeds button.on{background:var(--primary);color:#fff;border-color:var(--primary)}
  .warn{color:var(--bad);font-size:12px;margin-top:4px;line-height:1.4}
  .meta{flex:1;min-width:0}
  .name{font-weight:600;word-break:break-all}
  .sub{color:var(--muted);font-size:12px;margin-top:2px}
  input[type=number]{width:110px;padding:6px 8px;border:1px solid var(--line);
       border-radius:6px;font-size:16px}
  .filled{border-color:var(--primary);background:#f0f6ff}
  .bar{position:sticky;bottom:0;background:var(--bg);padding:14px 0;display:flex;gap:12px}
  button{padding:8px 18px;border-radius:6px;border:1px solid var(--line);background:#fff;
       cursor:pointer;font-size:14px}
  button.primary{background:var(--primary);border-color:var(--primary);color:#fff}
  table{border-collapse:collapse;width:100%;background:#fff;font-size:13px;margin-top:8px}
  th,td{border:1px solid var(--line);padding:6px 8px;text-align:center}
  th{background:#f0f3f6}
  .ok{color:var(--ok);font-weight:600}
  .bad{color:var(--bad);font-weight:600}
  #result{display:none;margin-top:20px}
  textarea{width:100%;height:120px;font-family:Consolas,monospace;font-size:12px;
       border:1px solid var(--line);border-radius:6px;padding:8px}
</style></head>
<body>
<h1>__TITLE__</h1>
<p class="hint">逐段看视频，把**你数出的次数**填进输入框。提交前不显示算法结果，避免先入为主。
若某段视频无法播放，用系统播放器打开同目录下的同名文件。</p>

<div id="list"></div>

<div class="bar">
  <button class="primary" onclick="submitAll()">提交并对照</button>
  <span id="progress" style="align-self:center;color:#656d76"></span>
</div>

<div id="result">
  <h2 style="font-size:16px;margin:18px 0 6px">对照结果</h2>
  <div id="summary"></div>
  <div id="table"></div>
  <h2 style="font-size:16px;margin:18px 0 6px">复制给开发同学</h2>
  <textarea id="csv" readonly></textarea>
  <div style="margin-top:8px"><button onclick="copyCsv()">复制 CSV</button></div>
</div>

<script>
const ITEMS = __ITEMS__;

function render(){
  const list = document.getElementById('list');
  ITEMS.forEach((it, i) => {
    const div = document.createElement('div');
    div.className = 'row';
    div.innerHTML = `
      <div class="vwrap">
        <video src="${it.src}" controls preload="metadata"></video>
        <div class="speeds"><span>倍速</span>
          <button onclick="setSpeed(${i},0.5,this)">0.5×</button>
          <button onclick="setSpeed(${i},0.75,this)">0.75×</button>
          <button class="on" onclick="setSpeed(${i},1,this)">1×</button>
          <button onclick="setSpeed(${i},1.5,this)">1.5×</button>
        </div>
        <div class="warn" id="warn${i}"></div>
      </div>
      <div class="meta">
        <div class="name">${i+1}. ${it.name}</div>
        <div class="sub">${it.plane_label} · 时长 ${it.seconds} 秒</div>
        <div style="margin-top:10px">人工数出：
          <input type="number" min="0" step="1" id="in${i}"
                 oninput="this.classList.toggle('filled', this.value!=='')"> 次
        </div>
      </div>`;
    list.appendChild(div);
    div.querySelector('video').addEventListener('error', () => {
      document.getElementById('warn'+i).textContent =
        '此段无法在浏览器播放，请用系统播放器打开同目录下的同名文件，数完再填入';
    });
  });
}

function setSpeed(i, rate, btn){
  document.querySelectorAll('video')[i].playbackRate = rate;
  btn.parentNode.querySelectorAll('button').forEach(b => b.classList.remove('on'));
  btn.classList.add('on');
}

function progress(){
  let n = 0;
  ITEMS.forEach((_, i) => { if (document.getElementById('in'+i).value !== '') n++; });
  document.getElementById('progress').textContent = `已填 ${n}/${ITEMS.length}`;
}

function submitAll(){
  const rows = [];
  let missing = 0;
  ITEMS.forEach((it, i) => {
    const v = document.getElementById('in'+i).value.trim();
    if (v === '') { missing++; return; }
    const manual = parseInt(v, 10);
    rows.push({name: it.name, manual, algo: it.count});
  });
  if (missing > 0 && !confirm(`还有 ${missing} 段没填，仍要提交吗？`)) return;

  let absSum = 0, exact = 0;
  const lines = ['name,manual,algo,diff'];
  const table = [];
  rows.forEach(r => {
    const d = r.algo - r.manual;
    absSum += Math.abs(d);
    if (d === 0) exact++;
    lines.push(`${r.name},${r.manual},${r.algo},${d}`);
    table.push(`<tr><td>${r.name}</td><td>${r.manual}</td><td>${r.algo}</td>
      <td class="${d===0?'ok':'bad'}">${d>0?'+':''}${d}</td></tr>`);
  });
  const mae = rows.length ? (absSum / rows.length).toFixed(2) : '—';
  const manualTotal = rows.reduce((s,r)=>s+r.manual, 0);
  const algoTotal = rows.reduce((s,r)=>s+r.algo, 0);

  document.getElementById('summary').innerHTML =
    `<b>已核对 ${rows.length} 段</b>：人工合计 ${manualTotal} 次，算法合计 ${algoTotal} 次，
     完全一致 ${exact} 段，平均绝对误差 <b>${mae}</b> 次/段。`;
  document.getElementById('table').innerHTML =
    `<table><tr><th>素材</th><th>人工</th><th>算法</th><th>差值</th></tr>${table.join('')}</table>`;
  document.getElementById('csv').value = lines.join('\\n');
  document.getElementById('result').style.display = 'block';
  document.getElementById('result').scrollIntoView({behavior:'smooth'});
}

function copyCsv(){
  const t = document.getElementById('csv');
  t.select(); document.execCommand('copy');
  alert('已复制，粘给开发同学即可。');
}

render();
setInterval(progress, 400);
progress();
</script>
</body></html>
"""

if __name__ == "__main__":
    sys.exit(main())
