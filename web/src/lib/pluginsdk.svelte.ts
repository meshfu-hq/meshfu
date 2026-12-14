// The page interface for plugins (interface version 2; docs/PLUGIN-HOST.md, "The page interface").
//
// A plugin's page part adds to fixed places: its pane, layers and controls on the main map, buttons in a node's box,
// bars above the main views, and sections in Settings. Official plugins in standard mode are ES modules loaded into
// the page (page/index.js: register(meshfu) at start, mount(element, meshfu) for the pane). Everything else runs in
// a locked frame and makes the same calls by messages. Data comes only through the plugin's grants, checked on the
// server (/api/plugins/v2/<id>/data/...); events are filtered and positions blurred here by the same rules.
import { VARIABLES_TOPIC } from './variables.svelte'
import { api } from './api'
import { app, say } from './state.svelte'
import { look, themeVars, prefs, tempText, windText, precipText, dateText, timeText, parts, dist, useUnits } from './prefs.svelte'
import { lang, useLanguage } from './i18n.svelte'
import { ago, clock } from './state.svelte'

export type Layer = { plugin: string; id: string; data: any; style: any; n: number }
export type Control = { plugin: string; id: string; title: string; rows: [string, string][]; n: number }
export type Action = { plugin: string; id: string; label: string; icon: string; protocols?: string[]; run: (node: any) => void }
export type Bar = { plugin: string; id: string; text: string; tone: string; buttons: { id: string; label: string }[]; press: (id: string) => void }
export type Heat = { plugin: string; id: string; label: string; data: (view: any) => Promise<any>; follow: boolean; press?: (id: string) => void; about: string; n: number }
export type Popup = { plugin: string; id: string; label: string; title: string; positioned: boolean; rolesNot: string[]; run: (node: any) => void }
export type Section = { plugin: string; id: string; title: string; mount?: (el: HTMLElement) => (() => void) | void; frame?: string }

export type Annotator = { plugin: string; icon: string; fn: (m: any) => Promise<{ text: string; title?: string } | null> | { text: string; title?: string } | null }
export type ChatTool = { plugin: string; id: string; label: string; icon: string; choices: [string, string][]; run: (draft: string, choice: string) => Promise<string | null> | string | null }
// what a plugin's map panel may ask of the map shown (set by MapView while it is open)
export type MapAccess = { center: () => { lat: number; lon: number } | null; bounds: () => { w: number; s: number; e: number; n: number } | null; zoom: () => number | null }
export const mapAccess: MapAccess = { center: () => null, bounds: () => null, zoom: () => null }

export const slots = $state({
  layers: {} as Record<string, Layer>,
  controls: {} as Record<string, Control>,
  actions: [] as Action[],
  bars: {} as Record<string, Bar>,
  sections: {} as Record<string, Section>,
  heats: {} as Record<string, Heat>,
  popups: [] as Popup[],
  panels: {} as Record<string, { plugin: string; id: string; mount: (el: HTMLElement, view: MapAccess) => (() => void) | void; n: number }>,
  menus: {} as Record<string, { plugin: string; id: string; label: string; run: (at: { lat: number; lon: number; name: string }) => void }>,
  annotators: [] as Annotator[],
  chatTools: [] as ChatTool[],
  notes: {} as Record<number, { plugin: string; icon: string; text: string; title: string }[]>,
})

const key = (plugin: string, id: string) => plugin + ':' + id
const clean = (s: unknown, n = 200) => String(s ?? '').slice(0, n)

