# opencode-status-winrust

Показывает сессии OpenCode в «Динамическом острове» и на панели задач WinRust и/или в Python-окошке с кнопками ответа на запросы разрешений. WinRust не патчится.

## Имена сессий

Во всех UI сессия подписывается заголовком из OpenCode (`ctx.session.get` → `title`, например «WinRust как замена проводника Windows»); пока заголовка нет — именем папки проекта.

- Остров: строка статуса и уведомление о завершении.
- Пилюля на панели: `WinRust как замена проводни… · shell: …` (до 40 символов).
- Python-окошко: заголовок карточки и панель статуса.

## Фронтенды и флаги установщика

| Флаг | Что ставит | Что видно |
|---|---|---|
| `--winRustIsland` | интеграцию со штатным островом WinRust (хуки, включённый остров) | строку статуса и карточку разрешения острова |
| `--winRustBar` | мод `mod/opencode-status.rhai` | пилюлю «OpenCode» на панели задач (до 40 символов) |
| `--PythonIsland` (синоним `--PyhonIsland`) | Python-окошко (tkinter) | окно с 4 кнопками и панель статуса всех активных сессий |

Флаги комбинируются (можно все три). Без флагов установщик выходит с ошибкой и ничего не ставит.

### Флаги

| Флаги | Статус | Карточка разрешений |
|---|---|---|
| (нет) | — | ошибка, ничего не ставится |
| `--winRustIsland` | «Динамический остров» | карточка острова |
| `--winRustBar` | пилюля на панели задач | нет — ответ в терминале OpenCode |
| `--PythonIsland` | панель статуса всех активных сессий | Python-окошко |
| `--winRustIsland --PyhonIsland` | остров + панель статуса | карточка острова и Python-окошко одновременно (ответ в любом убирает обе) |
| `--winRustIsland --winRustBar` | остров + пилюля | карточка острова |
| `--winRustBar --PyhonIsland` | пилюля + панель статуса | Python-окошко |
| все три флага | остров + пилюля + панель статуса | карточка острова и Python-окошко одновременно |

### Кнопки

| Кнопка | Где | Действие |
|---|---|---|
| **Allow** | остров («Разрешить»), Python-окошко | OpenCode получает `once` |
| **Always allow** | Python-окошко | OpenCode получает `always` — запомнить правило |
| **Deny** | остров («Отклонить»), Python-окошко | OpenCode получает `reject` |
| **View in terminal** | остров («В терминале»), Python-окошко | фокус на окно терминала OpenCode (при необходимости переключает виртуальный рабочий стол, разворачивает свёрнутое, открывает Windows Terminal в папке проекта); вопрос остаётся в терминале OpenCode |

Карточка острова штатная (3 кнопки WinRust: «Отклонить / В терминале / Разрешить»); подписи и заголовок без патча WinRust не меняются: «Отклонить» = Deny, «В терминале» = View in terminal, «Разрешить» = Allow. Кнопки Always allow в острове нет — она есть в Python-окошке (`--PythonIsland`). Текст запроса обрезается до 150 символов, чтобы «Разрешить» не блокировалась как «Не помещается».

**Панель статуса Python-окошка.** Пока нет запроса разрешения, окно показывает до 8 активных сессий сразу, свежие сверху:

```
• WinRust как замена проводника Windows · thinking
• Другая сессия · shell: python install.py
• Третья сессия · need shell
```

Когда приходит запрос, панель сменяется карточкой с 4 кнопками; после ответа возвращается. Если в очереди ещё есть запросы, в карточке написано `ещё в очереди: N`.

**Очередь.** Показывается одна заявка; остальные ждут в `queue/` и показываются по очереди. Ответ в терминале OpenCode тоже снимает карточку и очередь.

**Пилюля на панели задач** (`--winRustBar`): последняя активная сессия, до 40 символов; при нескольких активных — `×2 · …`. Пока сессия занята, `until` продлевается раз в 15 с (+75 с).

## Что должно быть включено и где

