"""在 GitHub 上找带真实运动视频素材的仓库（只读，不下载视频本体）。"""

from __future__ import annotations

import json
import time
import urllib.request

UA = {"User-Agent": "curl/8"}
VIDEO_EXT = (".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v")

QUERIES = [
    "squat counter mediapipe",
    "workout rep counter pose",
    "exercise recognition video dataset",
    "fitness pose estimation video",
    "squat video dataset",
]


def get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


repos: dict[str, int] = {}
for q in QUERIES:
    try:
        d = get(
            "https://api.github.com/search/repositories"
            f"?q={urllib.parse.quote(q)}&sort=stars&order=desc&per_page=10"
        )
        for it in d.get("items", []):
            repos[it["full_name"]] = it["stargazers_count"]
    except Exception as exc:  # noqa: BLE001
        print("search failed:", q, exc)
    time.sleep(7)

print(f"候选仓库 {len(repos)} 个，开始扫各自的文件树找视频...")
hits = []
for full, stars in sorted(repos.items(), key=lambda x: -x[1]):
    try:
        info = get(f"https://api.github.com/repos/{full}")
        br = info["default_branch"]
        t = get(f"https://api.github.com/repos/{full}/git/trees/{br}?recursive=1")
    except Exception as exc:  # noqa: BLE001
        print(f"  {full}: 树读取失败 {exc}")
        continue
    vids = [
        (n["path"], n.get("size", 0))
        for n in t.get("tree", [])
        if n["type"] == "blob" and n["path"].lower().endswith(VIDEO_EXT)
    ]
    if vids:
        hits.append((full, stars, info.get("license") and info["license"]["spdx_id"], vids))
        print(f"\n★{stars}  {full}  license={hits[-1][2]}")
        for p, s in vids[:8]:
            print(f"    {p}  ({s / 1048576:.2f} MB)")
    time.sleep(0.7)

print(f"\n共 {len(hits)} 个仓库带视频素材")
with open(r"C:\Users\l\AppData\Local\Temp\gh_videos.txt", "w", encoding="utf-8") as f:
    for full, stars, lic, vids in hits:
        f.write(f"★{stars} {full} license={lic}\n")
        for p, s in vids:
            f.write(f"   {p} {s / 1048576:.2f}MB\n")
