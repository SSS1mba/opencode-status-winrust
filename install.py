#!/usr/bin/env python3
"""Установка opencode-status (плагин OpenCode + выбранные фронтенды).

Нужен хотя бы один флаг (без флагов скрипт ничего не ставит и сразу выходит):
  --winRustIsland  «Динамический остров» WinRust: строка статуса и штатная карточка разрешений
  --winRustBar     пилюля «OpenCode» на панели задач WinRust (мод .rhai)
  --PythonIsland   Python-окошко с 4 кнопками (Allow / Always allow / Deny / View in terminal)
                   и панелью статуса всех активных сессий; синоним: --PyhonIsland
Флаги можно комбинировать (все три вместе тоже).
"""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else default


APPDATA = env_path("APPDATA", Path.home() / "AppData" / "Roaming")
LOCALAPPDATA = env_path("LOCALAPPDATA", Path.home() / "AppData" / "Local")
PROGRAM_FILES = env_path("ProgramFiles", Path(r"C:\Program Files"))
TOPBAR = PROGRAM_FILES / "topbar" / "topbar.exe"
TOPBAR_ISLAND = APPDATA / "topbar-island.txt"
MODS = APPDATA / "WinRust" / "mods"
STATE = LOCALAPPDATA / "WinRust" / "opencode-status"
PLUGIN_FILES = ("index.ts", "status.ts", "focus_terminal.py", "python_island.py")
FLAGS = "--winRustIsland, --winRustBar, --PythonIsland (--PyhonIsland)"


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "opencode"


def plugin_dir() -> Path:
    return config_dir() / "plugins" / "opencode-status"


def say(text: str = "") -> None:
    try:
        print(text, flush=True)
    except (UnicodeEncodeError, OSError):
        try:
            print(str(text).encode("ascii", "replace").decode("ascii"), flush=True)
        except OSError:
            pass


def post_reload() -> bool:
    """Попросить работающую панель WinRust перечитать настройки (WinRustReloadBarOpts)."""
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
    user32.RegisterWindowMessageW.restype = ctypes.c_uint
    user32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    hwnd = user32.FindWindowW("topbar", None)
    if not hwnd:
        return False
    msg = user32.RegisterWindowMessageW("WinRustReloadBarOpts")
    return bool(user32.PostMessageW(hwnd, msg, 0, 0))


def island_enabled() -> bool:
    try:
        return TOPBAR_ISLAND.read_text(encoding="utf-8", errors="ignore").strip() == "1"
    except OSError:
        return False


