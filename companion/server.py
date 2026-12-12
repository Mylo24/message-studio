"""Message Studio local Windows companion.

This restores the desktop-send flow from the user's previously working
message-studio-f8-channel-fix archive. It uses the Discord desktop window that
is already open; it does not use Discord credentials or API tokens.
"""
import json
import logging
import os
import sys
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = Path(__file__).resolve().parent
LOG_PATH = BASE_DIR / "companion.log"
VERSION = "2026.12.12.4"
HOST = "127.0.0.1"
PORT = 8765
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
MAX_MESSAGE_LENGTH = 2000

# Configure logging before importing packages so startup/import failures are
# captured even when launched with pythonw.exe and no console.
logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
)

try:
    import psutil
    import pyautogui
    import pyperclip
    import win32con
    import win32gui
    import win32process
except Exception:
    logging.exception(
        "Companion import failed (python=%s, executable=%s)",
        sys.version,
        sys.executable,
    )
    raise

last_send = 0.0
sent_count = 0
lock = __import__("threading").Lock()


class CompanionError(Exception):
    pass


def find_discord_window():
    """Find Discord's largest visible titled top-level window."""
    matches = []

    def callback(hwnd, _extra):
        if not win32gui.IsWindowVisible(hwnd):
            return
        try:
            _thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
            if name not in ("discord.exe", "discordcanary.exe", "discordptb.exe"):
                return
            title = win32gui.GetWindowText(hwnd)
            if not title:
                return
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            area = max(0, right - left) * max(0, bottom - top)
            if area > 100000:
                matches.append((area, hwnd))
        except (psutil.Error, win32gui.error, OSError):
            logging.debug("Skipping inaccessible Discord window", exc_info=True)

    win32gui.EnumWindows(callback, None)
    if not matches:
        raise CompanionError(
            "Couldn't find a running Discord window. Open Discord and select a channel first."
        )
    matches.sort(reverse=True)
    return matches[0][1]


def activate_window(hwnd):
    """Use the activation sequence from the previously working companion."""
    current = win32gui.GetForegroundWindow()
    current_thread = win32process.GetWindowThreadProcessId(current)[0] if current else 0
    target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
    attached = False
    try:
        if current_thread and current_thread != target_thread:
            try:
                attached = win32process.AttachThreadInput(current_thread, target_thread, True)
            except Exception:
                logging.warning("AttachThreadInput failed", exc_info=True)
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.BringWindowToTop(hwnd)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            # The previous working implementation tolerated this exception,
            # then verified actual foreground ownership below.
            logging.debug("SetForegroundWindow raised; checking actual foreground", exc_info=True)
        time.sleep(0.35)
        active = win32gui.GetForegroundWindow() == hwnd
        if not active:
            logging.error(
                "Discord did not become foreground (target=%s, actual=%s)",
                hwnd,
                win32gui.GetForegroundWindow(),
            )
        return active
    finally:
        if attached:
            try:
                win32process.AttachThreadInput(current_thread, target_thread, False)
            except Exception:
                logging.warning("Could not detach input queues", exc_info=True)


def send_to_discord(message):
    """Send one message to the channel already selected in Discord."""
    global last_send, sent_count
    with lock:
        now = time.monotonic()
        if sent_count >= MAX_MESSAGES_PER_RUN:
            raise CompanionError(
                f"Safety limit reached: {MAX_MESSAGES_PER_RUN} messages for this companion session."
            )
        remaining = MIN_SEND_INTERVAL - (now - last_send)
        if last_send and remaining > 0:
            raise CompanionError(f"Please wait {remaining:.1f} more seconds before sending another message.")

        hwnd = find_discord_window()
        previous = win32gui.GetForegroundWindow()
        was_minimized = win32gui.IsIconic(hwnd)
        try:
            if not activate_window(hwnd):
                raise CompanionError(
                    "Windows would not activate Discord. Keep Discord open and unlocked, then try again."
                )
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            width, height = right - left, bottom - top
            if width < 500 or height < 350:
                raise CompanionError("The Discord window is too small. Maximize it and try again.")
            # Use the message composer in the currently selected channel.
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
            logging.info("Sent message %s to the currently selected Discord channel", sent_count)
            return sent_count
        except CompanionError:
            logging.warning("Send rejected: %s", "Discord activation or window validation failed")
            raise
        except Exception as exc:
            logging.exception("Discord desktop send failed")
            raise CompanionError(str(exc) or exc.__class__.__name__)
        finally:
            try:
                if was_minimized:
                    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                elif previous and previous != hwnd and win32gui.IsWindow(previous):
                    try:
                        win32gui.SetForegroundWindow(previous)
                    except win32gui.error:
                        logging.warning("Could not restore previous foreground application", exc_info=True)
            except Exception:
                logging.warning("Window restoration failed", exc_info=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        logging.info("HTTP %s - %s", self.address_string(), fmt % args)

    def _cors(self):
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self._cors()
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            logging.debug("Client closed connection before response completed")

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        self.send_response(204 if origin in ALLOWED_ORIGINS else 403)
        self._cors()
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if self.path == "/status":
            discord_detected = True
            discord_error = None
            try:
                find_discord_window()
            except CompanionError as exc:
                discord_detected = False
                discord_error = str(exc)
            return self._json(200, {
                "ok": True,
                "service": "message-studio-companion",
                "version": VERSION,
                "pid": os.getpid(),
                "discordDetected": discord_detected,
                "discordError": discord_error,
                "sent": sent_count,
            })
        if self.path == "/health":
            try:
                find_discord_window()
                return self._json(200, {"ok": True, "discord": "detected", "version": VERSION, "sent": sent_count})
            except CompanionError as exc:
                return self._json(503, {"ok": False, "discord": "not-found", "version": VERSION, "error": str(exc)})
        return self._json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin not in ALLOWED_ORIGINS:
            return self._json(403, {"ok": False, "error": "This website origin is not authorized."})
        if self.path != "/send":
            return self._json(404, {"ok": False, "error": "Not found"})
        try:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise CompanionError("Invalid message request length.") from exc
            if length < 1 or length > 12000:
                raise CompanionError("Message payload is empty or too large.")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CompanionError("Message request must contain valid JSON.") from exc
            message = payload.get("message") if isinstance(payload, dict) else None
            if not isinstance(message, str) or not message.strip():
                raise CompanionError("Message text is empty.")
            if len(message) > MAX_MESSAGE_LENGTH:
                raise CompanionError(f"Discord messages must be {MAX_MESSAGE_LENGTH:,} characters or fewer.")
            count = send_to_discord(message)
            return self._json(200, {"ok": True, "sent": count, "version": VERSION})
        except CompanionError as exc:
            logging.warning("Send rejected: %s", exc)
            return self._json(400, {"ok": False, "error": str(exc), "version": VERSION})
        except Exception as exc:
            logging.exception("Unhandled send request failure")
            return self._json(500, {"ok": False, "error": str(exc) or exc.__class__.__name__, "version": VERSION})


def main():
    logging.info("Starting companion version=%s python=%s executable=%s", VERSION, sys.version, sys.executable)
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
        server.daemon_threads = True
    except OSError:
        logging.exception("Could not bind local companion to %s:%s; port may already be in use", HOST, PORT)
        raise
    logging.info("Companion ready version=%s pid=%s address=http://%s:%s", VERSION, os.getpid(), HOST, PORT)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        logging.info("Companion stopped pid=%s", os.getpid())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Companion startup terminated unexpectedly")
        raise
