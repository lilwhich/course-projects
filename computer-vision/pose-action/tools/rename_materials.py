#!/usr/bin/env python
"""素材统一重命名：把散落的旧名素材与派生产物改成统一规则名。

统一规则
--------
``lilwhich-MPFIT-{动作}-{来源}-{序号}.{扩展名}``

* ``lilwhich`` —— 归属标识，本项目全部素材共用，保证全局唯一；搜索该串即定位全部素材。
* ``MPFIT``    —— 项目代号（MediaPipe Fitness）。
* 动作        —— ``squat`` / ``pushup`` / ``pullup``。
* 来源        —— ``self``（本人录制） / ``pub``（公开数据集下载）。
* 序号        —— 两位十进制。

改错可逆：脚本只做重命名，不做删除；``--dry-run`` 先看清单。
派生产物（``<旧名>_quality.png`` 这类）按前缀一并改名。

用法::

    .venv\\Scripts\\python.exe tools\\rename_materials.py --dry-run
    .venv\\Scripts\\python.exe tools\\rename_materials.py --apply
"""

from __future__ import annotations

import argparse
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 旧名前缀 → 新名前缀。次序无关，两两之间互不为前缀。
STEM_MAP = {
    "squat_self_1": "lilwhich-MPFIT-squat-self-01",
    "pullup_self_1": "lilwhich-MPFIT-pullup-self-01",
    "squat_sample": "lilwhich-MPFIT-squat-pub-01",
    "pushup_sample": "lilwhich-MPFIT-pushup-pub-01",
    "pullup_sample": "lilwhich-MPFIT-pullup-pub-01",
}

# 项目根目录里那两份原始上传文件（文件名是平台生成的哈希串）
LOOSE_FILES = {
    "21604b47ab672db9d25c03d45388714b.mp4": "lilwhich-MPFIT-squat-self-01.mp4",
    "a461eeccdf5e3d5972718f695a4dd16a.mp4": "lilwhich-MPFIT-pullup-self-01.mp4",
}

SKIP_DIRS = {".venv", "reference", ".git", "__pycache__", "node_modules", ".workbuddy"}
TEXT_EXT = {".csv", ".md", ".json", ".txt", ".log", ".yaml", ".yml"}
TEXT_MAX_BYTES = 8 * 1024 * 1024


def map_name(name: str) -> str | None:
    """把一个文件名或目录名按前缀规则映射为新名；不匹配返回 None。"""
    if name in LOOSE_FILES:
        return LOOSE_FILES[name]
    for old, new in STEM_MAP.items():
        if name == old or name.startswith(old + "_") or name.startswith(old + "."):
            return new + name[len(old):]
    return None


def collect_renames() -> list[tuple[str, str, str]]:
    """收集待改名项，路径深的排前面（先改文件后改目录）。"""
    items: list[tuple[str, str, str]] = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files + dirs:
            new = map_name(fn)
            if not new:
                continue
            src = os.path.join(base, fn)
            dst = os.path.join(base, new)
            kind = "dir" if os.path.isdir(src) else "file"
            items.append((src, dst, kind))
    items.sort(key=lambda it: it[0].count(os.sep), reverse=True)
    return items


def collect_text_edits() -> list[tuple[str, int]]:
    """收集内容含旧名的文本文件（供替换），返回 (路径, 命中次数)。"""
    hits: list[tuple[str, int]] = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in TEXT_EXT:
                continue
            path = os.path.join(base, fn)
            try:
                if os.path.getsize(path) > TEXT_MAX_BYTES:
                    continue
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            n = sum(text.count(old) for old in STEM_MAP)
            if n:
                hits.append((path, n))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description="素材统一重命名（含派生产物与文本引用）")
    parser.add_argument("--apply", action="store_true", help="真正执行；缺省为 dry-run")
    parser.add_argument("--no-text", action="store_true", help="不做文本内容替换")
    args = parser.parse_args()

    renames = collect_renames()
    print(f"待改名条目 {len(renames)} 项")
    for src, dst, kind in renames:
        print(f"  [{kind}] {os.path.relpath(src, ROOT)}  ->  {os.path.basename(dst)}")

    edits = [] if args.no_text else collect_text_edits()
    print(f"\n待替换文本文件 {len(edits)} 个")
    for path, n in edits:
        print(f"  {n:3d} 处  {os.path.relpath(path, ROOT)}")

    if not args.apply:
        print("\n（dry-run，未做任何改动。加 --apply 执行）")
        return 0

    # 先做内容替换，再改名：改名会让收集到的旧路径失效
    edited = 0
    for path, _n in edits:
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            print(f"  读取失败，跳过：{os.path.relpath(path, ROOT)}")
            continue
        new_text = text
        for old, new in STEM_MAP.items():
            new_text = new_text.replace(old, new)
        if new_text != text:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(new_text)
            edited += 1
    print(f"已更新文本 {edited} 个")

    done = 0
    for src, dst, _kind in renames:
        if src == dst or not os.path.exists(src):
            continue
        if os.path.exists(dst):
            print(f"  冲突，跳过：{os.path.relpath(dst, ROOT)} 已存在")
            continue
        os.rename(src, dst)
        done += 1
    print(f"已改名 {done} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
