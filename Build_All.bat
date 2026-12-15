@echo off
setlocal
cd /d "%~dp0"
if not exist ".build_venv\Scripts\python.exe" (
    echo [ERROR] Build venv not found at .build_venv
    pause
    exit /b 1
)
".build_venv\Scripts\python.exe" "build.py"
echo.
pause
