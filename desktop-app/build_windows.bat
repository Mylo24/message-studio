@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==============================================
echo Building the native Message Studio desktop app
echo ==============================================
echo.

if not exist "main.py" (
  echo ERROR: desktop-app\main.py is missing.
  goto :failed
)
if not exist "requirements.txt" (
  echo ERROR: desktop-app\requirements.txt is missing.
  goto :failed
)
if not exist "assets\message-studio.ico" (
  echo ERROR: Required icon is missing:
  echo %CD%\assets\message-studio.ico
  echo Re-extract this ZIP into the project root and try again.
  goto :failed
)

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python Launcher py.exe was not found.
  echo Install Python 3.10 or newer with the Python Launcher enabled.
  goto :failed
)

echo Checking Python version...
py -3 -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 goto :python_version

echo.
echo Installing desktop dependencies...
py -3 -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo Removing previous build output...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "Message Studio.spec" del /q "Message Studio.spec"

echo.
echo Building Message Studio.exe...
py -3 -m PyInstaller --noconfirm --clean --windowed --onefile --name "Message Studio" --icon "assets\message-studio.ico" --add-data "assets\message-studio.ico;assets" --collect-all webview --hidden-import webview.platforms.edgechromium --hidden-import win32crypt main.py
if errorlevel 1 goto :failed

if not exist "dist\Message Studio.exe" (
  echo ERROR: PyInstaller completed but the EXE was not created.
  goto :failed
)

echo.
echo BUILD SUCCESSFUL
echo Output:
echo %CD%\dist\Message Studio.exe
echo.
pause
exit /b 0

:python_version
echo ERROR: Python 3.10 or newer is required.
goto :failed

:failed
echo.
echo BUILD FAILED. The error above identifies the failing step.
echo Build folder: %CD%
echo.
pause
exit /b 1
