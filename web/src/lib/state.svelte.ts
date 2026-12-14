// What the page knows, kept in one place. The server is the source of truth: after any gap everything is read again.
import { api, live, type LiveEvent } from './api'
import { loadLanguages, t as say_ } from './i18n.svelte'
import { play } from './sounds.svelte'
import { dateText, timeText, prefs, regionName } from './prefs.svelte'
import { cleanTheme, offered } from './themes.svelte'

/** The themes the server offers, and its default theme for a device that has not picked one. */
function serverThemes(p: any) {
  offered.themes = (p?.themes || []).map((t: any) => cleanTheme(t)).filter(Boolean)
  offered.dflt = p?.default_theme || ''
  if (!prefs.themeChosen && offered.dflt && prefs.theme !== offered.dflt) prefs.theme = offered.dflt
}
import { untrack } from 'svelte'
import { heardVoice } from './mtvoice.svelte'

export type Conv = { radio: string; channel: number | null; peer: string | null }
export type Radio = { id: string; protocol: string; label: string; color: string | null; enabled: number; status: any; about: any; channels: any[]; restarts: number; link?: { how: string; note: string }; last_heard?: number | null }

export const app = $state({
  config: null as any,
  me: null as any,
  radios: [] as Radio[],
  nodes: {} as Record<string, any[]>,
  my: {} as Record<string, any>,
  threads: [] as any[],
  conv: null as Conv | null,
  messages: [] as any[],
  tab: 'map' as string,                      // a pane's name, or 'plugin:<id>'
  plugins: [] as any[],
  overlays: {} as Record<string, any>,       // shapes plugins asked to have drawn on the map, by plugin
  spot: null as null | { lat: number; lon: number; name: string; n: number },   // a place to show on the map
  stale: false,                              // the server now serves a newer page than the one that is open
  drawings: { type: 'FeatureCollection', features: [], kinds: {} } as any,   // boundaries and marks people drew on the map
  mecpFor: '' as string,                     // 'radio|channel': open the emergency report composer for this channel
  placing: false as boolean | { radio: string; node: string; name: string },   // the map waits for a click: the home base (true) or a node's location
  dark: { on: false, report: [] as string[], by: '', busy: false } as any,   // go dark: no radio, no outside request
  chips: JSON.parse(localStorage.getItem('meshfu-chips') || '{}') as Record<string, { plugin: string; label: string; since?: number; until?: number; text?: string; ring?: boolean }>,
  layers: [] as any[],                       // map layers on offer (base maps and overlays)
  mapView: null as null | { bounds: number[]; zoom: number; center?: number[]; bearing?: number; pitch?: number },   // what the main map shows now (and where it opens again)
  call: null as null | { radio: string; status: string; peer?: string | null; name?: string | null; profile?: string | null; muted?: boolean; text?: string },   // a Reticulum call (Voice plugin)
  prefs: null as any,                        // choices for the whole server (the color of our own nodes)
  location: null as any,
  showLocation: false,
  showBug: false,
  showIdea: false,
  alerts: (localStorage.getItem('meshfu-alerts') || 'private') as 'off' | 'private' | 'all',
  packets: [] as any[],
  tak: null as any,
  layersOpen: false,                          // a plugin asked for the map's layer panel to open                                   // goes up when a bulletin is posted or removed, on the page or over the mesh
  pairing: null as any,
  permsFor: '',                               // a plugin's page asked for its permissions in the Plugin manager
  scheduled: [] as any[],
  waypoints: [] as any[],
  pins: [] as any[],                       // pinned sites (the Pins pane), kept on the server
  pinFocus: null as null | { id: string; n: number },   // a pinned site the map is asked to show
  incidents: [] as any[],
  upkeep: { mecp: { buttons: true, ic: false, repeat_s: 60 }, blocked: [] as string[], protocols_on: [] as string[] } as any,     // the server-wide settings every page needs
  macros: [] as string[],
  myMacros: [] as string[],
  settingsTab: 'general' as string,          // the section of Settings to open                  // this account's own quick responses
  helpTopic: '' as string,                   // a page of Help to open (its id in lib/helpbook.ts), asked for from another screen
  answers: [] as any[],
  bridges: [] as any[],
  voiceBridges: [] as any[],          // voice bridges (services/voice_bridges.py)
  people: [] as any[],
  manage: null as string | null,
  nodeBox: null as null | { radio: string; node: string },
  online: false,
  notice: '',
  focus: null as null | { radio: string; node: string; n: number },
})

const PALETTE = ['#2f7ed8', '#d8732f', '#3aa35f', '#a04fd0', '#c9a227', '#1fa3a3']

