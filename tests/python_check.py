# Self-check of the Python helpers (focus_terminal.py, python_island.py). Run: python tests/python_check.py
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "plugin"))

import focus_terminal as F  # noqa: E402
import python_island as P  # noqa: E402

# --- window picking: OpenCode terminal wins; a browser mentioning opencode never matches ---
wins = [
    (1, "OpenCode docs - Edge", 10, "msedge.exe"),
    (2, "Windows PowerShell", 11, "windowsterminal.exe"),
    (3, "OC | WinRust - OpenCode", 12, "windowsterminal.exe"),
    (4, "opencode", 13, "opencode.exe"),
    (5, "project - Visual Studio Code", 14, "code.exe"),
]
assert F.pick(wins, "C:\\a\\proj")[0] == 3, "OC | title in a terminal wins"
assert F.pick([wins[0], wins[1], wins[4]], "C:\\a\\proj")[0] == 2, "any terminal is the fallback, browser is not"
assert F.pick([wins[3]], "")[0] == 4, "opencode desktop window"
assert F.pick([wins[0], wins[4]], "") is None, "nothing terminal-like"
two = [(1, "OC | Session A", 10, "windowsterminal.exe"), (2, "OC | Session B", 11, "windowsterminal.exe")]
assert F.pick(two, "", "Session B")[0] == 2, "the session title picks its own terminal"
assert F.pick(two, "", "")[0] == 1
assert F.pick(two, "", "Session B", lambda h: h == 1)[0] == 2, "title match beats the current desktop tie-break"
assert F.pick(two, "", "")[0] == 1
w2 = [(1, "proj — terminal", 20, "windowsterminal.exe"), (2, "Other", 21, "windowsterminal.exe")]
assert F.pick(w2, "C:\\work\\proj")[0] == 1, "project folder name in a terminal title"
assert "python" in F._exe(os.getpid()), "own process exe is readable"

# --- virtual desktop manager object (documented COM API) ---
vdm = F._vdm()
assert vdm is not None, "IVirtualDesktopManager is available"
assert F._on_current_desktop(vdm, 0) in (True, False)

# --- Python frontend status helpers (session title first, project folder as fallback) ---
assert P.session_text({"project": "proj", "state": "tool", "tool": "shell", "detail": "git status"}) == "proj · shell: git status"
assert P.session_text({"project": "proj", "state": "waiting", "detail": "shell"}) == "proj · need shell"
assert P.session_text({"project": "proj", "state": "thinking"}) == "proj · thinking"
assert P.session_text({"project": "proj", "state": "error"}) == "proj · error"
assert P.session_text({"title": "Понятное имя сессии", "project": "proj", "state": "thinking"}) == "Понятное имя сессии · thinking"
assert P.clip("abcdef", 4) == "abc…"
assert P.one_line("a\n  b", 10) == "a b"
assert isinstance(P.status_lines(), list)
assert P.status_text() == "\n".join(P.status_lines())

print("ok: python checks passed")
