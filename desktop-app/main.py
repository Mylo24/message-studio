from __future__ import annotations

"""Message Studio native Windows desktop host.

Messages are delivered with an authorized Discord bot through Discord's REST API.
No Discord desktop window, keyboard simulation, clipboard access, or foreground
window activation is used. Bot credentials are encrypted with Windows DPAPI and
stored locally for the current Windows user.
"""

import ctypes
import json
import logging
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

APP_URL = os.environ.get("MESSAGE_STUDIO_URL", "https://message-studio-one.vercel.app/")
HOST = "127.0.0.1"
PORT = 8766
VERSION = "2026.12.13.3"
ALLOWED_ORIGINS = {"https://message-studio-one.vercel.app"}
DISCORD_API = "https://discord.com/api/v10"
DISCORD_USER_AGENT = "DiscordBot (https://message-studio-one.vercel.app, 1.0)"
MIN_SEND_INTERVAL = 2.0
MAX_MESSAGES_PER_RUN = 500
MAX_MESSAGE_LENGTH = 2000
MAX_REQUEST_BYTES = 16_000
APP_TITLE = "Message Studio"

LOCAL_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MessageStudio"
LOG_DIR = LOCAL_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = LOG_DIR / "desktop-app.log"
CONFIG_PATH = LOCAL_ROOT / "discord-bot-config.dpapi"
logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
)

try:
    import win32crypt
