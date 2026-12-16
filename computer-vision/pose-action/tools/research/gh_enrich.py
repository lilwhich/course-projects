"""为已搜索到的仓库补全 README 并做功能打标。

前置：先运行 gh_survey.py 生成 data/processed/results/gh_survey.json。
本脚本读该文件，做相关性过滤后，用 GitHub contents 接口抓取 README（raw 格式），
再对 README 做关键词打标。README 通道已从 jsDelivr（本机不可达）换为 contents 接口。

GitHub 未认证 core 配额 60 次/小时，脚本开头查询剩余量并据此限额，保留 5 次余量。
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gh_survey import ACTIONS, FEATURES, tag  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (compatible; cv-course-research)"}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IN_JSON = os.path.join(ROOT, "data", "processed", "results", "gh_survey.json")
OUT_JSON = os.path.join(ROOT, "data", "processed", "results", "gh_survey_enriched.json")

RELEVANT = (r"fitness|exercise|workout|\bgym\b|pose|posture|squat|push[- ]?ups?|"
            r"pull[- ]?ups?|repetition|\breps?\b|activity recognition|trainer|"
            r"calisthenic|bodyweight|lunge|plank|sit[- ]?up")


def core_remaining() -> int:
    req = urllib.request.Request("https://api.github.com/rate_limit", headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())["resources"]["core"]["remaining"]


def is_relevant(rec: dict) -> bool:
    blob = " ".join([rec["full_name"], rec.get("description") or "",
                     " ".join(rec.get("topics") or [])]).lower()
    return bool(re.search(RELEVANT, blob))


def fetch_readme(full_name: str) -> str:
    url = f"https://api.github.com/repos/{full_name}/readme"
    req = urllib.request.Request(url, headers={
        "User-Agent": UA["User-Agent"],
        "Accept": "application/vnd.github.v3.raw",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return ""


def main() -> int:
    with open(IN_JSON, encoding="utf-8") as fh:
        data = json.load(fh)
    print(f"读入 {len(data)} 个仓库")

    rel = [r for r in data if is_relevant(r) and not r.get("archived")]
    rel.sort(key=lambda x: -x["stars"])
    print(f"相关性过滤后 {len(rel)} 个（排除 archived 与无关项目）")

    budget = min(core_remaining() - 5, 45)
    print(f"core 配额可用 {budget} 次，为前 {min(budget, len(rel))} 个抓 README\n")

    ok = miss = 0
    for i, r in enumerate(rel):
        if i >= budget:
            r["readme_chars"] = 0
            r["readme_skipped"] = True
            continue
        text = fetch_readme(r["full_name"])
        r["readme_chars"] = len(text)
        if text:
            feats, acts = tag(text)
            ok += 1
        else:
            feats, acts = tag((r.get("description") or "") + " " + " ".join(r.get("topics") or []))
            miss += 1
        r["features"] = feats
        r["actions"] = acts
        r["n_actions"] = len(acts)
        time.sleep(1)

    for r in rel:
        r.setdefault("features", {k: False for k in FEATURES})
        r.setdefault("actions", [])
        r.setdefault("n_actions", 0)

    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(rel, fh, ensure_ascii=False, indent=1)

    print(f"README 抓取成功 {ok}，失败 {miss}\n")
    print(f"{'#':>2} {'仓库':44s} {'★':>6} {'语':5s} {'动':>2} {'推送':10s} GUI 网 ML 计 评 记 平")
    print("-" * 106)
    for i, r in enumerate(rel[:45], 1):
        f = r["features"]
        m = lambda k: " ✓ " if f.get(k) else " · "
        print(f"{i:2d} {r['full_name'][:44]:44s} {r['stars']:6d} "
              f"{(r['language'] or '?')[:5]:5s} {r['n_actions']:2d} "
              f"{(r['pushed_at'] or '')[:10]:10s}"
              f"{m('desktop_gui')}{m('web_ui')}{m('ml_model')}{m('counting')}"
              f"{m('form_feedback')}{m('records')}{m('smoothing')}")

    print("\n列：GUI=桌面界面  网=Web 界面  ML=机器学习  计=计数  评=动作评价  记=记录存储  平=平滑滤波")
    print(f"动=README 中出现的动作种类数")
    print(f"\n输出：{os.path.relpath(OUT_JSON, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
