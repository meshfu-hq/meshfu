// The map's view modes: how the base map is shown (day, dimmed, dark gray, red night vision, inverted), and the
// contour lines each mode gets. The contour color and strength are worked out for each mode, from how the mode turns
// a typical map's land and woods: the layer's own color is made lighter or darker, keeping its hue, until it stands out
// from both. A person can change a mode's settings; those changes are kept on this device for that mode and used each
// time the mode is chosen, until Reset.

export type MapMode = {
  id: string; name: string; about: string
  invert: boolean          // the base map's light and dark swapped
  brightness: number       // 0.2 .. 1.2 (1: as the map has it)
  contrast: number         // -0.5 .. 0.6
  saturation: number       // -1 (gray) .. 0
  red?: boolean            // the whole map in red, to keep night vision
  strength: number         // the contour lines' strength before the calculation adds to it
}
export const MAP_MODES: MapMode[] = [
  { id: 'day', name: 'Normal', about: 'The base map exactly as its maker draws it.', invert: false, brightness: 1, contrast: 0, saturation: 0, strength: 1 },
  { id: 'dim', name: 'Dimmed', about: 'Its own colors, much darker. Labels stay dark on light.', invert: false, brightness: 0.5, contrast: 0.15, saturation: -0.4, strength: 1.2 },
  { id: 'gray', name: 'Dark gray', about: 'Light roads and labels on near black. Water stays a dim blue, so rivers and lakes show. Easiest to read at night.', invert: true, brightness: 0.85, contrast: 0.25, saturation: -1, strength: 1.3 },
  { id: 'red', name: 'Red night vision', about: 'Everything on the map in dim red on black, to keep your eyes used to the dark.', invert: true, brightness: 0.6, contrast: 0.3, saturation: -1, red: true, strength: 1.3 },
  { id: 'night', name: 'Inverted', about: 'Light and dark swapped, with some of the colors kept.', invert: true, brightness: 0.95, contrast: 0.15, saturation: -0.5, strength: 1.3 },
]
export const modeOf = (id: string): MapMode => MAP_MODES.find((m) => m.id === id) || MAP_MODES[0]

/** What a person changed in one mode (kept on this device); anything not set comes from the mode and the calculation. */
export type ModeChanges = {
  brightness?: number; contrast?: number; contourColor?: string; contourStrength?: number
  // a vector base map: the color of water (and rivers), of roads and of place names, and how strongly each stands out (0.3 to 2.5; 1 = as calculated)
  waterColor?: string; waterStrength?: number; roadColor?: string; roadStrength?: number; nameColor?: string; nameStrength?: number
  // contour heights: the text's color (unset: the contour lines' color) and what is behind it: 'none', 'outline' (a thin edge, as before) or 'box'
  heightColor?: string; heightBack?: 'none' | 'outline' | 'box'
}

type RGB = [number, number, number]
const hex = (h: string): RGB => { const s = h.replace('#', ''), f = s.length === 3 ? s.split('').map((c) => c + c).join('') : s; return [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16) / 255) as RGB }
const toHex = (c: RGB) => '#' + c.map((v) => Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16).padStart(2, '0')).join('')
const lum = (c: RGB) => { const l = c.map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2] }
const ratio = (a: RGB, b: RGB) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) }
function hsl(c: RGB): [number, number, number] {
  const [r, g, b] = c, mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn
  if (!d) return [0, 0, l]
  const s = d / (1 - Math.abs(2 * l - 1)), h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [(h * 60 + 360) % 360, s, l]
}
function rgb(h: number, s: number, l: number): RGB {
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x]
  return [r + m, g + m, b + m]
}
const gray = (c: RGB): RGB => { const y = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]; return [y, y, y] }
/** A base-map color as the mode shows it (close to what the map's own drawing does). */
export function shown(c: RGB, m: { invert: boolean; brightness: number; contrast: number; saturation: number; red?: boolean }): RGB {
  let o: RGB = c.map((v) => (m.invert ? 1 - v : v)) as RGB
  const g = gray(o), s = 1 + m.saturation
  o = o.map((v, i) => g[i] + (v - g[i]) * s) as RGB
  o = o.map((v) => (v - 0.5) * (1 + m.contrast) + 0.5) as RGB
  o = o.map((v) => Math.max(0, Math.min(1, v * m.brightness))) as RGB
  return m.red ? [gray(o)[0] * 0.6, 0, 0] : o
}
// a typical map's open land and woods (OpenStreetMap, topo maps): the lines must stand out from both
const GROUNDS: RGB[] = [hex('#f2efe9'), hex('#add19e'), hex('#d8e8c8')]
const WANT = 4.5                                   // contrast wanted against every ground (thin lines need more than text does)

