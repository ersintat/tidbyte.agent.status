/**
 * Tidbyt agent display — DeepSeek Harness bridge.
 *
 * Forwards DSH events (tool calls, thinking, turn end, approval requests,
 * tokens) to the local or remote tidbyt-agents daemon via `/agent/hook`.
 * It never blocks the agent: the request runs in the background with a 900 ms
 * timeout and every error is swallowed.
 *
 * Resolution order:
 *   1. config on the plugin row (url/token/label/model)
 *   2. TIDBYT_AGENT_URL / TIDBYT_TOKEN / TIDBYT_LABEL environment variables
 *   3. ~/.tidbyt-agents/client.json  (written by install.py on a client)
 *   4. http://127.0.0.1:7777        (the hub itself)
 */
import { readFileSync } from 'node:fs'
import { homedir, hostname } from 'node:os'

const CLIENT_CFG = `${homedir()}/.tidbyt-agents/client.json`
const DONE_HOLD_MS = 8000
const TIMEOUT_MS = 900


function clientCfg() {
  try {
    return JSON.parse(readFileSync(CLIENT_CFG, 'utf8')) || {}
  } catch {
    return {}
  }
}

function target(config = {}) {
  const c = clientCfg()
  return {
    url: String(config.url || process.env.TIDBYT_AGENT_URL || c.url || 'http://127.0.0.1:7777').replace(/\/+$/, ''),
    token: String(config.token || process.env.TIDBYT_TOKEN || c.token || ''),
    label: String(config.label || process.env.TIDBYT_LABEL || c.label || hostname().split('.')[0]).slice(0, 10),
    model: String(config.model || 'DEEPSEEK').slice(0, 16),
  }
}

function send(t, body) {
  const payload = { host: t.label, agent: 'dsh', ...body }
  if (payload.detail) payload.detail = String(payload.detail).slice(0, 24)
  if (payload.subdetail) payload.subdetail = String(payload.subdetail).slice(0, 24)
  try {
    fetch(`${t.url}/agent/hook`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(t.token ? { 'X-Agent-Token': t.token } : {}),
      },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    }).catch(() => {})
  } catch {
    /* never block the agent */
  }
}

function str(v) {
  return typeof v === 'string' ? v : ''
}

function baseName(p) {
  const parts = str(p).split('/').filter(Boolean)
  return parts.length ? parts[parts.length - 1] : str(p)
}

function toolDetail(name, args) {
  const a = args && typeof args === 'object' ? args : {}
  const tool = str(name).toLowerCase()
  if (tool === 'bash' || tool === 'shell' || tool === 'exec_command') {
    return str(a.command).replace(/\s+/g, ' ').trim().slice(0, 19)
  }
  if (tool === 'edit' || tool === 'write' || tool === 'multiedit' || tool === 'apply_patch') {
    return baseName(a.file_path || a.path)
  }
  if (tool === 'read' || tool === 'notebookread') {
    return baseName(a.file_path || a.path)
  }
  if (tool === 'grep' || tool === 'glob' || tool === 'search') {
    return str(a.pattern || a.query).slice(0, 20)
  }
  if (tool === 'web_search') return str(a.query).slice(0, 20)
  if (tool === 'web_fetch' || tool === 'webfetch') return str(a.url).slice(0, 20)
  if (tool === 'task' || tool === 'subagent') return str(a.description || a.prompt).slice(0, 20)
  return str(a.description || a.prompt || a.title).slice(0, 20)
}

function shortTool(name) {
  return str(name).replace(/_/g, '').slice(0, 6) || 'tool'
}

