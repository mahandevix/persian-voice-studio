@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if "%PVS_MANAGED_PYTHON%"=="1" goto managed
for %%V in (3.11 3.12) do (
    py -%%V -c "import venv, ensurepip" >nul 2>nul
    if not errorlevel 1 (
        py -%%V scripts\launcher.py setup %*
        if errorlevel 1 goto failed
        exit /b 0
    )
)

:managed
set "architecture=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "architecture=%PROCESSOR_ARCHITEW6432%"
if /i not "%architecture%"=="AMD64" (
    echo Automatic Python setup requires Windows x64.
    goto failed
)
set "runtime_url="
set "runtime_hash="
for /f "usebackq tokens=1,2,3" %%A in ("scripts\python-runtime.txt") do (
    if "%%A"=="x86_64-pc-windows-msvc" (
        set "runtime_url=%%B"
        set "runtime_hash=%%C"
    )
)
if not defined runtime_hash goto failed
set "runtime_root=.python-runtime"
set "runtime_dest=%runtime_root%\x86_64-pc-windows-msvc-%runtime_hash:~0,12%"
set "runtime_python=%runtime_dest%\python.exe"
if exist "%runtime_python%" goto launch

set "runtime_stage=%runtime_root%\.bootstrap-%RANDOM%-%RANDOM%"
mkdir "%runtime_stage%" || goto failed
set "runtime_archive=%runtime_stage%\python.tar.gz"
echo Downloading Python for Vajin ^(about 49 MB^)...
curl.exe --fail --location --retry 2 --output "%runtime_archive%" "%runtime_url%" || goto failed
powershell.exe -NoProfile -NonInteractive -Command "if ((Get-FileHash -LiteralPath $env:runtime_archive -Algorithm SHA256 -ErrorAction Stop).Hash -ne $env:runtime_hash) { exit 1 }" || goto failed
tar.exe -xzf "%runtime_archive%" -C "%runtime_stage%" || goto failed
"%runtime_stage%\python\python.exe" -c "import venv, ensurepip" || goto failed
powershell.exe -NoProfile -NonInteractive -Command "[IO.Directory]::Move($env:runtime_stage + '\python', $env:runtime_dest)"
if not exist "%runtime_python%" goto failed
rmdir /s /q "%runtime_stage%"

:launch
"%runtime_python%" scripts\launcher.py setup %*
if errorlevel 1 goto failed
exit /b 0

:failed
if defined runtime_stage if exist "%runtime_stage%" rmdir /s /q "%runtime_stage%"
echo Vajin setup could not finish. Check the message above and reopen setup.bat to try again.
if not defined CI pause
exit /b 1
