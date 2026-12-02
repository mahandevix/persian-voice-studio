@echo off
cd /d "%~dp0"
for %%V in (3.11 3.12) do (
    py -%%V -c "import sys" >nul 2>nul
    if not errorlevel 1 (
        py -%%V scripts\launcher.py setup %*
        if errorlevel 1 pause
        exit /b
    )
)
echo Vajin requires Python 3.11. Install it from https://www.python.org/downloads/ with the Python launcher.
pause
exit /b 1
