// Self-check of the pure helpers (plugin/status.ts). Run: node tests/status.test.ts
import assert from "node:assert/strict"
import * as S from "../plugin/status.ts"

// paths and tool texts
assert.equal(S.basename("C:\\Users\\makno\\proj\\"), "proj")
assert.equal(S.basename("C:/a/b/notes.txt"), "notes.txt")
assert.equal(S.basename(""), "")

// readable session names: OpenCode session title first, project folder as fallback
assert.equal(S.displayName({ title: "WinRust как замена проводника Windows", project: "winrust" }), "WinRust как замена проводника Windows")
assert.equal(S.displayName({ project: "winrust" }), "winrust")
assert.equal(S.displayName({}), "opencode")
assert.equal(S.clip("abcdef", 4), "abc…")
assert.equal(S.clip("abc", 4), "abc")
assert.equal(S.basename(S.nameCwd("WinRust: как замена?", "C:\\work\\proj")), "WinRust как замена")

assert.deepEqual(S.islandInput("shell", { command: "git status; ls" }), { command: "git status; ls" })
assert.deepEqual(S.islandInput("edit", { path: "C:\\a\\b\\main.rs", old: "x" }), { file_path: "C:\\a\\b\\main.rs" })
assert.deepEqual(S.islandInput("grep", { pattern: "foo(" }), { command: "foo(" })
assert.equal(S.toolDetail("shell", { command: "git status\nsecond line" }), "git status second line")
assert.equal(S.toolDetail("edit", { path: "C:\\a\\b\\main.rs" }), "main.rs")
assert.equal(S.toolDetail("read", { path: "/x/y.ts" }), "y.ts")

// permission card: stock WinRust hook fields
const permEvent = S.permissionEvent({ id: "per_1", sessionID: "ses_1", action: "shell", resources: ["chcp 65001 > $null", "Get-Content x"], cwd: "C:\\Users\\makno\\opencode status" })
assert.equal(permEvent.hook_event_name, "PermissionRequest")
assert.equal(permEvent.tool_name, "shell")
assert.deepEqual(permEvent.tool_input, { command: "chcp 65001 > $null ; Get-Content x" })
assert.deepEqual(Object.keys(permEvent).sort(), ["cwd", "hook_event_name", "session_id", "tool_input", "tool_name"])
const ext = S.permissionEvent({ action: "external_directory", resources: ["C:/Temp/*"], cwd: "C:\\p" })
assert.deepEqual(ext.tool_input, { file_path: "C:/Temp/*" })
// the stock WinRust card takes the session name from the last cwd component: put it there
const titled = S.permissionEvent({ action: "shell", resources: ["ls"], cwd: "C:\\p\\proj", title: "My session" })
assert.equal(S.basename(titled.cwd), "My session")
assert.equal(S.basename(S.permissionEvent({ action: "shell", resources: ["ls"], cwd: "C:\\p\\proj" }).cwd), "proj")

// card text always fits: short stays, long is cut, huge tokens are shortened
assert.equal(S.fitCardText("git status"), "git status")
const fitted = S.fitCardText("x".repeat(400))
assert.ok(fitted.length <= 150, `fitted is ${fitted.length}`)
assert.ok(fitted.endsWith("…"))
const tokens = S.fitCardText("C:\\a\\" + "y".repeat(200) + " tail")
assert.ok(tokens.split(" ").every((t) => t.length <= 40))
const cut = S.permissionInput("shell", ["a".repeat(300)]).command!
assert.ok(cut.length <= 150 && cut.endsWith("…"))
const many = S.permissionInput("shell", ["word ".repeat(80)]).command!
assert.ok(many.length <= 150 && many.endsWith("…"))

// hook answers: stock WinRust card (allow/deny; the middle button closes the hook with no output)
assert.equal(S.parseHookDecision('{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}'), "allow")
assert.equal(S.parseHookDecision('{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"deny","message":"x"}}}'), "deny")
assert.equal(S.parseHookDecision(""), "")
assert.equal(S.parseHookDecision("junk"), "")
assert.equal(S.parseHookDecision('{"hookSpecificOutput":{"decision":{"behavior":"other"}}}'), "")

// session summaries (now = 1_000_000)
const now = 1_000_000
const mk = (p: Partial<S.SessionInfo>): S.SessionInfo => ({ id: "ses_1", directory: "C:\\w\\proj", project: "proj", state: "thinking", since: now - 1000, updated: now - 500, ...p })

assert.deepEqual(S.modSummary([], now), { status: "", until: "" })
assert.equal(S.modSummary([mk({ state: "idle" })], now).status, "")
assert.equal(S.modSummary([mk({ state: "thinking", updated: now - S.STALE_MS - 1 })], now).status, "")

const one = S.modSummary([mk({ state: "tool", tool: "shell", detail: "git status" })], now)
assert.equal(one.status, "proj · shell: git status")
assert.ok(one.until.length === 19)

const two = S.modSummary([
  mk({ id: "a", state: "thinking", updated: now - 2000 }),
  mk({ id: "b", project: "other", state: "tool", tool: "edit", detail: "main.rs", updated: now - 100 }),
], now)
assert.equal(two.status, "×2 · other · edit: main.rs")

const long = S.modSummary([mk({ state: "tool", tool: "shell", detail: "x".repeat(100) })], now)
assert.ok(long.status.length <= S.MOD_PILL_MAX, `pill is ${long.status.length} chars`)
assert.equal(long.status, "proj · shell: " + "x".repeat(S.MOD_PILL_MAX - "proj · shell: ".length))

const waiting = S.modSummary([mk({ state: "waiting", detail: "shell" })], now)
assert.equal(waiting.status, "proj · need shell")

const named = S.modSummary([mk({ title: "Понятное имя сессии", state: "tool", tool: "shell", detail: "git status" })], now)
assert.equal(named.status, "Понятное имя сессии · shell: git status")
const longTitle = S.modSummary([mk({ title: "Очень длинное название сессии про WinRust и остров", state: "thinking" })], now)
assert.ok(longTitle.status.includes("…"), longTitle.status)
assert.ok(longTitle.status.length <= S.MOD_PILL_MAX)

// winrust settings file: local time like now() prints, key = value lines
assert.equal(S.localTime(new Date(2026, 11, 28, 1, 2, 3).getTime()), "2026-12-28 01:02:03")
const ini = S.iniText("a\nb", "2026-12-28 01:02:03\nnext")
assert.ok(ini.includes("status = a b\n"))
assert.ok(ini.includes("until = 2026-12-28 01:02:03 next\n"))

// queue file names
const q = S.queueFileName(1766870000123, "per_2b993afcb001HUHznB8DdVOiCg")
assert.equal(q, "1766870000123-per_2b993afcb001HUHznB8DdVOiCg.json")
assert.equal(S.queueId(q), "per_2b993afcb001HUHznB8DdVOiCg")
assert.equal(S.queueFileName(1, "bad/id"), `${String(1).padStart(13, "0")}-bad_id.json`)

console.log("ok: status.ts checks passed")
