@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem Direct double-clicks create a log and keep the window open.
rem The root launcher passes --no-pause and captures the output itself.
if /I not "%~1"=="--no-pause" (
  set "LOG_FILE=%~dp0build_windows.log"
  call "%~f0" --no-pause > "%LOG_FILE%" 2>&1
  set "BUILD_EXIT=%ERRORLEVEL%"
  echo.
  echo ================= MESSAGE STUDIO BUILD LOG =================
  type "%LOG_FILE%"
  echo =============================================================
  if "%BUILD_EXIT%"=="0" (
    echo.
    echo BUILD SUCCEEDED. Open: "%~dp0dist\Message Studio.exe"
  ) else (
    echo.
    echo BUILD FAILED with exit code %BUILD_EXIT%.
    echo Full log: "%LOG_FILE%"
  )
  echo.
  echo Press any key to close this window.
  pause >nul
  exit /b %BUILD_EXIT%
)

if not exist "main.py" (
  echo ERROR: desktop-app\main.py is missing.
  exit /b 2
)
if not exist "requirements.txt" (
  echo ERROR: desktop-app\requirements.txt is missing.
  exit /b 2
)
if not exist "assets\message-studio.ico" (
  echo ERROR: Required icon is missing: "%CD%\assets\message-studio.ico"
  echo Re-extract the complete project ZIP so desktop-app\assets is included.
  exit /b 2
)

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python Launcher py.exe was not found.
  echo Install Python 3.10 or newer and enable the Python Launcher.
  exit /b 2
)

echo Checking Python version...
py -3 -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo ERROR: Python 3.10 or newer is required.
  exit /b 2
)

echo.
echo Installing Message Studio desktop dependencies...
py -3 -m pip install -r requirements.txt
if errorlevel 1 (
  echo ERROR: Dependency installation failed.
  exit /b 3
)

echo.
echo Removing previous build output...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "Message Studio.spec" del /q "Message Studio.spec"

 echo.
echo Building Message Studio.exe...
py -3 -m PyInstaller --noconfirm --clean --windowed --onefile --name "Message Studio" --icon "assets\message-studio.ico" --add-data "assets\message-studio.ico;assets" --collect-all webview --hidden-import webview.platforms.edgechromium main.py
if errorlevel 1 (
  echo ERROR: PyInstaller failed. See the log above for the exact error.
  exit /b 4
)

if not exist "dist\Message Studio.exe" (
  echo ERROR: PyInstaller finished but dist\Message Studio.exe was not created.
  exit /b 5
)

echo.
echo BUILD SUCCESSFUL.
echo Output: "%CD%\dist\Message Studio.exe"
exit /b 0
