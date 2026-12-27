// opencode-status: shows OpenCode sessions in WinRust's built-in Dynamic Island / taskbar bar,
// and answers permission requests from the stock island card or from the Python frontend
// (plugin/python_island.py, a window with Allow / Always allow / Deny / View in terminal).
import { Plugin } from "@opencode/plugin"
import fs from "node:fs"
import path from "node:path"
import os from "node:os"
import { spawn } from "node:child_process"
import * as S from "./status.ts"

const APPDATA = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming")
const LOCALAPPDATA = process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local")
const CONFIG_DIR = process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config")
const PLUGIN_DIR = path.join(CONFIG_DIR, "opencode", "plugins", "opencode-status")
const MODS_DIR = path.join(APPDATA, "WinRust", "mods")
const INI = path.join(MODS_DIR, "settings", "opencode-status.ini")
const STATE = path.join(LOCALAPPDATA, "WinRust", "opencode-status")
const SESSIONS = path.join(STATE, "sessions")
const QUEUE = path.join(STATE, "queue")
const ANSWERS = path.join(STATE, "answers")
const LOCK = path.join(STATE, "leader.lock")
const CONFIG = path.join(STATE, "config.json")
const DEBUG_LOG = path.join(STATE, "debug.log")
const PY_PID = path.join(STATE, "python-island.pid")
const TOPBAR = path.join(process.env.ProgramFiles || "C:\\Program Files", "topbar", "topbar.exe")

const HEARTBEAT_MS = 15_000
const TICK_MS = 350
const LOCK_STALE_MS = 6_000
const CARD_TIMEOUT_MS = 118_000
const QUEUE_TTL_MS = 10 * 60_000
const ANSWER_TTL_MS = 5 * 60_000
const SESSION_FILE_TTL_MS = 10 * 60_000
const DENY_MESSAGE = "Denied from the WinRust island"

function ensure(dir: string) {
  try { fs.mkdirSync(dir, { recursive: true }) } catch {}
}

function sleepSync(ms: number) {
  try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms) } catch {}
}

function writeFileAtomic(file: string, text: string) {
  ensure(path.dirname(file))
  const tmp = `${file}.${process.pid}.${Math.random().toString(36).slice(2, 8)}.tmp`
  try { fs.writeFileSync(tmp, text) } catch { return }
  for (let i = 0; i < 8; i++) {
    try { fs.renameSync(tmp, file); return } catch { sleepSync(4) }
  }
  try { fs.copyFileSync(tmp, file) } catch {}
  try { fs.unlinkSync(tmp) } catch {}
}

type Config = { island: boolean; bar: boolean; python: boolean; debug: boolean; python_exe: string; pythonw_exe: string }

function readConfig(): Config {
  try {
    const j = JSON.parse(fs.readFileSync(CONFIG, "utf8"))
    return {
      island: j.island !== false,
      bar: j.bar !== false,
      python: j.python === true,
      debug: !!j.debug,
      python_exe: String(j.python_exe || ""),
      pythonw_exe: String(j.pythonw_exe || ""),
    }
  } catch {
    return { island: true, bar: true, python: false, debug: false, python_exe: "", pythonw_exe: "" }
  }
}

function topbarExists() {
  try { return fs.existsSync(TOPBAR) } catch { return false }
}

