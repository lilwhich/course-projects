@echo off
chcp 65001 >nul
title 石头剪刀布 · 一键安装并启动
cd /d "%~dp0"

echo ============================================
echo    石头 · 剪刀 · 布   环境安装
echo ============================================
echo.

rem ---------- 1. 找 Python 3.12 ----------
set "PY="
py -3.12 -V >nul 2>&1
if not errorlevel 1 set "PY=py -3.12"

if not defined PY (
  python -V 2>nul | findstr "3.12" >nul
  if not errorlevel 1 set "PY=python"
)

if not defined PY (
  echo [X] 没有找到 Python 3.12
  echo.
  echo     MediaPipe 目前只支持 Python 3.9 ~ 3.12，3.13 及以上不行。
  echo     装一个 3.12 之后再运行本脚本：
  echo     https://www.python.org/downloads/release/python-3129/
  echo.
  echo     安装时务必勾选 "Add python.exe to PATH"。
  echo.
  pause
  exit /b 1
)

echo [1/3] 解释器：%PY%
%PY% -V

rem ---------- 2. 虚拟环境 ----------
if exist ".venv\Scripts\python.exe" (
  echo [2/3] 虚拟环境已存在，跳过创建
) else (
  echo [2/3] 创建虚拟环境 .venv
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [X] 创建虚拟环境失败
    pause
    exit /b 1
  )
)

rem ---------- 3. 装依赖 ----------
echo [3/3] 安装依赖（首次约 5~10 分钟，中途别关窗）
echo.
.venv\Scripts\python.exe -m pip install --upgrade pip -i https://mirrors.aliyun.com/pypi/simple --quiet
.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple --timeout 180

if errorlevel 1 (
  echo.
  echo [X] 依赖安装失败，换个网络环境再试一次
  pause
  exit /b 1
)

echo.
echo ============================================
echo    安装完成，正在启动
echo ============================================
echo.

.venv\Scripts\python.exe main.py

echo.
echo 程序已退出。
pause
