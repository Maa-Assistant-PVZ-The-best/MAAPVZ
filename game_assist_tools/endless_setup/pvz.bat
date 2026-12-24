@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "EDITOR_DIR=%~dp0"
for %%I in ("%EDITOR_DIR%..\..") do set "INSTALL_ROOT=%%~fI"
set "PY=%INSTALL_ROOT%\python\python.exe"
if not exist "%PY%" if exist "%INSTALL_ROOT%\.git" set "PY=%INSTALL_ROOT%\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Bundled Python was not found in this MAAPVZ installation.
    pause
    exit /b 1
)
if /i "%~1"=="restart" (
    echo Close the running editor using its "Close backend" button, then open pvz.bat again.
    pause
    exit /b 2
)
chcp 65001 >nul
"%PY%" -X utf8 -B "%EDITOR_DIR%pvz.py" --open-browser
set "STATUS=%ERRORLEVEL%"
if not "%STATUS%"=="0" pause
exit /b %STATUS%
