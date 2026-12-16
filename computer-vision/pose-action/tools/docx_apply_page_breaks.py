"""给 docx 的指定段落加「段前分页」。

html_to_docx 只对 div 的 page-break-after 生效，且同一文档里第二处分页会失效；
改用 Word 原生的 page_break_before 属性更可靠。本工具在转换之后运行。

用法：
    .venv\\Scripts\\python.exe tools\\docx_apply_page_breaks.py ^
        --docx "deliver\\给报告同学\\课程设计报告（正文成稿）.docx" ^
        --before "给做报告的同学" "摘要"
"""

from __future__ import annotations

import argparse
import os
import sys

try:
    import docx
except ImportError:  # python-docx 只在 html-to-docx 的虚拟环境里
    print("需要 python-docx，请用 html-to-docx 的环境运行本脚本")
    raise SystemExit(2)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_TARGETS = ["给做报告的同学", "摘要"]


def apply(path: str, targets: list[str]) -> int:
    document = docx.Document(path)
    hit = 0
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        if any(text.startswith(target) for target in targets):
            paragraph.paragraph_format.page_break_before = True
            hit += 1
    document.save(path)
    return hit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docx", required=True, help="docx 路径（相对项目根或绝对路径）")
    parser.add_argument("--before", nargs="+", default=DEFAULT_TARGETS,
                        help="在这些段落前分页，按段落文本前缀匹配")
    args = parser.parse_args()

    path = args.docx if os.path.isabs(args.docx) else os.path.join(ROOT, args.docx)
    if not os.path.isfile(path):
        print(f"文件不存在：{path}")
        return 1
    hit = apply(path, args.before)
    print(f"已为 {hit} 处段落设置段前分页：{path}")
    for target in args.before:
        print(f"  · {target}")
    return 0 if hit else 1


if __name__ == "__main__":
    sys.exit(main())
