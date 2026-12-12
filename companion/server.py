"""Local Windows bridge between Message Studio and the Discord desktop UI.
No Discord token, password, or API credentials are used.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pyautogui
import pyperclip
import win32con
import win32gui
import win32process

HOST = "127.0.0.1"
PORT = 8765
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
last_send = 0.0
sent_count = 0
lock = threading.Lock()

class CompanionError(Exception):
    pass

def find_discord_window():
    matches = []
    def callback(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
            if name in ("discord.exe", "discordcanary.exe", "discordptb.exe"):
                matches.append(hwnd)
        except (psutil.Error, win32gui.error):
            pass
    win32gui.EnumWindows(callback, None)
    if not matches:
        raise CompanionError("Discord desktop was not found. Open Discord and select a channel first.")
    return matches[0]

def send_to_discord(message):
    global last_send, sent_count
    now = time.monotonic()
    with lock:
        if sent_count >= MAX_MESSAGES_PER_RUN:
            raise CompanionError("Safety limit reached: 500 messages for this companion session. Restart the companion to reset it.")
        remaining = MIN_SEND_INTERVAL - (now - last_send)
        if last_send and remaining > 0:
            raise CompanionError(f"Please wait {remaining:.1f} more seconds before sending another message.")
        hwnd = find_discord_window()
        previous = win32gui.GetForegroundWindow()
        was_minimized = win32gui.IsIconic(hwnd)
        try:
            if was_minimized:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.3)
            if win32gui.GetForegroundWindow() != hwnd:
                raise CompanionError("Windows could not activate Discord. Click Discord once and try again.")
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            width, height = right - left, bottom - top
            if width < 500 or height < 350:
                raise CompanionError("Discord window is too small. Maximize it and try again.")
            # The user must manually select the destination channel before starting.
            x = left + int(width * 0.55)
            y = bottom - max(55, min(85, int(height * 0.09)))
            pyautogui.click(x, y)
            time.sleep(0.12)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.12)
            pyautogui.press("enter")
            time.sleep(0.15)
            last_send = time.monotonic()
            sent_count += 1
        finally:
            try:
                if was_minimized:
                    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                elif previous and previous != hwnd and win32gui.IsWindow(previous):
                    win32gui.SetForegroundWindow(previous)
            except win32gui.error:
                pass

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        self.send_response(204 if origin in ALLOWED_ORIGINS else 403)
        self._cors()
        self.end_headers()

    def _json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self._json(404, {"ok": False, "error": "Not found"})
        try:
            find_discord_window()
            return self._json(200, {"ok": True, "discord": "detected", "sent": sent_count})
        except Exception as exc:
            return self._json(503, {"ok": False, "error": str(exc)})

    def do_POST(self):
        if self.path != "/send":
            return self._json(404, {"ok": False, "error": "Not found"})
        origin = self.headers.get("Origin", "")
        if origin not in ALLOWED_ORIGINS:
            return self._json(403, {"ok": False, "error": "This website origin is not authorized."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 10000:
                raise CompanionError("Message payload is empty or too large.")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            message = payload.get("message") if isinstance(payload, dict) else None
            if not isinstance(message, str) or not message.strip():
                raise CompanionError("Message text is empty.")
            if len(message) > 2000:
                raise CompanionError("Discord messages must be 2,000 characters or fewer.")
            send_to_discord(message)
            return self._json(200, {"ok": True, "sent": sent_count})
        except CompanionError as exc:
            return self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            return self._json(500, {"ok": False, "error": f"Send failed: {exc}"})

if __name__ == "__main__":
    print(f"Message Studio Companion listening on http://{HOST}:{PORT}")
    print("Open Discord, select the destination channel, and keep this window running.")
    print("Close this window to disconnect the companion.")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