// ---- positions blurred on Meshtastic's grid (the same as meshfu/plugin_host/scopes.py)
const GRID: [number, number][] = [[19, 45], [18, 91], [17, 182], [16, 364], [15, 729], [14, 1458], [13, 2916], [12, 5832], [11, 11664], [10, 23328]]
export function precisionBits(text?: string | null): number {
  const t = (text || 'exact').toLowerCase()
  if (t === 'exact') return 32
  if (t === 'none') return 0
  const m = t.match(/^(\d+(?:\.\d+)?)(m|km)$/)
  if (!m) return 0
  const metres = parseFloat(m[1]) * (m[2] === 'km' ? 1000 : 1)
  for (const [bits, size] of GRID) if (size >= metres) return bits
  return 10
}
export function blur(lat: number | null, lon: number | null, bits: number): [number | null, number | null] {
  if (lat == null || lon == null || bits <= 0) return [null, null]
  if (bits >= 32) return [lat, lon]
  const one = (v: number) => {
    let i = Math.round(v * 1e7) >>> 0
    i = (i & ((0xffffffff << (32 - bits)) >>> 0)) >>> 0
    i = (i + 2 ** (31 - bits)) >>> 0
    return (i >= 2 ** 31 ? i - 2 ** 32 : i) / 1e7
  }
  return [one(lat), one(lon)]
}

