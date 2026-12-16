@echo off
chcp 936 >nul
title 健身动作识别 - 查看源代码

set "CODE=C:\Users\l\Desktop\mediapipe\源代码"
set "PYCHARM=C:\Users\l\Desktop\python\PyCharm 2024.3.4\bin\pycharm64.exe"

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
