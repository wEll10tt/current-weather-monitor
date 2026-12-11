@echo off
rem Puts a "Weather" shortcut on your desktop. Run once.
set "TARGET=%~dp0Start Weather.bat"
powershell -NoProfile -Command ^
  "$d=[Environment]::GetFolderPath('Desktop');" ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Weather.lnk'));" ^
  "$s.TargetPath='%TARGET%'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7;" ^
  "$s.IconLocation='%~dp0assets\weather.ico'; $s.Save()"
echo Shortcut created on your desktop.
pause
