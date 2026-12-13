@echo off
setlocal
cd /d "%~dp0"

echo Checking Python version...
py -3 -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto :python_version

echo Installing Message Studio desktop dependencies...
py -3 -m pip install --upgrade pip
if errorlevel 1 goto :failed
py -3 -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo Building the standalone Message Studio Windows application...
py -3 -m PyInstaller --noconfirm --clean --windowed --onefile --name "Message Studio" --icon "assets\message-studio.ico" --add-data "assets\message-studio.ico;assets" --collect-all webview --hidden-import webview.platforms.edgechromium main.py
if errorlevel 1 goto :failed

echo.
echo Build complete:
echo %CD%\dist\Message Studio.exe
echo.
pause
exit /b 0

:python_version
echo Python 3.10 or newer is required.
pause
exit /b 1

:failed
echo.
echo Build failed. Review the error above and see README.txt.
pause
exit /b 1
