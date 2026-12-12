# Message Studio — Remove Keyboard Shortcuts

Replace these files in the GitHub repository root:
- `app.js`
- `index.html`
- `styles.css`
- `sw.js`

Commit the four replacements to `main`. Vercel should deploy automatically. The complete Keyboard shortcuts section and its browser/global shortcut synchronization logic have been removed. Start/Stop/Restart and the Windows companion message-sending integration are otherwise retained. The service worker cache is bumped to v8.
