# -*- coding: utf-8 -*-
"""把「源代码」里的 .py 合并为一个纯文本，供没有 IDE 时直接读。

按依赖顺序拼接，每段前加分隔标题。输出 UTF-8 BOM + CRLF，
Windows 记事本双击即可正确显示中文。
"""
from __future__ import annotations

import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_DIR = os.path.join(ROOT, "源代码")
OUT = os.path.join(CODE_DIR, "99-全部代码（单文件版）.txt")

ORDER = [
    "pose_estimator.py",
    "features.py",
    "smoothing.py",
    "counter.py",
    "adaptive.py",
    "quality.py",
    "analysis.py",
    "config.py",
    "pipeline.py",
    "skeleton.py",
    "video_source.py",
    "landmarks_io.py",
]

HEAD = """健身动作识别与质量分析 —— 全部核心代码（单文件版）

按调用依赖排列，顺序即阅读顺序：
  pose_estimator → features → smoothing → counter → adaptive → quality → analysis
其后是配置与支撑模块。

每个文件的分隔线后标了文件名与行数。带注释的版本，注释讲三件事：
这一步在干什么、为什么这么设计、不这么写会出什么问题。

完整工程与运行方式见同目录的「00-先看我.txt」。

"""


def main() -> None:
    parts = [HEAD]
    total = 0
    for name in ORDER:
        path = os.path.join(CODE_DIR, name)
        with io.open(path, encoding="utf-8") as handle:
            text = handle.read().rstrip("\n")
        lines = text.count("\n") + 1
        total += lines
        bar = "=" * 78
        parts.append(
            f"\n{bar}\n{name}    {lines} 行\n{bar}\n\n{text}\n"
        )
        print(f"  {name:<20} {lines:>4} 行")
    parts.append(f"\n{'-' * 78}\n共 {len(ORDER)} 个文件，{total} 行。\n")
    io.open(OUT, "w", encoding="utf-8-sig", newline="\r\n").write("".join(parts))
    size = os.path.getsize(OUT) / 1024
    print(f"\n已生成 {OUT}（{size:.0f} KB，{total} 行）")


if __name__ == "__main__":
    main()
