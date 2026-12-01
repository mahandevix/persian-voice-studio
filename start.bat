@echo off
cd /d "%~dp0"
if not exist ".venv-web\.studio-ready" goto setup
if not exist ".venv-web\Scripts\python.exe" goto setup
".venv-web\Scripts\python.exe" scripts\launcher.py start
if errorlevel 1 pause
exit /b
:setup
call setup.bat
exit /b
