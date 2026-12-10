@echo off
setlocal
cd /d "%~dp0"

echo =========================================================
echo   Standup Studio - Local VoxCPM TTS Sidecar Server
echo   Requires Python 3.10 - 3.12 (separate from .venv 3.14)
echo =========================================================

if not exist ".venv_voxcpm\Scripts\python.exe" (
    echo Checking for Python 3.11 or 3.12...
    set "PY311="
    py -3.11 -c "import sys" >nul 2>&1 && set "PY311=py -3.11"
    if "%PY311%"=="" py -3.12 -c "import sys" >nul 2>&1 && set "PY311=py -3.12"
    if "%PY311%"=="" py -3.10 -c "import sys" >nul 2>&1 && set "PY311=py -3.10"

    if "%PY311%"=="" (
        echo Python 3.10-3.12 not found. Attempting install via winget...
        winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
        py -3.11 -c "import sys" >nul 2>&1 && set "PY311=py -3.11"
    )

    if "%PY311%"=="" (
        echo ERROR: Install Python 3.11 from python.org and re-run this script.
        pause
        exit /b 1
    )

    echo Creating isolated .venv_voxcpm environment...
    %PY311% -m venv .venv_voxcpm
    .venv_voxcpm\Scripts\python.exe -m pip install --upgrade pip
    .venv_voxcpm\Scripts\python.exe -m pip install voxcpm torch fastapi uvicorn pydantic numpy
)

echo Starting VoxCPM server at http://127.0.0.1:8080 ...
.venv_voxcpm\Scripts\python.exe tools\voxcpm_server.py --host 127.0.0.1 --port 8080
pause
