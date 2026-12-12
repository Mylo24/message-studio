"""Message Studio's local Windows companion.

Sends text through the Discord desktop window that is already open.  It uses
no Discord token, password, or account credentials.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import psutil
import pyautogui
import pyperclip
import win32api
import win32con
import win32gui
import win32process

HOST = "127.0.0.1"
PORT = 8765
VERSION = "2026.12.12.3"
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
MAX_MESSAGE_LENGTH = 2000
BASE_DIR = Path(__file__).resolve().parent
LOG_PATH = BASE_DIR / "companion.log"

logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
)

last_send = 0.0
sent_count = 0
send_lock = threading.Lock()


class CompanionError(RuntimeError):
    """An expected error safe to show in the Message Studio UI."""


def find_discord_window() -> int:
    """Return Discord's largest visible, titled top-level desktop window."""
    matches: list[tuple[int, int]] = []

    def callback(hwnd: int, _extra: Any) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        try:
            _thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
            process_name = psutil.Process(pid).name().lower()
            if process_name not in {"discord.exe", "discordcanary.exe", "discordptb.exe"}:
                return
            if not win32gui.GetWindowText(hwnd).strip():
                return
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            area = max(0, right - left) * max(0, bottom - top)
            if area >= 100_000:
                matches.append((area, hwnd))
        except (psutil.Error, win32gui.error, OSError):
            logging.debug("Skipping an inaccessible top-level window", exc_info=True)

    win32gui.EnumWindows(callback, None)
    if not matches:
        raise CompanionError(
            "Discord desktop was not found. Open the Discord app and the text channel you want to use."
        )
    matches.sort(reverse=True)
    return matches[0][1]


def _create_current_thread_message_queue() -> None:
    """Ensure the HTTP server thread has a Win32 message queue before attaching input."""
    try:
        # PumpWaitingMessages calls PeekMessage internally, which creates a
        # queue for this thread if one does not already exist.
        win32gui.PumpWaitingMessages()
    except Exception:
        logging.debug("Could not pump the companion thread message queue", exc_info=True)


def _attach_input_threads(hwnd: int) -> list[tuple[int, int]]:
    """Attach the calling thread to both the current foreground and target UI threads."""
    _create_current_thread_message_queue()
    caller_thread = win32api.GetCurrentThreadId()
    foreground_hwnd = win32gui.GetForegroundWindow()
    foreground_thread = (
        win32process.GetWindowThreadProcessId(foreground_hwnd)[0]
        if foreground_hwnd and win32gui.IsWindow(foreground_hwnd)
        else 0
    )
    target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]

    attached: list[tuple[int, int]] = []
    pairs = ((caller_thread, foreground_thread), (caller_thread, target_thread))
    for first, second in pairs:
        if not second or first == second or (first, second) in attached:
            continue
        try:
            if win32process.AttachThreadInput(first, second, True):
                attached.append((first, second))
                logging.debug("Attached input queues %s -> %s", first, second)
            else:
                logging.warning("AttachThreadInput returned False for %s -> %s", first, second)
        except Exception:
            logging.warning("AttachThreadInput failed for %s -> %s", first, second, exc_info=True)
    return attached


def _detach_input_threads(attached: list[tuple[int, int]]) -> None:
    for first, second in reversed(attached):
        try:
            win32process.AttachThreadInput(first, second, False)
        except Exception:
            logging.warning("Could not detach input queues %s -> %s", first, second, exc_info=True)


def activate_window(hwnd: int, timeout: float = 1.5) -> bool:
    """Activate a window, attaching the actual calling thread to the input queues.

    Unlike the earlier implementation, this attaches the HTTP server's calling
    thread—not just the browser's foreground thread—to the target thread.
    """
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    attached: list[tuple[int, int]] = []
    activation_error: str | None = None
    try:
        attached = _attach_input_threads(hwnd)

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.BringWindowToTop(hwnd)

        # These calls may fail individually depending on Windows focus policy;
        # success is determined by checking the actual foreground window below.
        try:
            win32gui.SetActiveWindow(hwnd)
        except Exception as exc:
            logging.debug("SetActiveWindow did not activate hwnd=%s: %s", hwnd, exc)
        try:
            win32gui.SetFocus(hwnd)
        except Exception as exc:
            logging.debug("SetFocus did not focus hwnd=%s: %s", hwnd, exc)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception as exc:
            activation_error = str(exc)
            logging.warning("SetForegroundWindow raised for hwnd=%s: %s", hwnd, exc, exc_info=True)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if win32gui.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.025)

        logging.error(
            "Discord activation failed: hwnd=%s foreground=%s caller_thread=%s error=%s attached=%s",
            hwnd,
            win32gui.GetForegroundWindow(),
            win32api.GetCurrentThreadId(),
            activation_error,
            attached,
        )
        return False
    finally:
        _detach_input_threads(attached)