/** The contour color and strength worked out for a mode, from the layer's own color. */
export function bestContours(m: MapMode & { brightness: number; contrast: number }, layerColor = '#a0826a') {
  const grounds = GROUNDS.map((g) => shown(g, m)), dark = grounds.reduce((a, g) => a + lum(g), 0) / grounds.length < 0.18
  const [h, s0, l0] = hsl(hex(/^#[0-9a-f]{3,6}$/i.test(layerColor) ? layerColor : '#a0826a'))
  const s = m.saturation <= -1 ? 0.25 : Math.min(s0, 0.7)
  const seen = (c: RGB) => (m.red ? ([gray(c)[0] * 0.6, 0, 0] as RGB) : c)          // the red filter grays and tints the lines too
  const worst = (c: RGB) => Math.min(...grounds.map((g) => ratio(seen(c), g)))
  let best = rgb(h, s, l0), bestR = worst(best)
  for (let i = 0; i <= 40; i++) {                  // lighter on a dark map, darker on a light one, until it stands out
    const l = dark ? l0 + ((0.85 - l0) * i) / 40 : l0 - ((l0 - 0.12) * i) / 40, c = rgb(h, s, l), r = worst(c)
    if (r > bestR) { best = c; bestR = r }
    if (r >= WANT) break
  }
  // where even the best color stands out less, the lines are drawn stronger
  const strength = Math.round(Math.min(2.5, m.strength + (bestR < WANT ? (WANT - bestR) * 0.4 : 0)) * 10) / 10
  return { color: m.id === 'day' && layerColor ? layerColor : toHex(best), strength: m.id === 'day' ? 1 : strength, dark }
}

/** Everything the map needs to draw a mode: the mode, a person's changes on top, and the contour lines. */
export function lookFor(id: string, changes: Record<string, ModeChanges> | undefined, layerColor?: string) {
  const m = modeOf(id), ch = (changes || {})[m.id] || {}
  const brightness = ch.brightness ?? m.brightness, contrast = ch.contrast ?? m.contrast
  const best = bestContours({ ...m, brightness, contrast }, layerColor || '#a0826a')
  return { ...m, brightness, contrast, contourColor: ch.contourColor || best.color, contourStrength: ch.contourStrength ?? best.strength, dark: best.dark, best,
           changed: Object.keys(ch).length > 0 }
}

/** The raster paint for a base map in a mode. */
export function basePaint(l: ReturnType<typeof lookFor>): Record<string, number> {
  if (l.id === 'day' && l.brightness === 1 && l.contrast === 0) return {}
  return l.invert
    ? { 'raster-brightness-min': l.brightness, 'raster-brightness-max': 0, 'raster-hue-rotate': l.saturation > -1 ? 180 : 0, 'raster-saturation': l.saturation, 'raster-contrast': l.contrast }
    : { 'raster-brightness-min': 0, 'raster-brightness-max': l.brightness, 'raster-saturation': l.saturation, 'raster-contrast': l.contrast }
}
/** The filter on the whole map for red night vision ('' for every other mode). */
export const redFilter = (l: ReturnType<typeof lookFor>) => (l.red ? 'grayscale(1) sepia(1) hue-rotate(-50deg) saturate(6) brightness(0.6)' : '')


// ---- a vector base map (the OpenFreeMap styles): water, rivers, roads and names given colors that stand out in each night mode.
// The base map's own colors are kept in Day. In the other modes each kind of thing gets its own color, found against the mode's ground
// the way the contour colors are: lighter than the ground until it stands out by the contrast wanted, and that contrast grows
// with the intensity chosen for it.
export type VectorPalette = {
  land: string; park: string; landuse: string; water: string; river: string; building: string; casing: string
  roadMajor: string; roadMinor: string; path: string; rail: string; boundary: string
  text: string; waterText: string; roadText: string; halo: string
  waterScale: number; roadScale: number; nameScale: number
  dashRivers: boolean       // a mode of one hue (Red) tells rivers from roads by a dashed line
}
type Hue = { hue: number; sat: number }
// the ground of each mode, and the hues things take in it (a mode with saturation 0 has no color: kinds are told apart by lightness)
const GROUND: Record<string, { land: string; tint: number; maxL: number }> = {
  dim: { land: '#24282c', tint: 1, maxL: 0.9 }, gray: { land: '#151515', tint: 0, maxL: 0.92 },
  red: { land: '#140000', tint: 1, maxL: 0.5 }, night: { land: '#1a2028', tint: 0.8, maxL: 0.9 },
}
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))
const strengthOf = (v: number | undefined) => clamp(Number.isFinite(+(v as number)) && v !== undefined ? +v : 1, 0.3, 2.5)
/** A color of the given hue and saturation, lighter than the ground until it stands out from it by `want` (a contrast ratio). */
function fit(ground: RGB, h: Hue, want: number, maxL: number, red: boolean): string {
  const [, , gl] = hsl(ground)
  let best = rgb(red ? 0 : h.hue, h.sat, gl), r0 = ratio(best, ground)
  for (let i = 0; i <= 50; i++) {
    const l = gl + ((maxL - gl) * i) / 50, c = rgb(red ? 0 : h.hue, h.sat, l), r = ratio(c, ground)
    if (r > r0) { best = c; r0 = r }
    if (r >= want) break
  }
  return toHex(best)
}
const darker = (ground: RGB, f: number) => { const [h, s, l] = hsl(ground); return toHex(rgb(h, s, Math.max(0.01, l * f))) }
/** The colors of a vector base map in a night mode (null in Day: the style's own colors stay). */
export function vectorPalette(id: string, ch: ModeChanges = {}): VectorPalette | null {
  const g = GROUND[id]
  if (!g) return null
  const ground = hex(g.land), red = id === 'red', t = g.tint
  const kw = strengthOf(ch.waterStrength), kr = strengthOf(ch.roadStrength), kn = strengthOf(ch.nameStrength)
  const want = (base: number, k: number) => 1 + (base - 1) * k
  const f = (hue: number, sat: number, base: number, k: number) => fit(ground, { hue, sat: sat * t }, want(base, k), g.maxL, red)
  // water keeps a dim blue even in Dark gray, so that rivers and lakes are told from roads (a mode of one hue, Red, tells them by lightness: brighter fills)
  const fw = (hue: number, sat: number, base: number, k: number) => fit(ground, { hue, sat: id === 'gray' ? sat * 0.85 : sat * t }, want(base, k), g.maxL, red)
  const water = ch.waterColor || fw(208, 0.6, red ? 2.7 : 2.2, kw), river = ch.waterColor || fw(205, 0.75, red ? 3.8 : 3.6, kw)
  const roadMajor = ch.roadColor || f(36, 0.7, 4.4, kr)
  const roadMinor = ch.roadColor ? toHex(mix(hex(ch.roadColor), ground, 0.45)) : f(40, 0.12, 2.6, kr)
  const text = ch.nameColor || f(45, 0.1, 9, kn), waterText = ch.nameColor || f(205, 0.45, 6.5, kn), roadText = ch.nameColor || f(40, 0.15, 7, kn)
  return { land: g.land, park: f(115, 0.35, 1.25, 1), landuse: f(60, 0.08, 1.12, 1), water, river, building: f(30, 0.06, 1.3, 1), casing: darker(ground, 0.45),
    roadMajor, roadMinor, path: f(30, 0.25, 2.2, kr), rail: f(0, 0, 2.0, kr), boundary: f(285, 0.45, 2.4, 1),
    text, waterText, roadText, halo: darker(ground, 0.6), waterScale: 0.7 + 0.3 * kw, roadScale: 0.7 + 0.3 * kr, nameScale: kn, dashRivers: red }
}
function mix(a: RGB, b: RGB, t: number): RGB { return [a[0] * (1 - t) + b[0] * t, a[1] * (1 - t) + b[1] * t, a[2] * (1 - t) + b[2] * t] }

