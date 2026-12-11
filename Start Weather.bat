@echo off
rem Starts the Weather app using the private Python environment in this folder.
rem If it isn't set up yet, run "Setup.bat" once first.
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0WeatherApp.pyw"
    exit /b
)
echo The Weather app isn't set up yet. Running Setup.bat first...
call "%~dp0Setup.bat"
if exist "%~dp0.venv\Scripts\pythonw.exe" start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0WeatherApp.pyw"
