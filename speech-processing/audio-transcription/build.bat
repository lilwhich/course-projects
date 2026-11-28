@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 在项目目录下重建单文件 exe：dist\AudioTranscribe.exe
rem 需要已装 Python 3.9+；首次运行会创建 .venv 并安装依赖。

set PY=.venv\Scripts\python.exe

if not exist "%PY%" (
    echo [1/3] 创建虚拟环境 ...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if not exist "%PY%" (
        echo 创建虚拟环境失败：未找到 Python，请先安装 Python 3.9 以上版本。
        pause
        exit /b 1
    )
)

echo [2/3] 安装依赖 ...
"%PY%" -m pip install -q --upgrade pip
"%PY%" -m pip install -q -r requirements.txt pyinstaller
if errorlevel 1 (
    echo 依赖安装失败。
    pause
    exit /b 1
)

echo [3/3] 打包 ...
"%PY%" -m PyInstaller --noconfirm --onefile --console --name AudioTranscribe ^
    --collect-all faster_whisper --collect-all ctranslate2 --collect-all av ^
    录音转文字.py
if errorlevel 1 (
    echo 打包失败。
    pause
    exit /b 1
)

echo.
echo 完成：dist\AudioTranscribe.exe
echo 用法示例：dist\AudioTranscribe.exe 录音.m4a
pause
