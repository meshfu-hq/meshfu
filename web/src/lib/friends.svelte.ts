// Friends and places to find: the people in Contacts whose radios are heard here, with where and when; the Safety
// plugin's board of who is OK (when it is on); home (where this MeshFu server is); the car or tent marked on this
// phone; waypoints shared on the mesh and marks drawn on the map. Only what this account can already see: nodes and
// contacts as the page has them, the Safety board as Safety shows it to this account. Nothing new leaves the server.
import { api } from './api'
import { app, ago } from './state.svelte'
import { t } from './i18n.svelte'
import { car } from './car.svelte'
import { bearing, distance } from './sun'

export type Target = {
  key: string
  kind: 'friend' | 'home' | 'car' | 'place' | 'meet'
  name: string
  lat: number
  lon: number
  t: number | null            // when the position was given (seconds), if known
  heard: number | null        // when their radio was last heard (seconds), if a radio
  state?: 'ok' | 'help' | 'pickup' | ''
  color?: string
  radio?: string
  node?: string
}

const safetyOn = () => app.plugins.some((p: any) => p.id === 'safety' && p.enabled)

/** Safety's board (who said OK, needs help, pick me up, and where), as this account may see it. */
export const board = $state({ rows: {} as Record<string, any>, names: {} as Record<string, string>, me: null as number | null, loaded: 0 })

export async function loadBoard() {
  if (!safetyOn()) { board.rows = {}; return }
  try {
    const v = await api('/api/safety')
    board.rows = v.board || {}
    const names: Record<string, string> = {}
    for (const c of v.circles || []) for (const m of c.members || []) names['c:' + m.id] = m.name
    board.names = names
    board.me = v.me?.person ?? null                 // the contact that is this account: not someone to find
    board.loaded = Date.now()
  } catch { /* Safety is off or not reachable: the board stays as it was */ }
}

// other parts of the page (a family plan's meeting points, for example) may offer places to find
const offered = new Map<string, () => Target[]>()
export function offerTargets(source: string, fn: () => Target[]) { offered.set(source, fn) }

const fresh = (n: any) => n.pos_time || n.last_heard || 0

/** Each contact with a radio heard here and a position: the newest position among their radios. */
export function friends(): Target[] {
  const out: Target[] = []
  const nodeBy = new Map<string, any>()
  for (const list of Object.values(app.nodes)) for (const n of list as any[]) nodeBy.set(n.radio_id + '|' + n.node_id, n)
  for (const p of app.people || []) {
    if (p.id === board.me) continue
    let best: any = null, heard = 0
    for (const w of p.nodes || []) {
      const n = nodeBy.get(w.radio + '|' + w.node_id)
      if (!n) continue
      heard = Math.max(heard, n.last_heard || 0)
      if (n.lat == null || n.lon == null) continue
      if (!best || fresh(n) > fresh(best)) best = n
    }
    const b = board.rows['c:' + p.id]
    const said = b?.pos?.lat != null ? b : null
    const name = p.name || (p.locked ? t('Locked contact') : t('Someone'))
    if (said && (!best || (said.t || 0) > fresh(best))) {
      out.push({ key: 'p:' + p.id, kind: 'friend', name, lat: said.pos.lat, lon: said.pos.lon, t: said.t || null, heard: heard || null, state: b?.state || '', color: p.color || undefined })
    } else if (best) {
      out.push({ key: 'p:' + p.id, kind: 'friend', name, lat: best.lat, lon: best.lon, t: best.pos_time || null, heard: heard || null, state: b?.state || '', color: p.color || undefined,
        radio: best.radio_id, node: best.node_id })
    }
  }
  // people Safety knows by their account only (a child's phone with no radio): where they last said they were
  for (const [key, b] of Object.entries(board.rows)) {
    if (!key.startsWith('a:') || b?.pos?.lat == null || b.account === app.me?.name) continue
    out.push({ key, kind: 'friend', name: String(b.account || key.slice(2)), lat: b.pos.lat, lon: b.pos.lon, t: b.t || null, heard: null, state: b.state || '' })
  }
  return out
}

/** Everything that can be found: friends, home, the car, meeting points, waypoints and marks on the map. */
export function targets(): Target[] {
  const out = friends()
  const fix = app.location?.fix
  if (fix?.lat != null) out.push({ key: 'home', kind: 'home', name: t('Home'), lat: fix.lat, lon: fix.lon, t: null, heard: null })
  if (car.mark) out.push({ key: 'car', kind: 'car', name: car.mark.name === 'car' ? t('The car') : car.mark.name, lat: car.mark.lat, lon: car.mark.lon, t: car.mark.t / 1000, heard: null })
  for (const fn of offered.values()) { try { out.push(...fn()) } catch { /* a source that failed is left out */ } }
  for (const w of app.waypoints || []) if (w.lat != null && w.lon != null) out.push({ key: 'w:' + w.radio_id + ':' + w.wp_id, kind: 'place', name: w.name || t('Waypoint'), lat: w.lat, lon: w.lon, t: w.t || null, heard: null })
  for (const f of app.drawings?.features || []) {
    if (f?.geometry?.type !== 'Point') continue
    const [lon, lat] = f.geometry.coordinates
    out.push({ key: 'd:' + (f.id ?? f.properties?.id ?? lat + ',' + lon), kind: 'place', name: f.properties?.name || t('Mark on the map'), lat, lon, t: null, heard: null })
  }
  return out
}

export const away = (x: { lat: number; lon: number }) => (car.here ? distance(car.here, x) : null)
export const towards = (x: { lat: number; lon: number }) => (car.here ? bearing(car.here, x) : null)

/** How long ago, in plain words ("just now", "5 min ago"), or '' when not known. */
export const age = (when: number | null) => (when ? ago(when) : '')

const STATES: Record<string, string> = { ok: "Said they're OK", help: 'NEEDS HELP', pickup: 'Asked to be picked up' }
/** What a person last said through Safety, in the page's language. */
export const stateWords = (s: string) => (STATES[s] ? t(STATES[s]) : '')
