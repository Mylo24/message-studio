# Message Studio

Message Studio is a native Windows desktop app with a web-based message editor. It supports drafts, previews, timing, loops, and Start / Stop / Restart controls. Messages are delivered through a Discord bot using Discord's documented REST API. Discord does not need to be open or focused while a session runs.

## Project layout

- `index.html`, `styles.css`, `app.js`: editor and session UI.
- `sw.js`, `manifest.webmanifest`, `assets/`: web application shell and artwork.
- `desktop-app/`: native Windows host, encrypted local bot configuration, and build scripts.
- `BUILD_MESSAGE_STUDIO.bat`: root-level Windows build entry point.
- `companion/`: legacy build shortcut only. The new desktop app runs its own local bridge on `127.0.0.1:8766`.

## Discord bot setup

1. Create an application in the Discord Developer Portal and add a bot user.
2. Copy the bot token from the application's Bot page. Treat it like a password; never commit it to GitHub or share it.
3. Invite the bot to your server using the OAuth2 URL Generator with the `bot` scope and only the permissions needed for the target channel: View Channel and Send Messages.
4. Enable Developer Mode in Discord and copy the destination text-channel or thread ID.
5. Open Message Studio, go to Settings, paste the bot token and channel ID, and choose **Connect bot**.
6. The desktop bridge validates the bot and channel against Discord before saving the configuration.

The bot token is encrypted using Windows DPAPI and stored under `%LOCALAPPDATA%\MessageStudio\discord-bot-config.dpapi`. It is not written to browser localStorage, exported settings, logs, or this repository. The encryption is tied to the current Windows user account.

The bot must be a member of the target server and have permission to view and send messages in the chosen channel. Message Studio disables mention parsing for sent content, so message text will not ping users, roles, or everyone.

## Build the Windows application

Requirements:

- Windows 10 or Windows 11
- Python 3.10 or newer with the Python Launcher (`py.exe`)
- Microsoft Edge WebView2 Runtime
- Internet access to install Python packages and reach Discord's API

Steps:

1. Extract the complete project ZIP.
2. Double-click `BUILD_MESSAGE_STUDIO.bat` in the project root.
3. The script installs `desktop-app/requirements.txt` and builds the app with PyInstaller.
4. Launch `desktop-app/dist/Message Studio.exe`.
5. Pin Message Studio to the Windows taskbar from its own application window.

## Draft storage

Drafts and editor settings are saved in the WebView profile under `%LOCALAPPDATA%\MessageStudio\WebViewProfile`. That profile is separate from your ordinary Edge or Chrome profile.

## Delivery behavior

- Start sends each prepared message to the channel ID configured in Settings.
- Stop cancels the remaining session.
- Restart returns to the first message.
- The desktop host sends directly to Discord's REST API; it does not inspect, activate, or type into the Discord desktop window.
- A minimum two-second interval and 500-message per-session cap are enforced locally. Discord's API rate-limit responses are surfaced to the user; Message Studio does not try to bypass them.
