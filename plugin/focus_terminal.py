#!/usr/bin/env python3
"""Focus the OpenCode terminal window: restore it, switch to the virtual desktop it is on,
and open a new Windows Terminal window in the project folder when no OpenCode window exists."""
import ctypes
import ctypes.wintypes as wt
import os
import re
import subprocess
import sys
import time
import uuid

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")

user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.BringWindowToTop.restype = wt.BOOL
user32.GetForegroundWindow.restype = wt.HWND
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.AttachThreadInput.restype = wt.BOOL
user32.SetFocus.argtypes = [wt.HWND]
user32.SetFocus.restype = wt.HWND
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_void_p]
kernel32.GetCurrentThreadId.restype = wt.DWORD
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM), wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL

TERMINALS = {
    "windowsterminal.exe", "conhost.exe", "cmd.exe", "powershell.exe", "pwsh.exe",
    "wezterm-gui.exe", "alacritty.exe", "kitty.exe", "mintty.exe", "tabby.exe", "hyper.exe",
}
OC_TITLE = re.compile(r"^(OC\s*[|\-–—:]|OpenCode\b)", re.IGNORECASE)
STATE_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local"), "WinRust", "opencode-status")
FOCUS_LOG = os.path.join(STATE_DIR, "focus.log")


def _log(text):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(FOCUS_LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def _short(guid):
    return guid.hex()[:8] if guid else "?"


def _exe(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(h)
    return ""


def _windows():
    out = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        out.append((int(hwnd or 0), title, int(pid.value), _exe(pid.value)))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
    return out


def _norm(text):
    return " ".join(str(text or "").split()).lower()


def pick(windows, cwd="", title="", current=None):
    """Best window for OpenCode: prefer the terminal whose title matches this session's title,
    then any OpenCode terminal / process, then the project folder name, then any terminal."""
    base = os.path.basename(str(cwd).rstrip("\\/")) if cwd else ""
    want = _norm(title)
    best = None
    for hwnd, wtitle, _pid, exe in windows:
        term = exe in TERMINALS
        is_oc = "opencode" in exe
        wt = _norm(wtitle)
        stripped = re.sub(r"^oc\s*\|\s*", "", wt)
        score = 0
        if (term or is_oc) and (OC_TITLE.search(wtitle) or "opencode" in wt):
            score = 100
        elif is_oc:
            score = 80
        elif term and len(base) >= 3 and base.lower() in wt:
            score = 20
        elif term:
            score = 10
        if not score:
            continue
        if want and len(want) >= 3 and (want in wt or stripped.startswith(want) or (stripped and want.startswith(stripped))):
            score += 70
        if term and base and len(base) >= 3 and base.lower() in wt:
            score += 15
        if current is not None:
            try:
                if current(hwnd):
                    score += 1  # tie-break: the desktop already in front
            except Exception:  # noqa: BLE001
                pass
        if best is None or score > best[0]:
            best = (score, hwnd, wtitle, exe)
    return best[1:] if best else None


def _vdm():
    """IVirtualDesktopManager (documented COM API on Windows 10/11) or None."""
    try:
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wt.DWORD]
        ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
        ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        ole32.CoCreateInstance.restype = ctypes.c_long
        clsid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("aa509086-5ca9-4c25-8f95-589d3c07b48a").bytes_le)
        iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("a5cd92ff-29be-454c-8d04-d82879fb3f1b").bytes_le)
        p = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 23, ctypes.byref(iid), ctypes.byref(p))  # CLSCTX_ALL
        return p if hr == 0 and p.value else None
    except Exception:  # noqa: BLE001
        return None


def _on_current_desktop(vdm, hwnd):
    if not vdm:
        return True
    try:
        vtbl = ctypes.cast(vdm, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.HWND, ctypes.POINTER(ctypes.c_int))(vtbl[3])
        on = ctypes.c_int(0)
        hr = fn(vdm, hwnd, ctypes.byref(on))
        return hr != 0 or bool(on.value)
    except Exception:  # noqa: BLE001
        return True


def _desktop_id(vdm, hwnd):
    if not vdm or not hwnd:
        return None
    try:
        vtbl = ctypes.cast(vdm, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.HWND, ctypes.c_void_p)(vtbl[4])
        buf = (ctypes.c_byte * 16)()
        hr = fn(vdm, hwnd, ctypes.byref(buf))
        if hr == 0:
            return bytes(buf)
    except Exception:  # noqa: BLE001
        pass
    return None


def _active_desktop_id(vdm):
    fg = user32.GetForegroundWindow()
    return _desktop_id(vdm, fg) if fg else None


def _same_desktop(vdm, hwnd):
    """Is the window on the desktop that is active right now? Compares the desktop ids of
    the window and the foreground window (the active desktop's window): IsWindowOnCurrentVirtualDesktop
    is unreliable for processes spawned by the background OpenCode service on another desktop."""
    target = _desktop_id(vdm, hwnd)
    active = _active_desktop_id(vdm)
    if target and active:
        return target == active
    return _on_current_desktop(vdm, hwnd)