1. **OpenCode v2.x**: плагин в `~/.config/opencode/plugins/opencode-status/` (`index.ts`, `status.ts`, `focus_terminal.py`, `python_island.py`). После установки при запущенном OpenCode — `opencode service restart`.
2. **Python 3.8+** с `tkinter`: для Python-окошка (`--PythonIsland`) и кнопки «В терминале» / «View in terminal» (плагин запускает `focus_terminal.py`). Путь к Python установщик пишет в `config.json`.
3. **WinRust** (`--winRustIsland` / `--winRustBar`), компонент «Панель задач»:
   - «Динамический остров»: установщик сам включает `%APPDATA%\topbar-island.txt = 1` и шлёт панели `WinRustReloadBarOpts`;
   - приём событий в острове: переключателя в rust-settings нет — установщик включает хуки служебной командой `topbar.exe` (с бэкапом файла настроек пользователя);
   - мод-пилюля: `%APPDATA%\WinRust\mods\opencode-status.rhai`, перечитывается по `Alt+Space`.

## Установка — все варианты запуска

```powershell
git clone https://github.com/SSS1mba/opencode-status-winrust.git
cd opencode-status-winrust

python install.py                                        # ошибка: нужен хотя бы один флаг, ничего не ставится
python install.py --winRustIsland                        # остров: статус + карточка разрешений
python install.py --winRustBar                           # только пилюля на панели задач
python install.py --PythonIsland                         # только Python-окошко: 4 кнопки + статус всех сессий
python install.py --winRustIsland --PyhonIsland          # остров + Python-окошко
python install.py --winRustIsland --winRustBar           # остров + пилюля
python install.py --winRustBar --PyhonIsland             # пилюля + Python-окошко
python install.py --winRustIsland --winRustBar --PyhonIsland   # всё вместе
python uninstall.py                                      # удалить все

# Python-зависимости: сторонних библиотек нет, pip не нужен — только стандартная библиотека и tkinter:
python -c "import tkinter"                               # проверка; если ошибка — переустановите Python с компонентом tcl/tk
```

- Флаги: `--winRustIsland`, `--winRustBar`, `--PythonIsland` (принимается и `--PyhonIsland`). Регистр букв важен, порядок любой.
- При любом флаге ставится плагин OpenCode; каждый флаг включает свой фронтенд в `config.json`.
- `--PythonIsland` сразу запускает окошко; плагин следит, чтобы оно было запущено (один экземпляр на пользователя).
- После установки: `opencode service restart` (если OpenCode был открыт), для пилюли — `Alt+Space`.

Повторный запуск `install.py` с другим набором флагов переключает фронтенды.

## Настройки и файлы

`%LOCALAPPDATA%\WinRust\opencode-status\config.json`:

```json
{
  "island": true,
  "bar": true,
  "python": false,
  "debug": false,
  "python_exe": "C:\\Python314\\python.exe",
  "pythonw_exe": "C:\\Python314\\pythonw.exe"
}
```

- `debug: true` (или `OPENCODE_STATUS_DEBUG=1`) — писать `debug.log`.
- `sessions\<sessionID>.json` — состояние сессии (`title`, `thinking` / `tool` / `waiting` / `idle` / `error`);
- `queue\<время>-<requestID>.json` — очередь запросов разрешений;
- `answers\<requestID>.json` — ответ из карточки, его забирает экземпляр OpenCode — владелец сессии (`ctx.permission.reply`);
- `leader.lock` — экземпляр плагина, показывающий карточки острова;
- `python-island.pid`, `python-island.log` — PID и ошибки Python-окошка.

Мод-пилюля читает `%APPDATA%\WinRust\mods\settings\opencode-status.ini` (`status`, `until`), пишет туда плагин при `"bar": true`.

## Удаление

```powershell
python uninstall.py                # снять все три фронтенда, плагин и хуки острова
python uninstall.py --keep-hooks   # то же, но оставить хуки острова в настройках пользователя
```

`uninstall.py` не требует флагов и не помнит, что ставилось: останавливает Python-окошко, удаляет папку плагина, мод и его файлы (`opencode-status*`), `%LOCALAPPDATA%\WinRust\opencode-status`, выключает хуки острова. Настройка «Динамический остров» остаётся как была; для пилюли нажмите `Alt+Space`.

## Ограничения

