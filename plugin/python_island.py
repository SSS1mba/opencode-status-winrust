#!/usr/bin/env python3
"""Python frontend for opencode-status: an always-on-top window with four buttons
(Allow / Always allow / Deny / View in terminal) for OpenCode permission requests.
The buttons are always enabled and the request text is shown in full in a scrollable box.
When neither WinRust island nor WinRust bar is enabled it also shows a compact status line."""
import ctypes
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    from focus_terminal import focus_opencode
except Exception:  # noqa: BLE001
    def focus_opencode(cwd=""):
        return False


APPDATA = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
LOCALAPPDATA = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
STATE = os.path.join(LOCALAPPDATA, "WinRust", "opencode-status")
SESSIONS = os.path.join(STATE, "sessions")
QUEUE = os.path.join(STATE, "queue")
ANSWERS = os.path.join(STATE, "answers")
CONFIG = os.path.join(STATE, "config.json")
PIDFILE = os.path.join(STATE, "python-island.pid")
LOG = os.path.join(STATE, "python-island.log")
STALE_MS = 75_000
DENY_MESSAGE = "Denied from the opencode-status window"
MUTEX_NAME = "Local\\opencode-status-python-island"
_MUTEX = None


def log(text):
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def single_instance():
    global _MUTEX
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    h = kernel32.CreateMutexW(None, 0, MUTEX_NAME)
    if not h or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return False
    _MUTEX = h
    return True


def one_line(value, limit):
    return " ".join(str(value or "").split())[:limit]


def clip(text, limit):
    t = str(text or "")
    return t if len(t) <= limit else t[: max(0, limit - 1)] + "…"


def queue_files():
    try:
        return sorted(n for n in os.listdir(QUEUE) if n.endswith(".json"))
    except OSError:
        return []


def session_text(s):
    who = clip(one_line(s.get("title"), 80), 28) or one_line(s.get("project"), 24) or "opencode"
    state = s.get("state")
    if state == "waiting":
        return f"{who} · need {one_line(s.get('detail'), 20) or 'permission'}"
    if state == "tool":
        detail = one_line(s.get("detail"), 80)
        tool = s.get("tool") or "tool"
        return f"{who} · {tool}: {detail}" if detail else f"{who} · {tool}"
    if state == "error":
        return f"{who} · error"
    return f"{who} · thinking"


def active_sessions():
    """All busy OpenCode sessions (thinking / tool / waiting), most recently updated first."""
    now = int(time.time() * 1000)
    all_sessions = []
    try:
        names = os.listdir(SESSIONS)
    except OSError:
        return []
    for name in names:
        if not name.endswith(".json"):
            continue
        s = read_json(os.path.join(SESSIONS, name))
        if isinstance(s, dict):
            all_sessions.append(s)
    active = [s for s in all_sessions if s.get("state") != "idle" and now - int(s.get("updated") or 0) <= STALE_MS]
    active.sort(key=lambda s: (int(s.get("updated") or 0), int(s.get("since") or 0)), reverse=True)
    return active


def status_lines(limit=8):
    """One line per active session for the persistent Python status panel."""
    return [f"• {session_text(s)}" for s in active_sessions()[:limit]]


def status_text():
    lines = status_lines()
    return "\n".join(lines)