export function radioColor(id: string): string {
  const i = app.radios.findIndex((r) => r.id === id)
  return app.radios[i]?.color || PALETTE[(i < 0 ? 0 : i) % PALETTE.length]
}

/** The node groups (Settings, Node colors; the same for everyone): personal and team, each optional, named and colored,
 *  and tags given a color. */
export type NodeGroups = { personal: { on: boolean; name: string; color: string }; team: { on: boolean; name: string; color: string }; labels: { tag: string; color: string }[] }
export function groups(): NodeGroups {
  const g = app.prefs?.node_groups
  return { personal: { on: g?.personal?.on ?? true, name: g?.personal?.name || 'Personal', color: g?.personal?.color || app.prefs?.mine_color || '' },
           team: { on: g?.team?.on ?? true, name: g?.team?.name || 'Team', color: g?.team?.color || '' }, labels: g?.labels || [] }
}
/** Whether a node counts as personal or team: marked so, and that group switched on. */
export const isPersonal = (n: any) => !!n?.owned && groups().personal.on
export const isTeam = (n: any) => !!n?.team && groups().team.on

/** The color a node is drawn in, the first that applies: its own, its group's (personal, team, then a tag given a
 *  color), else its radio's. */
export function nodeColor(n: { radio_id: string; color?: string | null; owned?: number | boolean; team?: number | boolean; tags?: any }): string {
  if (n.color) return n.color
  const g = groups()
  if (isPersonal(n) && g.personal.color) return g.personal.color
  if (isTeam(n) && g.team.color) return g.team.color
  if (g.labels.length) {
    const have = tagsOf(n).map((t) => t.toLowerCase())
    const hit = g.labels.find((l) => have.includes(l.tag.toLowerCase()))
    if (hit) return hit.color
  }
  return radioColor(n.radio_id)
}

/** A node's battery, as Meshtastic reports it: 101 means on external power, 0 means no reading (not an empty battery). */
export const batteryKnown = (b: number | null | undefined) => b != null && b > 0
export const batteryLow = (b: number | null | undefined, limit = 15) => b != null && b > 0 && b <= limit
export function batteryText(b: number | null | undefined): string {
  return b == null || b <= 0 ? '' : b > 100 ? 'on power' : Math.round(b) + '%'
}

/** Tags people can put on a node besides the personal and team groups; any other word can be added as a custom tag. */
export const STANDARD_TAGS = ['Vehicle', 'Base station', 'Repeater', 'Mobile', 'Portable', 'Sensor', 'Medical', 'Visitor']
/** A node's tags as a list (the server stores them as text). */
export function tagsOf(n: any): string[] {
  if (Array.isArray(n?.tags)) return n.tags
  try { const t = JSON.parse(n?.tags || '[]'); return Array.isArray(t) ? t : [] } catch { return [] }
}

export function radioLabel(id: string): string {
  return app.radios.find((r) => r.id === id)?.label || id
}

// Finding one node by id. Walking a radio's whole list would read (and so make the caller depend on) every node in it:
// with thousands of Reticulum peers announcing, every name on screen was worked out again for each announce. The index
// is plain (not watched); callers depend on one counter that goes up when the lists change.
const nodesVer = $state({ n: 0 })
let nodeIdx: Map<string, Map<string, any>> | null = null
function nodesChanged() { nodeIdx = null; nodesVer.n++ }
export function findNode(radio: string, id: string | null | undefined): any {
  void nodesVer.n
  if (!id) return undefined
  if (!nodeIdx) nodeIdx = untrack(() => {
    const idx = new Map<string, Map<string, any>>()
    for (const [rid, list] of Object.entries(app.nodes)) { const m = new Map<string, any>(); for (const n of list) m.set(n.node_id, n); idx.set(rid, m) }
    return idx
  })
  return nodeIdx.get(radio)?.get(id)
}

export function nodeName(radio: string, id: string | null | undefined, fallback = ''): string {
  if (!id) return fallback || 'someone'
  if (app.my[radio]?.id === id) return app.my[radio].name || 'this radio'
  const n = findNode(radio, id)
  return n?.nickname || n?.long_name || n?.short_name || fallback || (id.length > 14 ? id.slice(0, 12) + '…' : id)
}

export function channelTitle(radio: string, index: number | null): string {
  const c = app.radios.find((r) => r.id === radio)?.channels.find((x) => x.index === index)
  return c?.name || c?.title || 'Channel ' + index
}

export function convTitle(c: Conv): string {
  return c.peer ? nodeName(c.radio, c.peer) : channelTitle(c.radio, c.channel)
}

export function sameConv(a: Conv | null, m: { radio_id: string; channel: number | null; peer: string | null }): boolean {
  return !!a && a.radio === m.radio_id && (a.peer ? a.peer === m.peer : m.peer == null && a.channel === m.channel)
}

