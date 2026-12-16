"""把课程报告正文（Markdown）转成可用于 docx 的 HTML。

只实现报告用得到的语法：标题、段落、无序/有序列表、表格、代码块、
行内粗体与行内代码。不做通用 Markdown 兼容。

用法：
    .venv\\Scripts\\python.exe tools\\md_to_report_html.py ^
        --md docs\\课程报告正文.md --out output\\_report\\report.html
"""

from __future__ import annotations

import argparse
import html
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CSS = """
@page { size: A4; margin: 2.4cm 2.4cm 2.2cm 2.4cm; }
body { font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
       font-size: 10.5pt; line-height: 1.75; color: #1f2328; }
.cover { text-align: center; padding-top: 90pt; }
.cover .ctitle { font-size: 24pt; font-weight: 700; color: #14395e; line-height: 1.5; }
.cover .csub { font-size: 15pt; color: #35506d; margin-top: 26pt; letter-spacing: 6pt; }
.cover .cmeta { font-size: 11pt; color: #4a5561; margin-top: 12pt; }
.cover .cinfo { margin: 70pt auto 0; border-collapse: collapse; font-size: 11pt; }
.cover .cinfo td { border: none; padding: 8pt 12pt; color: #4a5561; }
.cover .cinfo td.v { border-bottom: 1px solid #9aa5b1; min-width: 120pt; }
h1 { font-size: 17pt; color: #14395e; margin: 26pt 0 12pt;
     border-bottom: 2px solid #2f6feb; padding-bottom: 6pt; }
h2 { font-size: 13pt; color: #1c4b78; margin: 20pt 0 8pt;
     border-left: 4px solid #2f6feb; padding-left: 8pt; }
h3 { font-size: 11.5pt; color: #24435f; margin: 14pt 0 6pt; }
p { margin: 7pt 0; text-align: justify; }
ul, ol { margin: 6pt 0 6pt 18pt; padding: 0; }
li { margin: 4pt 0; }
table { border-collapse: collapse; width: 100%; margin: 9pt 0; font-size: 9.5pt; }
th, td { border: 1px solid #b9c2cc; padding: 5pt 7pt; }
th { background: #eef2f7; color: #14395e; font-weight: 600; text-align: center; }
td { text-align: left; }
pre { background: #f4f6f8; border: 1px solid #dde3e9; border-radius: 3pt;
      padding: 8pt 10pt; font-family: Consolas, "Courier New", monospace;
      font-size: 9pt; line-height: 1.5; white-space: pre-wrap; }
code { font-family: Consolas, "Courier New", monospace; font-size: 9.5pt;
       background: #f0f3f6; padding: 0 3pt; border-radius: 2pt; }
strong { color: #14395e; }
hr { border: none; border-top: 1px solid #dde3e9; margin: 16pt 0; }
p.figure { text-align: center; margin: 14pt 0 4pt; }
p.figcap { text-align: center; color: #5b6b7c; font-size: 9pt; margin: 0 0 16pt; }
.note { color: #6b7785; font-size: 9.5pt; }
.notice { border: 1.5pt solid #c2410c; background: #fff8f1; padding: 18pt 20pt; }
.notice h2 { color: #9a3412; border-left-color: #c2410c; margin-top: 4pt; }
.notice h3 { color: #9a3412; }
.notice p, .notice li { font-size: 10pt; line-height: 1.7; }
blockquote { margin: 10pt 0; padding: 8pt 14pt; border-left: 3pt solid #2f6feb;
             background: #f5f8fd; }
blockquote p { margin: 5pt 0; }
"""


