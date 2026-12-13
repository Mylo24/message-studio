MESSAGE STUDIO - NATIVE WINDOWS DESKTOP APP BUILD
=================================================

IMPORTANT: Build the native desktop app from the desktop-app folder, not from
companion. The companion folder contains the older local helper. Its
build_windows.bat has been replaced with a redirect to this builder so that
running the old shortcut does not build the wrong project.

EASIEST BUILD METHOD
--------------------
1. Extract this ZIP into the project root (the folder that contains companion).
2. Double-click BUILD_MESSAGE_STUDIO.bat in the project root.
   Alternatively, double-click desktop-app\build_windows.bat.
3. When the build finishes, open desktop-app\dist\Message Studio.exe.

REQUIREMENTS
------------
- Windows 10/11
- Python 3.10 or newer and the Python Launcher (py.exe)
- Microsoft Edge WebView2 Runtime
- Internet connection for dependency installation and loading the hosted site

WHAT THE BUILDER CHECKS
-----------------------
- Confirms that main.py, requirements.txt and assets\message-studio.ico exist.
- Installs dependencies from requirements.txt.
- Removes stale PyInstaller build output.
- Builds a windowed, single-file Message Studio.exe with the app icon.
- Verifies that the EXE was created before reporting success.

The standalone desktop app uses pywebview/WebView2 to display Message Studio in
its own titled window and taskbar identity. It is not an Edge browser app
window. The desktop bridge is hosted by the desktop app on 127.0.0.1:8766.

This package does not change website files in the GitHub repository.