def start_python_frontend(plugin: Path, exe: str, use_windowless: bool) -> None:
    script = plugin / "python_island.py"
    if not script.is_file():
        return
    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    CREATE_NO_WINDOW = 0x08000000
    flags = (DETACHED_PROCESS if use_windowless else CREATE_NO_WINDOW) | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(
            [exe, str(script)],
            cwd=str(plugin),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    except OSError as exc:
        say(f"  не удалось запустить Python-окошко: {exc}")


def install(args: argparse.Namespace) -> int:
    problems = []

    # 1. Плагин OpenCode (глобальные локальные плагины ~/.config/opencode/plugins/)
    src_plugin = ROOT / "plugin"
    missing = [n for n in PLUGIN_FILES if not (src_plugin / n).is_file()]
    if missing:
        say(f"Ошибка: в {src_plugin} нет файлов: {', '.join(missing)}")
        return 1
    dst_plugin = plugin_dir()
    dst_plugin.mkdir(parents=True, exist_ok=True)
    for name in PLUGIN_FILES:
        shutil.copyfile(src_plugin / name, dst_plugin / name)
    say(f"Плагин OpenCode:  {dst_plugin}")

    # 2. config.json: какие фронтенды включены
    STATE.mkdir(parents=True, exist_ok=True)
    old = {}
    try:
        old = json.loads((STATE / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    cfg = {
        "island": bool(args.winrust_island),
        "bar": bool(args.winrust_bar),
        "python": bool(args.python_island),
        "debug": bool(old.get("debug", False)) if isinstance(old, dict) else False,
        "python_exe": sys.executable,
        "pythonw_exe": str(pythonw) if pythonw.is_file() else "",
    }
    (STATE / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    say(f"Настройки:        {STATE / 'config.json'}")

    # 3. --winRustIsland: хуки topbar + включённый «Динамический остров»
    if args.winrust_island:
        if TOPBAR.is_file():
            try:
                r = subprocess.run([str(TOPBAR), "--claude-hooks", "on"], capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    say("Остров WinRust:   приём событий (хуки) включён")
                else:
                    problems.append(f"включение хуков острова вернуло код {r.returncode}: {(r.stderr or r.stdout).strip()}")
            except Exception as exc:  # noqa: BLE001
                problems.append(f"не удалось запустить {TOPBAR}: {exc}")
            if not island_enabled():
                TOPBAR_ISLAND.parent.mkdir(parents=True, exist_ok=True)
                TOPBAR_ISLAND.write_text("1", encoding="utf-8")
                say("Остров WinRust:   «Показывать вверху экрана» включено (%APPDATA%\\topbar-island.txt = 1)")
            else:
                say("Остров WinRust:   «Динамический остров» уже включён")
            if post_reload():
                say("                  панель попрошена перечитать настройки")
        else:
            problems.append(f"topbar.exe не найден ({TOPBAR}) — «Динамический остров» WinRust недоступен")

    # 4. --winRustBar: мод Rhai для пилюли на панели задач
    if args.winrust_bar:
        src_mod = ROOT / "mod" / "opencode-status.rhai"
        if not src_mod.is_file():
            problems.append(f"нет файла мода {src_mod}")
        else:
            if not MODS.is_dir():
                problems.append(f"папка WinRust не найдена ({MODS}) — пилюля появится только после установки WinRust")
            MODS.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_mod, MODS / "opencode-status.rhai")
            say(f"Панель WinRust:   мод установлен ({MODS / 'opencode-status.rhai'})")

    # 5. --PythonIsland: окно с кнопками Allow / Always allow / Deny / View in terminal + статус всех сессий
    if args.python_island:
        t = subprocess.run([sys.executable, "-c", "import tkinter"], capture_output=True, text=True)
        if t.returncode != 0:
            problems.append("в Python нет модуля tkinter — окошко с кнопками не запустится (переустановите Python с tkinter)")
        start_python_frontend(dst_plugin, cfg["pythonw_exe"] or sys.executable, bool(cfg["pythonw_exe"]))
        say("Python-окошко:    установлено и запущено (4 кнопки: Allow / Always allow / Deny / View in terminal)")

    # 6. Итог и что дальше
    enabled = [name for name, on in (("--winRustIsland", args.winrust_island), ("--winRustBar", args.winrust_bar), ("--PythonIsland", args.python_island)) if on]
    say("")
    say("Установленные фронтенды: " + ", ".join(enabled))
    if args.winrust_island and args.python_island:
        say("  Карточку показывают оба фронтенда сразу: в острове — штатная (Отклонить = Deny, В терминале = перейти в терминал, Разрешить = Allow),")
        say("  в Python-окошке — Allow / Always allow / Deny / View in terminal. Ответ в любом из них убирает обе карточки.")
    elif args.winrust_island:
        say("  Карточка острова штатная: Отклонить = Deny, «В терминале» = перейти в терминал, Разрешить = Allow.")
        say("  Кнопки Always allow в острове нет (WinRust её не умеет) — она есть в Python-окошке (--PythonIsland).")
    elif args.python_island:
        say("  Python-окошко показывает и статус всех активных сессий (thinking / инструмент / ожидание разрешения).")
    say("")
    say("Дальше:")
    say("  1) OpenCode подхватит плагин сам; если нет — выполните: opencode service restart")
    if args.winrust_bar:
        say("  2) Нажмите один раз Alt+Space (или перезапустите rs-launcher), чтобы появилась пилюля «OpenCode» на панели.")
    say("  Проверка: попросите OpenCode выполнить команду, требующую подтверждения.")
    if problems:
        say("")
        say("Предупреждения:")
        for p in problems:
            say(f"  - {p}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Установить opencode-status. Нужен хотя бы один флаг фронтенда.",
        epilog=f"Флаги: {FLAGS}. Флаги можно комбинировать.",
    )
    parser.add_argument("--winRustIsland", dest="winrust_island", action="store_true",
                        help="«Динамический остров» WinRust: статус и штатная карточка разрешений")
    parser.add_argument("--winRustBar", dest="winrust_bar", action="store_true",
                        help="пилюля «OpenCode» на панели задач WinRust (мод .rhai)")
    parser.add_argument("--PythonIsland", "--PyhonIsland", dest="python_island", action="store_true",
                        help="Python-окошко с 4 кнопками (Allow / Always allow / Deny / View in terminal) и статусом всех сессий")
    args = parser.parse_args()
    if not (args.winrust_island or args.winrust_bar or args.python_island):
        say(f"Ничего не установлено: нужен хотя бы один флаг: {FLAGS}.")
        say("Пример: python install.py --winRustIsland --PyhonIsland")
        return 2
    return install(args)


if __name__ == "__main__":
    sys.exit(main())