def _get_composer_screen_point(hwnd: int) -> tuple[int, int]:
    """Find a click point near the bottom of Discord's client area, not its window border."""
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    width, height = right - left, bottom - top
    if width < 500 or height < 350:
        raise CompanionError("The Discord window is too small. Maximize it and try again.")

    client_x = left + int(width * 0.55)
    bottom_margin = max(55, min(90, int(height * 0.09)))
    client_y = bottom - bottom_margin
    return win32gui.ClientToScreen(hwnd, (client_x, client_y))


def _restore_previous_window(previous_hwnd: int, discord_hwnd: int, was_minimized: bool) -> None:
    try:
        if was_minimized:
            win32gui.ShowWindow(discord_hwnd, win32con.SW_MINIMIZE)
        if previous_hwnd and previous_hwnd != discord_hwnd and win32gui.IsWindow(previous_hwnd):
            if not activate_window(previous_hwnd, timeout=1.0):
                logging.warning("Could not restore previous foreground window hwnd=%s", previous_hwnd)
    except Exception:
        logging.exception("Could not restore the previously active application")


def send_to_discord(message: str) -> int:
    """Send one message into the channel already open in the Discord desktop app."""
    global last_send, sent_count

    with send_lock:
        now = time.monotonic()
        if sent_count >= MAX_MESSAGES_PER_RUN:
            raise CompanionError(
                f"Safety limit reached: {MAX_MESSAGES_PER_RUN} messages for this companion session. "
                "Restart the companion to reset it."
            )
        remaining = MIN_SEND_INTERVAL - (now - last_send)
        if last_send and remaining > 0:
            raise CompanionError(f"Please wait {remaining:.1f} more seconds before sending another message.")

        hwnd = find_discord_window()
        previous_hwnd = win32gui.GetForegroundWindow()
        was_minimized = win32gui.IsIconic(hwnd)
        old_clipboard: str | None = None
        clipboard_read = False
        sent = False

        try:
            if not activate_window(hwnd):
                raise CompanionError(
                    "Windows did not activate Discord. The companion attempted to attach its own input "
                    "thread to Discord and the current foreground app, but Windows kept another window active. "
                    "See companion.log for the Windows thread details."
                )

            x, y = _get_composer_screen_point(hwnd)
            try:
                old_clipboard = pyperclip.paste()
                clipboard_read = True
            except Exception:
                logging.debug("Could not preserve the previous clipboard", exc_info=True)

            pyautogui.click(x, y)
            time.sleep(0.15)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.15)
            pyautogui.press("enter")
            time.sleep(0.2)
            sent = True
            last_send = time.monotonic()
            sent_count += 1
            logging.info("Sent message number %s to the currently open Discord channel", sent_count)
            return sent_count
        except CompanionError:
            raise
        except Exception as exc:
            logging.exception("Discord desktop send failed")
            raise CompanionError(f"Discord desktop send failed: {exc}") from exc
        finally:
            if clipboard_read:
                try:
                    pyperclip.copy(old_clipboard or "")
                except Exception:
                    logging.warning("Could not restore the previous clipboard", exc_info=True)
            # Never attempt focus restoration before the send action has had a
            # chance to finish. Restore on both success and failure.
            _restore_previous_window(previous_hwnd, hwnd, was_minimized)
            if not sent:
                logging.info("A send attempt did not complete successfully")


class CompanionHTTPServer(HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    server_version = f"MessageStudioCompanion/{VERSION}"

    def log_message(self, fmt: str, *args: Any) -> None:
        logging.info("HTTP %s - %s", self.address_string(), fmt % args)

    def _cors(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin", "")
        self.send_response(204 if origin in ALLOWED_ORIGINS else 403)
        self._cors()
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _json(self, status: int, payload: dict[str, Any]) -> None:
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
            logging.debug("Browser closed the companion connection before the response completed")

    def do_GET(self) -> None:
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

    def do_POST(self) -> None:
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
            if length < 1 or length > 12_000:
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
            logging.exception("Unhandled /send error")
            # Keep the payload free of the duplicate "Send failed:" prefix;
            # the web app adds that label exactly once for the user.
            return self._json(500, {"ok": False, "error": str(exc) or exc.__class__.__name__, "version": VERSION})


def main() -> None:
    # HTTPServer handles requests on this main thread. It avoids creating a
    # fresh worker thread with no Win32 message queue for every /send request.
    _create_current_thread_message_queue()
    server = CompanionHTTPServer((HOST, PORT), Handler)
    logging.info("Companion v%s started (pid=%s) on http://%s:%s", VERSION, os.getpid(), HOST, PORT)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        logging.info("Companion stopped (pid=%s)", os.getpid())


if __name__ == "__main__":
    try:
        main()
    except OSError as exc:
        logging.exception("Could not start companion HTTP server")
        raise SystemExit(f"Could not start Message Studio companion on {HOST}:{PORT}: {exc}")
