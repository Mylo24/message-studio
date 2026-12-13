MESSAGE STUDIO DESKTOP APP

This app sends messages through an authorized Discord bot using Discord's REST API. Discord does not need to be open or focused.

BUILD
1. Extract the complete project ZIP.
2. Run BUILD_MESSAGE_STUDIO.bat from the project root.
3. Or run this folder's build_windows.bat.
4. Launch dist\Message Studio.exe.

FIRST-TIME DISCORD SETUP
1. Create a bot in the Discord Developer Portal.
2. Invite it to your server with View Channel and Send Messages permissions for the destination channel.
3. Copy the destination channel ID.
4. In Message Studio, open Settings, paste the bot token and channel ID, and click Connect bot.

SECURITY
The bot token is encrypted with Windows DPAPI and stored in %LOCALAPPDATA%\MessageStudio. It is not written to browser settings, exports, logs, or source files. Do not share or commit the token. If it is exposed, regenerate it in the Developer Portal.

The app sends only to the configured channel. It disables automatic mention parsing, enforces at least two seconds between messages, and caps each run at 500 messages. Discord's own rate-limit errors stop the session with an explanation.

LOG
%LOCALAPPDATA%\MessageStudio\logs\desktop-app.log
