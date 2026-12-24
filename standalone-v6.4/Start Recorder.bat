@echo off
setlocal
cd /d "%~dp0"
title Browser Share Tool V6.4
echo.
echo Select the publishing browser:
echo   1. Microsoft Edge (recommended)
echo   2. Google Chrome
echo   3. Mozilla Firefox (tab audio may be unavailable)
echo   4. Default browser
choice /C 1234 /N /T 12 /D 1 /M "Browser [1-4] (default Edge): "
set "BROWSER=edge"
if errorlevel 4 (set "BROWSER=default") else if errorlevel 3 (set "BROWSER=firefox") else if errorlevel 2 (set "BROWSER=chrome")
where /q py
if errorlevel 1 goto try_python
py -3 -c "import sys; sys.exit(0 if sys.version_info[0] == 3 and sys.version_info[1] >= 9 else 1)" >nul 2>&1
if not errorlevel 1 goto run_py

:try_python
where /q python
if errorlevel 1 goto missing
python -c "import sys; sys.exit(0 if sys.version_info[0] == 3 and sys.version_info[1] >= 9 else 1)" >nul 2>&1
if not errorlevel 1 goto run_python

:missing
echo A working Python 3 installation, version 3.9 or newer, is required.
echo Install a supported Python 3 release from:
echo https://www.python.org/downloads/windows/
echo Then run this batch file again.
set "RC=1"
goto done

:run_py
py -3 --version
py -3 server.py --open --browser %BROWSER%
set "RC=%ERRORLEVEL%"
goto done

:run_python
python --version
python server.py --open --browser %BROWSER%
set "RC=%ERRORLEVEL%"

:done
echo.
if not "%RC%"=="0" echo Startup or server exited with code %RC%.
pause
exit /b %RC%
