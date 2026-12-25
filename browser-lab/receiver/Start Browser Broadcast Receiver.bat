@echo off
setlocal
cd /d "%~dp0system\runtime"
if not exist bst_receiver.exe (
  echo Receiver runtime missing. Extract the entire ZIP first.
  pause
  exit /b 1
)
icacls "." /grant "*S-1-15-2-2:(OI)(CI)(RX)" >nul
if errorlevel 1 (
  echo Unable to prepare the Chromium sandbox runtime.
  pause
  exit /b 1
)
start "" /min "%CD%\bst_receiver.exe"
