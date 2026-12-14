// How this browser shows MeshFu: colors, where things sit, which nodes are tracked. Kept in the browser, per device.
import { untrack } from 'svelte'
import { COLOR_KEYS, offered, type ThemeDef } from './themes.svelte'

// system, light, dark, night, contrast, dark:<palette>, my:<id> (this device's own) or srv:<id> (offered by the server)
export type Theme = string
import { lookFor, MAP_MODES, type ModeChanges } from './mapmodes'
export const THEMES: [Theme, string][] = [['system', 'Device theme'], ['light', 'Light'], ['dark', 'Dark'], ['night', 'Night (red on black)'], ['contrast', 'High contrast']]
export const ACCENTS: [string, string][] = [['', 'Default'], ['#1f6fd0', 'Blue'], ['#0b8a6f', 'Teal'], ['#2e7d32', 'Green'], ['#b7791f', 'Amber'], ['#c2410c', 'Orange'], ['#b91c1c', 'Red'], ['#7c3aed', 'Violet'], ['#be185d', 'Pink']]

const KEY = 'meshfu-look'
const first = {
  lang: 'en-US',                             // the language of the page, and how numbers are written and lists sorted
  langChosen: false,                         // a language was picked on this device; until then the browser's own languages choose one
  topClock: true,                           // the day, date and time are shown on the top bar
  tz: 'device' as string,                    // 'device', 'location' (from the server's position), 'UTC', or a zone name such as America/Chicago
  tzLocation: '',                            // the zone last found for the server's position
  hour12: true,                              // times as 3:05 PM (true) or 15:05 (false)
  region: '',                                // the region whose ways of writing numbers (and, if chosen, dates) are used: a locale such as fr-FR; '' = as the language
  dateForm: 'iso' as 'iso' | 'region',       // dates as YYYY-MM-DD everywhere (the default), or as the region writes them
  units: 'imperial' as 'imperial' | 'metric',   // miles and feet, or kilometers and meters
  theme: 'system' as Theme,
  accent: '',
  size: 15,                                  // text size in pixels
  reduceMotion: false,                       // no moving decoration: transitions and animations are switched off
  palette: '',                               // a set of background colors for the dark theme ('' = the usual ones)
  compact: false,                            // chat messages closer together
  showActions: false,                        // the reply and react buttons under a message always show, not only when pointed at
  coordFormat: 'dd' as 'dd' | 'mgrs',        // how positions are written
  farFilter: false, farMax: 100, farUnit: 'mi' as 'mi' | 'km',   // hide nodes farther than this from the home base (map and lists; nothing is deleted)
  hideMqtt: false,                           // hide nodes only ever heard through an MQTT broker
  anonPeers: false,                          // list Reticulum peers that announce no name (the public network has thousands)
  msgLimit: 0,                               // how many messages a conversation shows at most (0 = all loaded)
  soundOn: true,                             // notification sounds
  chatNotify: 'all' as 'all' | 'mentions',   // which channel messages alert: all of them, or only replies and mentions (direct messages always do)
  sounds: {} as Record<string, { tone?: string; volume?: number; name?: string; repeat?: boolean }>,   // per event: see lib/sounds.svelte.ts
  batteryLow: 20,                            // a node of ours or a tracked one at or below this alerts once (0 = never)
  navOpen: true,                             // the left bar shows names, not only icons
  order: [] as string[],                     // the left bar's items, in the user's order (new ones go to the end)
  hidden: [] as string[],                    // items taken off the left bar
  pinned: ['map', 'inbox', 'incident'],      // items that are also on the top bar, always in view
  listSide: 'usual' as 'usual' | 'right' | 'left',   // where the lists beside the map and the chats sit (usual: map right, chats left)
  trails: 'tracked' as 'off' | 'tracked' | 'all',
  trailHours: 24,
  tracked: [] as string[],                   // 'radio|node'
  follow: '',
  hiddenRadios: [] as string[],              // radios not shown on this device (map, inbox, monitor); they stay connected
  keepOffline: [] as string[],               // radios whose nodes stay on the map while the radio is disconnected (otherwise they go)
  aircraftMinutes: 30,                       // aircraft (ADS-B) are on the map this long after they were last heard; 0 keeps all of them
  radioBar: true,                            // the strip of radios under the top bar
  panes: {} as Record<string, Record<string, boolean | string>>,   // per-panel choices (see lib/panes.ts)
  heat: 'off' as string,                         // on the map: off, node density, where packets were heard (wardrive), or each node's estimated reach (terrain and hardware)
  mapShow: { nodes: true, areas: false, waypoints: true, incidents: true, tak: true, home: true, drawings: true } as Record<string, boolean>,   // which kinds of marker the map draws
  darkMap: false,                            // (before day and night maps: the base map shown inverted; read once, into mapMode)
  mapMode: 'day' as string,                  // the map's view mode on this device (lib/mapmodes.ts: day, dim, gray, red, night = inverted)
  // what a person changed in each mode, kept on this device and used each time that mode is chosen: base map
  // brightness and contrast, contour color and strength (anything not set: the mode's own, and the calculated lines)
  mapLooks: {} as Record<string, ModeChanges>,
  mapFavs: ['day', 'night'] as string[],     // (before the day and night favorites: the starred modes; read once, into mapDay and mapNight)
  mapDay: 'day' as string,                   // the day favorite: the view mode the map's ☀️/🌙 button gives for day, on this device
  mapNight: 'gray' as string,                // the night favorite
  mapDayBase: '' as string,                  // the base map the day favorite brings ('' = keep the one shown)
  mapNightBase: '' as string,                // the base map the night favorite brings
  mapSide: '' as string,                     // the side the map shows: 'day' or 'night' ('' = worked out from the mode, once)
  mapFollow: false,
  magnify: 2,                                // the magnifying glass's zoom level on this device (1.5 to 8)
  nodeMgrWho: 'mine' as string,             // Node manager: which nodes (mine = Personal and team), and when a node needs a look
  nodeMgrQuietH: 6,
  nodeMgrLowBatt: 20,
  sensorsWho: 'all' as string,               // Sensor manager: which nodes' sensors
  statsNodes: 'all' as string,               // Network Statistics shows: all nodes, Personal ('owned'), Team, or both ('mine')
                          // switch between the two with this device's own light and dark setting (the app's theme is not changed)
  pins: [] as { id: string; lat: number; lon: number; name: string; color: string }[],   // this device's own pins on the map
  baseLayer: '',                             // the base map chosen on this device ('' = the first one)
  overlays: [] as string[],                  // overlay layers shown on this device
  layerIcons: true,                          // places on plugins' map layers that have an icon are drawn with it on this device; off: as dots
  themes: [] as ThemeDef[],                  // this device's own themes (the theme manager, under Settings)
  themeChosen: false,                        // a theme was picked on this device; until then the server's default is used
  contourHeights: [] as string[],            // contour layers whose lines show their heights on this device
  contourStep: { ft: 100, m: 50 } as { ft: number; m: number },   // how much height between two numbers on contour lines (feet, meters)
  tempUnit: 'f' as 'f' | 'c',
  windUnit: 'mph' as 'mph' | 'kmh' | 'ms' | 'kn',
  precipUnit: 'in' as 'in' | 'mm',
}
let saved: Partial<typeof first> = {}
try { saved = JSON.parse(localStorage.getItem(KEY) || '{}') } catch { /* start fresh */ }
if (saved.langChosen === undefined && saved.lang && saved.lang !== 'en-US') saved.langChosen = true   // picked before the browser chose
if (saved.mapMode === undefined && saved.darkMap) saved.mapMode = 'night'                               // the inverted map chosen before there were two looks
// an object saved before a key was added to it gets that key's default (else the map draws a kind its box shows unticked)
if (saved.mapShow) saved.mapShow = { ...first.mapShow, ...saved.mapShow }
if (saved.contourStep) saved.contourStep = { ...first.contourStep, ...saved.contourStep }
// before the view modes, both looks were kept whole even when unchanged: keep only what differs from those old defaults
if (saved.mapLooks) {
  const old: Record<string, [string, number]> = { day: ['', 1], night: ['#e6b77a', 1.5] }, out: Record<string, ModeChanges> = {}
  for (const [id, v] of Object.entries(saved.mapLooks as Record<string, any>)) {
    if (!v || typeof v !== 'object') continue
    const keep: ModeChanges = {}
    for (const k of ['brightness', 'contrast', 'contourStrength'] as const) if (typeof v[k] === 'number' && !(old[id] && k === 'contourStrength' && v[k] === old[id][1])) keep[k] = v[k]
    if (typeof v.contourColor === 'string' && v.contourColor && !(old[id] && v.contourColor === old[id][0])) keep.contourColor = v.contourColor
    // the vector base map's own settings (water, roads, place names)
    for (const k of ['waterStrength', 'roadStrength', 'nameStrength'] as const) if (typeof v[k] === 'number' && v[k] >= 0.3 && v[k] <= 2.5) keep[k] = v[k]
    for (const k of ['waterColor', 'roadColor', 'nameColor', 'heightColor'] as const) if (typeof v[k] === 'string' && /^#[0-9a-f]{6}$/i.test(v[k])) keep[k] = v[k]
    if (['none', 'outline', 'box'].includes(v.heightBack)) keep.heightBack = v.heightBack
    if (Object.keys(keep).length) out[id] = keep
  }
  saved.mapLooks = out
}
if (saved.mapMode && !MAP_MODES.some((m) => m.id === saved.mapMode)) saved.mapMode = 'day'
// the starred favorites of before become the day and the night favorite: the first starred one for day, the next for night
if (saved.mapDay === undefined && Array.isArray(saved.mapFavs) && saved.mapFavs.length) {
  const f = saved.mapFavs.filter((x: string) => MAP_MODES.some((m) => m.id === x))
  if (f.length) { saved.mapDay = f[0]; saved.mapNight = f.find((x: string) => x !== f[0]) || (f[0] === 'gray' ? 'day' : 'gray') }
}
for (const k of ['mapDay', 'mapNight'] as const) if (saved[k] && !MAP_MODES.some((m) => m.id === saved[k])) delete saved[k]
export const prefs = $state({ ...first, ...saved })

/** The map's view mode in use, with this device's changes and the contour lines for a layer of this color. */
export function mapLook(layerColor?: string) { return lookFor(prefs.mapMode, prefs.mapLooks, layerColor) }
/** Change one setting of a mode (kept for that mode on this device). */
export function setModeChange(id: string, key: keyof ModeChanges, value: number | string | undefined) {
  const cur = { ...(prefs.mapLooks[id] || {}) } as any
  if (value === undefined || value === '') delete cur[key]; else cur[key] = value
  const next = { ...prefs.mapLooks }
  if (Object.keys(cur).length) next[id] = cur; else delete next[id]
  prefs.mapLooks = next
}
/** Put a mode back as it comes: its own settings and the calculated contour lines. */
export function resetMapLook(id: string) { const next = { ...prefs.mapLooks }; delete next[id]; prefs.mapLooks = next }

/** The locale for Intl (numbers, sorting, zone names): the region chosen for formats, else the chosen language; US
 *  English if neither is one. */
export function locale(): string {
  try { return Intl.getCanonicalLocales(prefs.region || prefs.lang || 'en-US')[0] || 'en-US' } catch { return 'en-US' }
}

// Regions offered for formats: [country, the locale whose conventions stand for it]. Only how numbers and dates are
// written is taken from the locale, never words: the page's words come from the language.
export const REGIONS: [string, string][] = [['US', 'en-US'], ['CA', 'en-CA'], ['GB', 'en-GB'], ['IE', 'en-IE'], ['AU', 'en-AU'], ['NZ', 'en-NZ'], ['ZA', 'en-ZA'], ['IN', 'en-IN'],
  ['PH', 'en-PH'], ['SG', 'en-SG'], ['FR', 'fr-FR'], ['BE', 'fr-BE'], ['CH', 'de-CH'], ['DE', 'de-DE'], ['AT', 'de-AT'], ['NL', 'nl-NL'], ['ES', 'es-ES'], ['MX', 'es-MX'], ['AR', 'es-AR'],
  ['CL', 'es-CL'], ['CO', 'es-CO'], ['PE', 'es-PE'], ['IT', 'it-IT'], ['PT', 'pt-PT'], ['BR', 'pt-BR'], ['SE', 'sv-SE'], ['NO', 'nb-NO'], ['DK', 'da-DK'], ['FI', 'fi-FI'], ['IS', 'is-IS'],
  ['PL', 'pl-PL'], ['CZ', 'cs-CZ'], ['GR', 'el-GR'], ['TR', 'tr-TR'], ['UA', 'uk-UA'], ['JP', 'ja-JP'], ['KR', 'ko-KR'], ['TW', 'zh-TW']]
/** A region's name in the page's language. */
export function regionName(country: string): string {
  try { return new Intl.DisplayNames([prefs.lang || 'en-US'], { type: 'region' }).of(country) || country } catch { return country }
}
/** Choose the region whose formats are used ('' = as the language). With a region, the clock and the units are set
 *  as people there use them (each can still be changed on its own afterwards). */
export function useRegion(loc: string) {
  prefs.region = REGIONS.some(([, l]) => l === loc) ? loc : ''
  if (!prefs.region) return
  const country = prefs.region.split('-')[1]
  try { prefs.hour12 = !!new Intl.DateTimeFormat(prefs.region, { hour: 'numeric' }).resolvedOptions().hour12 } catch { /* the clock stays */ }
  if (country === 'US') useUnits('imperial')
  else if (country === 'GB') { useUnits('imperial'); prefs.tempUnit = 'c'; prefs.precipUnit = 'mm' }     // miles and mph, with °C and millimetres
  else useUnits('metric')
}

export function resetLook() { Object.assign(prefs, { theme: first.theme, accent: '', size: 15, order: [], hidden: [], pinned: [...first.pinned], listSide: 'usual', navOpen: true }) }

const dark = window.matchMedia('(prefers-color-scheme: dark)')
export const look = $state({ theme: 'light' as 'light' | 'dark' | 'night' | 'contrast', n: 0 })
function apply() {
  const th = String(prefs.theme || 'system')
  const own: ThemeDef | undefined = th.startsWith('my:') ? (prefs.themes || []).find((t: ThemeDef) => 'my:' + t.id === th) : th.startsWith('srv:') ? offered.themes.find((t) => 'srv:' + t.id === th) : undefined
  let pal = ''
  if (own) look.theme = own.base
  else if (th.startsWith('dark:')) { look.theme = 'dark'; pal = th.slice(5) }
  else if (th === 'light' || th === 'dark' || th === 'night' || th === 'contrast') { look.theme = th; if (th === 'dark') pal = prefs.palette }
  else look.theme = dark.matches ? 'dark' : 'light'          // the device's, also for a theme that is no longer there
  const root = document.documentElement
  root.dataset.theme = look.theme
  root.dataset.side = prefs.listSide
  root.dataset.motion = prefs.reduceMotion ? 'reduce' : ''
  root.dataset.palette = pal
  for (const [k] of COLOR_KEYS) if (own) root.style.setProperty('--' + k, own.colors[k]); else root.style.removeProperty('--' + k)
  root.dataset.compact = prefs.compact ? '1' : ''
  root.dataset.actions = prefs.showActions ? '1' : ''
  if (!own) { if (prefs.accent && look.theme !== 'night') root.style.setProperty('--accent', prefs.accent); else root.style.removeProperty('--accent') }
  root.style.fontSize = prefs.size + 'px'
  look.n++
}
dark.addEventListener('change', apply)
$effect.root(() => {
  $effect(() => { localStorage.setItem(KEY, JSON.stringify(prefs)); untrack(apply) })
  $effect(() => { void JSON.stringify(offered.themes); untrack(apply) })
})

/** The colors a plugin's frame is given, so that it looks like the rest of the page. */
export function themeVars(): Record<string, string> {
  const cs = getComputedStyle(document.documentElement), out: Record<string, string> = {}
  for (const k of ['--bg', '--panel', '--ink', '--soft', '--line', '--accent', '--bad', '--ok', '--head', '--head-ink']) out[k] = cs.getPropertyValue(k).trim()
  return out
}

export const trackKey = (radio: string, node: string) => radio + '|' + node
export function toggleTrack(key: string) {
  prefs.tracked = prefs.tracked.includes(key) ? prefs.tracked.filter((k) => k !== key) : [...prefs.tracked, key]
  if (prefs.follow === key && !prefs.tracked.includes(key)) prefs.follow = ''
}

/** Items in the user's order. One the user has not placed yet (a new plugin) goes right after the item it follows by default. */
export function arrange<T extends [string, ...unknown[]]>(all: T[], order: string[]): T[] {
  const out = order.map((id) => all.find((x) => x[0] === id)).filter(Boolean) as T[]
  all.forEach((x, i) => {
    if (out.includes(x)) return
    const before = all.slice(0, i).reverse().find((p) => out.includes(p))
    out.splice(before ? out.indexOf(before) + 1 : 0, 0, x)
  })
  return out
}

/** A distance in meters, written in the chosen units. */
export function dist(meters: number): string {
  if (prefs.units === 'metric') return meters < 1000 ? Math.round(meters) + ' m' : (meters / 1000).toFixed(meters < 10000 ? 1 : 0) + ' km'
  const mi = meters / 1609.344
  return mi < 0.2 ? Math.round(meters * 3.28084) + ' ft' : mi.toFixed(mi < 10 ? 1 : 0) + ' mi'
}

import { forward as toMgrs } from 'mgrs'
/** A position as text, in the chosen format: decimal degrees, or MGRS to one meter. */
export function coords(lat: number, lon: number, places = 5): string {
  if (prefs.coordFormat === 'mgrs') { try { return toMgrs([lon, lat], 5).replace(/^(\d{1,2}[A-Z])([A-Z]{2})(\d{5})(\d{5})$/, '$1 $2 $3 $4') } catch { /* outside the grid (the poles): fall through */ } }
  return lat.toFixed(places) + ', ' + lon.toFixed(places)
}
export const PALETTES: [string, string][] = [['', 'Default'], ['midnight', 'Midnight'], ['slate', 'Slate'], ['zinc', 'Zinc'], ['graphite', 'Graphite'], ['deepsea', 'Deep sea'], ['dusk', 'Dusk'], ['evergreen', 'Evergreen']]
/** Whether a node is hidden by this device's filters: too far from the home base, or only ever heard through MQTT. */
export function filteredOut(n: any, home: { lat: number; lon: number } | null | undefined): boolean {
  if (prefs.hideMqtt && n.via === 'mqtt') return true
  if (!prefs.farFilter || !home) return false
  const lat = n.pin_lat ?? n.lat, lon = n.pin_lon ?? n.lon
  if (lat == null || lon == null) return false
  const rad = Math.PI / 180, a = Math.sin((lat - home.lat) * rad / 2) ** 2 + Math.cos(home.lat * rad) * Math.cos(lat * rad) * Math.sin((lon - home.lon) * rad / 2) ** 2
  const max = Number(prefs.farMax)
  if (!(max > 0)) return false               // an empty or zero distance kept from before hides nothing (it would hide every node)
  return 12742 * Math.asin(Math.sqrt(a)) > max * (prefs.farUnit === 'mi' ? 1.609344 : 1)
}

const two = (n: number) => String(n).padStart(2, '0')
/** The zone times are shown in, or undefined for the device's own. */
export function zone(): string | undefined {
  const z = prefs.tz === 'location' ? prefs.tzLocation : prefs.tz === 'device' ? '' : prefs.tz
  return z || undefined
}
/** The parts of a moment in the chosen zone. */
export function parts(d: Date): { y: number; mo: number; d: number; h: number; mi: number; wd: number } {
  const z = zone()
  if (!z) return { y: d.getFullYear(), mo: d.getMonth() + 1, d: d.getDate(), h: d.getHours(), mi: d.getMinutes(), wd: d.getDay() }
  try {
    const f = new Intl.DateTimeFormat('en-US', { timeZone: z, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', weekday: 'short', hourCycle: 'h23' }).formatToParts(d)
    const get = (t: string) => f.find((x) => x.type === t)?.value || '0'
    return { y: +get('year'), mo: +get('month'), d: +get('day'), h: +get('hour') % 24, mi: +get('minute'), wd: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(get('weekday')) }
  } catch { return { y: d.getFullYear(), mo: d.getMonth() + 1, d: d.getDate(), h: d.getHours(), mi: d.getMinutes(), wd: d.getDay() } }
}
/** A date: YYYY-MM-DD, or (when chosen under Settings) as the region writes it, in numbers. */
export function dateText(d: Date): string {
  if (prefs.dateForm === 'region') {
    try { return new Intl.DateTimeFormat(locale(), { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: zone() }).format(d) } catch { /* the usual form */ }
  }
  const p = parts(d); return `${p.y}-${two(p.mo)}-${two(p.d)}`
}
/** A time of day: 3:05 PM, or 1505h in the 24-hour form. */
export function timeText(d: Date): string {
  const p = parts(d)
  return prefs.hour12 ? `${p.h % 12 || 12}:${two(p.mi)} ${p.h < 12 ? 'AM' : 'PM'}` : `${two(p.h)}${two(p.mi)}h`
}
/** A short name for the chosen zone, for the top bar: Z for UTC, otherwise its abbreviation. */
export function zoneLabel(d: Date): string {
  const z = zone()
  if (z === 'UTC') return 'Z'
  try { return new Intl.DateTimeFormat(locale(), { timeZone: z, timeZoneName: 'short' }).formatToParts(d).find((x) => x.type === 'timeZoneName')?.value || '' } catch { return '' }
}

/** Switch every unit at once; each can still be set on its own afterwards. */
export function useUnits(system: 'imperial' | 'metric') {
  prefs.units = system
  prefs.tempUnit = system === 'metric' ? 'c' : 'f'
  prefs.windUnit = system === 'metric' ? 'kmh' : 'mph'
  prefs.precipUnit = system === 'metric' ? 'mm' : 'in'
}
export const tempText = (c: number | null | undefined) => (c == null ? '–' : prefs.tempUnit === 'c' ? Math.round(c) + ' °C' : Math.round(c * 9 / 5 + 32) + ' °F')
export function windText(ms: number | null | undefined): string {
  if (ms == null) return '–'
  const [k, u] = ({ mph: [2.23694, 'mph'], kmh: [3.6, 'km/h'], ms: [1, 'm/s'], kn: [1.94384, 'kn'] } as Record<string, [number, string]>)[prefs.windUnit]
  return Math.round(ms * k) + ' ' + u
}
export const precipText = (mm: number | null | undefined) => (mm == null ? '–' : prefs.precipUnit === 'mm' ? mm.toFixed(1) + ' mm' : (mm / 25.4).toFixed(2) + ' in')

/** Show or hide a radio on this device. A hidden radio stays connected and keeps receiving. */
export function showRadio(id: string, on: boolean) { prefs.hiddenRadios = on ? prefs.hiddenRadios.filter((x) => x !== id) : [...prefs.hiddenRadios.filter((x) => x !== id), id] }

import { COMMON, PANES } from './panes'
/** A panel's setting, or its default. */
export function paneOpt(pane: string, key: string): boolean | string {
  const v = prefs.panes[pane]?.[key]
  if (v !== undefined) return v
  return [...COMMON, ...(PANES[pane] || [])].find((o) => o.key === key)?.default ?? ''
}
export function setPaneOpt(pane: string, key: string, value: boolean | string) { prefs.panes = { ...prefs.panes, [pane]: { ...(prefs.panes[pane] || {}), [key]: value } } }
export function resetPane(pane: string) { const next = { ...prefs.panes }; delete next[pane]; prefs.panes = next }