export function say(words: string) {
  app.notice = words
  if (words) setTimeout(() => { if (app.notice === words) app.notice = '' }, 6000)
}

export async function attempt<T>(job: () => Promise<T>): Promise<T | undefined> {
  try { return await job() } catch (e) { say((e as Error).message); return undefined }
}

let threadsTimer: ReturnType<typeof setTimeout> | null = null
let takTimer: ReturnType<typeof setTimeout> | null = null
function threadsSoon() {
  if (threadsTimer) return
  threadsTimer = setTimeout(async () => {
    threadsTimer = null
    if (simpleLevel()) setThreads((await attempt(() => api('/api/simple/state')))?.threads || app.threads)
    else setThreads((await attempt(() => api('/api/threads'))) || app.threads)
  }, 400)
}

/** The simplified levels (adult, kid: api/simple_access.py on the server): an account of either is answered only through
 * /api/simple, with what its view needs and may see. */
export const simpleLevel = () => app.me?.role === 'adult' || app.me?.role === 'kid'

export async function loadSimple() {
  const s = await api('/api/simple/state')
  app.layers = s.layers || []
  app.radios = s.radios || []
  setThreads(s.threads || [])
  setNodes(groupNodes(s.nodes || []))
  app.people = s.people || []
  app.location = s.home ? { fix: s.home } : null
  app.plugins = s.safety ? [{ id: 'safety', enabled: true }] : []
  app.waypoints = []
  app.pins = []
  if (app.conv) await openConv(app.conv)
}

// A Reticulum peer that announces no name (or the apps' "Anonymous Peer") is kept like any node but left out of the lists
// people look through (the map, pickers), unless it was given a name here, is marked as ours or the team's, is tracked,
// or has a conversation. Settings can list them all. Only the lists filter: lookups, totals and plugins see every node.
const NO_NAME = new Set(['', 'anonymous peer'])
let threadPeers = new Set<string>()
function setThreads(list: any[]) { app.threads = list; threadPeers = new Set(list.filter((t) => t.peer).map((t) => t.radio_id + '|' + t.peer)) }
export function listed(n: any): boolean {
  if (prefs.anonPeers || app.radios.find((r) => r.id === n.radio_id)?.protocol !== 'reticulum') return true
  if (!NO_NAME.has(String(n.long_name || n.short_name || '').trim().toLowerCase())) return true
  if (n.nickname || isPersonal(n) || isTeam(n) || prefs.tracked.includes(n.radio_id + '|' + n.node_id)) return true
  void app.threads                                   // a new conversation lists its peer
  return threadPeers.has(n.radio_id + '|' + n.node_id)
}
/** How many nodes the lists leave out (unnamed Reticulum peers), for the line that says so. */
export function unlistedCount(): number {
  let k = 0
  for (const list of Object.values(app.nodes)) for (const n of list) if (!listed(n)) k++
  return k
}
function groupNodes(list: any[]): Record<string, any[]> {
  const by: Record<string, any[]> = {}
  for (const n of list) (by[n.radio_id] ||= []).push(n)
  return by
}
function setNodes(by: Record<string, any[]>) { app.nodes = by; nodesChanged() }

// Node reports are put in the lists together, a few times a second at most, so a busy network is one update, not hundreds.
const nodeQueue = new Map<string, { gone: boolean; rid: string; data: any }>()
let nodeTimer: ReturnType<typeof setTimeout> | null = null
function nodeSoon(rid: string, data: any, gone: boolean) {
  nodeQueue.set(rid + '|' + data.node_id, { gone, rid, data })
  if (!nodeTimer) nodeTimer = setTimeout(flushNodes, 500)
}
function flushNodes() {
  nodeTimer = null
  const batch = [...nodeQueue.values()]
  nodeQueue.clear()
  const alerts: (() => void)[] = []
  try {
    untrack(() => {
      const pos = new Map<string, Map<string, number>>()           // where each node is in its radio's list
      const where = (rid: string) => { let m = pos.get(rid); if (!m) { m = new Map(); (app.nodes[rid] || []).forEach((n, i) => m!.set(n.node_id, i)); pos.set(rid, m) } return m }
      for (const { gone, rid, data } of batch) {
        try {
          const list = app.nodes[rid], i = list ? where(rid).get(data.node_id) : undefined
          if (gone) { if (list && i !== undefined) { list.splice(i, 1); pos.delete(rid) } continue }
          // a personal or team node, or a tracked one, whose battery has just fallen to the alert level
          const was = list && i !== undefined ? list[i].battery : null, now = data.battery
          if (prefs.batteryLow > 0 && batteryLow(now, prefs.batteryLow) && !batteryLow(was, prefs.batteryLow) && (isPersonal(data) || isTeam(data) || prefs.tracked.includes(rid + '|' + data.node_id)))
            alerts.push(() => { play('battery_low'); say(`${nodeName(rid, data.node_id)}: battery at ${Math.round(now)}%.`) })
          if (list && i !== undefined) list[i] = data
          else if (list) { list.push(data); where(rid).set(data.node_id, list.length - 1) }
          else { app.nodes[rid] = [data]; pos.delete(rid) }
        } catch (err) { console.error('node report not applied', err) }
      }
    })
  } finally { nodesChanged() }
  for (const a of alerts) { try { a() } catch { /* a sound that cannot play */ } }
}

