// name: OpenCode status
// author: SSS1mba
// description: shows the active OpenCode session (thinking, a tool, a waiting permission) as a pill on the bar; needs the OpenCode plugin from https://github.com/SSS1mba/opencode-status-winrust
// The OpenCode half (TypeScript plugin, installs with install.py): https://github.com/SSS1mba/opencode-status-winrust
// The plugin writes `status = ...` and `until = ...` into this mod's settings file
// (%APPDATA%\WinRust\mods\settings\opencode-status.ini); setting() reads them fresh every time.
// The first run creates that file, empty, which hides the pill.
widget "OpenCode" 2.sec {
    let ends = setting("until", "")
    if ends != "" && now() < ends { setting("status", "") } else { "" }
}
