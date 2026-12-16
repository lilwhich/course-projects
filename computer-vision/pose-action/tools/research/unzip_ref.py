"""从整仓 zip 中抽取样本视频与参考代码。"""

from __future__ import annotations

import os
import zipfile

ZIP = r"C:\Users\l\AppData\Local\Temp\mfc.zip"
RAW_DIR = r"C:\Users\l\Desktop\mediapipe\data\raw"
REF_DIR = r"C:\Users\l\AppData\Local\Temp\ref_mfc"
VIDEO_EXT = (".mp4", ".avi", ".mov", ".mkv")
CODE_EXT = (".py", ".md", ".txt", ".json", ".ipynb")

os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(REF_DIR, exist_ok=True)

with zipfile.ZipFile(ZIP) as z:
    names = z.namelist()
    root = names[0].split("/")[0]
    print(f"仓库根目录: {root} | 条目 {len(names)} 个\n--- 全部文件 ---")
    for n in names:
        info = z.getinfo(n)
        if not n.endswith("/"):
            print(f"  {n[len(root) + 1:]:60s} {info.file_size / 1024:9.1f} KB")

    print("\n--- 抽取 ---")
    for n in names:
        base = n[len(root) + 1:]
        if not base or n.endswith("/"):
            continue
        if base.lower().endswith(VIDEO_EXT):
            dst = os.path.join(RAW_DIR, os.path.basename(base).replace("-", "_"))
            with z.open(n) as src, open(dst, "wb") as out:
                out.write(src.read())
            print(f"  视频 -> {dst} ({os.path.getsize(dst) / 1048576:.2f} MB)")
        elif base.lower().endswith(CODE_EXT):
            dst = os.path.join(REF_DIR, base.replace("/", "__"))
            with z.open(n) as src, open(dst, "wb") as out:
                out.write(src.read())
            print(f"  代码/文档 -> {dst}")