export default Plugin.define({
  id: "opencode-status",
  async setup(ctx: any) {
    ensure(STATE); ensure(SESSIONS); ensure(QUEUE); ensure(ANSWERS)
    const cfg = readConfig()
    const instance = `${process.pid}-${Math.random().toString(36).slice(2, 8)}`
    const defaultDir = String(ctx?.location?.directory || "")
    const wantDebug = () => {
      if (process.env.OPENCODE_STATUS_DEBUG) return true
      try { return JSON.parse(fs.readFileSync(CONFIG, "utf8")).debug === true } catch { return false }
    }
    const log = (kind: string, data?: unknown) => {
      if (!wantDebug()) return
      try {
        const text = typeof data === "string" ? data : JSON.stringify(data ?? "")
        fs.appendFileSync(DEBUG_LOG, `${new Date().toISOString()} [${process.pid}] ${kind} ${String(text).slice(0, 300)}\n`)
      } catch {}
    }
    log("setup", { directory: defaultDir, cfg, instance })

    const sessions = new Map<string, S.SessionInfo>()
    const lastInput = new Map<string, { tool: string; input: any }>()
    const pending = new Map<string, { sessionID: string }>()
    const lastIsland = new Map<string, string>()
    const titleAt = new Map<string, number>()
    let lastIni = ""

    /** Readable session name from OpenCode (session title), cached on the session; falls back to project. */
    async function refreshTitle(id: string, force = false) {
      const now = Date.now()
      if (!force && now - (titleAt.get(id) || 0) < 15_000) return
      titleAt.set(id, now)
      try {
        const get = ctx?.session?.get
        if (typeof get !== "function") return
        const info = await get.call(ctx.session, { sessionID: id })
        const title = S.oneLine(info?.title, 100)
        if (!title) return
        const s = sessions.get(id)
        if (s && s.title !== title) {
          s.title = title
          saveSession(s); refreshIni()
          log("title", { id, title })
          if (s.state === "thinking" || s.state === "tool") sendIsland(s.state === "thinking" ? "thinking" : "tool", s)
        }
      } catch (err) { log("title.err", { id, err: String(err).slice(0, 140) }) }
    }

    // ---------- session files ----------

    const sessionFile = (id: string) => path.join(SESSIONS, `${id}.json`)

    function ensureSession(id: string, directory?: string): S.SessionInfo {
      let s = sessions.get(id)
      if (!s) {
        const dir = directory || defaultDir
        s = { id, directory: dir, project: S.basename(dir), state: "thinking", since: Date.now(), updated: Date.now() }
        sessions.set(id, s)
      }
      const nextDir = directory || s.directory
      if (nextDir && nextDir !== s.directory) { s.directory = nextDir; s.project = S.basename(nextDir) }
      return s
    }

    function saveSession(s: S.SessionInfo) {
      try {
        writeFileAtomic(sessionFile(s.id), JSON.stringify({
          id: s.id, directory: s.directory, project: s.project, title: s.title, agent: s.agent, model: s.model,
          state: s.state, tool: s.tool, detail: s.detail, since: s.since, updated: s.updated,
        }))
      } catch (err) { log("session.write.err", String(err)) }
    }

    function readAllSessions(): S.SessionInfo[] {
      const out: S.SessionInfo[] = []
      let names: string[] = []
      try { names = fs.readdirSync(SESSIONS).filter((n) => n.endsWith(".json")) } catch { return out }
      for (const n of names) {
        try {
          const s = JSON.parse(fs.readFileSync(path.join(SESSIONS, n), "utf8"))
          if (s && typeof s.id === "string" && typeof s.state === "string") out.push(s)
        } catch {}
      }
      return out
    }

    function refreshIni() {
      try {
        if (!cfg.bar || !fs.existsSync(MODS_DIR)) return // --winRustBar not installed (or WinRust is absent)
        const { status, until } = S.modSummary(readAllSessions(), Date.now())
        const text = S.iniText(status, until)
        if (text === lastIni && fs.existsSync(INI)) return
        writeFileAtomic(INI, text)
        lastIni = text
      } catch (err) { log("ini.err", String(err)) }
    }

    // ---------- WinRust island (`topbar --hook`) ----------

    function runHook(payload: object, timeoutMs: number): Promise<string> {
      return new Promise((resolve) => {
        let child: any
        try {
          child = spawn(TOPBAR, ["--hook"], { stdio: ["pipe", "pipe", "ignore"], windowsHide: true })
        } catch { resolve(""); return }
        let out = ""
        let done = false
        const finish = (v: string) => { if (done) return; done = true; try { clearTimeout(timer) } catch {}; resolve(v) }
        const timer = setTimeout(() => { try { child.kill() } catch {}; finish("") }, timeoutMs)
        child.stdout?.on("data", (b: any) => { out += String(b) })
        child.on("error", () => finish(""))
        child.on("close", () => finish(out))
        try { child.stdin?.end(JSON.stringify(payload) + "\n") } catch { finish("") }
      })
    }

    function sendIsland(kind: "thinking" | "tool" | "idle" | "end", s: S.SessionInfo, force = false) {
      if (!cfg.island || !topbarExists()) return
      // WinRust shows the last path component of cwd as the session name: send "<project>\<title>".
      const base = { session_id: s.id, cwd: S.nameCwd(S.displayName(s), s.directory || s.project) }
      let payload: Record<string, unknown>
      if (kind === "thinking") {
        payload = { ...base, hook_event_name: "PreToolUse", tool_name: "thinking", tool_input: {} }
      } else if (kind === "tool") {
        const li = lastInput.get(s.id)
        payload = { ...base, hook_event_name: "PreToolUse", tool_name: s.tool || "tool", tool_input: li ? S.islandInput(li.tool, li.input) : {} }
      } else if (kind === "idle") {
        payload = { ...base, hook_event_name: "Stop" }
      } else {
        payload = { ...base, hook_event_name: "SessionEnd" }
      }
      const key = JSON.stringify(payload)
      if (!force && lastIsland.get(s.id) === key) return
      lastIsland.set(s.id, key)
      log("island.send", { kind, session: s.id, payload })
      void runHook(payload, 4_000).then((out) => { if (out) log("island.out", out.slice(0, 120)) }).catch(() => {})
    }

    /** The stock island keeps one status line: after a session finishes, show the freshest remaining one. */
    function restoreIslandStatus(excludeId?: string) {
      if (!cfg.island) return
      const now = Date.now()
      const other = [...sessions.values()]
        .filter((s) => s.id !== excludeId && s.state !== "idle" && s.state !== "error" && S.isFresh(s, now))
        .sort((a, b) => Number(b.updated || 0) - Number(a.updated || 0))[0]
      if (!other) return
      sendIsland(other.state === "tool" ? "tool" : "thinking", other, true)
    }

    // ---------- permission queue (one island card at a time, across plugin instances) ----------

    const lockAge = () => { try { return Date.now() - fs.statSync(LOCK).mtimeMs } catch { return null } }

    let leading = false
    let current: { file: string; req: any; child: any; out: string; done: boolean; timer: any; started: number } | null = null

    function acquireLock(): boolean {
      const write = () => {
        try {
          const fd = fs.openSync(LOCK, "wx")
          fs.writeSync(fd, JSON.stringify({ pid: process.pid, instance, ts: Date.now() }))
          fs.closeSync(fd)
          leading = true
          return true
        } catch { return false }
      }
      if (write()) return true
      const age = lockAge()
      if (age !== null && age > LOCK_STALE_MS) {
        try { fs.unlinkSync(LOCK) } catch {}
        if (write()) return true
      }
      return false
    }

    function refreshLock() {
      if (!leading) return
      const t = new Date()
      try { fs.utimesSync(LOCK, t, t) } catch {}
    }

    function releaseLock() {
      if (!leading) return
      leading = false
      try { fs.unlinkSync(LOCK) } catch {}
    }

    function queueFiles(): string[] {
      try { return fs.readdirSync(QUEUE).filter((n) => n.endsWith(".json")).sort() } catch { return [] }
    }

    function removeQueueFor(requestID: string) {
      for (const n of queueFiles()) {
        if (S.queueId(n) === requestID) { try { fs.unlinkSync(path.join(QUEUE, n)) } catch {} }
      }
    }

    function pyExe(): string {
      return cfg.pythonw_exe || cfg.python_exe || "python"
    }

    /** Island "В терминале": restore/focus the OpenCode terminal of this session, switch to its
     *  virtual desktop, or open Windows Terminal in the session folder (plugin/focus_terminal.py). */
    function focusOpenCode(cwd?: string, title?: string) {
      const script = path.join(PLUGIN_DIR, "focus_terminal.py")
      try {
        if (!fs.existsSync(script)) { log("focus.missing", script); return }
        const child = spawn(pyExe(), [script, cwd || "", title || ""], { stdio: "ignore", windowsHide: true, detached: true })
        child.on("error", (e: any) => log("focus.err", String(e)))
        child.unref()
        log("focus.spawn", { cwd: cwd || "", title: title || "" })
      } catch (err) { log("focus.err", String(err)) }
    }

    function finishCard(cur: NonNullable<typeof current>, out: string) {
      if (!cur || cur.done) return
      cur.done = true
      try { clearTimeout(cur.timer) } catch {}
      if (current === cur) current = null
      const id = String(cur.req?.id || "")
      const hookDecision = S.parseHookDecision(out)
      // Stock WinRust card: "Отклонить" returns deny, "Разрешить" returns allow, and the middle button
      // "В терминале" (also right-click) closes the hook with no output: focus/open the OpenCode
      // terminal and leave the question in OpenCode's TUI. A hook that closes empty right away was
      // never shown as a card (fullscreen, island off) and is not a click. WinRust itself drops a
      // card after 110 s (empty close at ~110 s): keep the request in queue/ so tickQueue shows it again.
      const elapsed = Date.now() - cur.started
      const emptyClose = !hookDecision && !out.trim()
      const retry = emptyClose && elapsed >= 100_000
      const terminalClick = emptyClose && elapsed >= 1_000 && elapsed < 100_000
      if (retry) {
        log("card.timeout", { id, elapsed })
        refreshLock()
        return
      }
      if (terminalClick) {
        focusOpenCode(String(cur.req?.cwd || ""), String(cur.req?.title || ""))
      } else if (hookDecision && id) {
        try {
          writeFileAtomic(path.join(ANSWERS, `${id}.json`), JSON.stringify({ id, decision: hookDecision, message: hookDecision === "deny" ? DENY_MESSAGE : "", ts: Date.now() }))
        } catch (err) { log("answer.write.err", String(err)) }
      }
      try { fs.unlinkSync(cur.file) } catch {}
      log("card.done", { id, decision: terminalClick ? "terminal" : hookDecision || "none", out: String(out).slice(0, 100) })
      refreshLock()
    }

    function startCard(file: string, req: any) {
      let child: any
      try {
        child = spawn(TOPBAR, ["--hook"], { stdio: ["pipe", "pipe", "ignore"], windowsHide: true })
      } catch {
        try { fs.unlinkSync(file) } catch {}
        return
      }
      const cur = { file, req, child, out: "", done: false, timer: null as any, started: Date.now() }
      current = cur
      cur.timer = setTimeout(() => {
        if (cur.done) return
        cur.done = true
        try { child.kill() } catch {}
        if (current === cur) current = null
        try { fs.unlinkSync(file) } catch {}
        refreshLock()
      }, CARD_TIMEOUT_MS)
      child.stdout?.on("data", (b: any) => { cur.out += String(b) })
      child.on("error", () => finishCard(cur, ""))
      child.on("close", () => finishCard(cur, cur.out))
      try { child.stdin?.end(JSON.stringify(S.permissionEvent(req)) + "\n") } catch { finishCard(cur, "") }
    }

    function tickQueue() {
      try {
        const now = Date.now()
        // drop forgotten requests/answers from dead sessions (even when another frontend shows the cards)
        for (const n of queueFiles()) {
          const full = path.join(QUEUE, n)
          if (current && current.file === full) continue
          try { if (now - fs.statSync(full).mtimeMs > QUEUE_TTL_MS) fs.unlinkSync(full) } catch {}
        }
        try {
          for (const n of fs.readdirSync(ANSWERS)) {
            const full = path.join(ANSWERS, n)
            if (now - fs.statSync(full).mtimeMs > ANSWER_TTL_MS) fs.unlinkSync(full)
          }
        } catch {}

        // Stock WinRust cards are shown by --winRustIsland; the Python frontend (if installed) shows the same
        // request in its own window at the same time — whichever is answered first removes the other.
        if (!cfg.island || !topbarExists()) { if (leading) releaseLock(); return }

        if (current) {
          refreshLock()
          if (!current.done && !fs.existsSync(current.file)) {
            // the request was answered in OpenCode's terminal (or vanished): the bar drops the card when the hook closes
            current.done = true
            try { clearTimeout(current.timer) } catch {}
            try { current.child?.kill() } catch {}
            current = null
            refreshLock()
          }
          return
        }
        const files = queueFiles()
        if (!leading) {
          if (!files.length) return
          if (!acquireLock()) return
        }
        refreshLock()
        if (!files.length) { releaseLock(); return }
        const file = path.join(QUEUE, files[0])
        let req: any
        try { req = JSON.parse(fs.readFileSync(file, "utf8")) } catch { try { fs.unlinkSync(file) } catch {}; return }
        log("card.show", { file: files[0], action: req?.action, id: req?.id })
        startCard(file, req)
      } catch (err) { log("queue.tick.err", String(err)) }
    }

    const answerFails = new Map<string, number>()

    async function pollAnswers() {
      if (!pending.size) return
      for (const [reqID, info] of [...pending]) {
        const f = path.join(ANSWERS, `${reqID}.json`)
        let ans: any
        try { ans = JSON.parse(fs.readFileSync(f, "utf8")) } catch { continue }
        const deny = ans?.decision === "deny"
        const decision = deny ? "reject" : ans?.decision === "always" ? "always" : "once"
        try {
          await ctx.permission.reply({ sessionID: info.sessionID, requestID: reqID, decision, message: deny ? String(ans?.message || DENY_MESSAGE) : undefined })
        } catch (err) {
          // Several plugin instances can live in one OpenCode server (one per location, or after a hot reload);
          // only the instance that owns the request can reply. Keep the answer file for it and give up only
          // if nobody could answer.
          const n = (answerFails.get(reqID) || 0) + 1
          answerFails.set(reqID, n)
          if (n === 1) log("reply.err", { reqID, err: String(err) })
          if (n >= 20) {
            pending.delete(reqID); answerFails.delete(reqID)
            try { fs.unlinkSync(f) } catch {}
            removeQueueFor(reqID)
            log("reply.giveup", { reqID })
          }
          continue
        }
        answerFails.delete(reqID)
        pending.delete(reqID)
        try { fs.unlinkSync(f) } catch {}
        removeQueueFor(reqID)
        log("reply", { reqID, decision })
        // the session state moves on in the permission.replied event handler
      }
    }

    // ---------- event handling ----------

    function setThinking(s: S.SessionInfo, send: boolean) {
      const now = Date.now()
      if (s.state !== "thinking" && s.state !== "tool") s.since = now
      if (s.state === "thinking") { s.updated = now; return }
      s.state = "thinking"; s.tool = undefined; s.detail = undefined; s.updated = now
      saveSession(s); refreshIni()
      if (send) sendIsland("thinking", s)
    }

    function setIdle(s: S.SessionInfo, state: "idle" | "error") {
      const now = Date.now()
      s.state = state; s.tool = undefined; s.detail = undefined; s.since = now; s.updated = now
      saveSession(s); refreshIni()
      sendIsland(state === "error" ? "end" : "idle", s)
      restoreIslandStatus(s.id)
    }

    async function handleEvent(ev: any) {
      const t = String(ev?.type || "")
      const d: any = ev?.data ?? {}
      const locDir = String(ev?.location?.directory || "")
      const noisy = t.endsWith(".delta") || t.startsWith("session.tool.") || t === "session.step.streamed" || t.startsWith("rpc.") || t.startsWith("provider.") || t.startsWith("model.") || t === "shell.created" || t === "shell.updated"
      if (!noisy) log("ev", { t, data: JSON.stringify(d).slice(0, 160) })
      switch (t) {
        case "permission.asked": {
          const id = String(d.id || ""); const sid = String(d.sessionID || "")
          if (!id || !sid) return
          const s = ensureSession(sid, locDir || undefined)
          const now = Date.now()
          s.state = "waiting"; s.tool = undefined; s.detail = String(d.action || "permission"); s.since = now; s.updated = now
          saveSession(s); refreshIni()
          pending.set(id, { sessionID: sid })
          await refreshTitle(sid, !s.title)
          const qfile = path.join(QUEUE, S.queueFileName(now, id))
          if (cfg.island || cfg.python) try {
            if (!fs.existsSync(qfile)) {
              writeFileAtomic(qfile, JSON.stringify({
                id, sessionID: sid, action: String(d.action || "permission"),
                resources: Array.isArray(d.resources) ? d.resources.map(String) : [],
                message: d.message ? String(d.message) : "",
                cwd: s.directory, project: s.project, title: S.displayName(s), ts: now,
              }))
            }
          } catch (err) { log("queue.write.err", String(err)) }
          log("permission.asked", { id, sid, action: d.action, resources: d.resources })
          return
        }
        case "permission.replied": {
          const reqID = String(d.requestID || ""); const sid = String(d.sessionID || "")
          pending.delete(reqID)
          answerFails.delete(reqID)
          removeQueueFor(reqID)
          try { fs.unlinkSync(path.join(ANSWERS, `${reqID}.json`)) } catch {}
          const s = sessions.get(sid)
          if (s && s.state === "waiting") {
            const li = d.reply !== "reject" ? lastInput.get(sid) : undefined
            if (li) {
              // approved: the call was already announced by execute.before and now really runs
              s.state = "tool"; s.tool = li.tool; s.detail = S.toolDetail(li.tool, li.input); s.since = Date.now(); s.updated = s.since
              saveSession(s); refreshIni()
            } else {
              setThinking(s, false)
            }
          }
          log("permission.replied", { reqID, reply: d.reply })
          return
        }
        case "session.step.started":
        case "session.execution.started": {
          const sid = String(d.sessionID || "")
          if (!sid) return
          const s = ensureSession(sid, locDir || undefined)
          if (d.agent) s.agent = String(d.agent)
          if (d.model?.id) s.model = String(d.model.id)
          void refreshTitle(sid, !s.title)
          if (s.state === "tool" || s.state === "waiting") { s.updated = Date.now(); saveSession(s); refreshIni(); return }
          setThinking(s, true)
          return
        }
        case "session.reasoning.started": {
          const sid = String(d.sessionID || "")
          if (!sid) return
          const s = ensureSession(sid, locDir || undefined)
          if (s.state !== "tool" && s.state !== "waiting") setThinking(s, true)
          return
        }
        case "session.idle":
        case "session.execution.succeeded":
        case "session.execution.interrupted": {
          const sid = String(d.sessionID || "")
          const s = sid ? sessions.get(sid) : undefined
          if (s && s.state !== "idle" && s.state !== "error") setIdle(s, "idle")
          return
        }
        case "session.step.ended": {
          // fallback for older/other builds: the last step of a turn ends with finish "stop"
          const sid = String(d.sessionID || "")
          const s = sid ? sessions.get(sid) : undefined
          if (s && s.state !== "waiting" && s.state !== "idle" && s.state !== "error" && (d.finish === "stop" || d.finish === "length")) setIdle(s, "idle")
          return
        }
        case "session.execution.failed": {
          const sid = String(d.sessionID || "")
          const s = sid ? sessions.get(sid) : undefined
          if (s) setIdle(s, "error")
          return
        }
        case "session.agent.selected": {
          const sid = String(d.sessionID || "")
          const s = sid ? sessions.get(sid) : undefined
          if (s && d.agent) { s.agent = String(d.agent); saveSession(s) }
          return
        }
        case "session.deleted": {
          const sid = String(d.sessionID || "")
          if (!sid) return
          sessions.delete(sid)
          lastInput.delete(sid)
          lastIsland.delete(sid)
          titleAt.delete(sid)
          try { fs.unlinkSync(sessionFile(sid)) } catch {}
          for (const n of queueFiles()) {
            try {
              const req = JSON.parse(fs.readFileSync(path.join(QUEUE, n), "utf8"))
              if (req?.sessionID === sid) { try { fs.unlinkSync(path.join(QUEUE, n)) } catch {} }
            } catch {}
          }
          refreshIni()
          return
        }
      }
    }

    // ---------- hooks ----------

    try {
      await ctx.tool.hook("execute.before", (e: any) => {
        try {
          const id = String(e?.sessionID || "")
          if (!id) return
          const s = ensureSession(id)
          const input = e?.input ?? {}
          const tool = S.toolName(e?.tool)
          lastInput.set(id, { tool, input })
          void refreshTitle(id, !s.title)
          const detail = S.toolDetail(tool, input)
          const now = Date.now()
          if (s.state !== "tool" || s.tool !== tool || s.detail !== detail) s.since = now
          s.state = "tool"; s.tool = tool; s.detail = detail; s.updated = now
          if (e?.agent) s.agent = String(e.agent)
          saveSession(s); refreshIni()
          sendIsland("tool", s)
          log("tool.before", { id, tool, detail })
        } catch (err) { log("tool.before.err", String(err)) }
      })
      await ctx.tool.hook("execute.after", (e: any) => {
        try {
          const id = String(e?.sessionID || "")
          if (!id) return
          const s = ensureSession(id)
          if (s.state === "tool" || s.state === "waiting") {
            s.state = "thinking"; s.tool = undefined; s.detail = undefined; s.since = Date.now()
          }
          s.updated = Date.now()
          saveSession(s); refreshIni()
          if (s.state === "thinking") sendIsland("thinking", s)
          log("tool.after", { id, status: e?.status })
        } catch (err) { log("tool.after.err", String(err)) }
      })
    } catch (err) { log("tool.hook.err", String(err)) }

    // ---------- Python frontend (Allow / Always allow / Deny window) ----------

    function pidAlive(pid: number): boolean {
      if (!Number.isFinite(pid) || pid <= 0) return false
      try { process.kill(pid, 0); return true } catch { return false }
    }

    function ensurePythonFrontend() {
      if (!cfg.python) return
      const script = path.join(PLUGIN_DIR, "python_island.py")
      if (!fs.existsSync(script)) { log("python.missing", script); return }
      try {
        const pid = Number(String(fs.readFileSync(PY_PID, "utf8")).trim())
        if (pidAlive(pid)) return
      } catch {}
      try {
        const child = spawn(pyExe(), [script], { stdio: "ignore", windowsHide: true, detached: true, cwd: PLUGIN_DIR })
        child.on("error", (e: any) => log("python.spawn.err", String(e)))
        child.unref()
        log("python.spawn", pyExe())
      } catch (err) { log("python.spawn.err", String(err)) }
    }
    ensurePythonFrontend()

    const controller = new AbortController()
    void (async () => {
      try {
        for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
          try { await handleEvent(event) } catch (err) { log("event.err", String(err), String(event?.type || "")) }
        }
      } catch (err) { if (!controller.signal.aborted) log("subscribe.err", String(err)) }
    })()

    const timers: any[] = [
      setInterval(tickQueue, TICK_MS),
      setInterval(() => { void pollAnswers() }, 250),
      setInterval(() => {
        const now = Date.now()
        let touched = false
        for (const s of sessions.values()) {
          if (s.state === "idle" || s.state === "error") continue
          if (s.state === "waiting" && now - s.since > 5 * 60_000) continue
          s.updated = now
          saveSession(s)
          touched = true
        }
        if (touched) refreshIni()
        ensurePythonFrontend()
      }, HEARTBEAT_MS),
      setInterval(() => {
        const now = Date.now()
        for (const s of readAllSessions()) {
          if (now - Number(s.updated || 0) > SESSION_FILE_TTL_MS) { try { fs.unlinkSync(sessionFile(s.id)) } catch {} }
        }
      }, 60_000),
    ]

    return () => {
      controller.abort()
      for (const t of timers) { try { clearInterval(t) } catch {} }
      if (current) { try { current.done = true; clearTimeout(current.timer); current.child?.kill() } catch {}; current = null }
      releaseLock()
    }
  },
})
