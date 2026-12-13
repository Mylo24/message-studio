# Message Studio

Message Studio is a native Windows desktop app with a web-based message editor. It supports local drafts, previews, timing, loops, and Start / Stop / Restart controls.

## Discord workflow (no bot required)

Message Studio uses a manual clipboard workflow. Start copies each prepared message to the Windows clipboard on the configured timer. Switch to Discord, paste the message into the channel you selected, and press Enter yourself. The message is then sent under your currently signed-in Discord account.

Message Studio does not store a Discord token, connect to a Discord API endpoint, control the Discord window, or send messages automatically. This also means it does not need Discord to be installed for editing and copying, although Discord must be open when you paste and send.

## Project layout

- `index.html`, `styles.css`, `app.js`: editor, settings, clipboard session, and previews.
- `sw.js`, `manifest.webmanifest`, `assets/`: web application shell and artwork.
- `desktop-app/`: native Windows host and build scripts.
- `BUILD_MESSAGE_STUDIO.bat`: root-level Windows build entry point.

## Build the Windows application

Requirements:

- Windows 10 or Windows 11
- Python 3.10 or newer with the Python Launcher (`py.exe`)
- Microsoft Edge WebView2 Runtime
- Internet access to install Python packages

Steps:

1. Extract the project ZIP.
2. Double-click `BUILD_MESSAGE_STUDIO.bat` in the project root.
3. The script installs `desktop-app/requirements.txt` and builds the app with PyInstaller.
4. Launch `desktop-app/dist/Message Studio.exe`.
5. Pin Message Studio to the Windows taskbar from its own application window.

## Draft storage

Drafts and editor settings are saved in the WebView profile under `%LOCALAPPDATA%\MessageStudio\WebViewProfile`. That profile is separate from your ordinary Edge or Chrome profile.

## Session behavior

- Start copies each message to the clipboard in sequence.
- Stop cancels the remaining copy sequence.
- Restart begins copying again from the first message.
- You must paste and send each copied message yourself in Discord.
- The app enforces a 500-copy-per-session limit.
