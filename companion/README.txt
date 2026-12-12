MESSAGE STUDIO COMPANION (WINDOWS)

OPEN MESSAGE STUDIO WITHOUT A TERMINAL
1. Install Python 3 for Windows once from https://www.python.org/downloads/windows/
   (the Python launcher must be installed).
2. Extract this companion folder to a normal folder on your PC.
3. Double-click open_message_studio.vbs.
4. It quietly installs/updates the required packages, starts the local companion
   without a console window, and opens Message Studio in an Edge/Chrome app window
   when available (otherwise it opens the default browser).
5. Open Discord, sign in, and manually select the destination text channel.
6. Use Start in Message Studio.

To stop the local companion, use Task Manager to end the pythonw.exe process
running server.py, or sign out/restart Windows.

IMPORTANT
- The companion only listens on 127.0.0.1 (your own PC).
- It only accepts browser requests from https://message-studio-one.vercel.app.
- Never enter a Discord password or user token. This program does not request them.
- It sends through the currently selected channel in the Discord desktop app.
- Discord briefly comes to the foreground while each message is sent.
- Minimum send interval is 2 seconds; maximum 500 messages per companion run.
- Use only in channels where you are allowed to post. Avoid unsolicited bulk
  messages, harassment, or spam; follow Discord's rules and server rules.
- If the browser blocks local-network access, allow local-network permission for
  the Message Studio site in browser site settings.

TROUBLESHOOTING
- If the app window opens but says the companion is unavailable, wait a few
  seconds and refresh Message Studio.
- If Discord is not detected, open the Discord desktop client and try again.
- If the wrong place is clicked, maximize Discord and ensure a text channel is open.
