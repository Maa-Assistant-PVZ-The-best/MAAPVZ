@echo off
setlocal
chcp 65001 >nul
rem 模型：GPT-6，思考强度：未知
title MaaPVZ 定位编辑器
set "PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo [定位编辑器] 未找到项目的 .venv，请在仓库根目录执行 python -m venv .venv 创建虚拟环境。 1>&2
    if "%~1"=="" pause
    exit /b 1
)
"%PYTHON%" -X utf8 -B "%~dp0navigation.py" %*
if errorlevel 1 (
    if "%~1"=="" pause
    exit /b 1
)
