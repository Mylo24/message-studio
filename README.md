# Message Studio

Message Studio is a small web editor with a native Windows desktop host. The
web editor provides message drafting, preview, timing, loops, saved settings,
and Start / Stop / Restart controls. The Windows desktop host displays the
hosted Message Studio site in its own application window and provides the local
bridge used by the Start session workflow.

## Project layout

- `index.html`, `styles.css`, `app.js`: web application source.
- `sw.js`, `manifest.webmanifest`, `assets/`: PWA shell and artwork.
- `desktop-app/`: native Windows application host and build configuration.
- `BUILD_MESSAGE_STUDIO.bat`: root-level Windows build entry point.
- `companion/`: legacy build shortcut redirecting to the native desktop app.

## Publish the website

Commit the root web files and folders to the `main` branch of the GitHub
repository connected to Vercel. Vercel should deploy the updated website.

The native desktop app loads `https://message-studio-one.vercel.app/` by
default. To point it at another deployment, set the `MESSAGE_STUDIO_URL`
environment variable before launching the app, or change `APP_URL` in
`desktop-app/main.py` and rebuild.

## Build the Windows desktop app

Requirements:

- Windows 10 or Windows 11
- Python 3.10 or newer, with the Python Launcher (`py.exe`)
- Microsoft Edge WebView2 Runtime
- Internet access to install Python dependencies and load the hosted website

Steps:

1. Extract the complete project ZIP.
2. Double-click `BUILD_MESSAGE_STUDIO.bat` in the project root.
3. The script installs `desktop-app/requirements.txt` and builds the app with
   PyInstaller.
4. When successful, launch `desktop-app/dist/Message Studio.exe`.
5. Pin Message Studio to the Windows taskbar from its own application window.

The `companion/build_windows.bat` legacy entry point redirects to the same
native desktop builder. Do not start an older standalone `companion/server.py`
with the native app: the native app hosts its own local bridge on
`127.0.0.1:8766`.

## Draft storage

Drafts and settings are saved in the webview's persistent profile under
`%LOCALAPPDATA%\\MessageStudio\\WebViewProfile`. That profile is separate from
your ordinary Edge or Chrome profile, so data saved in the browser may need to
be exported and imported when first moving to the desktop app.

## Discord desktop interaction

The local bridge detects the Discord desktop window and uses the channel that
is already open. The sending method relies on Windows desktop focus and input
behavior. Windows can block foreground activation when another application
owns focus; the app reports that condition rather than bypassing Windows'
foreground restrictions. Keep Discord open and use Message Studio's own
window when initiating a session.

The companion includes a minimum send interval and a per-session message cap.
