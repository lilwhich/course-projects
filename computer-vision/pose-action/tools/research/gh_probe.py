"""抓取 GitHub 上同类项目的关键信息（只读，不下载仓库）。"""

from __future__ import annotations

import json
import urllib.request

OUT = "/tmp/gh_report.txt"
UA = {"User-Agent": "curl/8"}
lines: list[str] = []


def get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def log(s: str = "") -> None:
    lines.append(s)
    print(s)


REPOS = [
    "Hamza-Asif-ai/Squat-Detection-Rep-Counter",
    "1yakub/PoseEstimationProject",
    "deeppethani02/Real-Time-Pose-Estimation-Activity-Recognition",
    "yanfeng17/Good-GYM",
    "yo-WASSUP/Good-GYM",
    "leooooii/PoseEstimation_Squat-system",
]

log("########## 仓库概况 ##########")
meta = {}
for full in REPOS:
    try:
        d = get(f"https://api.github.com/repos/{full}")
        meta[full] = d
        log(
            f"{full}\n  stars={d['stargazers_count']} forks={d['forks_count']} "
            f"lang={d['language']} license={(d.get('license') or {}).get('spdx_id')} "
            f"pushed={d['pushed_at'][:10]}\n  desc={d.get('description')}"
        )
    except Exception as exc:  # noqa: BLE001
        log(f"{full} -> 取不到 {exc}")

log()
log("########## 文件树看点（视频文件 / 配置 / 关键脚本）##########")
KEY = ("test", "sample", "demo", "video", "mp4", "avi", "mov", "config", "json", "py", "star")
for full, d in meta.items():
    branch = d.get("default_branch", "main")
    try:
        t = get(f"https://api.github.com/repos/{full}/git/trees/{branch}?recursive=1")
    except Exception as exc:  # noqa: BLE001
        log(f"{full}: 树读取失败 {exc}")
        continue
    paths = [n["path"] for n in t.get("tree", []) if n["type"] == "blob"]
    vids = [p for p in paths if p.lower().endswith((".mp4", ".avi", ".mov", ".mkv", ".webm"))]
    log(f"\n--- {full} (文件 {len(paths)} 个) ---")
    log(f"  视频素材: {vids if vids else '无'}")
    others = [p for p in paths if "/" not in p][:28]
    log(f"  顶层文件: {others}")

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("\nwritten:", OUT)
