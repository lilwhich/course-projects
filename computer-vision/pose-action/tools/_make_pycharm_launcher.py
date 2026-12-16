"""生成 `主代码/双击用PyCharm打开.bat`（GBK 编码，cmd 下手写中文不乱码）。

为什么单独写一个脚本生成？
    bat 里既有反斜杠路径、又有中文提示，直接用 shell 内联命令拼字符串
    会被各层转义规则吃掉，最后写出来的路径是坏的。
    先落成一个 .py，再让它去写文件，转义只经过 python 一层，可控。

用法：
    .venv\\Scripts\\python.exe tools/_make_pycharm_launcher.py
"""

from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "源代码", "双击用PyCharm打开.bat")

# PyCharm 的安装路径。换机器时要改这里。
# 本机是从 AppData\\Local\\JetBrains\\PyCharm2024.3\\.home 里读出来的，
# 开始菜单那份快捷方式指向的路径已经失效，别按它找。
PYCHARM = r"C:\Users\l\Desktop\python\PyCharm 2024.3.4\bin\pycharm64.exe"

BAT = "\r\n".join([
    "@echo off",
    "chcp 936 >nul",
    "title 用 PyCharm 打开主代码",
    'set "PYCHARM=' + PYCHARM + '"',
    "",
    'if not exist "%PYCHARM%" (',
    "    echo.",
    "    echo   [错误] 未找到 PyCharm",
    "    echo   期望路径：%PYCHARM%",
    "    echo.",
    "    echo   请手动打开 PyCharm，File - Open，选中本目录。",
    "    echo.",
    "    pause",
    "    exit /b 1",
    ")",
    "",
    "echo.",
    "echo   正在用 PyCharm 打开：%~dp0",
    "echo   首次打开会提示是否信任项目，选「信任」即可。",
    "echo.",
    'start "" "%PYCHARM%" "%~dp0."',
    "exit /b 0",
    "",
])


def main() -> int:
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, "w", encoding="gbk", newline="") as handle:
        handle.write(BAT)
    size = os.path.getsize(TARGET)
    print(f"已写入 {TARGET}（{size} 字节，GBK 编码）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
