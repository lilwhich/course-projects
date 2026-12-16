@echo off
rem Console launcher: keeps error messages in the window for troubleshooting.
rem For normal use, double-click the desktop shortcut instead.
cd /d "%~dp0"
title Fitness Action Analysis - starting
if not exist ".venv\Scripts\python.exe" goto nopython
".venv\Scripts\python.exe" "app.py"
set CODE=%ERRORLEVEL%
if not "%CODE%"=="0" (
    echo.
    echo [exited with code %CODE%]
    pause
)
exit /b %CODE%

:nopython
echo [ERROR] .venv\Scripts\python.exe not found
echo Create the environment first: python -m venv .venv
pause
exit /b 1
