MESSAGE STUDIO - NATIVE WINDOWS DESKTOP APP
==========================================

WHAT THIS DOES
--------------
This package creates a standalone Windows application titled "Message Studio".
It opens the existing hosted Message Studio interface in its own native window,
with its own taskbar entry and application icon. It does not open an Edge or
Chrome browser window.

The local Discord desktop bridge runs inside the same Python process as the
Message Studio window. This avoids the old split-process arrangement where a
separate hidden pythonw companion attempted to activate Discord from a process
that did not own the foreground Message Studio window.

IMPORTANT WINDOWS LIMITATION
----------------------------
This uses desktop UI automation (window activation, click, paste, Enter).
Windows restricts applications from stealing foreground focus. Start the
session while Message Studio is the active window. If you switch focus to an
unrelated application while a run is waiting between messages, Windows may
block a later activation. No desktop wrapper can safely bypass that OS rule.
The companion reports a clear message instead of surfacing a raw
SetForegroundWindow exception.

The app sends into the channel already open in the Discord desktop application.
It does not select or navigate to a different channel. Discord must be open.

The desktop host and its local sender run in the same Windows process. Start a
session while the Message Studio window is active. Windows can still block
foreground activation after you switch to another application; this app does not
bypass that Windows restriction. For truly background sending while actively
using unrelated applications, desktop keyboard automation is not a reliable
mechanism.

INSTALL / BUILD
---------------
1. Extract this desktop-app folder somewhere permanent, for example:
   C:\Users\<you>\Apps\Message Studio\
2. Ensure Python 3.10 or newer is installed and the Python Launcher (py.exe) is available.
3. Ensure the Microsoft Edge WebView2 Runtime is installed.
4. Double-click build_windows.bat.
5. When the build finishes, open the dist folder.
6. Double-click "Message Studio.exe".
7. Pin Message Studio to the taskbar if desired.

The resulting EXE runs without a console window and has its own Message Studio
window title, taskbar entry and application icon. You only need to run the
builder again when this package is updated. The app persists its WebView profile
under %LOCALAPPDATA%\MessageStudio\WebViewProfile, so localStorage drafts
remain available between desktop-app launches. This profile is separate from
Edge/Chrome browser storage; export drafts from the old browser and import them
into the desktop app once if you need to move existing drafts.

GITHUB / VERCEL UPDATE
----------------------
This ZIP also contains two changed website files at its root:
- app.js: points the local bridge at 127.0.0.1:8766.
- sw.js: increments the service worker cache to v14.

Replace those two files in the GitHub repository root and commit to main.
Wait for Vercel to deploy before launching the Windows app.

The desktop application requires an internet connection because it loads the
hosted Message Studio site at https://message-studio-one.vercel.app/.

LOGS
----
The desktop application writes logs to:
%LOCALAPPDATA%\MessageStudio\logs\desktop-app.log

PORT
----
The integrated bridge listens only on 127.0.0.1:8766. The old companion on
port 8765 is not used and is deliberately left untouched by this app.

DEPENDENCIES
------------
The builder installs pywebview, pywin32, PyAutoGUI, pyperclip, psutil and
PyInstaller. The native window uses the WebView2 runtime (the window is titled and branded
Message Studio; it is not an Edge browser window). Windows also needs the .NET
runtime used by Python.NET (the current pywebview package prefers .NET 6 Desktop
Runtime and can fall back to .NET Framework 4.6.2+). If WebView2 is missing,
install the Microsoft Edge WebView2 Runtime and build again.