let loadedOnce = false
export async function loadAll() {
  // after a reconnect: has the server been updated under this page? (at the very start the answer was just read)
  if (loadedOnce) api('/api/config').then((c) => { if (app.config?.build && c.build && c.build !== app.config.build) app.stale = true }).catch(() => {})
  loadedOnce = true
  // everything is asked for at once and taken in the order below, so the start costs a few round trips and not twenty
  // (over a slow link each one is a wait); a request that fails stops the load where it always did
  const ask = <T = any>(path: string): Promise<T> => { const p = api(path); p.catch(() => {}); return p }
  const want = {
    radios: ask('/api/radios'), nodes: ask('/api/nodes'), threads: ask('/api/threads'),
    answers: ask('/api/answers'), bridges: ask('/api/bridges'), people: ask('/api/people'), location: ask('/api/location'), tak: ask('/api/tak'),
    voiceBridges: ask('/api/voice-bridges'), scheduled: ask('/api/scheduled'), macros: ask('/api/macros'), waypoints: ask('/api/waypoints'), pins: ask('/api/pins'),
    incidents: ask('/api/incidents'), plugins: ask('/api/plugins'), dark: ask('/api/dark'), myMacros: ask('/api/macros/mine'),
    drawings: ask('/api/drawings'), prefs: ask('/api/prefs'), layers: ask('/api/layers'),
  }
  api('/api/upkeep').then((v) => (app.upkeep = v)).catch(() => {})
  if (prefs.tz === 'location') api('/api/timezone').then((z) => { if (z.zone) prefs.tzLocation = z.zone }).catch(() => {})
  const nodes = await want.nodes
  app.radios = await want.radios
  setThreads(await want.threads)
  setNodes(groupNodes(nodes.nodes))
  app.my = nodes.me
  app.answers = await want.answers; app.bridges = await want.bridges; app.people = await want.people; app.location = await want.location; app.tak = await want.tak
  app.voiceBridges = await want.voiceBridges.catch(() => [])
  app.scheduled = await want.scheduled; app.macros = await want.macros; app.waypoints = await want.waypoints; app.pins = (await want.pins.catch(() => [])) || []
  app.incidents = await want.incidents
  app.plugins = await want.plugins
  app.dark = await want.dark
  app.myMacros = await want.myMacros
  app.drawings = await want.drawings
  app.prefs = await want.prefs
  serverThemes(app.prefs)
  app.layers = (await want.layers).layers
  if (app.conv) await openConv(app.conv)
}

let convAsk = 0                                    // counts conversation loads: only the latest one may fill the list
export async function openConv(c: Conv) {
  const mine = ++convAsk
  if (!app.conv || !sameConv(app.conv, { radio_id: c.radio, channel: c.channel, peer: c.peer })) app.messages = []      // not the last one's messages under this title
  app.conv = c
  const before = new Set(app.messages.map((m) => m.id))
  // a slower, older load must not replace a newer one's list; a message that came live while this one was asked
  // for (onEvent pushes it into app.messages) is kept when the answer was read before it was stored
  const take = (got: any[] | undefined) => {
    if (mine !== convAsk) return false
    const list = got || [], have = new Set(list.map((m) => m.id))
    list.forEach(noteSent)
    app.messages = [...list, ...app.messages.filter((m) => !before.has(m.id) && !have.has(m.id))]
    return true
  }
  const q = c.peer ? 'peer=' + encodeURIComponent(c.peer) : 'channel=' + c.channel
  if (simpleLevel()) {                              // an adult account: its own conversations only, through /api/simple
    if (!take(await attempt(() => api(`/api/simple/messages?radio=${encodeURIComponent(c.radio)}&${q}`)))) return
    await attempt(() => api('/api/simple/seen', 'POST', { radio: c.radio, ...(c.peer ? { peer: c.peer } : { channel: c.channel }) }))
    threadsSoon()
    return
  }
  if (!take(await attempt(() => api(`/api/radios/${c.radio}/messages?${q}`)))) return
  await attempt(() => api(`/api/radios/${c.radio}/seen`, 'POST', c.peer ? { peer: c.peer } : { channel: c.channel }))
  threadsSoon()
}

