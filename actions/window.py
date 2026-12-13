"""
JARVIS — Window & GUI Automation Utilities (Windows)

Provides helpers to interact with the interactive desktop:
  - attach_to_default_desktop: Connects the calling thread to the interactive user desktop
  - bring_window_to_foreground: Forcefully brings a window to the front with focus
  - open_url_in_running_browser: Injects a new tab + URL into an already running browser
"""

import ctypes
from ctypes import wintypes
import logging
import time

logger = logging.getLogger(__name__)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Configure 64-bit safe ctypes signatures
try:
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
except Exception as exc:
    logger.debug("Win32 ctypes signature setup: %s", exc)


def attach_to_default_desktop() -> bool:
    """Connects the current thread to the interactive Windows desktop."""
    try:
        hdesk = user32.OpenDesktopW("default", 0, False, 0x01FF)
        if hdesk:
            return bool(user32.SetThreadDesktop(hdesk))
    except Exception as exc:
        logger.debug("attach_to_default_desktop error: %s", exc)
    return False


def set_clipboard_text(text: str) -> bool:
    """Copies text to the Windows Unicode clipboard."""
    try:
        GMEM_MOVEABLE = 0x0002
        CF_UNICODETEXT = 13
        if not user32.OpenClipboard(None):
            return False
        user32.EmptyClipboard()
        encoded = text.encode("utf-16le") + b"\x00\x00"
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        ptr = kernel32.GlobalLock(h_mem)
        ctypes.memmove(ptr, encoded, len(encoded))
        kernel32.GlobalUnlock(h_mem)
        user32.SetClipboardData(CF_UNICODETEXT, h_mem)
        user32.CloseClipboard()
        return True
    except Exception as exc:
        logger.debug("set_clipboard_text error: %s", exc)
        return False


def send_key_combo(ctrl: bool, vk: int) -> None:
    """Simulates a keystroke or Ctrl+key combination."""
    VK_CONTROL = 0x11
    KEYEVENTF_KEYUP = 0x0002
    if ctrl:
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if ctrl:
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def find_window_by_keywords(keywords: list[str]) -> int | None:
    """Finds the first visible top-level window whose title matches any keyword."""
    attach_to_default_desktop()
    hdesk = user32.OpenDesktopW("default", 0, False, 0x0100)
    if not hdesk:
        hdesk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())

    matches = []

    def cb(hwnd, lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value.lower()
                for kw in keywords:
                    if kw.lower() in title:
                        matches.append(hwnd)
                        break
        return 1

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, WNDENUMPROC, wintypes.LPARAM]
    user32.EnumDesktopWindows.restype = wintypes.BOOL
    user32.EnumDesktopWindows(hdesk, WNDENUMPROC(cb), 0)

    return matches[0] if matches else None


def bring_window_to_foreground(keywords: list[str]) -> bool:
    """
    Finds the first visible window matching keywords and brings it
    to the foreground with keyboard focus.
    """
    try:
        hwnd = find_window_by_keywords(keywords)
        if not hwnd:
            return False

        attach_to_default_desktop()
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SwitchToThisWindow(hwnd, True)

        # Foreground unlock keystroke
        VK_MENU = 0x12
        KEYEVENTF_KEYUP = 0x0002
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)

        return True
    except Exception as exc:
        logger.debug("Failed to bring window to foreground: %s", exc)
        return False


def open_url_in_running_browser(url: str, browser_keywords: list[str]) -> bool:
    """
    If the browser is already running, brings it to the front and
    navigates to the URL via Ctrl+T (New Tab) -> Ctrl+V (Paste) -> Enter.
    Bypasses any Chromium ProcessSingleton profile locks.
    """
    try:
        hwnd = find_window_by_keywords(browser_keywords)
        if not hwnd:
            return False

        attach_to_default_desktop()
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.3)

        if not set_clipboard_text(url):
            return False

        # Ctrl + T (New Tab)
        send_key_combo(ctrl=True, vk=ord('T'))
        time.sleep(0.3)

        # Ctrl + V (Paste URL)
        send_key_combo(ctrl=True, vk=ord('V'))
        time.sleep(0.15)

        # Enter (Navigate)
        VK_RETURN = 0x0D
        send_key_combo(ctrl=False, vk=VK_RETURN)
        logger.info("Successfully injected URL '%s' into running browser window (HWND %s)", url, hwnd)
        return True
    except Exception as exc:
        logger.warning("open_url_in_running_browser failed: %s", exc)
        return False
