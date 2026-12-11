@echo off
rem Runs the automated tests. They don't use the network or your saved data.
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -m unittest discover -s tests -v
) else (
    echo Run Setup.bat first.
)
echo.
pause