/** Others that want every live event as it comes (the plugin frames). */
export const taps = new Set<(e: LiveEvent) => void>()

function onEvent(e: LiveEvent) {
  const rid = e.radio
  if (simpleLevel()) { onSimpleEvent(e); return }
  for (const t of taps) { try { t(e) } catch { /* a listener's own trouble */ } }
  if (e.kind === 'status' && rid) {
    const r = app.radios.find((x) => x.id === rid)
    if (r) { r.status = e.data; app.my[rid] = e.data.me }
  } else if (e.kind === 'node' && rid) {
    nodeSoon(rid, e.data, false)
  } else if (e.kind === 'node_gone' && rid) {
    nodeSoon(rid, e.data, true)
  } else if (e.kind === 'views') {                      // an account's view changed: lib/view.svelte.ts reads its own again
    window.dispatchEvent(new Event('meshfu-views'))
  } else if (e.kind === 'layers') {
    attempt(async () => { app.layers = (await api('/api/layers')).layers })
  } else if (e.kind === 'voicemail' && e.radio) {
    say(`New voicemail from ${e.data.name || nodeName(e.radio, e.data.from)} (${e.data.seconds} s), under Reticulum Navigation, Voice rooms.`)
  } else if (e.kind === 'ptt' && e.radio && e.data) {   // push-to-talk voice heard on a Meshtastic radio (lib/mtvoice.svelte.ts)
    heardVoice(e.radio, e.data)
  } else if (e.kind === 'voice' && e.radio) {          // a call on a Reticulum radio: ringing, calling, in call, ended
    app.call = { ...e.data, radio: e.radio }
  } else if (e.kind === 'prefs') {
    serverThemes(e.data)
    app.prefs = e.data
  } else if (e.kind === 'dark') {
    app.dark = e.data
    if (!e.data.busy) attempt(async () => { app.radios = await api('/api/radios') })
  } else if (e.kind === 'drawings') {
    attempt(async () => { app.drawings = await api('/api/drawings') })
  } else if (e.kind === 'plugins') {
    attempt(async () => { app.plugins = await api('/api/plugins') })
  } else if (e.kind === 'incidents') {
    attempt(async () => { app.incidents = await api('/api/incidents') })
  } else if (e.kind === 'incident') {
    if (!e.data.mine && !e.data.drill) { if (e.data.severity <= 1) siren(e.data.severity); play(['mecp_mayday', 'mecp_urgent', 'mecp_safety', 'mecp_routine'][e.data.severity] || 'mecp_routine', false, String(e.data.title || e.data.text || '').slice(0, 80)) }       // an emergency ignores the alert setting
  } else if (e.kind === 'upkeep') {
    app.upkeep = { ...app.upkeep, ...e.data, mecp: { ...app.upkeep.mecp, ...e.data.mecp } }
    api('/api/config').then((c) => { if (app.config) app.config = { ...app.config, protocols: c.protocols } }).catch(() => {})
  } else if (e.kind === 'alert') {
    if (e.data.kind === 'same' && e.data.level === 'urgent') siren(1)      // a weather radio's warning sounds like an URGENT report
    else if (e.data.kind !== 'link') play('diag_error')        // a lost link was already sounded when it dropped
    say(`${e.data.title}: ${e.data.text}`)
    if (e.data.kind === 'same' && app.alerts !== 'off' && 'Notification' in window && Notification.permission === 'granted')
      new Notification(e.data.title, { body: e.data.text, tag: 'meshfu-alert-' + e.data.key })
  } else if (e.kind === 'pins') {
    attempt(async () => { app.pins = await api('/api/pins') })
  } else if (e.kind === 'waypoints') {
    attempt(async () => { app.waypoints = await api('/api/waypoints') })
  } else if (e.kind === 'scheduled') {
    attempt(async () => { app.scheduled = await api('/api/scheduled') })
  } else if (e.kind === 'macros') {
    app.macros = e.data
  } else if (e.kind === 'bluetooth') {
    app.pairing = e.data
  } else if (e.kind === 'tak') {
    if (!takTimer) takTimer = setTimeout(async () => { takTimer = null; app.tak = (await attempt(() => api('/api/tak'))) || app.tak }, 800)
  } else if (e.kind === 'location') {
    app.location = e.data
  } else if (e.kind === 'packet' && rid) {
    app.packets.unshift(e.data)
    if (app.packets.length > 600) app.packets.length = 500
  } else if (e.kind === 'message') {
    noteSent(e.data); alertFor(e.data)
    if (sameConv(app.conv, e.data)) {
      const i = app.messages.findIndex((m) => m.id === e.data.id)
      if (i >= 0) app.messages[i] = e.data
      else {
        app.messages.push(e.data)
        if (e.data.direction === 'rx' && app.conv) api(`/api/radios/${app.conv.radio}/seen`, 'POST', app.conv.peer ? { peer: app.conv.peer } : { channel: app.conv.channel }).catch(() => {})
      }
    }
    threadsSoon()
  } else if (e.kind === 'seen' || e.kind === 'cleared') {
    threadsSoon()
    if (e.kind === 'cleared' && app.conv && app.conv.radio === rid) openConv(app.conv)
  } else if (e.kind === 'tool' && rid) {
    // (one already in the list, read by the first load while the event waited, is not added twice)
    if (!app.answers.slice(0, 20).some((a) => a.t === e.data.t && a.node_id === e.data.node_id && a.tool === e.data.tool && a.radio_id === rid)) app.answers.unshift({ ...e.data, radio_id: rid })
    if (app.answers.length > 240) app.answers.length = 200        // the server keeps the latest 200 too
    say(nodeName(rid, e.data.node_id) + ': ' + (e.data.text || (e.data.ok ? 'responded' : 'no response')))
  } else if (e.kind === 'answers') {
    app.answers = []
  } else if (e.kind === 'bridges' || e.kind === 'bridge') {
    attempt(async () => { app.bridges = await api('/api/bridges') })
  } else if (e.kind === 'voice_bridges' || e.kind === 'voice_bridge') {
    voiceBridgesSoon()
  } else if (e.kind === 'people') {
    attempt(async () => { app.people = await api('/api/people'); setNodes(groupNodes((await api('/api/nodes')).nodes)) })
  } else if (e.kind === 'radios' || e.kind === 'channels') {
    attempt(async () => {
      const before = new Map(app.radios.map((r) => [r.id, r.status?.state]))
      app.radios = await api('/api/radios')
      for (const r of app.radios) if (before.get(r.id) === 'connected' && r.status?.state === 'error') { play('link_lost', false, r.label || r.id); say(`${r.label || r.id}: the radio link was lost.`) }
    })
  }
}

