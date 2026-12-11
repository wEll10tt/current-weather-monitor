@echo off
rem One-time setup: makes a private Python environment (.venv) in this folder
rem and installs Pillow into it. Nothing is installed system-wide.
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
    echo Could not find Python 3. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)
if not exist "%~dp0.venv\Scripts\python.exe" %PY% -m venv "%~dp0.venv"
"%~dp0.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
echo.
echo Setup finished. Double-click "Start Weather.bat" to open the app.
pause
