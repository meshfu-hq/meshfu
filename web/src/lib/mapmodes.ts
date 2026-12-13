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
  { id: 'day', name: 'Day', about: 'The map as it is made.', invert: false, brightness: 1, contrast: 0, saturation: 0, strength: 1 },
  { id: 'dim', name: 'Dimmed', about: 'Its own colors, much darker. Labels stay dark on light.', invert: false, brightness: 0.5, contrast: 0.15, saturation: -0.4, strength: 1.2 },
  { id: 'gray', name: 'Dark gray', about: 'Light roads and labels on near black, without color. Easiest to read at night.', invert: true, brightness: 0.85, contrast: 0.25, saturation: -1, strength: 1.3 },
  { id: 'red', name: 'Red night vision', about: 'Everything on the map in dim red on black, to keep your eyes used to the dark.', invert: true, brightness: 0.6, contrast: 0.3, saturation: -1, red: true, strength: 1.3 },
  { id: 'night', name: 'Inverted', about: 'Light and dark swapped, with some of the colors kept.', invert: true, brightness: 0.95, contrast: 0.15, saturation: -0.5, strength: 1.3 },
]
export const modeOf = (id: string): MapMode => MAP_MODES.find((m) => m.id === id) || MAP_MODES[0]

/** What a person changed in one mode (kept on this device); anything not set comes from the mode and the calculation. */
export type ModeChanges = { brightness?: number; contrast?: number; contourColor?: string; contourStrength?: number }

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
