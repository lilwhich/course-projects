"""生成 `源代码/00-代码导读.md`：读代码的导读，含每个函数的实际行号。

行号由脚本现扫现写，不用手抄——注释增删后重跑一次即可，
不会出现「文档写 78 行、实际在 92 行」这种尴尬。

用法：
    .venv\\Scripts\\python.exe tools/_make_walkthrough_readme.py
"""

from __future__ import annotations

import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.join(ROOT, "源代码")

# 阅读顺序 + 每个文件一句话（顺序也是讲给老师听的顺序）
ORDER: list[tuple[str, str, str]] = [
    ("pose_estimator.py", "第 1 讲 · 感知层",
     "一帧图 → 33 个关键点。整个项目的输入边界，也是唯一依赖 MediaPipe 的文件。"),
    ("features.py", "第 3 讲 · 角度", "关键点 → 关节角度。全项目第一条铁律在这里：先乘宽高还原像素。"),
    ("smoothing.py", "第 2 讲 · 平滑", "去抖动。中值去单帧尖峰，均值 + σ 截断去离群，两层不能混。"),
    ("counter.py", "第 5 讲 · 计数", "双阈值迟滞状态机。为什么单阈值会把一次深蹲数成三次。"),
    ("adaptive.py", "第 4 讲 · 自适应阈值", "不预设角度，从本段活动范围里按比例定阈值。两个实测反例支撑这个设计。"),
    ("quality.py", "第 7 讲 · 分段与评分", "切出每一次动作、每项指标打分、加权求总分、定等级。"),
    ("analysis.py", "第 8 讲 · 主入口", "★ 被要求「打开主代码」就看这个。六件事在一处串完。"),
    ("config.py", "配置层", "所有阈值从 JSON 读。加动作不改代码的基础设施。"),
    ("pipeline.py", "管线", "读帧 + 推理 + 画骨架。离线、实时、成片渲染共用同一个 step()。"),
    ("skeleton.py", "支撑件", "画骨架与画面文字。注意画面里只能写 ASCII。"),
    ("landmarks_io.py", "支撑件", "关键点存 CSV。调参时省掉九成重复推理。"),
    ("video_source.py", "支撑件", "摄像头与视频文件统一成一个接口。"),
]

# 四处最该讲的地方（函数名 → 一句话）
HOTSPOTS: list[tuple[str, str, str]] = [
    ("features.py", "to_pixel_coords", "归一化坐标不能直接算角度——失真中位 27.5°，阈值可行区间只有 86.5°"),
    ("counter.py", "run", "状态转移无条件执行，闸门只拦事件：改状态会拖动分段与评分"),
    ("quality.py", "decide_informative", "无信息量不计分，但只能发现「测不出差异」，发现不了「测错」"),
    ("analysis.py", "analyse", "整条链路六十行，从角度到评分一次看完"),
]


def outline(path: str) -> list[tuple[int, str, str]]:
    """返回 [(行号, 类型, 名字)]，顶层函数与类，类的方法以「类.方法」列出。"""
    with io.open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    items: list[tuple[int, str, str]] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            items.append((node.lineno, "def", node.name))
        elif isinstance(node, ast.ClassDef):
            items.append((node.lineno, "class", node.name))
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef):
                    items.append((sub.lineno, "method", f"{node.name}.{sub.name}"))
    return items


def find_line(path: str, name: str) -> int | None:
    for line, _kind, item in outline(path):
        # 支持「函数名」与「类.方法」两种写法
        if item == name or item.endswith("." + name):
            return line
    return None


def main() -> int:
    lines: list[str] = []
    lines.append("# 代码导读\n")
    lines.append("这是一份**带讲解注释的代码副本**，供逐行阅读与答辩前准备。\n")
    lines.append("| 项 | 说明 |")
    lines.append("|---|---|")
    lines.append("| 它与 `src/` 的关系 | 内容完全同步：可执行代码**零改动**，只多了注释与说明文字 |")
    lines.append("| 能不能直接跑 | 能。把本目录加进 `sys.path` 即可，结果与 `src/` 逐位一致 |")
    lines.append("| 正式运行用哪个 | 仍用 `src/`。本目录是「读」的版本，改动请改 `src/` |")
    lines.append("")

    lines.append("## 在 PyCharm 里打开\n")
    lines.append("双击本目录下的 `双击用PyCharm打开.bat`，或者：")
    lines.append("")
    lines.append("```")
    lines.append("PyCharm → File → Open → 选到本目录（mediapipe\\主代码）→ 信任项目")
    lines.append("```")
    lines.append("")
    lines.append("打开后若 `import features` 这类扁平导入标红：右键本目录 → "
                 "Mark Directory as → Sources Root。一次即可，之后不再需要。\n")

    lines.append("## 阅读顺序\n")
    lines.append("按这个顺序读，每一步只依赖上一步的结论，不会跳。\n")
    lines.append("| 序 | 文件 | 这一讲讲什么 |")
    lines.append("|---|---|---|")
    for index, (name, title, desc) in enumerate(ORDER, start=1):
        lines.append(f"| {index} | `{name}`<br>{title} | {desc} |")
    lines.append("")

    lines.append("## 四处最该讲的地方\n")
    lines.append("被追问时，多半落在这四段。直接跳到对应行号。\n")
    lines.append("| 文件 | 函数 | 行号 | 要点 |")
    lines.append("|---|---|---|---|")
    for name, func, point in HOTSPOTS:
        line = find_line(os.path.join(DST, name), func)
        lines.append(f"| `{name}` | `{func}()` | {line if line else '—'} | {point} |")
    lines.append("")

    lines.append("## 每个文件的函数索引\n")
    lines.append("行号为本副本的实际行号（注释已计入）。\n")
    for name, title, _desc in ORDER:
        path = os.path.join(DST, name)
        items = outline(path)
        if not items:
            continue
        lines.append(f"### `{name}` —— {title}\n")
        lines.append("| 行号 | 定义 |")
        lines.append("|---|---|")
        for line, kind, item in items:
            suffix = "()" if kind in ("def", "method") else ""
            lines.append(f"| {line} | `{item}{suffix}` |")
        lines.append("")

    lines.append("## 一句话记住整条链路\n")
    lines.append("```")
    lines.append("视频 → 33 个关键点 → 关节角度 → 平滑 → 计数 → 分段 → 评分")
    lines.append("```")
    lines.append("")
    lines.append("七个箭头，七步。每一步只干一件事，所以每一步都不长。\n")
    lines.append("其中第 3 步（角度）决定**量得准不准**，第 5 步（计数）决定**数得对不对**——"
                 "这两步是核心。\n")

    out_path = os.path.join(DST, "00-代码导读.md")
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines))
    print(f"已生成 {out_path}（{len(lines)} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
