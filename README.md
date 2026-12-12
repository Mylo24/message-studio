# Message Studio Desktop Companion

This package includes the Message Studio website files and a Windows companion
that sends through the already-open Discord desktop UI. It does not use a bot
token, user token, or account password.

## Windows launch (no terminal window)

1. Install Python 3 for Windows once: https://www.python.org/downloads/windows/
2. Extract `companion/` to a normal folder.
3. Double-click `companion/open_message_studio.vbs`.
4. The launcher quietly installs dependencies, starts the companion with
   `pythonw` (no console), and opens Message Studio in an Edge/Chrome app window
   when available.
5. Open Discord and manually select the destination text channel. Then use Start.

The companion listens only on `127.0.0.1:8765` and accepts requests only from
`https://message-studio-one.vercel.app`. It enforces a 2-second minimum interval
and a 500-message per-session limit. Use only in channels where you are allowed
to post; do not use it for unsolicited bulk messages, harassment, or spam.

If the app window opens before the companion is ready, wait a few seconds and
refresh. If local-network access is blocked, allow it for the Message Studio site.


### Configurable global shortcuts

The companion now registers the Start, Stop, Next, and Copy shortcuts configured in Message Studio. Changes are synchronized automatically while the page is open. Restart the companion once after updating `server.py`.
