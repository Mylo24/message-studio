from __future__ import annotations

"""Message Studio native Windows desktop host.

The WebView and Discord desktop bridge run in the SAME Windows process.
This gives the sender the foreground permissions available to the desktop app
when the user starts a session from its active window. It does not bypass
Windows' foreground-lock policy after the user switches to another app.
"""

import ctypes
import json
import logging
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

APP_URL = os.environ.get("MESSAGE_STUDIO_URL", "https://message-studio-one.vercel.app/")
HOST = "127.0.0.1"
PORT = 8766
VERSION = "2026.12.13.2"
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
MAX_MESSAGE_LENGTH = 2000
APP_TITLE = "Message Studio"


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


LOG_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MessageStudio" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = LOG_DIR / "desktop-app.log"
logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
)

try:
    import psutil
    import pyautogui
    import pyperclip
    import win32api
    import win32con
    import win32gui
    import win32process
except Exception as exc:  # pragma: no cover - Windows installation path
    logging.exception("Windows desktop dependencies could not be imported")
    ctypes.windll.user32.MessageBoxW(
        0,
        "Message Studio could not load its Windows desktop components.\n\n"
        f"{exc}\n\nRun build_windows.bat again to install the required packages.",
        APP_TITLE,
        0x10,
    )
    raise SystemExit(1)

try:
    import webview
except Exception as exc:  # pragma: no cover - Windows installation path
    logging.exception("pywebview could not be imported")
    ctypes.windll.user32.MessageBoxW(
        0,
        "Message Studio's desktop window engine is not installed.\n\n"
        f"{exc}\n\nRun build_windows.bat and then launch Message Studio.exe.",
        APP_TITLE,
        0x10,
    )
    raise SystemExit(1)

last_send = 0.0
sent_count = 0
send_lock = threading.Lock()


class CompanionError(RuntimeError):
    pass


def find_discord_window() -> int:
    """Find Discord's main visible window; never changes its channel."""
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
            logging.debug("Skipping inaccessible window hwnd=%s", hwnd, exc_info=True)

    win32gui.EnumWindows(callback, None)
    if not matches:
        raise CompanionError(
            "Discord desktop was not found. Open Discord and the channel you want to use."
        )
    matches.sort(reverse=True)
    return matches[0][1]


def ensure_message_queue() -> None:
    """Create a Win32 message queue for this HTTP request thread."""
    try:
        win32gui.PumpWaitingMessages()
    except Exception:
        logging.debug("Message-queue initialization returned an error", exc_info=True)


def attach_input_queues(target_hwnd: int) -> list[tuple[int, int]]:
    """Temporarily attach this app-process thread to foreground/target queues."""
    ensure_message_queue()
    caller_tid = win32api.GetCurrentThreadId()
    foreground = win32gui.GetForegroundWindow()
    foreground_tid = (
        win32process.GetWindowThreadProcessId(foreground)[0]
        if foreground and win32gui.IsWindow(foreground)
        else 0
    )
    target_tid = win32process.GetWindowThreadProcessId(target_hwnd)[0]
    attached: list[tuple[int, int]] = []
    for other_tid in (foreground_tid, target_tid):
        pair = (caller_tid, other_tid)
        if not other_tid or caller_tid == other_tid or pair in attached:
            continue
        try:
            if win32process.AttachThreadInput(caller_tid, other_tid, True):
                attached.append(pair)
            else:
                logging.warning("AttachThreadInput returned False: %s -> %s", *pair)
        except Exception:
            logging.warning("AttachThreadInput failed: %s -> %s", *pair, exc_info=True)
    return attached


def detach_input_queues(attached: list[tuple[int, int]]) -> None:
    for first, second in reversed(attached):
        try:
            win32process.AttachThreadInput(first, second, False)
        except Exception:
            logging.warning("Could not detach input queues %s -> %s", first, second, exc_info=True)


