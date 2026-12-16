"""抓取标杆项目的代码与文档要点（只读）。注意：Windows 下 /tmp 不可用，须用 %TEMP%。"""

from __future__ import annotations

import json
import os
import urllib.request

TMP = os.environ.get("TEMP", r"C:\Users\l\AppData\Local\Temp")
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"
UA = {"User-Agent": "curl/8"}


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def fetch_file(repo: str, branch: str, path: str) -> str:
    """raw.githubusercontent.com 在本机不可达，改走 api.github.com 的 contents 接口取原文。"""
    url = f"https://api.github.com/repos/{repo}/contents/{path}?ref={branch}"
    req = urllib.request.Request(url, headers={**UA, "Accept": "application/vnd.github.raw"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


out: list[str] = []


def log(s: str = "") -> None:
    out.append(s)
    print(s)


REPO = "yo-WASSUP/Good-GYM"
BRANCH = json.loads(
    fetch(f"https://api.github.com/repos/{REPO}")
)["default_branch"]
log(f"########## {REPO} 文件树（默认分支 {BRANCH}）##########")
tree = json.loads(fetch(f"https://api.github.com/repos/{REPO}/git/trees/{BRANCH}?recursive=1"))
for n in tree["tree"]:
    if n["type"] == "blob":
        log(f"  {n['path']}  ({n.get('size', 0)} B)")

for path, cap in [
    ("requirements.txt", 3000),
    ("data/exercises.json", 5000),
    ("exercise_counters.py", 12000),
]:
    log(f"\n########## {path} ##########")
    try:
        txt = fetch_file(REPO, BRANCH, path)
        log(txt[:cap])
        if len(txt) > cap:
            log(f"...(截断，原文 {len(txt)} 字符)")
    except Exception as exc:  # noqa: BLE001
        log(f"取不到: {exc}")

dst = os.path.join(TMP, "gh_goodgym.txt")
with open(dst, "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("\nwritten:", dst)
