"""校验讲解副本与源码的**可执行代码**完全一致。

加注释这件事的底线是：除了注释与 docstring 的文字，一行代码都不能变。
所以校验分两步：
    ① 剥掉模块/类/函数三层 docstring，比对语法树 —— 必须完全相同
    ② 单独统计 docstring 被补写的数量 —— 只作信息报告，不算失败

为什么要把 docstring 排除在外？
    docstring 在语法树里是字符串常量，改一个字就会让 AST 不同。
    但它是写给人看的说明，不是可执行逻辑。
    把两者分开验，结论才准确：代码没动、说明变多了。

用法：
    .venv\\Scripts\\python.exe tools/_verify_notes_identical.py
"""

from __future__ import annotations

import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DST = os.path.join(ROOT, "源代码")


def _strip_docstring(node: ast.AST) -> ast.AST:
    """去掉一个节点 body 里打头的字符串常量（即 docstring）。"""
    body = getattr(node, "body", None)
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        node.body = body[1:]
    return node


class StripDocstrings(ast.NodeTransformer):
    def visit_Module(self, node):          # noqa: N802
        self.generic_visit(node)
        return _strip_docstring(node)

    def visit_ClassDef(self, node):        # noqa: N802
        self.generic_visit(node)
        return _strip_docstring(node)

    def visit_FunctionDef(self, node):     # noqa: N802
        self.generic_visit(node)
        return _strip_docstring(node)

    def visit_AsyncFunctionDef(self, node):  # noqa: N802
        self.generic_visit(node)
        return _strip_docstring(node)


def normalized(path: str) -> str:
    with io.open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    return ast.dump(StripDocstrings().visit(tree))


def count_docstrings(path: str) -> int:
    with io.open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    total = 0
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(body, list) and body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            total += 1
    return total


def main() -> int:
    names = sorted(n for n in os.listdir(DST) if n.endswith(".py"))
    if not names:
        print("讲解目录里没有 .py 文件")
        return 1

    bad: list[str] = []
    for name in names:
        src_path = os.path.join(SRC, name)
        dst_path = os.path.join(DST, name)
        if not os.path.isfile(src_path):
            bad.append(f"{name}（源码里没有对应文件）")
            continue
        try:
            same = normalized(src_path) == normalized(dst_path)
        except SyntaxError as exc:
            bad.append(f"{name}（语法错误：{exc}）")
            continue

        with io.open(src_path, encoding="utf-8") as h1, io.open(dst_path, encoding="utf-8") as h2:
            lines_src = len(h1.read().splitlines())
            lines_dst = len(h2.read().splitlines())
        docs = count_docstrings(dst_path)

        if same:
            print(f"  OK   {name:<20} {lines_src:>4} 行 → {lines_dst:>4} 行"
                  f"（+{lines_dst - lines_src}，docstring {docs} 段）")
        else:
            bad.append(name)
            print(f"  DIFF {name:<20} 可执行代码不一致")

    print()
    if bad:
        print(f"有 {len(bad)} 个文件不一致：{', '.join(bad)}")
        return 1
    print(f"全部 {len(names)} 个文件：剥离 docstring 后语法树逐一相同，可执行代码零改动。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