def activate_window(hwnd: int, timeout: float = 1.25) -> bool:
    """Activate a window only when Windows permits this app process to do so."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False

    attached: list[tuple[int, int]] = []
    activation_error = ""
    try:
        attached = attach_input_queues(hwnd)
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.BringWindowToTop(hwnd)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception as exc:
            activation_error = str(exc)
            logging.warning("SetForegroundWindow failed for hwnd=%s: %s", hwnd, exc)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if win32gui.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.025)

        foreground = win32gui.GetForegroundWindow()
        foreground_pid = 0
        if foreground and win32gui.IsWindow(foreground):
            try:
                foreground_pid = win32process.GetWindowThreadProcessId(foreground)[1]
            except Exception:
                pass
        logging.error(
            "Activation denied: target=%s foreground=%s foreground_pid=%s app_pid=%s error=%s attached=%s",
            hwnd, foreground, foreground_pid, os.getpid(), activation_error, attached,
        )
        return False
    finally:
        detach_input_queues(attached)


def composer_point(hwnd: int) -> tuple[int, int]:
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    width, height = right - left, bottom - top
    if width < 500 or height < 350:
        raise CompanionError("The Discord window is too small. Maximize it and try again.")
    x = int(width * 0.55)
    y = height - max(55, min(90, int(height * 0.09)))
    return win32gui.ClientToScreen(hwnd, (x, y))


def restore_previous_window(previous_hwnd: int, discord_hwnd: int, was_minimized: bool) -> None:
    try:
        if was_minimized:
            win32gui.ShowWindow(discord_hwnd, win32con.SW_MINIMIZE)
        if previous_hwnd and previous_hwnd != discord_hwnd and win32gui.IsWindow(previous_hwnd):
            # The previous window is normally this Message Studio app window.
            if not activate_window(previous_hwnd, timeout=0.8):
                logging.warning("Could not restore previous window hwnd=%s", previous_hwnd)
    except Exception:
        logging.exception("Previous-window restoration failed")


def send_to_discord(message: str) -> int:
    """Send one message to the channel already open in the Discord app."""
    global last_send, sent_count
    with send_lock:
        if sent_count >= MAX_MESSAGES_PER_RUN:
            raise CompanionError(f"Safety limit reached: {MAX_MESSAGES_PER_RUN} messages this session.")
        remaining = MIN_SEND_INTERVAL - (time.monotonic() - last_send)
        if last_send and remaining > 0:
            raise CompanionError(f"Please wait {remaining:.1f} more seconds before sending another message.")

        discord_hwnd = find_discord_window()
        previous_hwnd = win32gui.GetForegroundWindow()
        was_minimized = win32gui.IsIconic(discord_hwnd)
        old_clipboard: str | None = None
        clipboard_saved = False
        send_completed = False
        try:
            # This app hosts both the window and the sender. Starting from the
            # active Message Studio window makes this process eligible for the
            # foreground request, unlike the old separate pythonw companion.
            foreground = win32gui.GetForegroundWindow()
            foreground_pid = (
                win32process.GetWindowThreadProcessId(foreground)[1]
                if foreground and win32gui.IsWindow(foreground)
                else 0
            )
            if foreground_pid != os.getpid():
                raise CompanionError(
                    "Windows blocked Discord activation because another app currently has focus. "
                    "Bring the Message Studio desktop window to the front and start again."
                )

            if not activate_window(discord_hwnd):
                raise CompanionError(
                    "Windows refused to activate Discord. Start the session while the Message Studio "
                    "desktop window is active. Windows does not allow this UI-automation method to "
                    "take focus away from an unrelated application."
                )

            x, y = composer_point(discord_hwnd)
            try:
                old_clipboard = pyperclip.paste()
                clipboard_saved = True
            except Exception:
                logging.debug("Could not read clipboard before sending", exc_info=True)

            pyautogui.click(x, y)
            time.sleep(0.12)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.12)
            pyautogui.press("enter")
            time.sleep(0.18)
            send_completed = True
            sent_count += 1
            last_send = time.monotonic()
            logging.info("Sent message %s to the currently open Discord channel", sent_count)
            return sent_count
        except CompanionError:
            raise
        except Exception as exc:
            logging.exception("Discord UI send failed")
            raise CompanionError(f"Discord desktop send failed: {exc}") from exc
        finally:
            if clipboard_saved:
                try:
                    pyperclip.copy(old_clipboard or "")
                except Exception:
                    logging.warning("Could not restore clipboard", exc_info=True)
            if not send_completed:
                logging.info("Message send did not complete")
            restore_previous_window(previous_hwnd, discord_hwnd, was_minimized)


class CompanionHandler(BaseHTTPRequestHandler):
    server_version = f"MessageStudioDesktop/{VERSION}"

    def log_message(self, fmt: str, *args: Any) -> None:
        logging.info("HTTP %s - %s", self.address_string(), fmt % args)

    def write_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            logging.debug("Browser closed before companion response completed")

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin", "")
        self.send_response(204 if origin in ALLOWED_ORIGINS else 403)
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/status":
            detected = True
            error = None
            try:
                find_discord_window()
            except CompanionError as exc:
                detected = False
                error = str(exc)
            return self.write_json(200, {
                "ok": True,
                "service": "message-studio-companion",
                "version": VERSION,
                "pid": os.getpid(),
                "desktopHost": True,
                "discordDetected": detected,
                "discordError": error,
                "sent": sent_count,
            })
        if self.path == "/health":
            return self.write_json(200, {
                "ok": True,
                "service": "message-studio-companion",
                "version": VERSION,
                "pid": os.getpid(),
                "desktopHost": True,
            })
        return self.write_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin not in ALLOWED_ORIGINS:
            return self.write_json(403, {"ok": False, "error": "This website origin is not authorized."})
        if self.path != "/send":
            return self.write_json(404, {"ok": False, "error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 12_000:
                raise CompanionError("Message payload is empty or too large.")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CompanionError("Message request must be valid JSON.") from exc
            message = payload.get("message") if isinstance(payload, dict) else None
            if not isinstance(message, str) or not message.strip():
                raise CompanionError("Message text is empty.")
            if len(message) > MAX_MESSAGE_LENGTH:
                raise CompanionError(f"Discord messages must be {MAX_MESSAGE_LENGTH:,} characters or fewer.")
            count = send_to_discord(message)
            return self.write_json(200, {"ok": True, "sent": count, "version": VERSION})
        except CompanionError as exc:
            logging.warning("Send rejected: %s", exc)
            return self.write_json(400, {"ok": False, "error": str(exc), "version": VERSION})
        except Exception as exc:
            logging.exception("Unhandled /send failure")
            return self.write_json(500, {"ok": False, "error": str(exc) or exc.__class__.__name__, "version": VERSION})


class DesktopHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def check_port_available() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((HOST, PORT))
        except OSError as exc:
            raise RuntimeError(
                f"Port {PORT} is already in use. Close an older Message Studio desktop app and try again."
            ) from exc


desktop_server: DesktopHTTPServer | None = None
server_thread: threading.Thread | None = None
shutdown_lock = threading.Lock()
shutdown_started = False

# pywebview 6.2.1 (the version installed by this project's build script)
# does not accept the `single_instance` keyword. Use a native Windows mutex
# instead, so one desktop window is enforced without passing an unsupported
# argument into webview.start(). Keep the handle alive for the full app lifetime.
_SINGLE_INSTANCE_MUTEX: int | None = None
_SINGLE_INSTANCE_MUTEX_NAME = r"Local\MessageStudio.Desktop.NativeWindow"
_ERROR_ALREADY_EXISTS = 183


def acquire_single_instance() -> bool:
    """Return False if another Message Studio desktop instance is running."""
    global _SINGLE_INSTANCE_MUTEX

    if os.name != "nt":
        # This package targets Windows. Do not prevent local syntax/test imports
        # on other platforms.
        return True

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_mutex = kernel32.CreateMutexW
    create_mutex.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
    create_mutex.restype = ctypes.c_void_p
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (ctypes.c_void_p,)
    close_handle.restype = ctypes.c_bool

    ctypes.set_last_error(0)
    handle = create_mutex(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
    if not handle:
        error_code = ctypes.get_last_error()
        raise OSError(error_code, "Could not create the Message Studio single-instance mutex")

    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        close_handle(handle)
        logging.info("An existing Message Studio desktop instance already owns the mutex")
        return False

    _SINGLE_INSTANCE_MUTEX = int(handle)
    logging.info("Acquired native single-instance mutex")
    return True


def release_single_instance() -> None:
    """Release the native mutex after the desktop window closes."""
    global _SINGLE_INSTANCE_MUTEX
    handle = _SINGLE_INSTANCE_MUTEX
    _SINGLE_INSTANCE_MUTEX = None
    if handle and os.name == "nt":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel32.CloseHandle.restype = ctypes.c_bool
            if not kernel32.CloseHandle(ctypes.c_void_p(handle)):
                logging.warning("CloseHandle failed for single-instance mutex: %s", ctypes.get_last_error())
        except Exception:
            logging.exception("Could not release single-instance mutex")


def show_fatal_error(message: str) -> None:
    logging.error(message)
    ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)


def start_local_bridge() -> None:
    """Start the local sender after pywebview has claimed the single instance."""
    global desktop_server, server_thread
    try:
        desktop_server = DesktopHTTPServer((HOST, PORT), CompanionHandler)
        server_thread = threading.Thread(
            target=desktop_server.serve_forever,
            kwargs={"poll_interval": 0.25},
            name="MessageStudioLocalBridge",
            daemon=True,
        )
        server_thread.start()
        logging.info(
            "Native desktop host v%s started; bridge pid=%s port=%s",
            VERSION, os.getpid(), PORT,
        )
    except OSError as exc:
        logging.exception("Could not bind the integrated desktop bridge")
        show_fatal_error(
            f"Message Studio could not start its local Discord connection on port {PORT}.\n\n"
            f"{exc}\n\nClose another Message Studio desktop app and try again.\n\nLog: {LOG_PATH}"
        )


def stop_local_bridge() -> None:
    global shutdown_started
    with shutdown_lock:
        if shutdown_started or desktop_server is None:
            return
        shutdown_started = True
        server = desktop_server

    def shutdown_server() -> None:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            logging.exception("Could not shut down the integrated desktop bridge")

    threading.Thread(
        target=shutdown_server,
        name="MessageStudioBridgeShutdown",
        daemon=True,
    ).start()


def main() -> int:
    try:
        if not acquire_single_instance():
            ctypes.windll.user32.MessageBoxW(
                0,
                "Message Studio is already running. Check its existing taskbar window.",
                APP_TITLE,
                0x40,
            )
            return 0

        window = webview.create_window(
            APP_TITLE,
            APP_URL,
            width=1280,
            height=880,
            min_size=(940, 680),
            background_color="#171923",
            text_select=True,
            confirm_close=False,
        )
        window.events.closed += stop_local_bridge

        # Persist localStorage, cookies, IndexedDB and the service worker cache
        # so drafts remain saved between desktop-app launches.
        profile_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MessageStudio" / "WebViewProfile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        icon_path = resource_path("assets/message-studio.ico")
        if not icon_path.is_file():
            raise FileNotFoundError(f"Message Studio application icon is missing: {icon_path}")

        # Do not pass single_instance here. pywebview 6.2.1, installed by
        # requirements.txt, does not accept that keyword. The native mutex
        # above provides single-instance behavior for this Windows app.
        webview.start(
            func=start_local_bridge,
            gui="edgechromium",
            debug=False,
            private_mode=False,
            storage_path=str(profile_dir),
            icon=str(icon_path),
        )
        return 0
    except Exception as exc:
        logging.exception("Message Studio desktop app failed to start")
        detail = (
            "Message Studio could not open its desktop window.\n\n"
            f"Error: {exc}\n\n"
        )
        error_text = str(exc).lower()
        if any(term in error_text for term in ("webview2", "edgechromium", "browser runtime", "class not registered")):
            detail += "Check that the Microsoft WebView2 Runtime is installed.\n\n"
        detail += f"Full details are in: {LOG_PATH}"
        show_fatal_error(detail)
        return 1
    finally:
        stop_local_bridge()
        release_single_instance()

if __name__ == "__main__":
    raise SystemExit(main())