let stop: (() => void) | null = null

/** The live events an adult or kid account gets (the server sends it nothing else): its messages, its people's radios,
 * and a change of its view. */
function onSimpleEvent(e: LiveEvent) {
  const rid = e.radio
  if (e.kind === 'node' && rid) nodeSoon(rid, e.data, false)
  else if (e.kind === 'node_gone' && rid) nodeSoon(rid, e.data, true)
  else if (e.kind === 'views') { window.dispatchEvent(new Event('meshfu-views')); attempt(loadSimple) }      // its view, or what it may see, changed
  else if (e.kind === 'message') {
    noteSent(e.data); alertFor(e.data)
    if (sameConv(app.conv, e.data)) {
      const i = app.messages.findIndex((m) => m.id === e.data.id)
      if (i >= 0) app.messages[i] = e.data
      else {
        app.messages.push(e.data)
        if (e.data.direction === 'rx' && app.conv) api('/api/simple/seen', 'POST', { radio: app.conv.radio, ...(app.conv.peer ? { peer: app.conv.peer } : { channel: app.conv.channel }) }).catch(() => {})
      }
    }
    threadsSoon()
  }
}

export async function start() {
  app.config = await api('/api/config')
  if (app.config.tiles?.startsWith('/')) app.config.tiles = location.origin + app.config.tiles      // the map library wants whole addresses
  await loadLanguages()
  try { app.me = await api('/api/me') } catch { app.me = null; return }
  const load = simpleLevel() ? loadSimple : loadAll
  // the live feed is opened before the first load and its events are kept until the load is done, so nothing that
  // happens during the load (a message, a node, an unread count) is lost until the next reconnect
  let ready = false
  const early: LiveEvent[] = []
  stop?.()
  stop = live((e) => { if (ready) onEvent(e); else if (early.length < 5000) early.push(e) }, () => attempt(load), (up) => { app.online = up })
  try { await load() } catch (err) { stop?.(); stop = null; throw err }
  ready = true
  for (const e of early.splice(0)) onEvent(e)
}

export async function signOut() {
  await attempt(() => api('/api/logout', 'POST'))
  stop?.(); stop = null
  app.me = null
}

window.addEventListener('meshfu-signed-out', () => { if (app.me) { app.me = null; stop?.(); stop = null } })

