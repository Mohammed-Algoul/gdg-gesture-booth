@echo off
setlocal
rem ==========================================================================
rem  GDG Face Puzzle - one-click launcher for Windows
rem  1st run: creates .venv and installs requirements (needs internet ONCE).
rem  Later runs: starts the game directly (works offline).
rem  Extra options are passed through, e.g.:  run_windows.bat --camera 1
rem ==========================================================================
cd /d "%~dp0"
title GDG Face Puzzle

if exist ".venv\Scripts\python.exe" goto :check_deps

echo [setup] Looking for Python 3.10 - 3.13 ...
set "PYCMD="
for %%V in (3.12 3.13 3.11 3.10) do (
    if not defined PYCMD (
        py -%%V -c "import sys" >nul 2>&1 && set "PYCMD=py -%%V"
    )
)
if not defined PYCMD (
    python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1 && set "PYCMD=python"
)
if not defined PYCMD (
    echo.
    echo [ERROR] Python 3.10 - 3.13 was not found.
    echo         Install Python 3.12 from https://www.python.org/downloads/windows/
    echo         and tick "Add python.exe to PATH" during installation. Then run this file again.
    echo.
    pause
    exit /b 1
)
echo [setup] Using: %PYCMD%
%PYCMD% -m venv .venv
if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    pause
    exit /b 1
)

:check_deps
rem Install / update packages only when requirements.txt changed since the last install.
fc /b requirements.txt ".venv\installed-requirements.txt" >nul 2>&1
if not errorlevel 1 goto :run
echo [setup] Installing packages (first run only, a few minutes) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --disable-pip-version-check -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo [ERROR] Package installation failed. Check the internet connection and run this file again.
    pause
    exit /b 1
)
copy /y requirements.txt ".venv\installed-requirements.txt" >nul

:run
rem Models are bundled; this only downloads them if they are missing.
".venv\Scripts\python.exe" scripts\download_models.py >nul 2>&1
rem Rebuild the generated frame if assets\gdg_logo.png was added (never touches an official frame).
".venv\Scripts\python.exe" scripts\make_frame.py --auto
echo [run] Starting GDG Face Puzzle ...   (Q or Esc to quit)
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo [ERROR] The game stopped with an error - see the messages above.
    pause
)
endlocal