export function apply(ctx, config = {}) {
  const t = target(config)
  let currentModel = t.model
  let doneAt = 0
  let lastKey = ''
  let turnNo = -1
  let tin = 0
  let tout = 0

  const emit = (body) => {
    try {
      const payload = { model: currentModel, ...body }
      const key = JSON.stringify(payload)
      if (key === lastKey) return
      lastKey = key
      send(t, payload)
    } catch {
      /* yut */
    }
  }


  // Tool starts → TOOL screen
  ctx.on('tools/pre-execute', (exec, next) => {
    try {
      emit({
        phase: 'tool',
        tool: shortTool(exec.name),
        detail: toolDetail(exec.name, exec.arguments),
        subdetail: '',
      })
    } catch {
      /* yut */
    }
    return next()
  })

  // Tool finished → the model thinks again
  ctx.on('tools/post-execute', (exec, result, next) => {
    try {
      emit({ phase: 'thinking', tool: shortTool(exec.name), detail: '', subdetail: '' })
    } catch {
      /* yut */
    }
    return next()
  })

  // Selected model + reasoning effort for every step (effort may be an adapter default)
  ctx.on('agent/pre-step', (payload, next) => {
    try {
      const sel = (payload && payload.modelSelection) || {}
      if (sel.model) {
        currentModel = String(sel.model).toUpperCase()
        const effort = sel.reasoningEffort ? String(sel.reasoningEffort) : ''
        if (effort) emit({ effort })
      }
    } catch {
      /* swallow */
    }
    return next()
  })

  // Session running / idle
  ctx.on('agent/status', (payload) => {
    try {
      const running = payload && payload.status === 'running'
      if (running) {
        emit({ phase: 'thinking', detail: '', subdetail: '' })
      } else if (Date.now() - doneAt > DONE_HOLD_MS) {
        emit({ phase: 'idle', detail: '', subdetail: '' })
      }
    } catch {
      /* yut */
    }
  })

  // The turn is closing → DONE
  ctx.on('agent/turn-stopping', () => {
    try {
      doneAt = Date.now()
      emit({ phase: 'done', detail: '', subdetail: '' })
    } catch {
      /* yut */
    }
  })

  // Approval request (tool permission) → NEEDS OK
  ctx.on('approval/request', (req, next) => {
    try {
      emit({ phase: 'approval', detail: str(req && (req.reason || req.title)).slice(0, 20), subdetail: '' })
    } catch {
      /* yut */
    }
    const pending = next()
    if (pending && typeof pending.finally === 'function') {
      pending.finally(() => emit({ phase: 'thinking', detail: '', subdetail: '' }))
    }
    return pending
  })

  // Question to the user → NEEDS OK
  ctx.on('user-questions/request', (req, next) => {
    try {
      const q = req && Array.isArray(req.questions) && req.questions[0]
      emit({ phase: 'approval', detail: str(q && (q.header || q.question)).slice(0, 20), subdetail: '' })
    } catch {
      /* yut */
    }
    const pending = next()
    if (pending && typeof pending.finally === 'function') {
      pending.finally(() => emit({ phase: 'thinking', detail: '', subdetail: '' }))
    }
    return pending
  })

  // Token counter: current context input + cumulative output within the turn
  ctx.on('session/event', (session, event) => {
    try {
      if (!event) return
      if (event.type === 'request/header') {
        // The request header carries the real model and reasoning effort.
        const cfg = (event.data && event.data.header && event.data.header.config) || {}
        if (cfg.model) currentModel = String(cfg.model).toUpperCase()
        const effort = cfg.reasoningEffort ? String(cfg.reasoningEffort) : ''
        if (cfg.model || effort) emit(effort ? { effort } : {})
        return
      }
      if (event.type !== 'assistant/message') return
      const data = event.data || {}
      if (typeof data.turn === 'number' && data.turn !== turnNo) {
        turnNo = data.turn
        tin = 0
        tout = 0
      }
      const u = data.usage
      if (!u) return
      // cacheRead is context re-read on every request; summing it inflates the counter.
      tin = Number(u.inputTokens || 0) + Number(u.cacheReadTokens || 0)
      tout += Number(u.outputTokens || 0)
      if (tin || tout) emit({ tokens_in: tin, tokens_out: tout })
    } catch {
      /* yut */
    }
  })
}
