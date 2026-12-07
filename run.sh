#!/usr/bin/env bash
# Mac / Linux launcher: sets everything up the first time, then starts the app.
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv || { echo "Python 3.10+ is required (https://www.python.org/downloads/)"; exit 1; }
  . .venv/bin/activate
  pip install --upgrade pip
  pip install -r requirements.txt
  python -m playwright install chromium
else
  . .venv/bin/activate
fi
python app.py
