#!/usr/bin/env python3
"""Удаление opencode-status: пытается снять все три фронтенда и сам плагин OpenCode,
без флагов и без памяти о том, что было установлено.

  --PythonIsland  -> останавливает Python-окошко, удаляет его файлы и рабочие данные
  --winRustBar    -> удаляет мод .rhai, его настройки, данные и логи
  --winRustIsland -> выключает хуки острова (служебная команда topbar)
  плагин          -> удаляет папку плагина OpenCode

Запуск:  python uninstall.py [--keep-hooks]
  --keep-hooks  не выключать хуки острова в настройках пользователя
"""
import argparse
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
MODS = APPDATA / "WinRust" / "mods"
STATE = LOCALAPPDATA / "WinRust" / "opencode-status"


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


def python_frontend_pids() -> set[int]:
    """PID из pid-файла плюс все процессы python/pythonw с python_island.py в командной строке."""
    pids: set[int] = set()
    try:
        pids.add(int((STATE / "python-island.pid").read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        pass
    try:
        ps = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*python_island.py*' -and $_.Name -like 'python*' } | ForEach-Object { $_.ProcessId }"],
            capture_output=True, text=True, timeout=25,
        )
        for line in (ps.stdout or "").splitlines():
            try:
                pids.add(int(line.strip()))
            except ValueError:
                pass
    except Exception:  # noqa: BLE001
        pass
    pids.discard(os.getpid())
    return {p for p in pids if p > 0}


def stop_python_frontend() -> int:
    killed = 0
    for pid in python_frontend_pids():
        try:
            r = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                killed += 1
        except Exception:  # noqa: BLE001
            pass
    return killed


def remove(path: Path) -> bool:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            return True
        if path.exists() or path.is_symlink():
            path.unlink()
            return True
    except OSError as exc:
        say(f"  не удалось удалить {path}: {exc}")
    return False


def remove_mod_files() -> int:
    """Мод, его настройки, данные и логи (известные имена и opencode-status* в папках WinRust)."""
    removed = 0
    targets = [
        MODS / "opencode-status.rhai",
        MODS / "opencode-status.txt",
        MODS / "settings" / "opencode-status.ini",
        MODS / "data" / "opencode-status.txt",
        MODS / "logs" / "opencode-status.log",
    ]
    for sub in ("settings", "data", "logs"):
        folder = MODS / sub
        try:
            if folder.is_dir():
                for p in folder.glob("opencode-status*"):
                    targets.append(p)
        except OSError:
            pass
    seen = set()
    for path in targets:
        if path in seen:
            continue
        seen.add(path)
        if remove(path):
            removed += 1
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description="Удалить opencode-status: все три фронтенда и плагин OpenCode.")
    parser.add_argument("--keep-hooks", action="store_true", help="оставить хуки острова в настройках пользователя")
    args = parser.parse_args()

    # 1. --PythonIsland: окно с 4 кнопками Allow / Always allow / Deny / View in terminal (pid-файл + процессы python_island.py)
    killed = stop_python_frontend()
    say("Python-окошко:    " + (f"остановлено (процессов: {killed})" if killed else "не запущено"))

    # 2. Плагин OpenCode и файлы Python-фронтенда (index.ts, status.ts, focus_terminal.py, python_island.py)
    pdir = plugin_dir()
    say("Плагин OpenCode:  " + (f"удалён ({pdir})" if remove(pdir) else f"не найден ({pdir})"))

    # 3. --winRustBar: мод-пилюля и его файлы
    n = remove_mod_files()
    say("Мод WinRust:      " + (f"удалён (файлов: {n})" if n else "не найден"))

    # 4. Рабочие данные всех фронтендов (config.json, sessions, queue, answers, pid, логи)
    say("Рабочие файлы:    " + (f"удалены ({STATE})" if remove(STATE) else f"не найдены ({STATE})"))

    # 5. --winRustIsland: выключить хуки острова в настройках пользователя
    if not args.keep_hooks and TOPBAR.is_file():
        try:
            r = subprocess.run([str(TOPBAR), "--claude-hooks", "off"], capture_output=True, text=True, timeout=30)
            say("Хуки острова:     " + ("выключены" if r.returncode == 0 else f"код {r.returncode}"))
        except Exception as exc:  # noqa: BLE001
            say(f"Хуки острова:     не удалось выключить: {exc}")
    else:
        say("Хуки острова:     оставлены как есть")

    say("")
    say("Готово. Чтобы пилюля «OpenCode» исчезла с панели, нажмите Alt+Space (rs-launcher перечитает моды) или перезайдите в Windows.")
    say("Настройка «Динамический остров» в WinRust осталась как была.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
