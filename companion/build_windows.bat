@echo off
setlocal
set "APP_BUILDER=%~dp0..\desktop-app\build_windows.bat"
if not exist "%APP_BUILDER%" (
  echo This is the legacy companion folder. The standalone desktop app is built from:
  echo %~dp0..\desktop-app\build_windows.bat
  echo Extract the Message Studio desktop build files into the project root first.
  pause
  exit /b 1
)
echo Redirecting to the native Message Studio desktop-app builder...
call "%APP_BUILDER%"
exit /b %errorlevel%