- Остров одновременно показывает одну карточку; подписи кнопок и заголовок карточки — штатные (WinRust), без патча не меняются, кнопки Always allow в острове нет. Правая кнопка мыши по карточке острова работает как «В терминале» — переключает на терминал.
- Python-окошко — правый верхний угол основного экрана, поверх всех окон; кнопки активны сразу, текст запроса в прокручиваемом поле. Показывает до 8 активных сессий.
- «View in terminal» сначала ищет терминал с заголовком своей сессии (`OC | <имя сессии>`), затем любой OpenCode-терминал / процесс `opencode`, иначе любой терминал. Переключение рабочего стола — Win+Ctrl+→ и `IVirtualDesktopManager` (ждёт завершения каждого переключения, до 12 шагов); если сочетания переназначены, может не сработать. Окна нет — открывает Windows Terminal (`wt.exe -d <папка>`).
- Остров скрыт в полноэкранном приложении: хук закрывается без карточки, заявка снимается с очереди, вопрос остаётся в терминале.
- WinRust сам держит карточку острова 110 с; после этого плагин сразу показывает её заново (запрос остаётся в `queue/`), поэтому карточка висит, пока на неё не ответят.
- Пилюля — до 40 символов, до 6 пилюль на панели (лимит WinRust).
- Python-окошко — один экземпляр на пользователя (мьютекс); плагин перезапускает его раз в 15 с, если оно не запущено.
- `--winRustBar` без других фронтендов карточку разрешений не показывает.
- Пока заголовок сессии OpenCode не сгенерирован, показывается имя папки проекта.

## Проверка

```powershell
node tests\status.test.ts        # чистые функции plugin/status.ts
python tests\python_check.py     # выбор окна терминала и хелперы Python-окошка
```

## Как это работает (для разработчиков)

**Плагин OpenCode** (`plugin/index.ts`, ставится в `~/.config/opencode/plugins/opencode-status/`):

- ловит `ctx.tool.hook("execute.before"/"execute.after")` и `ctx.event.subscribe`; состояние каждой сессии пишет в `sessions/<sessionID>.json` (`thinking` / `tool` / `waiting` / `idle` / `error`, поля `title`, `tool`, `detail`, `since`, `updated`). Заголовок сессии берётся через `ctx.session.get({ sessionID })` при старте шага и перед `permission.asked` (кэш 15 с, откат — имя папки проекта). Пока сессия занята, раз в 15 с обновляет `updated`; файлы старше 75 с считаются протухшими.
- на `permission.asked` кладёт заявку в `queue/<13 цифр времени>-<requestID>.json` (`id`, `sessionID`, `action`, `resources`, `message`, `cwd`, `project`, `title`) и запоминает `pending[requestID]`. На `permission.replied` (ответ в терминале OpenCode) удаляет файлы заявки/ответа и возвращает сессии рабочее состояние.
- ответы из карточек — файлы `answers/<requestID>.json`: `{ "id", "decision": "allow" | "always" | "deny", "message" }`. Экземпляр плагина — владелец заявки — раз в 250 мс читает ответы для своих `pending` и вызывает `ctx.permission.reply({ sessionID, requestID, decision: "once" | "always" | "reject", message })`; после ответа `permission.replied` удаляет файл из `queue/` (карточки и Python-окошко видят, что заявка закрыта). Очередь общая для всех экземпляров плагина; `queue` чистится через 10 мин, `answers` — через 5 мин.
- **остров** (`config.island`): на каждое событие запускает `topbar.exe --hook` и пишет JSON в stdin (схема WinRust: `hook_event_name` = `PreToolUse` / `Stop` / `SessionEnd` / `PermissionRequest`, `session_id`, `cwd`, `tool_name`, `tool_input`). WinRust берёт имя сессии из последнего компонента `cwd`, поэтому плагин шлёт `cwd = <папка>\<заголовок сессии>` (`status.ts::nameCwd`). Текст заявки обрезается `fitCardText` до 150 символов, чтобы кнопка «Разрешить» не блокировалась как «Не помещается». Карточки показывает только лидер: `leader.lock` создаётся эксклюзивно (`wx`), его mtime обновляется, через 6 с lock считается протухшим; лидер запускает один `topbar.exe --hook` на первую заявку очереди и ждёт stdout: `{"hookSpecificOutput":{"decision":{"behavior":"allow"|"deny"}}}`. Пустой ответ после ≥1 с и раньше 100 с (средняя кнопка «В терминале» или правый клик) — плагин запускает `focus_terminal.py` (фокус/открытие терминала) и не пишет ответ, вопрос остаётся в терминале OpenCode; пустой ответ после 100 с — это таймаут самой WinRust (110 с), файл заявки остаётся в `queue/` и карточка показывается заново (висит, пока не ответят); если файл заявки исчез (ответили в терминале или в Python-окошке), дочерний процесс убивается — карточка острова пропадает. После `Stop` сессии плагин повторно шлёт статус другой активной сессии (`restoreIslandStatus`), иначе штатный остров оставил бы строку пустой.
- **панель задач** (`config.bar`): `refreshIni` атомарно пишет `%APPDATA%\WinRust\mods\settings\opencode-status.ini` (`status` — последняя активная сессия, `×N · …` при нескольких, до 40 символов; `until` — локальное время `updated + 75 с`). Мод `mod/opencode-status.rhai` — `widget "OpenCode" 2.sec`, читает эти ключи через `setting()` и показывает текст, пока `now() < until`.
- **Python-окошко** (`config.python`): плагин раз в 15 с проверяет `python-island.pid` и запускает `python_island.py` через `pythonw.exe`, если процесса нет.

