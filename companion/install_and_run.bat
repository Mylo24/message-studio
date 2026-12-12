@echo off
cd /d "%~dp0"
py -3 -m pip install --upgrade pip
py -3 -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installation failed. Make sure Python 3 is installed and added to PATH.
  pause
  exit /b 1
)
py -3 server.py
pause
