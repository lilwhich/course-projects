@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 重建两个单文件 exe：dist\ClassroomMaster.exe 与 dist\ClassroomEdge.exe
rem 前提：models\ 下已放好 yunet.onnx 与 face_recognition_sface_2021dec.onnx
rem       （下载地址与校验值见 README.md 第 1 步）

set PY=.venv\Scripts\python.exe

if not exist "models\yunet.onnx" (
    echo [ERROR] 缺少 models\yunet.onnx，先按 README 第 1 步下载模型。
    pause
    exit /b 1
)
if not exist "models\face_recognition_sface_2021dec.onnx" (
    echo [ERROR] 缺少 models\face_recognition_sface_2021dec.onnx，先按 README 第 1 步下载模型。
    pause
    exit /b 1
)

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

echo [3/3] 打包主机端 ...
"%PY%" -m PyInstaller --noconfirm --onefile --console --name ClassroomMaster ^
    --add-data "models;models" --add-data "master/board.html;master" ^
    --collect-submodules common --hidden-import edge.recognize entry_master.py
if errorlevel 1 (
    echo 主机端打包失败。
    pause
    exit /b 1
)

echo [3/3] 打包从机端 ...
"%PY%" -m PyInstaller --noconfirm --onefile --console --name ClassroomEdge ^
    --add-data "models;models" ^
    --collect-submodules common --hidden-import edge.recognize entry_edge.py
if errorlevel 1 (
    echo 从机端打包失败。
    pause
    exit /b 1
)

echo.
echo 完成：dist\ClassroomMaster.exe 与 dist\ClassroomEdge.exe
echo 主机直接双击 ClassroomMaster.exe；从机执行 ClassroomEdge.exe --role out
pause
