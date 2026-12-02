"""UI Automation: read controls of a window, invoke a button – without the mouse (SPEC fáze 3).

Reading works on any window (texts are masked for secrets like window titles).
Clicking/typing is limited to apps in UI_CONTROL_APPS (harmless ones); anything else is refused,
because a click in an arbitrary app can send, delete or pay.
"""
import functools

import uiautomation as auto


def _com(fn):
    """UI Automation needs COM initialised on the calling thread (tools run on worker threads)."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        with auto.UIAutomationInitializerInThread():
            return fn(*a, **kw)
    return wrapper

from .win import redact

UI_CONTROL_APPS = {"CalculatorApp.exe", "ApplicationFrameHost.exe", "Notepad.exe", "notepad.exe"}
UI_CONTROL_TITLES = ("Kalkulačka", "Calculator", "Poznámkový blok", "Notepad")
INTERACTIVE = {"ButtonControl", "EditControl", "DocumentControl", "CheckBoxControl", "ComboBoxControl",
               "ListItemControl", "MenuItemControl", "TabItemControl", "HyperlinkControl", "TextControl",
               "RadioButtonControl", "TreeItemControl"}


def _window(window_id: int | None, title_contains: str | None):
    if window_id is not None:
        w = auto.ControlFromHandle(window_id)
    elif title_contains:
        w = auto.WindowControl(searchDepth=1, SubName=title_contains)
        if not w.Exists(1, 0.2):
            w = auto.PaneControl(searchDepth=1, SubName=title_contains)
    else:
        w = auto.GetForegroundControl().GetTopLevelControl()
    if w is None or not w.Exists(1, 0.2):
        raise LookupError("window not found")
    return w


@_com
def read(window_id: int | None = None, title_contains: str | None = None, max_items: int = 80) -> dict:
    w = _window(window_id, title_contains)
    items = []
    for ctrl, depth in auto.WalkControl(w, maxDepth=12):
        name = ctrl.Name or ""
        icon_only = name and all(0xE000 <= ord(ch) <= 0xF8FF for ch in name)  # Segoe icon glyphs
        if ctrl.ControlTypeName in INTERACTIVE and not icon_only and (name or ctrl.AutomationId):
            items.append({"type": ctrl.ControlTypeName.replace("Control", ""), "name": redact(ctrl.Name or ""),
                          "automation_id": ctrl.AutomationId or None})
            if len(items) >= max_items:
                break
    return {"window": redact(w.Name), "controls": items, "truncated": len(items) >= max_items}


def _check_allowed(w) -> None:
    """Both the process and the title must match: a browser tab titled "Notepad tips" must not pass."""
    import psutil

    title = w.Name or ""
    try:
        proc = psutil.Process(w.ProcessId).name()
    except psutil.Error:
        proc = ""
    if proc not in UI_CONTROL_APPS or not any(t.lower() in title.lower() for t in UI_CONTROL_TITLES):
        raise PermissionError(f"UI control is allowed only in Calculator and Notepad (got {proc or '?'})")


@_com
def click(name: str, window_id: int | None = None, title_contains: str | None = None) -> dict:
    w = _window(window_id, title_contains)
    _check_allowed(w)
    btn = w.Control(searchDepth=12, Name=name)
    if not btn.Exists(1, 0.2):
        btn = w.Control(searchDepth=12, AutomationId=name)
    if not btn.Exists(1, 0.2):
        raise LookupError(f"no control named '{name}'")
    pattern = btn.GetInvokePattern() if hasattr(btn, "GetInvokePattern") else None
    if pattern:
        pattern.Invoke()
    else:
        btn.Click(simulateMove=False)
    return {"clicked": btn.Name, "window": redact(w.Name)}


@_com
def type_text(text: str, window_id: int | None = None, title_contains: str | None = None) -> dict:
    w = _window(window_id, title_contains)
    _check_allowed(w)
    w.SetActive()
    edit = w.Control(searchDepth=12, ControlType=auto.ControlType.DocumentControl)
    if not edit.Exists(0.5, 0.1):
        edit = w.EditControl(searchDepth=12)
    edit.SetFocus()
    escaped = "".join("{" + ch + "}" if ch in "{}" else ch for ch in text)  # plain text, no key codes
    auto.SendKeys(escaped, interval=0.01, waitTime=0.1)
    return {"typed_chars": len(text), "window": redact(w.Name)}