// ---- a plugin may call only its own routes: /api/p/<id>/... and the routes its manifest declares. The path is resolved
// as the browser would ("/api/p/x/../../accounts" is /api/accounts) and refused unless it is a plain path on this
// server: no other origin, no "." or ".." parts, no encoded dots or slashes and no backslashes. Returns the path to
// call, or null. (PluginPane2's frame bridge and makeMeshfu's api() both use this.)
export function ownRoute(path: unknown, pid: string, routes: string[] = []): string | null {
  if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')) return null
  const raw = path.split(/[?#]/)[0]
  // only plain path characters (a tab or a space inside "..", dropped by the browser, would hide one), no encoded
  // dot, slash or backslash
  if (!/^[A-Za-z0-9\-._~!$&'()*+,;=:@\/%]*$/.test(raw) || /%2e|%2f|%5c/i.test(raw) || raw.split('/').some((p) => p === '.' || p === '..')) return null
  let u: URL
  try { u = new URL(path, location.origin) } catch { return null }
  const p = u.pathname
  if (u.origin !== location.origin || p !== raw) return null      // the browser would call exactly what was checked
  const mine = p === '/api/p/' + pid || p.startsWith('/api/p/' + pid + '/') || routes.some((r) => { const b = String(r).replace(/\/$/, ''); return p === b || p.startsWith(b + '/') })
  return mine ? p + u.search : null
}

// ---- grants as the page knows them (from /api/plugins/v2: "mine", this person's)
export function scopeFind(granted: string[], want: string): string | null {
  const [wk, wt] = want.split('@')
  let best: string | null = null, bestLen = -2
  for (const g of granted) {
    const [head] = g.split('?')
    const [gk, gt] = head.split('@')
    if (gk !== wk) continue
    const covers = !gt || gt === 'all' || (wt && (wt === gt || wt.startsWith(gt.replace(/\/$/, '') + '/') || gt.split(',').includes(wt)))
    const len = !gt || gt === 'all' ? -1 : gt.length
    if (covers && len > bestLen) { best = g; bestLen = len }
  }
  return best
}
export const param = (scope: string | null, k: string) => (scope ? new URLSearchParams(scope.split('?')[1] || '').get(k) : null)

export function makeMeshfu(info: any, unmountPane?: () => void) {
  const pid: string = info.id
  const granted = (): string[] => info.mine || []
  const listeners: Record<string, ((radio: string, data: any) => void)[]> = {}
  const m = {
    version: 2,
    id: pid,
    me: () => ({ name: app.me.name, role: app.me.role }),
    theme: () => ({ mode: look.theme, vars: themeVars() }),
    say: (text: string) => say(clean(text)),
    granted: () => granted().slice(),
    dark: () => !!app.dark?.on,
    prefs: () => ({ units: prefs.units, tempUnit: prefs.tempUnit, windUnit: prefs.windUnit, precipUnit: prefs.precipUnit, hour12: prefs.hour12, lang: prefs.lang }),
    // the page's language and units, as a card or a plan brings them (call it only after the person agreed on the page);
    // a language this server has no file for is left as it is. languages() lists the ones it has.
    languages: () => lang.list.map((l) => ({ code: l.code, name: l.name })),
    usePrefs: async (p: { lang?: string; units?: string }) => {
      if (p?.units === 'metric' || p?.units === 'imperial') useUnits(p.units)
      if (p?.lang && p.lang !== prefs.lang && lang.list.some((l) => l.code === p.lang)) await useLanguage(p.lang)
    },
    // times are seconds since 1970; dates and times in this person's time zone and clock, temperatures in their unit
    format: {
      ago: (t: number) => ago(t), temp: (c: number) => tempText(c), clock: (t: number) => clock(t), dist: (metres: number) => dist(metres),
      wind: (ms: number) => windText(ms), precip: (mm: number) => precipText(mm),
      date: (t: number) => dateText(new Date(t * 1000)), time: (t: number) => timeText(new Date(t * 1000)),
      midnight: (t: number) => { const p = parts(new Date(t * 1000)); return p.h === 0 && p.mi === 0 },
    },
    // a node's details, the plugin's own pane, (for an administrator) its permissions in the Plugin manager, or a page
    // of Help: {help: 'variables'} is the list of every variable a message can be written with
    open: (what: { node?: { radio: string; id: string }; pane?: boolean; permissions?: boolean; help?: string }) => {
      if (what?.node) app.nodeBox = { radio: String(what.node.radio), node: String(what.node.id) }
      else if (what?.pane) app.tab = 'plugin:' + pid
      else if (what?.permissions && app.me.role === 'admin') { app.permsFor = pid; app.tab = 'plugins' }
      else if (what?.help) { app.helpTopic = what.help === 'variables' ? VARIABLES_TOPIC : String(what.help).slice(0, 60); app.tab = 'help' }
    },
    options: () => info.values || {},
    api: (path: string, method = 'GET', body?: any) => { const p = ownRoute(path, pid, info.routes || []); if (!p) throw new Error('A plugin may call only its own routes.'); return api(p, method, body) },
    get: (what: string, q: Record<string, any> = {}) => api(`/api/plugins/v2/${pid}/data/${encodeURIComponent(what)}?` + new URLSearchParams(Object.entries(q).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)]))),
    send: (radio: string, text: string, opts: { channel?: number; peer?: string } = {}) => api(`/api/plugins/v2/${pid}/send`, 'POST', { radio, text, ...opts }),
    store: {
      get: async (k: string) => (await api(`/api/plugins/${pid}/store`))[k],
      set: (k: string, v: any) => api(`/api/plugins/${pid}/store/${encodeURIComponent(k)}`, 'PUT', { value: v ?? null }),
    },
    // returns a function that stops listening (call it when the pane closes)
    on: (event: string, fn: (radio: string, data: any) => void) => { (listeners[event] ||= []).push(fn); return () => { listeners[event] = (listeners[event] || []).filter((f) => f !== fn) } },
    map: {
      layer: (id: string, spec: { data: any; style: any }) => {
        if (!scopeFind(granted(), 'map:draw')) throw new Error('This plugin has not been granted map:draw.')
        slots.layers[key(pid, id)] = { plugin: pid, id: clean(id, 40), data: spec.data, style: spec.style, n: Date.now() }
      },
      remove: (id: string) => { delete slots.layers[key(pid, id)] },
      control: (id: string, c: { title: string; rows?: [string, string][] }) => {
        slots.controls[key(pid, id)] = { plugin: pid, id: clean(id, 40), title: clean(c.title, 80), rows: (c.rows || []).slice(0, 12).map(([a, b]) => [clean(a, 40), clean(b, 80)]), n: Date.now() }
      },
      uncontrol: (id: string) => { delete slots.controls[key(pid, id)] },
      // a box in the map's side panel, drawn by the plugin: mount(el, view) may return a function that tidies up;
      // view.center(), view.bounds() and view.zoom() tell what the map shows
      panel: (id: string, mount: (el: HTMLElement, view: MapAccess) => (() => void) | void) => { slots.panels[key(pid, id)] = { plugin: pid, id: clean(id, 40), mount, n: Date.now() } },
      unpanel: (id: string) => { delete slots.panels[key(pid, id)] },
      // an item in the map's right-click menu: run({lat, lon, name}) is called with the spot (and a pin's name)
      menu: (id: string, label: string, run: (at: { lat: number; lon: number; name: string }) => void) => { slots.menus[key(pid, id)] = { plugin: pid, id: clean(id, 40), label: clean(label, 60), run } },
      unmenu: (id: string) => { delete slots.menus[key(pid, id)] },
      // a heat-map mode in the map's layer panel: data() gives GeoJSON points with a weight w (0 to 1) each
      // data(view) gets the stretch of map to cover ({w, s, e, n, zoom}) and gives GeoJSON points (weight w) or a picture
      // {image, corners} with an optional legend [{label, color}], note and buttons [{id, label}] (press(id) is called).
      // follow: asked again when the map moves well away or the zoom changes a lot (at most every 15 seconds)
      heat: (id: string, label: string, data: (view: any) => Promise<any>, opts: { follow?: boolean; press?: (id: string) => void; about?: string } = {}) => {
        if (!scopeFind(granted(), 'map:draw')) throw new Error('This plugin has not been granted map:draw.')
        slots.heats[key(pid, id)] = { plugin: pid, id: clean(id, 40), label: clean(label, 60), data, follow: !!opts.follow, press: opts.press, about: clean(opts.about, 400), n: 0 }
      },
      refreshHeat: (id: string) => { const h = slots.heats[key(pid, id)]; if (h) h.n++ },
      // a button in a node's popup on the map; run(node) gets {radio, id, name, lat, lon, role}
      popup: (id: string, b: { label: string; title?: string; positioned?: boolean; rolesNot?: string[] }, run: (node: any) => void) => {
        slots.popups = slots.popups.filter((x) => !(x.plugin === pid && x.id === id)).concat([{ plugin: pid, id: clean(id, 40), label: clean(b.label, 30), title: clean(b.title, 120),
          positioned: !!b.positioned, rolesNot: (b.rolesNot || []).map((r) => clean(r, 20)), run }])
      },
      openLayers: () => { app.layersOpen = true; app.tab = 'map' },
      // places with an icon on plugins' map layers: drawn with it, or as dots, as the person chose on this device
      icons: () => prefs.layerIcons !== false,
      useIcons: (on: boolean) => { prefs.layerIcons = !!on },
      showHeat: (id: string | null) => { prefs.heat = id ? 'p:' + key(pid, id) : 'off' },
      heatShown: (id: string) => prefs.heat === 'p:' + key(pid, id),
      // centre the main map on a place, with a pin, and show the map
      focus: (p: { lat: number; lon: number; name?: string }) => {
        if (!isFinite(+p.lat) || !isFinite(+p.lon)) return
        app.spot = { lat: +p.lat, lon: +p.lon, name: clean(p.name, 80), n: Date.now() }; app.tab = 'map'
      },
    },
    node: {
      action: (id: string, a: { label: string; icon?: string; protocols?: string[] }, run: (node: any) => void) => {
        slots.actions = slots.actions.filter((x) => !(x.plugin === pid && x.id === id)).concat([{ plugin: pid, id: clean(id, 40), label: clean(a.label, 40), icon: clean(a.icon, 4), protocols: a.protocols, run }])
      },
    },
    bar: {
      show: (id: string, b: { text: string; tone?: string; buttons?: { id: string; label: string }[] }, press: (id: string) => void = () => {}) => {
        slots.bars[key(pid, id)] = { plugin: pid, id: clean(id, 40), text: clean(b.text, 200), tone: ['info', 'warn', 'bad', 'ok'].includes(b.tone || '') ? b.tone! : 'info', buttons: (b.buttons || []).slice(0, 4).map((x) => ({ id: clean(x.id, 40), label: clean(x.label, 30) })), press }
      },
      hide: (id: string) => { delete slots.bars[key(pid, id)] },
    },
    chat: {
      // a note under each message received (a translation, for example): needs messages:read, as it sees the text
      annotate: (fn: Annotator['fn'], icon = '') => {
        if (!scopeFind(granted(), 'messages:read')) throw new Error('This plugin has not been granted messages:read.')
        slots.annotators = slots.annotators.filter((a) => a.plugin !== pid).concat([{ plugin: pid, icon: clean(icon, 4), fn }])
      },
      // a picker beside the message box that rewrites what the person wrote (they see it before sending)
      tool: (id: string, t: { label: string; icon?: string; choices: [string, string][] }, run: ChatTool['run']) => {
        slots.chatTools = slots.chatTools.filter((x) => !(x.plugin === pid && x.id === id)).concat([{ plugin: pid, id: clean(id, 40), label: clean(t.label, 60), icon: clean(t.icon, 4),
          choices: (t.choices || []).slice(0, 40).map(([v, l]) => [clean(v, 20), clean(l, 60)] as [string, string]), run }])
      },
      untool: (id: string) => { slots.chatTools = slots.chatTools.filter((x) => !(x.plugin === pid && x.id === id)) },
    },
    settings: {
      section: (id: string, title: string, mount: (el: HTMLElement) => (() => void) | void) => { slots.sections[key(pid, id)] = { plugin: pid, id: clean(id, 40), title: clean(title, 80), mount } },
    },
    _emit: (event: string, radio: string, data: any) => {
      if (event.includes('.')) {                 // a plugin's own events ("<plugin id>.<kind>") go to that plugin alone
        if (!event.startsWith(pid + '.')) return
        for (const fn of listeners[event.slice(pid.length + 1)] || []) { try { fn(radio, JSON.parse(JSON.stringify(data ?? null))) } catch (e) { console.warn('plugin', pid, e) } }
        return
      }
      // what each live event needs; push-to-talk voice is what was said on a channel, so it needs messages:read
      const need: Record<string, string> = { node: 'nodes:read', message: 'messages:read', packet: 'packets:read', position: 'positions:read', ptt: 'messages:read', location: 'location:read' }
      const g = need[event] ? scopeFind(granted(), need[event] + (radio ? '@' + radio : '')) : 'ok'
      if (!g) return
      let d = data
      if ((event === 'node' || event === 'position') && d && typeof d === 'object') {
        const pg = scopeFind(granted(), 'positions:read' + (radio ? '@' + radio : ''))
        const [lat, lon] = blur(d.lat ?? null, d.lon ?? null, pg ? precisionBits(param(pg, 'precision')) : 0)
        d = { ...d, lat, lon }
        delete d.public_key; delete d.notes; delete d.pin_lat; delete d.pin_lon
      }
      for (const fn of listeners[event] || []) { try { fn(radio, JSON.parse(JSON.stringify(d ?? null))) } catch (e) { console.warn('plugin', pid, e) } }
    },
    _forget: () => {
      for (const k of Object.keys(slots.layers)) if (slots.layers[k].plugin === pid) delete slots.layers[k]
      for (const k of Object.keys(slots.controls)) if (slots.controls[k].plugin === pid) delete slots.controls[k]
      for (const k of Object.keys(slots.panels)) if (slots.panels[k].plugin === pid) delete slots.panels[k]
      for (const k of Object.keys(slots.menus)) if (slots.menus[k].plugin === pid) delete slots.menus[k]
      for (const k of Object.keys(slots.bars)) if (slots.bars[k].plugin === pid) delete slots.bars[k]
      for (const k of Object.keys(slots.sections)) if (slots.sections[k].plugin === pid) delete slots.sections[k]
      for (const k of Object.keys(slots.heats)) if (slots.heats[k].plugin === pid) delete slots.heats[k]
      slots.popups = slots.popups.filter((a) => a.plugin !== pid)
      slots.actions = slots.actions.filter((a) => a.plugin !== pid)
      slots.annotators = slots.annotators.filter((a) => a.plugin !== pid)
      slots.chatTools = slots.chatTools.filter((a) => a.plugin !== pid)
      unmountPane?.()
    },
  }
  return m
}

// ---- plugins with page parts, started when the page starts
const running: Record<string, any> = {}

// one pass at a time: two passes overlapping (the page starting, a 'plugins' event) would start a plugin twice
let passes: Promise<void> = Promise.resolve()
export function startPagePlugins(): Promise<void> {
  passes = passes.then(startPass, startPass)
  return passes
}
/** The list of plugins. Parts of the page that start together (the plugins' page parts, the first-start card, a plugin's
 *  pane) share one answer when they ask within a few seconds of each other; `fresh` always asks. */
let listed: { at: number; got: Promise<any> } | null = null
export function pluginList(fresh = false): Promise<any> {
  if (fresh || !listed || Date.now() - listed.at > 4000) {
    const mine = { at: Date.now(), got: api('/api/plugins/v2') }
    mine.got.catch(() => { if (listed === mine) listed = null })
    listed = mine
  }
  return listed.got
}

/** Where a plugin's page part is. With the fingerprint of the plugin's files the browser keeps it until they change.
 *  Every import goes through here: the same address is the same running module. */
export const pagePart = (p: { id: string; version: string; stamp?: string }) => `/plugins/${p.id}/${p.version}/index.js` + (p.stamp ? '?d=' + p.stamp : '')

async function startPass() {
  const d = await pluginList().catch(() => null)
  if (!d) return
  const mode = (p: any) => (p.trust === 'official' && d.mode === 'standard' ? 'module' : 'frame')
  const todo = d.plugins.filter((p: any) => p.enabled && !running[p.id] && (p.kind || []).includes('page'))
  // their files are asked for together; each plugin then starts in its turn, in the list's order
  const files = new Map<string, Promise<any>>(todo.filter((p: any) => mode(p) === 'module').map((p: any) => [p.id, import(/* @vite-ignore */ pagePart(p)).then((mod) => ({ mod }), (failed) => ({ failed }))]))
  for (const p of todo) {
    if (running[p.id]) continue
    try {
      // the routes its screen may call come with the list; a server from before that is asked for each
      if (!p.routes) p.routes = (await api('/api/plugins/v2-routes/' + p.id).catch(() => ({ routes: [] }))).routes
      const meshfu = makeMeshfu(p)
      running[p.id] = { info: p, meshfu, mode: mode(p) }
      if (running[p.id].mode === 'module') {
        const got = await files.get(p.id)
        if (got.failed) throw got.failed
        running[p.id].mod = got.mod
        await got.mod.register?.(meshfu)
      }
    } catch (e) { console.warn('plugin', p.id, 'could not start', e) }
  }
}

export function pluginRunning(id: string) { return running[id] }

// after a change in the Plugin manager: each running plugin's page learns what it may do now, without a reload, and
// hears "granted" (with its permissions) when they changed; plugins just switched on start
export async function refreshPagePlugins() {
  const d = await pluginList(true).catch(() => null)
  if (!d) return
  for (const p of d.plugins) {
    const r = running[p.id]
    if (!r) continue
    const before = JSON.stringify(r.info.mine || [])
    Object.assign(r.info, { mine: p.mine, granted: p.granted, values: p.values, enabled: p.enabled })
    if (JSON.stringify(p.mine || []) !== before) r.meshfu._emit(p.id + '.granted', '', p.mine || [])
  }
  await startPagePlugins()
}

export function emitToPlugins(event: string, radio: string, data: any) {
  for (const r of Object.values(running)) r.meshfu._emit(event, radio, data)
}

// ---- notes under messages: each plugin that annotates is asked once per received message shown
const asked = new Set<string>()
export function annotate(messages: any[]) {
  for (const a of slots.annotators) {
    for (const m of messages) {
      if (m.direction !== 'rx' || m.emoji || !m.text) continue
      const k = a.plugin + ':' + m.id
      if (asked.has(k)) continue
      asked.add(k)
      const shown = { id: m.id, text: m.text, from_id: m.from_id, from_name: m.from_name, radio_id: m.radio_id, channel: m.channel, peer: m.peer, t: m.t }
      Promise.resolve().then(() => a.fn(shown)).then((r) => {
        if (r && r.text) slots.notes[m.id] = (slots.notes[m.id] || []).filter((n) => n.plugin !== a.plugin).concat([{ plugin: a.plugin, icon: a.icon, text: clean(r.text, 2000), title: clean(r.title, 200) }])
      }).catch(() => {})
    }
  }
}