**Python-окошко** (`plugin/python_island.py`, tkinter, один экземпляр на пользователя через мьютекс `Local\opencode-status-python-island`):

- раз в 200 мс читает `config.json`, `queue/` и `sessions/`. Если очередь не пуста — показывает карточку первой заявки (4 кнопки: Allow / Always allow / Deny / View in terminal; `ещё в очереди: N`), кнопки пишут `answers/<id>.json` и прячут карточку до смены головы очереди. Если очередь пуста — показывает панель всех активных сессий (`status_lines`, до 8 строк) или прячется. `config.python == false` (переустановка без `--PythonIsland`) — окно завершается.
- «View in terminal» (и «В терминале» в острове) кладёт `focus_terminal.py <cwd> <title>`: `EnumWindows` ищет окно терминала, сильнее всего совпадающее с заголовком сессии (`OC | <title>`), затем любой OpenCode-терминал / процесс `opencode`, затем по имени папки, иначе любой терминал; переключает виртуальный рабочий стол через `IVirtualDesktopManager` (`IsWindowOnCurrentVirtualDesktop` / `GetWindowDesktopId`) + Win+Ctrl+→, дожидаясь каждого переключения (до 12 шагов, с остановкой при возврате на исходный стол), разворачивает и выводит окно на передний план; если окна нет — запускает `wt.exe -d <папка>` (fallback `cmd.exe`).

**Установщик** (`install.py`) без флагов выходит с кодом 2 и ничего не трогает. С флагами: копирует файлы плагина в `~/.config/opencode/plugins/opencode-status/`, пишет `config.json` (`island`/`bar`/`python` по флагам, сохраняет `debug`, пути `python_exe`/`pythonw_exe`), для `--winRustIsland` включает хуки острова служебной командой `topbar.exe` (единственный способ включить приём событий в штатном WinRust), при необходимости ставит `%APPDATA%\topbar-island.txt = 1` и шлёт окну `topbar` сообщение `WinRustReloadBarOpts`, для `--winRustBar` копирует мод, для `--PythonIsland` запускает окошко. `uninstall.py` не помнит флагов: убивает процессы `python_island.py`, удаляет папку плагина, `opencode-status*` из папок мода, весь `%LOCALAPPDATA%\WinRust\opencode-status` и выключает хуки (`--keep-hooks` — оставить).

**Файлы:** `plugin/status.ts` — чистые функции (имена, `fitCardText`, `permissionEvent`, `parseHookDecision`, `modSummary`, `iniText`, `queueFileName`); `plugin/focus_terminal.py` — фокус терминала и рабочие столы; `plugin/python_island.py` — окно; `mod/opencode-status.rhai` — виджет панели; `install.py`, `uninstall.py`; `tests/status.test.ts`, `tests/python_check.py`.