def inline(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


def is_table_sep(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells)


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_notice(md_text: str) -> str:
    """把说明页的 Markdown 片段转成 HTML，只认标题、列表、段落。"""
    lines = [line.strip() for line in md_text.split("\n")]
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line:
            index += 1
            continue
        if line.startswith("### "):
            out.append(f"<h3>{inline(line[4:])}</h3>")
            index += 1
            continue
        if line.startswith("## "):
            out.append(f"<h2>{inline(line[3:])}</h2>")
            index += 1
            continue
        if line.startswith("- "):
            items = []
            while index < len(lines) and lines[index].startswith("- "):
                items.append(f"<li>{inline(lines[index][2:])}</li>")
                index += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        out.append(f"<p>{inline(line)}</p>")
        index += 1
    return "".join(out)


def convert(md_text: str, cover: bool = True, notice: str = "", base_dir: str = "") -> str:
    lines = md_text.split("\n")
    out: list[str] = []
    index = 0
    cover_done = False

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        # 代码块
        if stripped.startswith("```"):
            index += 1
            block = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            index += 1
            # 内联写字体：html4docx 只解析元素的 style 属性，不解析 CSS 类规则，
            # 仅写 <pre> 时 Word 里会退回正文字体，代码缩进跟着歪。
            out.append(
                '<pre style="font-family: Consolas, monospace;">'
                + html.escape("\n".join(block))
                + "</pre>"
            )
            continue

        # 图片：![图注](相对路径) —— 相对路径按 md 所在目录解析成绝对路径，
        # 因为输出 HTML 落在 output/_report/ 下，相对路径会断。
        image_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", stripped)
        if image_match:
            caption, rel = image_match.group(1), image_match.group(2)
            abs_path = os.path.normpath(os.path.join(base_dir or ROOT, rel)).replace("\\", "/")
            out.append(f'<p class="figure"><img src="{abs_path}" width="580"></p>')
            if caption:
                out.append(f'<p class="figcap">{inline(caption)}</p>')
            index += 1
            continue

        # 表格
        if stripped.startswith("|") and index + 1 < len(lines) and is_table_sep(lines[index + 1]):
            header = split_row(line)
            index += 2
            body = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                body.append(split_row(lines[index]))
                index += 1
            parts = ["<table><thead><tr>"]
            parts += [f"<th>{inline(c)}</th>" for c in header]
            parts.append("</tr></thead><tbody>")
            for row in body:
                parts.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
            parts.append("</tbody></table>")
            out.append("".join(parts))
            continue

        # 标题：md 的 ## 是章（HTML h1 / Word 标题1），### 是小节（HTML h2 / Word 标题2）
        if stripped.startswith("### "):
            out.append(f"<h2>{inline(stripped[4:])}</h2>")
            index += 1
            continue
        if stripped.startswith("## "):
            out.append(f"<h1>{inline(stripped[3:])}</h1>")
            index += 1
            continue
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            if cover and not cover_done:
                out.append(
                    '<div class="cover">'
                    f'<div class="ctitle">{inline(title)}</div>'
                    '<div class="csub">课程设计报告</div>'
                    '<div class="cmeta">动作范围：深蹲 · 俯卧撑 · 引体向上</div>'
                    '<div class="cmeta">2026 年 10 月</div>'
                    '<table class="cinfo">'
                    '<tr><td>姓　名</td><td class="v"></td><td>学　号</td><td class="v"></td></tr>'
                    '<tr><td>班　级</td><td class="v"></td><td>指导教师</td><td class="v"></td></tr>'
                    '</table></div>'
                    '<div style="page-break-after: always;"></div>'
                )
                cover_done = True
                index += 1
                # 封面已含副标题、动作范围与日期，跳过 md 里紧随其后的同名行
                while index < len(lines):
                    rest = lines[index].strip()
                    if (not rest or rest == "---" or rest.startswith("**课程设计报告")
                            or rest.startswith("动作范围")):
                        index += 1
                        continue
                    break
                if notice:
                    out.append('<div class="notice">' + notice
                               + '</div><div style="page-break-after: always;"></div>')
                continue

            out.append(f"<h1>{inline(title)}</h1>")
            index += 1
            continue

        # 引用块：用来标「这段是要念出口的话」，单独成块、留边距
        if stripped.startswith(">"):
            raw: list[str] = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                raw.append(lines[index].strip()[1:].strip())
                index += 1
            # 引用块内部单独一个 > 表示分段
            blocks: list[str] = []
            buf: list[str] = []
            for piece in raw:
                if piece:
                    buf.append(piece)
                elif buf:
                    blocks.append("<p>" + inline("".join(buf)) + "</p>")
                    buf = []
            if buf:
                blocks.append("<p>" + inline("".join(buf)) + "</p>")
            out.append('<blockquote>' + "".join(blocks) + '</blockquote>')
            continue

        # 分割线
        if stripped == "---":
            index += 1
            continue

        # 列表
        if re.match(r"^[-*] ", stripped):
            items = []
            while index < len(lines) and re.match(r"^[-*] ", lines[index].strip()):
                items.append(f"<li>{inline(lines[index].strip()[2:])}</li>")
                index += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\d+\. ", stripped):
            items = []
            while index < len(lines) and re.match(r"^\d+\. ", lines[index].strip()):
                text = re.sub(r"^\d+\. ", "", lines[index].strip())
                items.append(f"<li>{inline(text)}</li>")
                index += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        # 空行
        if not stripped:
            index += 1
            continue

        # 段落（合并连续行）
        para = [stripped]
        index += 1
        while index < len(lines):
            nxt = lines[index].strip()
            if (not nxt or nxt.startswith("#") or nxt.startswith("|")
                    or nxt.startswith("```") or re.match(r"^[-*] |^\d+\. ", nxt)
                    or nxt == "---"):
                break
            para.append(nxt)
            index += 1
        out.append(f"<p>{inline(''.join(para))}</p>")

    return ("<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            f"<style>{CSS}</style></head><body>" + "".join(out) + "</body></html>")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--md", default="docs/课程报告正文.md")
    parser.add_argument("--out", default="output/_report/report.html")
    parser.add_argument("--no-cover", action="store_true")
    parser.add_argument("--notice", default="",
                        help="说明页 Markdown 文件（相对项目根），插在封面之后独立成页")
    args = parser.parse_args()

    md_path = os.path.join(ROOT, args.md)
    out_path = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    with io.open(md_path, encoding="utf-8") as handle:
        md_text = handle.read()
    notice_html = ""
    if args.notice:
        with io.open(os.path.join(ROOT, args.notice), encoding="utf-8") as handle:
            notice_html = render_notice(handle.read())
    html_text = convert(md_text, cover=not args.no_cover, notice=notice_html,
                        base_dir=os.path.dirname(md_path))
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(html_text)

    tables = html_text.count("<table>")
    print(f"已生成 {out_path}")
    print(f"段落 {html_text.count('<p>')} 个，表格 {tables} 张，标题 "
          f"{html_text.count('<h2>') + html_text.count('<h3>')} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