export function ago(t: number | null | undefined): string {
  if (!t) return say_('never')
  const s = Math.max(0, Date.now() / 1000 - t)
  if (s < 90) return say_('just now')
  if (s < 5400) return say_('{0} min ago', { 0: Math.round(s / 60) })
  if (s < 129600) return say_('{0} h ago', { 0: Math.round(s / 3600) })
  return say_('{0} d ago', { 0: Math.round(s / 86400) })
}

/** Which way a node is going and how fast, in words, when its last position told it (aircraft and ships: reported by
 *  the source, or worked out from where it was last seen). '' when nothing is known. Speeds in knots, as those sources
 *  give them. */
const COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW']
export function motionText(n: any): string {
  const course = typeof n?.course === 'number' ? ((n.course % 360) + 360) % 360 : null, speed = typeof n?.speed === 'number' ? n.speed : null
  if (course === null && speed === null) return ''
  const kn = speed === null ? null : speed / 0.514444
  if (kn !== null && kn < 0.3) return say_('Not moving')
  const fill = { dir: course === null ? '' : say_(COMPASS[Math.round(course / 45) % 8]), deg: course === null ? '' : Math.round(course) % 360,
    speed: kn === null ? '' : kn >= 100 ? Math.round(kn) : Math.round(kn * 10) / 10 }
  const out = n.motion === 'worked out'
  if (course !== null && kn !== null) return say_(out ? 'Heading {dir} ({deg}°) at {speed} kn, worked out from where it was last seen' : 'Heading {dir} ({deg}°) at {speed} kn', fill)
  if (course !== null) return say_(out ? 'Heading {dir} ({deg}°), worked out from where it was last seen' : 'Heading {dir} ({deg}°)', fill)
  return say_(out ? 'Speed {speed} kn, worked out from where it was last seen' : 'Speed {speed} kn', fill)
}

/** Where a craft comes from and is going, in words: [the route, how it is known], or [] when nothing is known. A ship
 *  says its own destination; a flight's route is looked up from its call sign (when its source is set to). */
/** What is known of where a craft comes from and is going (the node's "voyage"), or null. */
export function voyageOf(n: any): any {
  let v: any = n?.voyage
  if (typeof v === 'string') { try { v = JSON.parse(v) } catch { v = null } }
  return v && typeof v === 'object' && (v.to || v.from) ? v : null
}
/** Where a craft comes from and is going, in plain words: a line for each end (an airport by its name, city and
 *  country, not its code; the code only where no name is known), and last a line that says how it is known. */
export function voyageText(n: any): string[] {
  const v = voyageOf(n)
  if (!v) return []
  if (v.source === 'reported') {
    return [v.eta ? say_('Going to {to}, expected {eta} UTC', { to: v.to, eta: v.eta }) : say_('Going to {to}', { to: v.to }), say_('As the ship itself reports it.')]
  }
  const flat = (x: string) => x.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  const end = (k: 'from' | 'to') => {
    const name = String(v[k + '_name'] || ''), city = String(v[k + '_place'] || ''), country = v[k + '_country'] ? regionName(String(v[k + '_country'])) : ''
    if (!name && !city) return String(v[k] || '')            // an airport the files do not have: its code is all there is
    const parts = [name || city]
    if (name && city && !flat(name).includes(flat(city))) parts.push(city)
    if (country) parts.push(country)
    return parts.join(', ')
  }
  const out: string[] = []
  if (v.from) out.push(say_('From {place}', { place: end('from') }))
  if (v.to) out.push(say_('To {place}', { place: end('to') }))
  const via = Array.isArray(v.via_names) && v.via_names.length ? v.via_names : Array.isArray(v.via) ? v.via : []
  if (via.length) out.push(say_('By way of {places}', { places: via.join(', ') }))
  out.push(say_('Looked up from its call sign. It can be out of date.'))
  return out
}

export function clock(t: number): string {
  const d = new Date(t * 1000)
  return (dateText(new Date()) === dateText(d) ? '' : dateText(d) + ' ') + timeText(d)
}


// ---- alerts: a sound and, where the browser allows it (https or the server itself), a notification
let audio: AudioContext | null = null
function beep() {
  try {
    audio ||= new AudioContext()
    const o = audio.createOscillator(), g = audio.createGain()
    o.frequency.value = 880; g.gain.value = 0.08
    o.connect(g); g.connect(audio.destination)
    o.start(); o.stop(audio.currentTime + 0.18)
  } catch { /* no sound available */ }
}

