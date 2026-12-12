MESSAGE STUDIO WINDOWS COMPANION

INSTALL / OPEN
1. Install Python 3 for Windows with the Python launcher (py.exe).
2. Extract this companion folder to a normal folder on your PC.
3. Double-click open_message_studio.vbs.
4. It installs the required packages, starts the companion with the same hidden
   pyw launch command used by the previously working package, waits up to 30
   seconds for the correct companion version, then opens Message Studio.
5. Open Discord and leave the destination text channel selected. Use Start
   in Message Studio. The companion does not navigate to another channel.

FILES / LOGS
- companion.log: Python startup, API, and send diagnostics.
- launcher.log: Windows launcher steps and readiness checks.
- install.log: pip output if dependency installation fails.

IMPORTANT
- Local server listens only on 127.0.0.1:8765.
- Requests are accepted only from https://message-studio-one.vercel.app.
- No Discord password, user token, or bot token is requested.
- Discord may briefly become the foreground window during each send; the
  previously active application is restored afterward when Windows permits it.
- Minimum send interval: 2 seconds. Maximum: 500 messages per companion run.
- Use only in channels where you are allowed to post; avoid unwanted bulk
  messages, harassment, or spam, and follow Discord and server rules.

UPDATING
Replace the website files app.js and sw.js in the GitHub repository. Replace
server.py, open_message_studio.vbs, requirements.txt, and README.txt in your
Windows companion folder. Commit the website files to main so Vercel deploys
the matching version. Then run open_message_studio.vbs again.

TROUBLESHOOTING
If startup verification fails, open launcher.log, companion.log, and install.log
in this folder. The launcher now waits up to 30 seconds and reports the last
HTTP response instead of failing after the old short timeout.
