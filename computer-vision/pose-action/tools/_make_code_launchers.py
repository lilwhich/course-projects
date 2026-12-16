# -*- coding: utf-8 -*-
"""生成「源代码」的两个启动脚本：目录内一份、桌面一份。

设计为双保险——先用资源管理器打开目录（必定成功），再尝试用 PyCharm 打开。
只依赖 PyCharm 的话，一旦习惯的 IDE 路径变动或实例锁冲突，老师面前就打不开。
bat 以 GBK 写入并在首行 chcp 936，否则 cmd 默认代码页下中文提示变乱码。
"""
from __future__ import annotations

import io
import os

DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
PROJECT = os.path.join(DESKTOP, "mediapipe")
CODE_DIR = os.path.join(PROJECT, "源代码")
PYCHARM = os.path.join(DESKTOP, "python", "PyCharm 2024.3.4", "bin", "pycharm64.exe")

TEMPLATE = r'''@echo off
chcp 936 >nul
title 健身动作识别 - 查看源代码

set "CODE={code_dir}"
set "PYCHARM={pycharm}"

if not exist "%CODE%" (
    echo.
    echo   [错误] 未找到源代码目录：
    echo   %CODE%
    echo.
    pause
    exit /b 1
)

echo.
echo   源代码目录：%CODE%
echo.
echo   已打开文件夹。目录里第一个文件是「00-先看我.txt」。
echo.

start "" explorer "%CODE%"

if exist "%PYCHARM%" (
    echo   正在用 PyCharm 打开同一目录，请稍候……
    start "" "%PYCHARM%" "%CODE%"
) else (
    echo   [提示] 未找到 PyCharm，可直接在已打开的文件夹里查看源码。
)
exit /b 0
'''


def write(path: str) -> None:
    text = TEMPLATE.format(code_dir=CODE_DIR, pycharm=PYCHARM)
    io.open(path, "w", encoding="gbk", newline="\r\n").write(text)
    print(f"写入 {path}（{len(text)} 字符）")


def main() -> None:
    write(os.path.join(CODE_DIR, "双击用PyCharm打开.bat"))
    write(os.path.join(DESKTOP, "健身动作识别-源代码.bat"))


if __name__ == "__main__":
    main()
