"""Thin ctypes / pycaw helpers for the Windows desktop (windows, focus, media keys, volume)."""
import ctypes
import re
import time
from ctypes import wintypes

import psutil

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
user32.GetWindow.restype = wintypes.HWND
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]

DWMWA_CLOAKED = 14
GW_OWNER = 4
SW_RESTORE = 9
KEYEVENTF_KEYUP = 0x2
VK_MENU = 0x12
MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


# Window titles leave the PC (to the LLM). An unsaved Notepad tab shows its first line in the title,
# so a pasted token would leak. Mask anything that looks like a secret.
_SECRET_RE = re.compile(
    r"(?:hf_|sk-|sk_|ghp_|gho_|github_pat_|glpat-|xox[abp]-|AKIA|AIza|tskey-|eyJ)[A-Za-z0-9_\-.]{8,}"  # known prefixes
    r"|(?<![A-Za-z0-9])(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{24,}(?![A-Za-z0-9])"  # long tokens
)


def redact(text: str) -> str:
    return _SECRET_RE.sub("[skryto]", text)


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return redact(buf.value)


def _cloaked(hwnd) -> bool:
    val = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return bool(val.value)


def _process(hwnd) -> str | None:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name()
    except psutil.Error:
        return None


def list_windows() -> list[dict]:
    """Top-level windows a person would see in Alt+Tab."""
    fg = user32.GetForegroundWindow()
    out: list[dict] = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, GW_OWNER) and not _cloaked(hwnd):
            title = _title(hwnd)
            if title and title not in ("Program Manager",):
                out.append({
                    "id": int(hwnd), "title": title, "process": _process(hwnd),
                    "active": hwnd == fg, "minimized": bool(user32.IsIconic(hwnd)),
                })
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return out


def active_window() -> dict | None:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    return {"id": int(hwnd), "title": _title(hwnd), "process": _process(hwnd)}


def focus(hwnd: int) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Windows only lets the foreground process change focus; a synthetic Alt press lifts that lock.
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    ok = bool(user32.SetForegroundWindow(hwnd))
    time.sleep(0.1)
    return ok and user32.GetForegroundWindow() == hwnd


def press_media_key(key: str) -> None:
    vk = MEDIA_KEYS[key]
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


# --- volume (default output device) -------------------------------------
def _endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # tools may run on any worker thread
    return AudioUtilities.GetSpeakers().EndpointVolume


def get_volume() -> dict:
    ep = _endpoint()
    return {"volume_percent": round(ep.GetMasterVolumeLevelScalar() * 100), "muted": bool(ep.GetMute())}


def set_volume(percent: int | None = None, muted: bool | None = None) -> dict:
    ep = _endpoint()
    if percent is not None:
        ep.SetMasterVolumeLevelScalar(max(0, min(100, percent)) / 100, None)
    if muted is not None:
        ep.SetMute(int(muted), None)
    return get_volume()
