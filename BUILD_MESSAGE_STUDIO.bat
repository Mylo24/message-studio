@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "APP_BUILDER=%~dp0desktop-app\build_windows.bat"
set "LOG_FILE=%~dp0BUILD_MESSAGE_STUDIO.log"
set "BUILD_EXIT=0"

> "%LOG_FILE%" echo Message Studio build started: %DATE% %TIME%
>> "%LOG_FILE%" echo Project folder: %CD%
>> "%LOG_FILE%" echo.

if not exist "%APP_BUILDER%" (
  >> "%LOG_FILE%" echo ERROR: Desktop builder not found: "%APP_BUILDER%"
  set "BUILD_EXIT=2"
  goto :show_result
)

call "%APP_BUILDER%" --no-pause >> "%LOG_FILE%" 2>&1
set "BUILD_EXIT=%ERRORLEVEL%"

:show_result
echo.
echo ================= MESSAGE STUDIO BUILD LOG =================
type "%LOG_FILE%"
echo =============================================================
if "%BUILD_EXIT%"=="0" (
  echo.
  echo BUILD SUCCEEDED.
  echo Expected output: "%~dp0desktop-app\dist\Message Studio.exe"
) else (
  echo.
  echo BUILD FAILED with exit code %BUILD_EXIT%.
  echo The full log is saved here:
  echo "%LOG_FILE%"
)
echo.
echo Press any key to close this window.
pause >nul
exit /b %BUILD_EXIT%