class App:
    def __init__(self, root):
        import tkinter as tk
        self.tk = tk
        self.root = root
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#3a3c46")
        self.cfg = {}
        self.cfg_at = 0.0
        self.head_file = None
        self.req = None
        self.req_id = None
        self.shown_id = None
        self.answered = None
        self.suppressed = None
        self.mode = None
        self.visible = False
        self.status_value = ""
        self.action_base = "permission"
        self.queue_extra = 0

        self.card = tk.Frame(root, bg="#15161a", padx=14, pady=12)
        self.title = tk.Label(self.card, text="OpenCode", bg="#15161a", fg="#f2f3f5", font=("Segoe UI", 11, "bold"), anchor="w")
        self.title.pack(fill="x")
        self.action = tk.Label(self.card, text="", bg="#15161a", fg="#9aa0ae", font=("Segoe UI", 9), anchor="w")
        self.action.pack(fill="x", pady=(2, 8))
        body = tk.Frame(self.card, bg="#0f1014")
        body.pack(fill="both", expand=True)
        self.text = tk.Text(body, height=5, width=64, wrap="word", bg="#0f1014", fg="#e7e8ec", font=("Consolas", 10),
                            relief="flat", bd=0, padx=8, pady=6, highlightthickness=0, insertbackground="#e7e8ec", selectbackground="#2f3a55")
        self.scroll = tk.Scrollbar(body, orient="vertical", command=self.text.yview, width=10)
        self.text.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<MouseWheel>", lambda e: self._wheel(e))
        self.text.configure(state="disabled")

        row = tk.Frame(self.card, bg="#15161a")
        row.pack(fill="x", pady=(10, 0))

        def button(parent, text, cmd, bg, fg="#f2f3f5", abg=None):
            return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=abg or bg, activeforeground=fg,
                             relief="flat", bd=0, highlightthickness=0, font=("Segoe UI", 10), padx=10, pady=5, cursor="hand2")

        self.b_allow = button(row, "Allow", lambda: self.answer("allow"), "#2563eb", abg="#1d4ed8")
        self.b_always = button(row, "Always allow", lambda: self.answer("always"), "#0f766e", abg="#0d5f59")
        self.b_deny = button(row, "Deny", lambda: self.answer("deny"), "#3a2629", fg="#ffd4d4", abg="#523035")
        self.b_term = button(row, "View in terminal", self.view_terminal, "#2c2f3a", abg="#3b3f4e")
        for b in (self.b_allow, self.b_always, self.b_deny, self.b_term):
            b.pack(side="left", expand=True, fill="x", padx=3)

        self.status = tk.Frame(root, bg="#15161a", padx=14, pady=8)
        self.status_label = tk.Label(self.status, text="", bg="#15161a", fg="#f2f3f5", font=("Segoe UI", 10), anchor="w", justify="left", wraplength=520)
        self.status_label.pack(fill="x")

    def _wheel(self, event):
        self.text.yview_scroll(int(-event.delta / 120), "units")
        return "break"

    def place_top_right(self):
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        h = self.root.winfo_reqheight()
        x = max(0, self.root.winfo_screenwidth() - w - 16)
        self.root.geometry(f"{w}x{h}+{x}+16")

    def show(self):
        if not self.visible:
            self.place_top_right()
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.visible = True

    def hide(self):
        if self.visible:
            self.root.withdraw()
            self.visible = False

    def set_action(self, extra=None):
        if extra is not None:
            self.queue_extra = extra
        text = self.action_base + (f" · ещё в очереди: {self.queue_extra}" if self.queue_extra > 0 else "")
        if str(self.action.cget("text")) != text:
            self.action.configure(text=text)

    def fill_card(self, req):
        project = one_line(req.get("project"), 40) or os.path.basename(str(req.get("cwd") or "").rstrip("\\/")) or "opencode"
        name = clip(one_line(req.get("title"), 80), 44) or project
        self.title.configure(text=f"OpenCode · {name}")
        self.action_base = one_line(req.get("action"), 40) or "permission"
        self.set_action()
        resources = req.get("resources") if isinstance(req.get("resources"), list) else []
        lines = [str(r) for r in resources if str(r).strip()]
        message = str(req.get("message") or "").strip()
        if message and message not in lines:
            lines.append(message)
        body = "\n".join(lines) if lines else "(no details)"
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", body)
        self.text.configure(state="disabled")
        self.text.yview_moveto(0)

    def show_card(self, req):
        if self.mode != "card":
            self.status.pack_forget()
            self.card.pack(padx=1, pady=1)
            self.mode = "card"
        self.fill_card(req)
        self.place_top_right()
        self.show()

    def show_status(self, text):
        if self.mode != "status":
            self.card.pack_forget()
            self.status.pack(padx=1, pady=1)
            self.mode = "status"
        self.status_label.configure(text=text)
        self.place_top_right()
        self.show()

    def answer(self, decision):
        rid = self.req_id
        if not rid:
            return
        payload = {"id": rid, "decision": decision, "message": DENY_MESSAGE if decision == "deny" else "", "ts": int(time.time() * 1000)}
        try:
            write_json(os.path.join(ANSWERS, f"{rid}.json"), payload)
        except OSError as exc:
            log(f"answer write failed: {exc}")
            return
        self.answered = rid
        self.hide()

    def view_terminal(self):
        rid = self.req_id
        if not rid:
            return
        cwd = str((self.req or {}).get("cwd") or "")
        title = str((self.req or {}).get("title") or "")
        self.suppressed = rid
        self.hide()

        def run():
            try:
                ok = focus_opencode(cwd, title)
            except Exception:  # noqa: BLE001
                ok = False
            if not ok:
                def restore():
                    if self.suppressed == rid:
                        self.suppressed = None
                try:
                    self.root.after(0, restore)
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            now = time.time()
            if now - self.cfg_at > 2.0:
                cfg = read_json(CONFIG)
                self.cfg = cfg if isinstance(cfg, dict) else {}
                self.cfg_at = now
                if self.cfg.get("python") is False:
                    # re-running install.py without --PythonIsland switches this frontend off
                    self.hide()
                    self.root.after(50, self.root.destroy)
                    return
            files = queue_files()
            head = files[0] if files else None
            self.head_file = head
            req = read_json(os.path.join(QUEUE, head)) if head else None
            rid = str(req.get("id") or "") if isinstance(req, dict) else ""
            if req and rid:
                if self.suppressed and self.suppressed != rid:
                    self.suppressed = None
                if self.answered and self.answered != rid:
                    self.answered = None
                self.req = req
                self.req_id = rid
                if rid == self.suppressed or rid == self.answered:
                    self.hide()
                else:
                    extra = max(0, len(files) - 1)
                    if rid != self.shown_id:
                        self.shown_id = rid
                        self.fill_card(req)
                    self.set_action(extra)
                    if self.mode != "card":
                        self.mode = "card"
                        self.status.pack_forget()
                        self.card.pack(padx=1, pady=1)
                    self.place_top_right()
                    self.show()
            else:
                self.req = None
                self.req_id = None
                self.shown_id = None
                self.suppressed = None
                self.answered = None
                # Persistent panel: every active session (thinking / tool / need permission) at once,
                # regardless of whether the WinRust island or bar is also showing a status.
                text = status_text()
                if text:
                    if text != self.status_value or self.mode != "status":
                        self.status_value = text
                        self.show_status(text)
                else:
                    self.status_value = ""
                    self.hide()
        except Exception as exc:  # noqa: BLE001
            log(f"poll: {exc}")
        try:
            self.root.after(200, self.poll)
        except Exception:  # noqa: BLE001
            pass


def main():
    os.makedirs(STATE, exist_ok=True)
    if not single_instance():
        return 0
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass
    try:
        import tkinter as tk
    except Exception as exc:  # noqa: BLE001
        log(f"tkinter unavailable: {exc}")
        return 1
    try:
        with open(PIDFILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    root = tk.Tk()
    app = App(root)
    root.after(50, app.poll)
    try:
        root.mainloop()
    finally:
        try:
            with open(PIDFILE, "r", encoding="utf-8") as f:
                mine = f.read().strip() == str(os.getpid())
            if mine:
                os.unlink(PIDFILE)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
