@echo off
setlocal
cd /d "%~dp0"
title Remote Edge Server - Browser Recorder V6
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
py -3 server.py --open
set "RC=%ERRORLEVEL%"
goto done

:run_python
python --version
python server.py --open
set "RC=%ERRORLEVEL%"

:done
echo.
if not "%RC%"=="0" echo Startup or server exited with code %RC%.
pause
exit /b %RC%