except Exception as exc:  # pragma: no cover - Windows packaging path
    logging.exception("Windows credential protection could not be imported")
    ctypes.windll.user32.MessageBoxW(
        0,
        "Message Studio could not load Windows credential protection.\n\n"
        f"{exc}\n\nRebuild the desktop app using the supplied build script.",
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


class CompanionError(RuntimeError):
    pass


class DiscordAPIError(CompanionError):
    def __init__(self, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


send_lock = threading.Lock()
last_send = 0.0
sent_count = 0


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def protect_config(config: dict[str, str]) -> bytes:
    """Encrypt credentials with DPAPI so only this Windows user can decrypt them."""
    raw = json.dumps(config, ensure_ascii=False).encode("utf-8")
    _description, protected = win32crypt.CryptProtectData(
        raw,
        "Message Studio Discord bot credentials",
        None,
        None,
        None,
        0,
    )
    return protected


def unprotect_config(encrypted: bytes) -> dict[str, str]:
    _description, raw = win32crypt.CryptUnprotectData(encrypted, None, None, None, 0)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise CompanionError("The saved Discord connection settings are invalid. Reconnect your bot.")
    token = data.get("bot_token")
    channel_id = data.get("channel_id")
    if not isinstance(token, str) or not isinstance(channel_id, str):
        raise CompanionError("The saved Discord connection settings are incomplete. Reconnect your bot.")
    return data


def load_bot_config() -> dict[str, str] | None:
    if not CONFIG_PATH.exists():
        return None
    try:
        return unprotect_config(CONFIG_PATH.read_bytes())
    except Exception as exc:
        logging.exception("Could not decrypt the local Discord bot configuration")
        raise CompanionError(
            "Message Studio could not read its encrypted Discord connection. Disconnect and reconnect the bot in Settings."
        ) from exc


def save_bot_config(config: dict[str, str]) -> None:
    encrypted = protect_config(config)
    temporary = CONFIG_PATH.with_suffix(".tmp")
    temporary.write_bytes(encrypted)
    os.replace(temporary, CONFIG_PATH)


def clear_bot_config() -> None:
    try:
        CONFIG_PATH.unlink(missing_ok=True)
    except OSError as exc:
        logging.exception("Could not remove the saved Discord bot configuration")
        raise CompanionError("Message Studio could not remove the saved Discord connection.") from exc


def discord_request(
    method: str,
    path: str,
    token: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    url = f"{DISCORD_API}{path}"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "User-Agent": DISCORD_USER_AGENT,
            "Accept": "application/json",
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1_000_000)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read(64_000)
        try:
            details = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            details = {}
        api_message = str(details.get("message") or "Discord rejected the request.")
        if exc.code == 401:
            raise DiscordAPIError("The bot token was rejected. Create a new bot token and reconnect it.", 401) from exc
        if exc.code == 403:
            raise DiscordAPIError(
                "The bot can access Discord, but it does not have permission to view or send messages in that channel. Check its channel permissions.",
                403,
            ) from exc
        if exc.code == 404:
            raise DiscordAPIError(
                "Discord could not find that channel, or the bot cannot access it. Check the channel ID and make sure the bot was invited to its server.",
                404,
            ) from exc
        if exc.code == 429:
            retry = details.get("retry_after")
            try:
                retry_value = max(0.5, float(retry))
            except (TypeError, ValueError):
                try:
                    retry_value = max(0.5, float(exc.headers.get("Retry-After", "2")))
                except (TypeError, ValueError):
                    retry_value = 2.0
            raise DiscordAPIError(
                f"Discord rate-limited this bot. Wait {retry_value:.1f} seconds before continuing.",
                429,
                retry_value,
            ) from exc
        raise DiscordAPIError(f"Discord API error ({exc.code}): {api_message}", exc.code) from exc
    except urllib.error.URLError as exc:
        logging.warning("Discord API connection failed: %s", exc.reason)
        raise DiscordAPIError("Could not connect to Discord. Check your internet connection and try again.") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise DiscordAPIError("Discord did not respond before the request timed out.") from exc
    except json.JSONDecodeError as exc:
        raise DiscordAPIError("Discord returned an unreadable response.") from exc


def validate_bot_connection(token: str, channel_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(token, str) or not token.strip() or len(token.strip()) > 512:
        raise CompanionError("Enter a valid Discord bot token.")
    token = token.strip()
    if not re.fullmatch(r"\d{17,20}", channel_id or ""):
        raise CompanionError("Enter a valid Discord channel ID (17–20 digits).")

    bot_user = discord_request("GET", "/users/@me", token)
    if bot_user.get("bot") is not True:
        raise CompanionError(
            "That credential did not authenticate as a Discord bot. Use the bot token from your application's Bot page, not a personal account token."
        )
    channel = discord_request("GET", f"/channels/{channel_id}", token)
    channel_type = channel.get("type")
    if channel_type not in {0, 5}:
        raise CompanionError("Choose a server text channel or announcement channel. Threads and direct messages are not supported in this version.")
    return bot_user, channel


def configure_bot(token: str, channel_id: str) -> dict[str, str]:
    bot_user, channel = validate_bot_connection(token, channel_id)
    config = {
        "bot_token": token.strip(),
        "channel_id": channel_id,
        "bot_id": str(bot_user.get("id", "")),
        "bot_name": str(bot_user.get("global_name") or bot_user.get("username") or "Discord bot"),
        "channel_name": str(channel.get("name") or "Discord channel"),
    }
    save_bot_config(config)
    logging.info("Discord bot connection configured: bot_id=%s channel_id=%s", config["bot_id"], channel_id)
    return config


def send_to_discord(message: str) -> int:
    global last_send, sent_count
    with send_lock:
        if sent_count >= MAX_MESSAGES_PER_RUN:
            raise CompanionError(f"Safety limit reached: {MAX_MESSAGES_PER_RUN} messages this session.")
        remaining = MIN_SEND_INTERVAL - (time.monotonic() - last_send)
        if last_send and remaining > 0:
            raise CompanionError(f"Please wait {remaining:.1f} more seconds before sending another message.")

        config = load_bot_config()
        if not config:
            raise CompanionError("Connect a Discord bot in Message Studio Settings before starting.")

        result = discord_request(
            "POST",
            f"/channels/{config['channel_id']}/messages",
            config["bot_token"],
            {
                "content": message,
                # Draft text cannot accidentally ping everyone, roles, or users.
                "allowed_mentions": {"parse": []},
            },
        )
        if not result.get("id"):
            raise DiscordAPIError("Discord did not confirm that the message was created.")
        sent_count += 1
        last_send = time.monotonic()
        logging.info(
            "Message delivered through Discord bot: message_id=%s channel_id=%s count=%s",
            result.get("id"), config["channel_id"], sent_count,
        )
        return sent_count


class CompanionHandler(BaseHTTPRequestHandler):
    server_version = f"MessageStudioDesktop/{VERSION}"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Never log request bodies or authorization data.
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

    def read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise CompanionError("Invalid request length.") from exc
        if length < 1 or length > MAX_REQUEST_BYTES:
            raise CompanionError("Request is empty or too large.")
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CompanionError("Request must contain valid JSON.") from exc
        if not isinstance(value, dict):
            raise CompanionError("Request must be a JSON object.")
        return value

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
        if self.path in {"/status", "/health"}:
            try:
                config = load_bot_config()
            except CompanionError as exc:
                return self.write_json(200, {
                    "ok": True,
                    "service": "message-studio-companion",
                    "version": VERSION,
                    "desktopHost": True,
                    "configured": False,
                    "configurationError": str(exc),
                })
            return self.write_json(200, {
                "ok": True,
                "service": "message-studio-companion",
                "version": VERSION,
                "pid": os.getpid(),
                "desktopHost": True,
                "configured": bool(config),
                "botName": config.get("bot_name") if config else None,
                "channelId": config.get("channel_id") if config else None,
                "channelName": config.get("channel_name") if config else None,
                "sent": sent_count,
            })
        return self.write_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin not in ALLOWED_ORIGINS:
            return self.write_json(403, {"ok": False, "error": "This website origin is not authorized."})
        try:
            if self.path == "/session-start":
                global sent_count
                with send_lock:
                    sent_count = 0
                return self.write_json(200, {"ok": True, "version": VERSION})

            if self.path == "/configure":
                payload = self.read_json_body()
                token = payload.get("botToken")
                channel_id = payload.get("channelId")
                config = configure_bot(token, channel_id)
                return self.write_json(200, {
                    "ok": True,
                    "configured": True,
                    "botName": config["bot_name"],
                    "channelId": config["channel_id"],
                    "channelName": config["channel_name"],
                    "version": VERSION,
                })

            if self.path == "/disconnect":
                clear_bot_config()
                return self.write_json(200, {"ok": True, "configured": False, "version": VERSION})

            if self.path == "/send":
                payload = self.read_json_body()
                message = payload.get("message")
                if not isinstance(message, str) or not message.strip():
                    raise CompanionError("Message text is empty.")
                if len(message) > MAX_MESSAGE_LENGTH:
                    raise CompanionError(f"Discord messages must be {MAX_MESSAGE_LENGTH:,} characters or fewer.")
                count = send_to_discord(message)
                return self.write_json(200, {"ok": True, "sent": count, "version": VERSION})

            return self.write_json(404, {"ok": False, "error": "Not found"})
        except (CompanionError, DiscordAPIError) as exc:
            logging.warning("Request rejected: %s", exc)
            response_code = 429 if isinstance(exc, DiscordAPIError) and exc.status == 429 else 400
            return self.write_json(response_code, {
                "ok": False,
                "error": str(exc),
                "retryAfter": exc.retry_after if isinstance(exc, DiscordAPIError) else None,
                "version": VERSION,
            })
        except Exception as exc:
            logging.exception("Unhandled local bridge request failure")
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
                f"Port {PORT} is already in use. Close another Message Studio desktop app and try again."
            ) from exc


desktop_server: DesktopHTTPServer | None = None
server_thread: threading.Thread | None = None
shutdown_lock = threading.Lock()
shutdown_started = False
_SINGLE_INSTANCE_MUTEX: int | None = None
_SINGLE_INSTANCE_MUTEX_NAME = r"Local\MessageStudio.Desktop.NativeWindow"
_ERROR_ALREADY_EXISTS = 183


def acquire_single_instance() -> bool:
    global _SINGLE_INSTANCE_MUTEX
    if os.name != "nt":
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
        raise OSError(ctypes.get_last_error(), "Could not create Message Studio single-instance mutex")
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        close_handle(handle)
        logging.info("An existing Message Studio desktop instance already owns the mutex")
        return False
    _SINGLE_INSTANCE_MUTEX = int(handle)
    return True


def release_single_instance() -> None:
    global _SINGLE_INSTANCE_MUTEX
    handle = _SINGLE_INSTANCE_MUTEX
    _SINGLE_INSTANCE_MUTEX = None
    if handle and os.name == "nt":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel32.CloseHandle.restype = ctypes.c_bool
            kernel32.CloseHandle(ctypes.c_void_p(handle))
        except Exception:
            logging.exception("Could not release single-instance mutex")


def show_fatal_error(message: str) -> None:
    logging.error(message)
    ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)


def start_local_bridge() -> None:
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
        logging.info("Native desktop host v%s started; local bridge port=%s", VERSION, PORT)
    except OSError as exc:
        logging.exception("Could not bind the integrated Discord API bridge")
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
            logging.exception("Could not shut down the integrated Discord API bridge")

    threading.Thread(target=shutdown_server, name="MessageStudioBridgeShutdown", daemon=True).start()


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

        profile_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MessageStudio" / "WebViewProfile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        icon_path = resource_path("assets/message-studio.ico")
        if not icon_path.is_file():
            raise FileNotFoundError(f"Message Studio application icon is missing: {icon_path}")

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
        detail = f"Message Studio could not open its desktop window.\n\nError: {exc}\n\n"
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
