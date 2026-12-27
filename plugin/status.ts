// Pure helpers for the opencode-status plugin. No OpenCode imports here, so plain Node can run the checks.

export type SessionState = "thinking" | "tool" | "idle" | "error" | "waiting"

export interface SessionInfo {
  id: string
  directory: string
  project: string
  title?: string
  agent?: string
  model?: string
  state: SessionState
  tool?: string
  detail?: string
  since: number
  updated: number
}

export const STALE_MS = 75_000
export const MOD_PILL_MAX = 40

export function basename(dir: unknown): string {
  const text = String(dir ?? "").replace(/[\\/]+$/, "")
  const parts = text.split(/[\\/]/)
  return parts[parts.length - 1] || text
}

export function oneLine(value: unknown, max = 300): string {
  return String(value ?? "").replace(/\s+/g, " ").trim().slice(0, max)
}

export function clip(text: unknown, max: number): string {
  const t = String(text ?? "")
  return t.length > max ? `${t.slice(0, Math.max(0, max - 1))}…` : t
}

/** The readable name shown in every UI: OpenCode's session title, else the project folder name. */
export function displayName(s: { title?: string; project?: string }): string {
  return oneLine(s?.title, 60) || oneLine(s?.project, 40) || "opencode"
}

/** WinRust takes the name it shows from the last path component of `cwd`; put the session name there. */
export function nameCwd(name: unknown, fallbackDir: unknown): string {
  const clean = oneLine(String(name ?? "").replace(/[\\/:*?"<>|]+/g, " "), 80)
  if (!clean) return String(fallbackDir ?? "") || "opencode"
  const base = String(fallbackDir ?? "").replace(/[\\/]+$/, "") || "opencode"
  return `${base}\\${clean}`
}

export function toolName(raw: unknown): string {
  return String(raw ?? "").trim() || "tool"
}

/** The string that best says what a tool call is about. */
export function mainText(input: any): { key: string; value: string } {
  if (input && typeof input === "object") {
    const pick = (key: string) => {
      const v = input[key]
      return typeof v === "string" && v.trim() ? v : ""
    }
    if (pick("command")) return { key: "command", value: pick("command") }
    for (const key of ["file_path", "path", "file", "pattern", "url", "query", "description", "subagent_type", "prompt", "goal"]) {
      const v = pick(key)
      if (v) return { key: key === "file" ? "file_path" : key, value: v }
    }
    for (const [k, v] of Object.entries(input)) if (typeof v === "string" && v.trim()) return { key: k, value: v as string }
  } else if (typeof input === "string" && input.trim()) {
    return { key: "command", value: input }
  }
  return { key: "command", value: "" }
}

/** Brief text about the call for the session file and the taskbar pill. */
export function toolDetail(tool: unknown, input: any): string {
  const { key, value } = mainText(input)
  if (!value) return ""
  if (key === "file_path" || key === "path") return oneLine(basename(value), 120)
  return oneLine(value, 120)
}

/** tool_input for WinRust's built-in island (`topbar --hook`): shell -> `project · shell: git status`,
 *  files -> `project · edit: main.rs` (WinRust strips a `file_path:` prefix to the file name). */
export function islandInput(tool: unknown, input: any): Record<string, string> {
  const { key, value } = mainText(input)
  if (!value) return {}
  if (key === "file_path" || key === "path") return { file_path: value }
  return { command: value }
}

/** Text for the stock WinRust permission card: the card has room for about four lines of 11 px text
 *  (348x64 logical px). Anything longer is cut with an ellipsis and long tokens are shortened so the
 *  text always fits and WinRust's "Allow" button is never disabled as "Too long" ("Не помещается").
 *  The Python frontend shows the full text and does not use this helper. */
export function fitCardText(text: string, max = 150, tokenMax = 40): string {
  const clean = String(text ?? "").replace(/\s+/g, " ").trim()
  if (!clean) return ""
  const tokens = clean.split(" ").map((t) => (t.length > tokenMax ? `${t.slice(0, tokenMax - 1)}…` : t))
  let out = ""
  for (const t of tokens) {
    const next = out ? `${out} ${t}` : t
    if (next.length > max) {
      const room = Math.max(0, max - out.length - (out ? 2 : 1))
      if (room > 1) out = `${out}${out ? " " : ""}${t.slice(0, room - 1)}…`
      else if (out) out = `${out.slice(0, Math.max(0, max - 1))}…`
      return out
    }
    out = next
  }
  return out
}

/** tool_input for a queued permission card. */
export function permissionInput(action: string, resources: string[], message?: string): Record<string, string> {
  const list = (resources || []).map((r) => String(r)).filter((r) => r.trim())
  const text = list.length ? list.join(" ; ") : message || ""
  if (!text) return {}
  const fitted = fitCardText(text)
  if (action === "external_directory") return { file_path: fitted }
  return { command: fitted }
}

export function permissionEvent(req: any): Record<string, unknown> {
  const title = oneLine(req?.title, 60)
  const cwd = title ? nameCwd(title, req?.cwd) : String(req?.cwd || req?.project || "")
  return {
    hook_event_name: "PermissionRequest",
    session_id: String(req?.sessionID || ""),
    cwd,
    tool_name: String(req?.action || "permission"),
    tool_input: permissionInput(String(req?.action || ""), Array.isArray(req?.resources) ? req.resources : [], req?.message),
  }
}

export type HookDecision = "allow" | "deny" | ""

export function parseHookDecision(out: unknown): HookDecision {
  const text = String(out ?? "").trim()
  if (!text) return ""
  try {
    const v = JSON.parse(text)
    const behavior = v?.hookSpecificOutput?.decision?.behavior
    if (behavior === "allow") return "allow"
    if (behavior === "deny") return "deny"
  } catch {}
  return ""
}

export function isFresh(s: SessionInfo, now: number): boolean {
  return !!s && now - Number(s.updated || 0) <= STALE_MS
}

export function activeSessions(all: SessionInfo[], now: number): SessionInfo[] {
  return (all || []).filter((s) => isFresh(s, now) && s.state !== "idle")
}

export function sessionText(s: SessionInfo): string {
  const who = clip(oneLine(s.title, 80), 28) || oneLine(s.project, 24) || "opencode"
  if (s.state === "waiting") return `${who} · need ${oneLine(s.detail, 20) || "permission"}`
  if (s.state === "tool") {
    const detail = oneLine(s.detail, 80)
    return detail ? `${who} · ${s.tool || "tool"}: ${detail}` : `${who} · ${s.tool || "tool"}`
  }
  if (s.state === "error") return `${who} · error`
  if (s.state === "idle") return `${who} · idle`
  return `${who} · thinking`
}

/** Text for the Rhai mod's taskbar pill and the winrust `until` time (local, as WinRust `now()` prints it). */
export function modSummary(all: SessionInfo[], now: number): { status: string; until: string } {
  const active = activeSessions(all, now)
  if (!active.length) return { status: "", until: "" }
  const latest = active.reduce((a, b) =>
    Number(b.updated) > Number(a.updated) || (b.updated === a.updated && Number(b.since) > Number(a.since)) ? b : a,
  )
  let text = oneLine(sessionText(latest), 400)
  if (active.length > 1) text = `×${active.length} · ${text}`
  return { status: text.slice(0, MOD_PILL_MAX), until: localTime(Number(latest.updated) + STALE_MS) }
}

export function localTime(ms: number): string {
  const d = new Date(ms)
  const p = (n: number) => String(n).padStart(2, "0")
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

export function iniText(status: string, until: string): string {
  const clean = (v: string) => String(v ?? "").replace(/[\r\n]+/g, " ").trim()
  return `# opencode-status: written by the OpenCode plugin (opencode-status), do not edit\nstatus = ${clean(status)}\nuntil = ${clean(until)}\n`
}

export function queueFileName(ts: number, id: string): string {
  return `${String(Math.max(0, Math.floor(ts))).padStart(13, "0")}-${String(id).replace(/[^A-Za-z0-9_.-]/g, "_")}.json`
}

export function queueId(fileName: string): string {
  const base = String(fileName).replace(/\.json$/i, "")
  const at = base.indexOf("-")
  return at >= 0 ? base.slice(at + 1) : ""
}
