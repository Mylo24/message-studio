"""Local Windows bridge between Message Studio and the Discord desktop UI.
No Discord token, password, or API credentials are used.
"""
import json
import re
import logging
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pyautogui
import pyperclip
import win32api
import win32con
import win32gui
import win32process
import keyboard

HOST = "127.0.0.1"
PORT = 8765
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
last_send = 0.0
sent_count = 0
lock = threading.Lock()
event_lock = threading.Lock()
pending_events = deque(maxlen=20)
logging.basicConfig(filename="companion.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
hotkey_error = None

def queue_hotkey_event(event_name):
    with event_lock:
        pending_events.append(event_name)


class CompanionError(Exception):
    pass

HOTKEY_ACTIONS = {"start": "start", "stop": "stop", "next": "next", "copy": "copy"}
DEFAULT_HOTKEYS = {"start": "F8", "stop": "F9", "next": "Alt+Shift+N", "copy": "Alt+Shift+C"}
hotkey_handles = []
current_hotkeys = dict(DEFAULT_HOTKEYS)

class CompanionError(Exception):
    pass

def normalize_companion_hotkey(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise CompanionError("Shortcut is empty or invalid.")
    aliases = {"arrowup": "up", "arrowdown": "down", "arrowleft": "left",
               "arrowright": "right", "escape": "esc", "space": "space",
               "pageup": "page up", "pagedown": "page down", "delete": "delete",
               "meta": "windows", "win": "windows"}
    parts = [p.strip() for p in value.split("+")]
    if not parts or any(not p for p in parts):
        raise CompanionError("Shortcut format is invalid.")
    normalized = []
    for part in parts:
        low = part.lower()
        low = aliases.get(low, low)
        if low not in {"ctrl", "control", "alt", "shift", "windows", "esc", "space", "enter",
                       "tab", "backspace", "delete", "insert", "home", "end", "page up", "page down",
                       "up", "down", "left", "right"} and not re.fullmatch(r"f(?:[1-9]|1[0-9]|2[0-4])|[a-z0-9]|[-=\[\];',./`\\]", low):
            raise CompanionError(f"Unsupported shortcut key: {part}")
        normalized.append(low)
    modifiers = [p for p in normalized if p in ("ctrl", "control", "alt", "shift", "windows")]
    keys = [p for p in normalized if p not in ("ctrl", "control", "alt", "shift", "windows")]
    if len(keys) != 1 or len(set(normalized)) != len(normalized):
        raise CompanionError("Use one non-modifier key, optionally combined with Ctrl, Alt, Shift, or Meta.")
    return "+".join([*modifiers, *keys])

def register_global_hotkeys(config=None):
    global hotkey_handles, current_hotkeys, hotkey_error
    config = config or DEFAULT_HOTKEYS
    normalized = {name: normalize_companion_hotkey(config.get(name, DEFAULT_HOTKEYS[name])) for name in HOTKEY_ACTIONS}
    if len({v.lower() for v in normalized.values()}) != len(normalized):
        raise CompanionError("Each action must have a different shortcut.")
    keyboard.unhook_all_hotkeys()
    hotkey_handles = []
    try:
        for action, shortcut in normalized.items():
            handle = keyboard.add_hotkey(shortcut, lambda a=action: queue_hotkey_event(a),
                                         suppress=False, trigger_on_release=False)
            hotkey_handles.append(handle)
    except Exception as exc:
        keyboard.unhook_all_hotkeys()
        hotkey_handles = []
        hotkey_error = str(exc)
        logging.exception("Global shortcut registration failed")
        raise CompanionError(f"Could not register configured shortcuts: {exc}") from exc
    current_hotkeys = normalized
    hotkey_error = None
    logging.info("Registered global shortcuts: %s", normalized)
    return normalized


def find_discord_window():
    matches = []
    def callback(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
            if name in ("discord.exe", "discordcanary.exe", "discordptb.exe"):
                title = win32gui.GetWindowText(hwnd)
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                area = max(0, right-left) * max(0, bottom-top)
                if title and area > 100000:
                    matches.append((area, hwnd))
        except (psutil.Error, win32gui.error):
            pass
    win32gui.EnumWindows(callback, None)
    if not matches:
        raise CompanionError("Discord desktop was not found. Open Discord and the channel you want to use.")
    # Prefer Discord's largest titled window, not a small pop-out or helper window.
    matches.sort(reverse=True)
    return matches[0][1]

def activate_window(hwnd):
    """Activate a target window from this worker thread despite Windows focus rules."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    # SetForegroundWindow can be denied when called from a background worker.
    # Temporarily attach this thread's input queue to the current foreground
    # thread, which is the documented Windows workaround for this situation.
    foreground = win32gui.GetForegroundWindow()
    current_thread = win32api.GetCurrentThreadId()
    foreground_thread = (
        win32process.GetWindowThreadProcessId(foreground)[0] if foreground else 0
    )
    attached = False
    try:
        if foreground_thread and foreground_thread != current_thread:
            win32process.AttachThreadInput(current_thread, foreground_thread, True)
            attached = True

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        win32gui.BringWindowToTop(hwnd)
        try:
            win32gui.SetActiveWindow(hwnd)
        except win32gui.error:
            pass
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        return win32gui.GetForegroundWindow() == hwnd
    except Exception:
        logging.exception("Could not activate window hwnd=%s", hwnd)
        return False
    finally:
        if attached:
            try:
                win32process.AttachThreadInput(current_thread, foreground_thread, False)
            except Exception:
                logging.exception("Could not detach Windows input queues")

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
            if not activate_window(hwnd):
                raise CompanionError("Windows would not activate Discord. Keep Discord open and unlocked, then try again.")
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            width, height = right - left, bottom - top
            if width < 500 or height < 350:
                raise CompanionError("Discord window is too small. Maximize it and try again.")
            # Do not navigate or select a channel. Use the channel already open
            # in Discord and focus only its message composer.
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
                if previous and previous != hwnd and win32gui.IsWindow(previous):
                    # Return focus to the browser/other app the user was using.
                    activate_window(previous)
            except Exception:
                logging.exception("Could not restore the previously active window")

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
        if self.path == "/events":
            with event_lock:
                events = list(pending_events)
                pending_events.clear()
            return self._json(200, {"ok": True, "events": events})
        if self.path != "/health":
            return self._json(404, {"ok": False, "error": "Not found"})
        try:
            find_discord_window()
            return self._json(200, {"ok": True, "discord": "detected", "sent": sent_count, "hotkeys": current_hotkeys, "hotkey_error": hotkey_error})
        except Exception as exc:
            return self._json(503, {"ok": False, "error": str(exc)})

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin not in ALLOWED_ORIGINS:
            return self._json(403, {"ok": False, "error": "This website origin is not authorized."})
        if self.path == "/hotkeys":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 4096:
                    raise CompanionError("Hotkey settings are missing or too large.")
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise CompanionError("Hotkey settings are invalid.")
                registered = register_global_hotkeys(payload)
                return self._json(200, {"ok": True, "hotkeys": registered})
            except CompanionError as exc:
                return self._json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                return self._json(500, {"ok": False, "error": f"Hotkey registration failed: {exc}"})
        if self.path != "/send":
            return self._json(404, {"ok": False, "error": "Not found"})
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
    try:
        register_global_hotkeys(DEFAULT_HOTKEYS)
    except Exception:
        logging.exception("Startup shortcut registration failed; waiting for browser settings")
    print(f"Message Studio Companion listening on http://{HOST}:{PORT}")
    print("Keep the desired Discord channel open. Discord may briefly foreground during each send; focus is then restored.")
    print("Close this window to disconnect the companion.")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
