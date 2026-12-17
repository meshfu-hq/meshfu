import { noteTrouble } from './bug'
import { askForPlugin, neededIn } from './needplugin.svelte'

// Every call the page makes to the server. Errors carry the server's own words for a person.
export async function api<T = any>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let r: Response
  try {
    r = await fetch(path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      // a server that takes the connection and never answers must not leave the page waiting for ever; only reads
      // are timed: a change (a send waits up to 90 s for the radio, an install longer) may rightly take its time
      signal: method === 'GET' ? AbortSignal.timeout(90000) : undefined,
    })
  } catch (e: any) {
    if (e?.name === 'TimeoutError') throw Object.assign(new Error('The server did not answer in time.'), { status: 0 })
    throw e
  }
  if (r.status === 401 && !path.startsWith('/api/login')) {
    window.dispatchEvent(new Event('meshfu-signed-out'))
  }
  const needed = await neededIn(r)
  if (needed && (await askForPlugin(needed))) return api<T>(path, method, body)        // installed and on: try again
  if (!r.ok) {
    let words = r.statusText
    try {
      const d = (await r.json()).detail
      // a check of the request's form (422) gives a list of {loc, msg, type}: its sentences, not "[object Object]"
      words = (Array.isArray(d) ? d.map((x) => (x && typeof x === 'object' ? x.msg : String(x))).filter(Boolean).join('; ') : typeof d === 'string' ? d : d ? JSON.stringify(d) : '') || words
    } catch { /* not JSON */ }
    noteTrouble('server', `${method} ${path.split('?')[0]}: ${r.status} ${words}`)
    throw Object.assign(new Error(words), { status: r.status })          // callers can tell "gone" (404) from a passing failure
  }
  return r.json()
}

export type LiveEvent = { radio: string | null; kind: string; data: any; t: number }

/** The live event feed. Reconnects by itself; `onGap` is called after a reconnect, when state must be read again. */
export function live(onEvent: (e: LiveEvent) => void, onGap: () => void, onState: (up: boolean) => void): () => void {
  let sock: WebSocket | null = null
  let stopped = false
  let wait = 1000
  let first = true
  const open = () => {
    if (stopped) return
    sock = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws?batch=1')
    sock.onopen = () => { onState(true); wait = 1000; if (!first) onGap(); first = false }
    // batched: one event per line (the server joins what was waiting while it was busy)
    sock.onmessage = (m) => { for (const line of String(m.data).split('\n')) { try { onEvent(JSON.parse(line)) } catch { /* ignore */ } } }
    sock.onclose = (ev) => {
      onState(false)
      // refused for the sign-in (the session ended): one ordinary request finds out, and its 401 shows the sign-in screen
      if (ev.code === 1008 && !stopped) api('/api/me').catch(() => {})
      if (!stopped) setTimeout(open, wait); wait = Math.min(wait * 2, 15000)
    }
  }
  open()
  return () => { stopped = true; sock?.close() }
}
