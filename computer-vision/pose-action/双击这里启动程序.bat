@echo off
chcp 936 >nul
cd /d "%~dp0"
title 健身动作识别与质量分析

echo.
echo   ============================================
echo      健身动作识别与质量分析
echo   ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo   [错误] 未找到虚拟环境 .venv
    echo   请先在项目根目录执行：
    echo       python -m venv .venv
    echo       .venv\Scripts\pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

set "PY=.venv\Scripts\python.exe"

"%PY%" -c "import PySide6" >nul 2>&1
if errorlevel 1 (
    echo   [提示] 缺少界面依赖 PySide6，正在安装（约 130 MB，需数分钟）...
    "%PY%" -m pip install PySide6==6.8.0
    if errorlevel 1 (
        echo.
        echo   [错误] 安装失败，请检查网络后重试。
        pause
        exit /b 1
    )
)

echo   正在启动界面...
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" app.py
    exit /b 0
)

"%PY%" app.py
if errorlevel 1 (
    echo.
    echo   [错误] 程序异常退出，错误信息见上。
    pause
)
