# -*- coding: utf-8 -*-
"""Markdown → DOCX，本项目的报告专用转换器。

只支持项目文档用得到的语法：一~三级标题、段落、无序/有序列表、表格、
图片、代码块、水平线，以及内联的 **粗体** 与 `代码`。

不依赖任何外部插件——原先走 tencent-docx 的 html_to_docx，
该模块在新版插件里已不提供，故改为直接用 python-docx 生成。

用法：
    .venv\\Scripts\\python.exe tools/md_to_docx.py --md docs/三动作判定逻辑.md
    .venv\\Scripts\\python.exe tools/md_to_docx.py --md x.md --out docs/x.docx
"""
from __future__ import annotations

import argparse
import io
import os
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BODY_FONT = "微软雅黑"
MONO_FONT = "Consolas"
INK = RGBColor(0x1C, 0x2B, 0x3A)
TITLE_COLOR = RGBColor(0x14, 0x39, 0x5E)
MUTED = RGBColor(0x5B, 0x6B, 0x7C)

# 版心宽 15.6cm：A4 21cm 减左右各 2.7cm。图片留 0.2cm 余量，避免顶到边距。
CONTENT_WIDTH_CM = 15.4


def set_run_font(run, name: str = BODY_FONT, size: float | None = None,
                 bold: bool | None = None, color: RGBColor | None = None) -> None:
    """python-docx 不会自动设中文字体，必须写 w:eastAsia。"""
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_inline(paragraph, text: str, size: float = 10.5,
               color: RGBColor = INK) -> None:
    """解析 **粗体** 与 `代码`，其余按普通文字写入。"""
    pattern = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`")
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            run = paragraph.add_run(text[pos:match.start()])
            set_run_font(run, size=size, color=color)
        if match.group(1) is not None:
            run = paragraph.add_run(match.group(1))
            set_run_font(run, size=size, bold=True, color=color)
        else:
            run = paragraph.add_run(match.group(2))
            set_run_font(run, name=MONO_FONT, size=size - 1, color=color)
        pos = match.end()
    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        set_run_font(run, size=size, color=color)


def setup_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.7)
    section.top_margin = section.bottom_margin = Cm(2.54)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(4)

    for level, size in ((1, 15), (2, 12)):
        style = doc.styles[f"Heading {level}"]
        style.font.name = BODY_FONT
        style.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = TITLE_COLOR
        style.paragraph_format.space_before = Pt(14 if level == 1 else 10)
        style.paragraph_format.space_after = Pt(6)

    title = doc.styles["Title"]
    title.font.name = BODY_FONT
    title.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
    title.font.size = Pt(20)
    title.font.bold = True
    title.font.color.rgb = TITLE_COLOR
    title.paragraph_format.space_after = Pt(12)
    return doc


def add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=0, cols=cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    for r_index, row in enumerate(rows):
        cells = table.add_row().cells
        for c_index in range(cols):
            text = row[c_index] if c_index < len(row) else ""
            cell = cells[c_index]
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.line_spacing = 1.2
            paragraph.paragraph_format.space_after = Pt(2)
            if r_index == 0:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_inline(paragraph, text, size=9.5, color=TITLE_COLOR)
                for run in paragraph.runs:
                    run.bold = True
                shade = cell._tc.get_or_add_tcPr()
                from docx.oxml import OxmlElement
                fill = OxmlElement("w:shd")
                fill.set(qn("w:fill"), "EEF2F7")
                shade.append(fill)
            else:
                add_inline(paragraph, text, size=9.5)
    # 表格后留一点空，免得与下段粘在一起
    doc.add_paragraph()


def add_image(doc: Document, path: str, caption: str) -> None:
    if not os.path.isfile(path):
        print(f"  [缺图] {path}")
        paragraph = doc.add_paragraph()
        add_inline(paragraph, f"（缺图：{os.path.basename(path)}）", color=MUTED)
        return
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(8)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.add_run().add_picture(path, width=Cm(CONTENT_WIDTH_CM))
    if caption:
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.space_after = Pt(10)
        add_inline(cap, caption, size=9, color=MUTED)


def convert(md_path: str, out_path: str) -> None:
    with io.open(md_path, encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    base_dir = os.path.dirname(md_path)

    doc = setup_document()
    index = 0
    table_buffer: list[list[str]] = []

    def flush_table() -> None:
        nonlocal table_buffer
        if table_buffer:
            add_table(doc, table_buffer)
            table_buffer = []

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        # 表格：连续以 | 开头的行，跳过分隔行
        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if not re.match(r"^[\s:\-|]+$", stripped):
                table_buffer.append(cells)
            index += 1
            continue
        flush_table()

        if not stripped:
            index += 1
            continue

        # 代码块
        if stripped.startswith("```"):
            index += 1
            block = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            index += 1
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.line_spacing = 1.15
            paragraph.paragraph_format.left_indent = Cm(0.4)
            for k, code_line in enumerate(block):
                run = paragraph.add_run(code_line)
                set_run_font(run, name=MONO_FONT, size=9, color=INK)
                if k < len(block) - 1:
                    run.add_break()
            continue

        # 图片
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if m:
            caption, rel = m.group(1), m.group(2)
            add_image(doc, os.path.normpath(os.path.join(base_dir, rel)), caption)
            index += 1
            continue

        # 标题：# 作文档标题（Title），## 作章（Heading 1），### 作节（Heading 2）——
        # 这样 Word 导航窗格里一章一条，不会全部挤在一级之下。
        if stripped.startswith("### "):
            paragraph = doc.add_heading(level=2)
            add_inline(paragraph, stripped[4:], size=12, color=TITLE_COLOR)
            index += 1
            continue
        if stripped.startswith("## "):
            paragraph = doc.add_heading(level=1)
            add_inline(paragraph, stripped[3:], size=15, color=TITLE_COLOR)
            index += 1
            continue
        if stripped.startswith("# "):
            paragraph = doc.add_heading(level=0)
            add_inline(paragraph, stripped[2:], size=20, color=TITLE_COLOR)
            index += 1
            continue

        # 水平线
        if stripped in ("---", "***", "___"):
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(2)
            run = paragraph.add_run("─" * 46)
            set_run_font(run, size=8, color=RGBColor(0xDD, 0xE3, 0xE9))
            index += 1
            continue

        # 列表
        if stripped.startswith(("- ", "* ")):
            paragraph = doc.add_paragraph(style="List Bullet")
            paragraph.paragraph_format.line_spacing = 1.4
            add_inline(paragraph, stripped[2:])
            index += 1
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if m:
            paragraph = doc.add_paragraph(style="List Number")
            paragraph.paragraph_format.line_spacing = 1.4
            add_inline(paragraph, m.group(2))
            index += 1
            continue

        # 普通段落
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.first_line_indent = Cm(0)
        add_inline(paragraph, stripped)
        index += 1

    flush_table()
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Markdown → DOCX")
    parser.add_argument("--md", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    md_path = args.md if os.path.isabs(args.md) else os.path.join(ROOT, args.md)
    out_path = args.out or os.path.splitext(md_path)[0] + ".docx"
    if not os.path.isabs(out_path):
        out_path = os.path.join(ROOT, out_path)

    convert(md_path, out_path)
    size = os.path.getsize(out_path) / 1024
    print(f"已生成 {out_path}（{size:.0f} KB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
