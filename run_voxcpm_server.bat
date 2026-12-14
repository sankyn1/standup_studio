@echo off
setlocal
cd /d "%~dp0"

echo =========================================================
echo   Standup Studio - Local VoxCPM TTS Sidecar Server
echo   Requires Python 3.10 - 3.12 (separate from .venv 3.14)
echo =========================================================

if not exist ".venv_voxcpm\Scripts\python.exe" (
    echo Checking for Python 3.11 or 3.12...
    set "PY_BIN="
    py -3.11 -c "import sys" >nul 2>&1 && set "PY_BIN=py -3.11"
    if "%PY_BIN%"=="" py -3.12 -c "import sys" >nul 2>&1 && set "PY_BIN=py -3.12"
    if "%PY_BIN%"=="" py -3.10 -c "import sys" >nul 2>&1 && set "PY_BIN=py -3.10"
    if "%PY_BIN%"=="" if exist "%LocalAppData%\Programs\Python\Python311\python.exe" set "PY_BIN=%LocalAppData%\Programs\Python\Python311\python.exe"
    if "%PY_BIN%"=="" if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PY_BIN=%LocalAppData%\Programs\Python\Python312\python.exe"

    if "%PY_BIN%"=="" (
        echo Python 3.10-3.12 not found. Attempting install via winget...
        winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
        py -3.11 -c "import sys" >nul 2>&1 && set "PY_BIN=py -3.11"
    )

    if "%PY_BIN%"=="" (
        echo ERROR: Install Python 3.11 from python.org and re-run this script.
        pause
        exit /b 1
    )

    echo Creating isolated .venv_voxcpm environment...
    %PY_BIN% -m venv .venv_voxcpm
)

".venv_voxcpm\Scripts\python.exe" -c "import numpy, torch, voxcpm, fastapi, uvicorn, soundfile" >nul 2>&1
if errorlevel 1 (
    echo Installing missing VoxCPM dependencies into .venv_voxcpm...
    ".venv_voxcpm\Scripts\python.exe" -m pip install --upgrade pip
    where nvidia-smi >nul 2>&1
    if errorlevel 1 (
        echo No NVIDIA GPU detected - installing faster CPU PyTorch build...
        ".venv_voxcpm\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cpu torch torchaudio
    ) else (
        ".venv_voxcpm\Scripts\python.exe" -m pip install torch torchaudio
    )
    ".venv_voxcpm\Scripts\python.exe" -m pip install voxcpm fastapi uvicorn pydantic numpy soundfile
    if errorlevel 1 (
        echo ERROR: Failed to install VoxCPM dependencies.
        pause
        exit /b 1
    )
)

if "%VOXCPM_THREADS%"=="" set "VOXCPM_THREADS=2"
if "%VOXCPM_INTEROP_THREADS%"=="" set "VOXCPM_INTEROP_THREADS=1"
if "%VOXCPM_DEFAULT_STEPS%"=="" set "VOXCPM_DEFAULT_STEPS=6"
set "OMP_NUM_THREADS=%VOXCPM_THREADS%"
set "MKL_NUM_THREADS=%VOXCPM_THREADS%"
set "OPENBLAS_NUM_THREADS=%VOXCPM_THREADS%"

echo Starting VoxCPM server at http://127.0.0.1:7865 (threads=%VOXCPM_THREADS%, default_steps=%VOXCPM_DEFAULT_STEPS%) ...
".venv_voxcpm\Scripts\python.exe" tools\voxcpm_server.py --host 127.0.0.1 --port 7865
pause
