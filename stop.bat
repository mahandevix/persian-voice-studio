@echo off
cd /d "%~dp0"
if not exist ".venv-web\Scripts\python.exe" (
  echo Run setup first.
  exit /b 1
)
".venv-web\Scripts\python.exe" scripts\launcher.py stop
if errorlevel 1 pause
