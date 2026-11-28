"""全量语法检查：只编译，不加载 mediapipe / opencv，几秒出结果。

用于提交前的自查，以及 CI 的第一步。能过这一关，说明没有语法与缩进错误。
"""
from __future__ import annotations

import py_compile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", "venv", "build", "dist", "__pycache__", ".git", ".idea", ".vscode"}


def locate() -> list[Path]:
    files = []
    for p in ROOT.rglob("*.py"):
        if SKIP_DIRS & set(p.parts):
            continue
        files.append(p)
    return sorted(files)


def main() -> int:
    files = locate()
    failed = 0
    for f in files:
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as exc:
            failed += 1
            print(f"FAIL  {f.relative_to(ROOT)}")
            print(f"      {exc.msg.strip()}")
    print(f"\n语法检查：{len(files)} 个文件，失败 {failed} 个")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
