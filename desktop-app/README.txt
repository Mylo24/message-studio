MESSAGE STUDIO DESKTOP APP

This is a native Windows shell for the Message Studio web editor. It does not require a Discord bot, bot token, user token, or Discord login credentials.

DISCORD WORKFLOW
1. Open Discord and choose the channel yourself.
2. In Message Studio, click Start.
3. Each prepared message is copied to your clipboard according to the selected timing.
4. Switch to Discord, paste the message, and press Enter yourself.

Message Studio never sends automatically or controls the Discord desktop window. The message appears under your account because you manually send it while signed in.

BUILD
1. Extract the complete project ZIP.
2. Run BUILD_MESSAGE_STUDIO.bat from the project root.
3. Or run this folder's build_windows.bat.
4. Launch dist\Message Studio.exe.

DRAFT STORAGE
The WebView profile is stored in %LOCALAPPDATA%\MessageStudio\WebViewProfile.

LOG
%LOCALAPPDATA%\MessageStudio\logs\desktop-app.log
