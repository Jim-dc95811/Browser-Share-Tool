@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0system\python\pythonw.exe" (
  echo Extract the complete The Screen Transporter folder before starting.
  pause
  exit /b 1
)
start "" "%~dp0system\python\pythonw.exe" "%~dp0system\appliance.py"
