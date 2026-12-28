@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Kurulum eksik. Bu klasorde "uv sync" calistirin.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" sunucu.py