def _send_next_desktop():
    VK_LWIN, VK_CONTROL, VK_RIGHT, KEYUP = 0x5B, 0x11, 0x27, 2
    user32.keybd_event(VK_LWIN, 0, 0, None)
    time.sleep(0.02)
    user32.keybd_event(VK_CONTROL, 0, 0, None)
    time.sleep(0.02)
    user32.keybd_event(VK_RIGHT, 0, 0, None)
    time.sleep(0.05)
    user32.keybd_event(VK_RIGHT, 0, KEYUP, None)
    time.sleep(0.02)
    user32.keybd_event(VK_CONTROL, 0, KEYUP, None)
    time.sleep(0.02)
    user32.keybd_event(VK_LWIN, 0, KEYUP, None)


def _focus_on_other_desktop(hwnd, max_steps=12):
    """The window could not be focused (it is on another virtual desktop): press Win+Ctrl+Right
    until focusing it succeeds. Never presses a key when plain focusing already worked."""
    start = user32.GetForegroundWindow()
    idle = 0
    for step in range(max_steps):
        before = user32.GetForegroundWindow()
        _send_next_desktop()
        deadline = time.time() + 1.6
        changed = False
        while time.time() < deadline:
            time.sleep(0.1)
            now = user32.GetForegroundWindow()
            if now and before and now != before:
                changed = True
                break
        if not changed:
            idle += 1
            _log(f"switch: step {step + 1} no desktop change")
            if idle >= 3:
                break  # the shortcut does not switch desktops here
            continue
        idle = 0
        if _focus(hwnd):
            _log(f"switch: step {step + 1} focused")
            return True
        now = user32.GetForegroundWindow()
        if start and now == start:
            _log("switch: went around all desktops")
            break
    return _focus(hwnd)


def _focus(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, None)  # tap Alt: lets SetForegroundWindow through
    user32.keybd_event(0x12, 0, 2, None)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        fg = user32.GetForegroundWindow()
        tid_fg = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        tid_cur = kernel32.GetCurrentThreadId()
        if tid_fg and tid_fg != tid_cur:
            user32.AttachThreadInput(tid_cur, tid_fg, True)
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
            user32.SetFocus(hwnd)
            user32.AttachThreadInput(tid_cur, tid_fg, False)
        else:
            user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


def open_terminal(cwd):
    before = {w[0] for w in _windows()}
    try:
        subprocess.Popen(["wt.exe", "-d", cwd] if cwd else ["wt.exe"], close_fds=True)
    except OSError:
        try:
            subprocess.Popen(["cmd.exe", "/c", "start", "OpenCode", "cmd.exe"], cwd=cwd or None, close_fds=True)
        except OSError:
            return None
    deadline = time.time() + 4.0
    while time.time() < deadline:
        time.sleep(0.25)
        for hwnd, _title, _pid, exe in _windows():
            if hwnd not in before and exe in TERMINALS:
                return hwnd
    return None


def focus_opencode(cwd="", title=""):
    """Bring the OpenCode terminal of this session (title) to the front; True when a window was focused."""
    vdm = _vdm()
    wins = _windows()
    fg = user32.GetForegroundWindow()
    active = _active_desktop_id(vdm)
    _log(f"focus: cwd={cwd!r} title={title!r} active={_short(active)} fg={fg}")
    for hwnd, wtitle, _pid, exe in wins:
        if exe in TERMINALS or "opencode" in exe:
            _log(f"  win hwnd={hwnd} exe={exe} desktop={_short(_desktop_id(vdm, hwnd))} title={wtitle[:80]!r}")
    win = pick(wins, cwd, title, lambda h: _same_desktop(vdm, h))
    if win:
        hwnd = win[0]
        _log(f"  picked hwnd={hwnd} exe={win[2]} title={win[1][:80]!r}")
        # Focus first without touching desktops: if the window is already on the active desktop this
        # succeeds and no Win+Ctrl+Right is sent at all. Only when it fails switch desktops.
        ok = _focus(hwnd)
        _log(f"  focus={ok} fg_now={user32.GetForegroundWindow()}")
        if not ok:
            ok = _focus_on_other_desktop(hwnd)
            _log(f"  after desktop switch focus={ok} fg_now={user32.GetForegroundWindow()}")
        return ok
    _log("  no window, opening terminal")
    hwnd = open_terminal(cwd)
    if hwnd:
        ok = _focus(hwnd)
        _log(f"  opened hwnd={hwnd} focus={ok}")
        return ok
    return False


if __name__ == "__main__":
    cwd = sys.argv[1] if len(sys.argv) > 1 else ""
    title = sys.argv[2] if len(sys.argv) > 2 else ""
    sys.exit(0 if focus_opencode(cwd, title) else 1)