/** A zoom expression (interpolate or step) with every output multiplied by k: line widths and text sizes can only be scaled that way
 *  (a zoom expression may not sit inside arithmetic). One this cannot scale safely is left as the style has it. */
function scaled(v: any, k: number): any {
  if (typeof v === 'number') return +(v * k).toFixed(3)
  if (!Array.isArray(v)) return v
  // ["interpolate", how, input, stop, output, stop, output, ...]: the outputs are at 4, 6, 8, ...
  if (v[0] === 'interpolate') return v.map((x: any, i: number) => (i >= 4 && i % 2 === 0 ? scaled(x, k) : x))
  // ["step", input, output, stop, output, stop, output, ...]: the outputs are at 2, 4, 6, ...
  if (v[0] === 'step') return v.map((x: any, i: number) => (i >= 2 && i % 2 === 0 ? scaled(x, k) : x))
  return v
}
const KINDS: [RegExp, keyof VectorPalette][] = [[/rail|transit|hatching/, 'rail'], [/path|track|pedestrian|steps|cycle|bridleway/, 'path'],
  [/motorway|trunk|primary|secondary|highway|_major/, 'roadMajor'], [/runway|taxiway/, 'path'], [/.*/, 'roadMinor']]
// Both kinds of vector base: OpenMapTiles' layers (OpenFreeMap) and Protomaps' (downloaded regions): earth is the land,
// roads the roads, lines in water the rivers, places and pois the names, buildings, boundaries
const PARKS = /park|green|landcover|wood|forest|grass|beach|zoo|natural/
/** The paint and layout a style layer should have in a night mode, or null to leave it as the style has it. `ly` is the style's own layer. */
export function recolorLayer(ly: any, pal: VectorPalette): { paint?: Record<string, any>; layout?: Record<string, any> } | null {
  const sl = ly.source_layer || ly['source-layer'] || '', id = String(ly.id || ''), type = ly.type, p = ly.paint || {}, lay = ly.layout || {}
  if (type === 'background') return { paint: { 'background-color': pal.land } }
  if (type === 'raster') return { paint: { 'raster-opacity': 0.12 } }
  if (type === 'fill' || type === 'fill-extrusion') {
    const key = type === 'fill' ? 'fill-color' : 'fill-extrusion-color'
    if (sl === 'water') return { paint: { [key]: pal.water } }
    if (sl === 'earth') return { paint: { [key]: pal.land } }
    if (sl === 'park' || sl === 'landcover' || (sl === 'landuse' && PARKS.test(id))) return { paint: { [key]: pal.park } }
    if (sl === 'landuse' || sl === 'aeroway') return { paint: { [key]: pal.landuse } }
    if (sl === 'building' || sl === 'buildings') return { paint: { [key]: pal.building } }
    if (sl === 'transportation') return { paint: { [key]: pal.roadMinor } }
    return null
  }
  if (type === 'line') {
    if (sl === 'waterway' || sl === 'water') return { paint: { 'line-color': pal.river, ...(pal.dashRivers ? { 'line-dasharray': [3, 1.5] } : {}), ...(p['line-width'] !== undefined ? { 'line-width': scaled(p['line-width'], pal.waterScale * 1.4) } : {}) } }
    if (sl === 'park') return { paint: { 'line-color': pal.park } }
    if (sl === 'boundary' || sl === 'boundaries') return { paint: { 'line-color': pal.boundary } }
    if (sl === 'aeroway' || sl === 'transportation' || sl === 'roads') {
      const casing = /casing/.test(id), kind = (KINDS.find(([re]) => re.test(id)) || KINDS[KINDS.length - 1])[1]
      return { paint: { 'line-color': casing ? pal.casing : pal[kind] as string, ...(p['line-width'] !== undefined ? { 'line-width': scaled(p['line-width'], pal.roadScale) } : {}) } }
    }
    return null
  }
  if (type === 'symbol') {
    const color = sl === 'water_name' || sl === 'waterway' || sl === 'water' ? pal.waterText : sl === 'transportation_name' || sl === 'roads' ? pal.roadText : pal.text
    const paint: Record<string, any> = { 'text-color': color, 'text-halo-color': pal.halo, 'text-halo-width': +(1 + pal.nameScale).toFixed(2), 'text-opacity': clamp(0.35 + 0.65 * pal.nameScale, 0.2, 1), 'icon-opacity': 0.55 }
    const layout: Record<string, any> = lay['text-size'] !== undefined ? { 'text-size': scaled(lay['text-size'], 0.85 + 0.15 * pal.nameScale) } : {}
    return { paint, layout }
  }
  return null
}
