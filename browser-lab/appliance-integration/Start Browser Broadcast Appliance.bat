@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0system\python\pythonw.exe" (
  echo Extract the complete Browser Broadcast Appliance folder before starting.
  pause
  exit /b 1
)
start "" "%~dp0system\python\pythonw.exe" "%~dp0system\appliance.py"
