@echo off
setlocal
set "APP_BUILDER=%~dp0desktop-app\build_windows.bat"
if not exist "%APP_BUILDER%" (
  echo Message Studio desktop-app folder was not found.
  echo Extract this ZIP into the project root - the folder containing companion.
  pause
  exit /b 1
)
call "%APP_BUILDER%"
exit /b %errorlevel%
