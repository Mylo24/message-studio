# Message Studio

A responsive, installable web app for preparing and copying messages. It works in modern desktop and mobile browsers.

## What it does
- Write multiple messages and copy them individually or all together.
- Use `{n}` as an incrementing number placeholder.
- Configure loop and delay values as a personal pacing reference.
- Save settings in the current browser, export them as JSON, and import them on another device.
- Install as a PWA on supported devices and use the cached app offline after the first visit.

## Important limitation
This is a message-preparation tool. It does **not** log into Discord, send messages, automate clicks, or run global hotkeys. Browser shortcuts work only while the page is open and focused. On iPhone and Android, use the copy buttons and paste into Discord.

## Run locally
You can open `index.html` for basic use. For install/offline support, serve the folder over HTTPS or localhost.

## Publish it as a website
Upload the contents of this folder to a static host such as GitHub Pages, Netlify, or Vercel. No backend or paid service is required for the basic version. PWA installation requires HTTPS (hosting providers supply this) or localhost.

### Vercel
1. Put these files in a GitHub repository.
2. In Vercel, import the repository.
3. Choose the **Other** framework preset.
4. Leave Build Command and Output Directory empty (or set Output Directory to `.`).
5. Deploy.

### GitHub Pages
1. Create a repository and upload all files.
2. Open Settings → Pages.
3. Select Deploy from a branch, choose `main` and `/ (root)`.
4. Save and wait for the site URL.

## Install
- **Windows / macOS / Linux:** open the website in a supported browser (Chrome or Edge recommended), then use the browser's Install app option or the app's Install button when shown.
- **iPhone / iPad:** open the website in Safari, tap Share, then Add to Home Screen.
- **Android:** open the website in Chrome and choose Install app / Add to Home screen.

## Data and privacy
Messages and settings are stored in browser local storage on that device. They are not uploaded to a server. Use Export settings to move your setup to another device. Clearing browser site data can erase locally stored settings.
