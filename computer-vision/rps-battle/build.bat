@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo 还没装环境，请先双击「一键安装并启动.bat」
  pause
  exit /b 1
)

if exist build rmdir /s /q build

call :pack RPS-Host entry_host.py
if errorlevel 1 goto fail

call :pack RPS-Guest entry_guest.py
if errorlevel 1 goto fail

echo.
echo ============================================
echo   两个程序已生成在 dist 目录
echo ============================================
dir /b dist\*.exe
echo.
echo 把 RPS-Host.exe 给主机那台，RPS-Guest.exe 给从机那台。
echo 两个都拷过去也行，同一台机器可以分别试。
echo.
pause
exit /b 0

:pack
echo.
echo ========== 打包 %~1 ==========
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --noconsole ^
  --name "%~1" ^
  --paths "." ^
  --add-data "web;web" ^
  --collect-all mediapipe ^
  --collect-submodules cv2 ^
  --hidden-import aiohttp ^
  --hidden-import tkinter ^
  "%~2"
exit /b %errorlevel%

:fail
echo.
echo 打包失败，请看上面的报错
pause
exit /b 1
