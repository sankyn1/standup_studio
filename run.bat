@echo off
REM Windows launcher: sets everything up the first time, then starts the app.
cd /d "%~dp0"
if not exist .venv (
  python -m venv .venv || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
  python -m playwright install chromium
) else (
  call .venv\Scripts\activate.bat
)
python app.py
pause
