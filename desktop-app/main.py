from __future__ import annotations

"""Message Studio native Windows desktop host.

This desktop shell opens the hosted Message Studio editor in its own Windows
application window. It does not store Discord credentials or automate Discord.
Messages are copied to the clipboard; the user pastes and sends them manually.
"""

import ctypes
import logging
import os
import sys
from pathlib import Path

APP_TITLE = "Message Studio"
APP_URL = os.environ.get("MESSAGE_STUDIO_URL", "https://message-studio-one.vercel.app/")
LOCAL_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MessageStudio"
LOG_DIR = LOCAL_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = LOG_DIR / "desktop-app.log"
logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

_SINGLE_INSTANCE_MUTEX_NAME = r"Local\\MessageStudio.Desktop.NativeWindow"
_ERROR_ALREADY_EXISTS = 183
_mutex_handle: int | None = None


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def show_error(message: str) -> None:
    logging.error(message)
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)


def acquire_single_instance() -> bool:
    global _mutex_handle
    if os.name != "nt":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    handle = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
    if not handle:
        raise OSError(ctypes.get_last_error(), "Could not create Message Studio application mutex")
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        ctypes.windll.user32.MessageBoxW(
            0,
            "Message Studio is already running. Check its existing taskbar window.",
            APP_TITLE,
            0x40,
        )
        return False
    _mutex_handle = int(handle)
    return True


def release_single_instance() -> None:
    global _mutex_handle
    handle = _mutex_handle
    _mutex_handle = None
    if handle and os.name == "nt":
        try:
            ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(ctypes.c_void_p(handle))
        except Exception:
            logging.exception("Could not release application mutex")


def main() -> int:
    try:
        if not acquire_single_instance():
            return 0

        try:
            import webview
        except Exception as exc:
            raise RuntimeError(
                "Message Studio's desktop window engine could not be loaded. "
                "Run BUILD_MESSAGE_STUDIO.bat again to install its dependencies.\n\n"
                f"Details: {exc}"
            ) from exc

        icon_path = resource_path("assets/message-studio.ico")
        if not icon_path.is_file():
            raise FileNotFoundError(f"Message Studio application icon is missing: {icon_path}")

        profile_dir = LOCAL_ROOT / "WebViewProfile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        webview.create_window(
            APP_TITLE,
            APP_URL,
            width=1280,
            height=880,
            min_size=(940, 680),
            background_color="#171923",
            text_select=True,
            confirm_close=False,
        )
        logging.info("Opening Message Studio native window at %s", APP_URL)
        webview.start(
            gui="edgechromium",
            debug=False,
            private_mode=False,
            storage_path=str(profile_dir),
            icon=str(icon_path),
        )
        return 0
    except Exception as exc:
        logging.exception("Message Studio desktop app failed to start")
        message = f"Message Studio could not open its desktop window.\n\n{exc}\n\nLog: {LOG_PATH}"
        lowered = str(exc).lower()
        if any(term in lowered for term in ("webview2", "edgechromium", "browser runtime", "class not registered")):
            message += "\n\nCheck that the Microsoft WebView2 Runtime is installed."
        show_error(message)
        return 1
    finally:
        release_single_instance()


if __name__ == "__main__":
    raise SystemExit(main())
