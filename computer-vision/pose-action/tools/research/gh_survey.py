"""GitHub 同类项目广度调研：多关键词搜索 + README 功能打标。

用途：横向对比同类项目的功能覆盖度与技术选型，用于校准本项目的目标设定。

通道说明：
  - 仓库搜索走 api.github.com（未认证限 10 次/分钟，脚本内置节流）
  - README 走 cdn.jsdelivr.net，不消耗 GitHub API 配额（raw.githubusercontent 在本机不可达）

输出：
  - data/processed/results/gh_survey.json   仓库元数据与功能标志
  - stdout                                   按星标排序的汇总表
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "Mozilla/5.0 (compatible; cv-course-research)"}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_JSON = os.path.join(ROOT, "data", "processed", "results", "gh_survey.json")

QUERIES = [
    "mediapipe exercise counter",
    "pose estimation fitness",
    "squat counter",
    "workout repetition counting",
    "exercise form correction pose",
    "push up pull up counter",
    "ai fitness trainer python",
    "gym pose classification",
    "real time exercise recognition",
]

FEATURES = {
    "desktop_gui": r"pyqt|pyside|tkinter|kivy|wxpython|dearpygui|\belectron\b|\btauri\b",
    "web_ui": r"streamlit|gradio|\bflask\b|\bdjango\b|\breact\b|next\.js|\bvue\b",
    "counting": r"\breps?\b|repetition|counter|counting",
    "form_feedback": r"form (?:check|correction|feedback)|posture|incorrect|mistake|technique",
    "records": r"sqlite|database|\bhistory\b|workout log|\brecord\b|session",
    "ml_model": r"\bsvm\b|random forest|\bknn\b|k-nearest|classifier|scikit|sklearn|tensorflow|pytorch|keras|\blstm\b|\bcnn\b",
    "smoothing": r"smooth|kalman|\bema\b|savitzky|filter",
    "multi_person": r"multi[- ]person|pose detection.*detector|yolo",
    "drawing_utils": r"drawing_utils|mp_drawing|mediapipe.*solutions",
}

ACTIONS = {
    "squat": r"squat",
    "pushup": r"push[- ]?ups?\b",
    "pullup": r"pull[- ]?ups?\b|chin[- ]?ups?\b",
    "plank": r"plank",
    "lunge": r"lunge",
    "bicep_curl": r"bicep|arm curl",
    "jumping_jack": r"jumping[- ]?jack",
    "situp": r"sit[- ]?ups?\b",
    "shoulder_press": r"shoulder press|overhead press",
    "deadlift": r"deadlift",
    "bench_press": r"bench press",
    "yoga": r"yoga",
    "burpee": r"burpee",
}


def get_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def get_text(url: str) -> str | None:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return None


def fetch_readme(owner: str, repo: str, branch: str) -> str:
    """经 jsDelivr 抓 README，多路径与多分支容错。"""
    branches = [branch, "main", "master"]
    names = ["README.md", "readme.md", "README.MD", "README.rst", "README.txt"]
    seen = set()
    for b in branches:
        if b in seen:
            continue
        seen.add(b)
        for n in names:
            url = f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{b}/{n}"
            txt = get_text(url)
            if txt and not txt.lstrip().startswith("Couldn't find"):
                return txt
    return ""


def tag(text: str) -> tuple[dict, list]:
    low = text.lower()
    feats = {k: bool(re.search(p, low)) for k, p in FEATURES.items()}
    acts = [k for k, p in ACTIONS.items() if re.search(p, low)]
    return feats, acts


def main() -> int:
    found: dict[str, dict] = {}
    print("=== 搜索中（9 个关键词，节流 7 秒/次）===")
    for i, q in enumerate(QUERIES, 1):
        url = ("https://api.github.com/search/repositories?q="
               + urllib.parse.quote(q)
               + "&sort=stars&order=desc&per_page=30")
        try:
            d = get_json(url)
        except urllib.error.HTTPError as e:
            print(f"  [{i}/{len(QUERIES)}] {q}  -> HTTP {e.code}，跳过")
            time.sleep(7)
            continue
        except Exception as e:
            print(f"  [{i}/{len(QUERIES)}] {q}  -> {e}，跳过")
            time.sleep(7)
            continue
        n_new = 0
        for it in d.get("items", []):
            fn = it["full_name"]
            if fn in found:
                continue
            found[fn] = {
                "full_name": fn,
                "url": it["html_url"],
                "stars": it["stargazers_count"],
                "forks": it["forks_count"],
                "language": it.get("language"),
                "pushed_at": it.get("pushed_at"),
                "created_at": it.get("created_at"),
                "size_kb": it.get("size"),
                "open_issues": it.get("open_issues_count"),
                "license": (it.get("license") or {}).get("spdx_id"),
                "archived": it.get("archived"),
                "default_branch": it.get("default_branch"),
                "description": (it.get("description") or "")[:200],
                "topics": it.get("topics", []),
                "hit_by": [q],
            }
            n_new += 1
        print(f"  [{i}/{len(QUERIES)}] {q:38s} 命中 {len(d.get('items', [])):2d}，新增 {n_new:2d}")
        time.sleep(7)

    ranked = sorted(found.values(), key=lambda x: -x["stars"])
    print(f"\n去重后共 {len(ranked)} 个仓库。抓取前 30 名的 README 并打标。\n")

    for r in ranked[:30]:
        owner, repo = r["full_name"].split("/")
        readme = fetch_readme(owner, repo, r["default_branch"] or "main")
        r["readme_chars"] = len(readme)
        if readme:
            feats, acts = tag(readme)
        else:
            feats, acts = tag(r["description"] + " " + " ".join(r["topics"]))
            r["readme_missing"] = True
        r["features"] = feats
        r["actions"] = acts
        r["n_actions"] = len(acts)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(ranked, fh, ensure_ascii=False, indent=1)

    print(f"{'#':>2} {'仓库':42s} {'★':>6} {'语':4s} {'动作':>3} {'推送':10s} GUI 网 ML 计 评 记 平")
    print("-" * 104)
    for i, r in enumerate(ranked[:30], 1):
        f = r["features"]
        m = lambda k: " ✓ " if f[k] else " · "
        print(f"{i:2d} {r['full_name'][:42]:42s} {r['stars']:6d} "
              f"{(r['language'] or '?')[:4]:4s} {r['n_actions']:3d} "
              f"{(r['pushed_at'] or '')[:10]:10s}"
              f"{m('desktop_gui')}{m('web_ui')}{m('ml_model')}{m('counting')}"
              f"{m('form_feedback')}{m('records')}{m('smoothing')}")

    print("\n列说明：GUI=桌面 GUI  网=Web 界面  ML=机器学习  计=计数  评=动作评价  记=记录存储  平=平滑滤波")
    print(f"\n原始数据已写出：{os.path.relpath(OUT_JSON, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
