MESSAGE STUDIO WINDOWS COMPANION

INSTALL / OPEN
1. Install Python 3 for Windows (the Python launcher must be installed).
2. Extract this companion folder to a normal folder on your PC.
3. Double-click open_message_studio.vbs.
4. The launcher stops an older copy of this same companion, quietly checks its
   dependencies, starts the updated server without a terminal, verifies the
   new companion version on port 8765, and opens Message Studio.
5. Open Discord and leave the destination text channel selected. Use Start in
   Message Studio. The companion does not navigate to another channel.

IMPORTANT
- The local server listens only on 127.0.0.1:8765.
- Requests are accepted only from https://message-studio-one.vercel.app.
- No Discord password, user token, or bot token is requested.
- Discord may briefly become the foreground window while each message is sent;
  the previously active app is then restored.
- Minimum interval: 2 seconds. Maximum: 500 messages per companion session.
- Use only in channels where you are allowed to post. Do not use for unwanted
  bulk messages, harassment, or spam; follow Discord and server rules.

UPDATING
Replace the files in this companion folder with the supplied replacements,
then double-click open_message_studio.vbs again. The launcher now detects and
terminates older copies of this exact server.py before starting the new one.

TROUBLESHOOTING
- The companion writes diagnostic details to companion.log beside server.py.
- If the launcher says the companion did not start, check companion.log. A
  different program may already be using local port 8765.
- If Discord is not detected, open the Discord desktop app and try again.
- If Discord is minimized, the companion restores it for sending and minimizes
  it again afterward.