const alerted = new Set<number>()
// our own messages this page has seen, in any conversation ("radio|packet id"): a reply to one of them is a mention
// even when its conversation is not the open one (app.messages holds only that one)
const sent = new Set<string>()
function noteSent(m: any) {
  if (m?.direction !== 'tx' || m.packet_id == null || m.packet_id === '') return
  if (sent.size > 5000) sent.clear()
  sent.add(m.radio_id + '|' + m.packet_id)
}
function alertFor(m: any) {
  if (m.direction !== 'rx' || app.alerts === 'off' || alerted.has(m.id)) return
  if (alerted.size > 5000) { let k = 0; for (const id of alerted) { alerted.delete(id); if (++k >= 1000) break } }    // the oldest go first
  alerted.add(m.id)
  const priv = m.peer != null || !!app.radios.find((r) => r.id === m.radio_id)?.channels.find((c) => c.index === m.channel)?.private
  if (app.alerts === 'private' && !priv) return
  if (sameConv(app.conv, m) && app.tab === 'inbox' && document.visibilityState === 'visible') return
  // a reply to something we sent, or our name in the text, counts as a mention
  const mine = app.my[m.radio_id]?.name || '', words = String(m.text || '').toLowerCase()
  const mention = (!!m.reply_to && (!!m.reply_to_mine || sent.has(m.radio_id + '|' + m.reply_to) || app.messages.some((x) => x.packet_id === m.reply_to && x.direction === 'tx'))) || (mine.length > 1 && words.includes('@' + mine.toLowerCase())) || (app.me.name.length > 1 && words.includes('@' + app.me.name.toLowerCase()))
  if (m.peer == null && !mention && prefs.chatNotify === 'mentions') return
  play(m.peer != null ? 'direct' : mention ? 'mention' : 'channel', false, `${nodeName(m.radio_id, m.from_id)}: ${String(m.text || '').slice(0, 80)}`)
  if ('Notification' in window && Notification.permission === 'granted') {
    const title = nodeName(m.radio_id, m.from_id, m.from_name) + (m.peer ? '' : ' · ' + channelTitle(m.radio_id, m.channel))
    new Notification(title, { body: m.text, tag: 'meshfu-' + m.id })
  }
}

export function setAlerts(v: 'off' | 'private' | 'all') {
  app.alerts = v
  localStorage.setItem('meshfu-alerts', v)
  if (v !== 'off') {
    beep()
    if ('Notification' in window && Notification.permission === 'default' && window.isSecureContext) Notification.requestPermission()
  }
}


// An Incident Command station: a MAYDAY or URGENT nobody here has dealt with keeps sounding
let standingAt = 0
setInterval(() => {
  const m = app.upkeep?.mecp
  if (!m?.ic || Date.now() - standingAt < (m.repeat_s || 60) * 1000) return
  const open = app.incidents.filter((i) => i.state === 'open' && !i.mine && !i.drill && i.severity <= 1 && !i.seen)
  if (!open.length) return
  standingAt = Date.now()
  const worst = Math.min(...open.map((i) => i.severity))
  siren(worst); play(worst === 0 ? 'mecp_mayday' : 'mecp_urgent')
}, 5000)

// MAYDAY and URGENT sound whatever the alert setting says; SAFETY and ROUTINE follow it
function siren(severity: number) {
  if (severity > 1 && app.alerts === 'off') return
  try {
    audio ||= new AudioContext()
    const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime
    g.gain.value = severity <= 1 ? 0.25 : 0.08
    o.connect(g); g.connect(audio.destination)
    const n = severity === 0 ? 6 : severity === 1 ? 3 : 1
    for (let i = 0; i < n; i++) { o.frequency.setValueAtTime(severity === 0 ? 660 : 880, t + i * 0.5); o.frequency.linearRampToValueAtTime(severity === 0 ? 1320 : 880, t + i * 0.5 + 0.4) }
    o.start(); o.stop(t + n * 0.5)
  } catch { /* no sound available */ }
}


/** A plugin's line on the top bar (see `meshfu.status` in docs/PLUGINS.md). It stays across views and reloads. */
export function setChip(plugin: string, key: string, spec: any) {
  const id = plugin + ':' + key.slice(0, 24)
  if (!spec) delete app.chips[id]
  else app.chips[id] = { plugin, label: String(spec.label || plugin).slice(0, 24), since: Number(spec.since) || undefined, until: Number(spec.until) || undefined, text: spec.text ? String(spec.text).slice(0, 24) : undefined, ring: !!spec.ring }
  localStorage.setItem('meshfu-chips', JSON.stringify(app.chips))
}
export function chime() { for (let i = 0; i < 4; i++) setTimeout(beep, i * 400) }

let vbTimer: ReturnType<typeof setTimeout> | null = null
function voiceBridgesSoon() {
  if (vbTimer) return
  vbTimer = setTimeout(() => { vbTimer = null; attempt(async () => { app.voiceBridges = await api('/api/voice-bridges') }) }, 500)
}
