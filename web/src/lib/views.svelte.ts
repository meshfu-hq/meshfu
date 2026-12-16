// Saved views: named grids of panes (Grid view), kept on this device. Each view is a grid of up to MAX by MAX tiles;
// a tile holds one pane of the left bar (any of them) or is empty. A pane is in a view's grid at most once (two copies
// of one pane would fight over the same state). Defined in Settings, View manager; switched by the buttons at the right
// of the radio bar; tiles are dragged onto each other to swap them, and a left-bar item dragged onto a tile puts it there.
import { untrack } from 'svelte'
import { app } from './state.svelte'

export const MAX = 6
// a tile's own state in a view, kept when the view is left and given back when it is shown again: the map's position
// and zoom (map), the tile's text zoom (size, 0.6 to 2), how far it was scrolled (scroll)
export type TileState = { map?: { center: number[]; zoom: number; bearing?: number; pitch?: number; bounds?: number[] }; size?: number; scroll?: number }
// a tile may cover more than one cell of the grid: spans[i] = [columns, rows] for the tile whose top left cell is i
// (for example the map over the left half of a 2 by 2 grid: spans[0] = [1, 2]); the cells it covers hold nothing
export type View = { id: string; name: string; cols: number; rows: number; cells: (string | null)[]; state: Record<string, TileState>; spans: Record<number, [number, number]> }

/** The cells of a view that another tile covers (they are not drawn). */
export function covered(v: View): Set<number> {
  const out = new Set<number>()
  for (const [k, sp] of Object.entries(v.spans || {})) {
    const i = +k, x0 = i % v.cols, y0 = Math.floor(i / v.cols)
    for (let y = y0; y < y0 + sp[1]; y++) for (let x = x0; x < x0 + sp[0]; x++) if (y * v.cols + x !== i) out.add(y * v.cols + x)
  }
  return out
}
/** Where a tile sits in the grid (CSS grid-column and grid-row). */
export function place(v: View, i: number) {
  const sp = v.spans?.[i] || [1, 1]
  return `grid-column:${(i % v.cols) + 1} / span ${sp[0]};grid-row:${Math.floor(i / v.cols) + 1} / span ${sp[1]}`
}
// spans that fit the grid and do not overlap, in cell order; a covered cell's pane leaves the view
function fitSpans(cols: number, rows: number, cells: (string | null)[], spans: any): Record<number, [number, number]> {
  const out: Record<number, [number, number]> = {}, taken = new Set<number>()
  for (const k of Object.keys(spans || {}).map(Number).sort((a, b) => a - b)) {
    const sp = spans[k]
    if (!Array.isArray(sp) || k < 0 || k >= cols * rows || taken.has(k)) continue
    const x0 = k % cols, y0 = Math.floor(k / cols)
    let w = Math.max(1, Math.min(cols - x0, Math.round(+sp[0]) || 1)), h = Math.max(1, Math.min(rows - y0, Math.round(+sp[1]) || 1))
    const free = (w2: number, h2: number) => { for (let y = y0; y < y0 + h2; y++) for (let x = x0; x < x0 + w2; x++) if (taken.has(y * cols + x)) return false; return true }
    while (!free(w, h) && (w > 1 || h > 1)) { if (w >= h && w > 1) w--; else h-- }
    for (let y = y0; y < y0 + h; y++) for (let x = x0; x < x0 + w; x++) { taken.add(y * cols + x); if (y * cols + x !== k) cells[y * cols + x] = null }
    if (w > 1 || h > 1) out[k] = [w, h]
  }
  return out
}

const KEY = 'meshfu-views'
const clampN = (n: unknown, d: number) => { const v = Math.round(Number(n)); return Number.isFinite(v) ? Math.max(1, Math.min(MAX, v)) : d }
const newId = () => Math.random().toString(36).slice(2, 10)

function clean(v: any): View | null {
  if (!v || typeof v !== 'object') return null
  const cols = clampN(v.cols, 2), rows = clampN(v.rows, 1), n = cols * rows, seen = new Set<string>()
  const cells = Array.from({ length: n }, (_, i) => {
    const c = Array.isArray(v.cells) ? v.cells[i] : null
    if (typeof c !== 'string' || !c || seen.has(c)) return null
    seen.add(c); return c
  })
  const state: Record<string, TileState> = {}
  for (const c of cells) {
    const t = c && v.state && typeof v.state === 'object' ? v.state[c] : null
    if (!t || typeof t !== 'object') continue
    const k: TileState = {}
    if (t.map && Array.isArray(t.map.center) && t.map.center.length === 2 && t.map.center.every(Number.isFinite) && Number.isFinite(t.map.zoom))
      k.map = { center: [+t.map.center[0], +t.map.center[1]], zoom: +t.map.zoom, bearing: +t.map.bearing || 0, pitch: +t.map.pitch || 0, ...(Array.isArray(t.map.bounds) ? { bounds: t.map.bounds.map(Number) } : {}) }
    if (Number.isFinite(t.size)) k.size = Math.max(0.6, Math.min(2, +t.size))
    if (Number.isFinite(t.scroll)) k.scroll = Math.max(0, +t.scroll)
    if (Object.keys(k).length) state[c!] = k
  }
  const spans = fitSpans(cols, rows, cells, v.spans)
  return { id: typeof v.id === 'string' && v.id ? v.id.slice(0, 20) : newId(), name: String(v.name || 'View').slice(0, 30) || 'View', cols, rows, cells, state, spans }
}

function load() {
  let saved: any = null
  try { saved = JSON.parse(localStorage.getItem(KEY) || 'null') } catch {}
  if (saved && Array.isArray(saved.list)) {
    const list = saved.list.map(clean).filter(Boolean) as View[]
    return { list, active: list.some((v) => v.id === saved.active) ? saved.active : list[0]?.id || '', on: !!saved.on && list.length > 0 }
  }
  // before saved views: "Side by side" and its panes become the first view
  let panes: string[] = []
  try { panes = JSON.parse(localStorage.getItem('meshfu-panes') || '[]') } catch {}
  panes = (Array.isArray(panes) ? panes : []).filter((x) => typeof x === 'string').slice(0, 4)
  if (!panes.length) panes = ['map', 'inbox']
  const first = clean({ id: newId(), name: 'Side by side', cols: panes.length, rows: 1, cells: panes })!
  return { list: [first], active: first.id, on: localStorage.getItem('meshfu-side') === '1' }
}

export const views = $state(load())
function save() { try { localStorage.setItem(KEY, JSON.stringify({ list: views.list, active: views.active, on: views.on })) } catch {} }

export const activeView = () => views.list.find((v) => v.id === views.active) || views.list[0] || null
const put = (v: View) => { views.list = views.list.map((x) => (x.id === v.id ? v : x)); save() }
const get = (id: string) => views.list.find((v) => v.id === id)

/** Grid view on or off (on: with the view in use, made first if there is none). */
export function setGrid(on: boolean) {
  if (on && !views.list.length) addView('View 1', 2, 2, ['map', 'inbox'])
  views.on = on && views.list.length > 0
  save()
}
/** Show a view (Grid view goes on). The map's position and zoom it kept is given to the map first, so the map tile
 * opens where it was in this view. */
export function useView(id: string) {
  const v = get(id); if (!v) return
  const m = v.state?.map?.map
  if (m) app.mapView = { ...(app.mapView || {}), ...m, bounds: m.bounds || app.mapView?.bounds || [] } as any
  views.active = id; views.on = true; save()
}

export function addView(name: string, cols: number, rows: number, cells: (string | null)[] = []) {
  const v = clean({ id: newId(), name: name.trim() || 'View ' + (views.list.length + 1), cols, rows, cells })!
  views.list = [...views.list, v]
  if (!views.active) views.active = v.id
  save()
  return v
}
export function removeView(id: string) {
  views.list = views.list.filter((v) => v.id !== id)
  if (views.active === id) views.active = views.list[0]?.id || ''
  if (!views.list.length) views.on = false
  save()
}
export function renameView(id: string, name: string) { const v = get(id); if (v) put({ ...v, name: name.trim().slice(0, 30) || v.name }) }
export function moveView(id: string, by: number) {
  const i = views.list.findIndex((v) => v.id === id), j = i + by
  if (i < 0 || j < 0 || j >= views.list.length) return
  const l = [...views.list]; [l[i], l[j]] = [l[j], l[i]]; views.list = l; save()
}
/** Change a view's size: tiles keep their row and column; those outside the new size are left out. */
export function resizeView(id: string, cols: number, rows: number) {
  const v = get(id); if (!v) return
  const c = clampN(cols, v.cols), r = clampN(rows, v.rows), cells: (string | null)[] = []
  const spans: Record<number, [number, number]> = {}
  for (let y = 0; y < r; y++) for (let x = 0; x < c; x++) {
    const inside = y < v.rows && x < v.cols
    cells.push(inside ? v.cells[y * v.cols + x] : null)
    if (inside && v.spans?.[y * v.cols + x]) spans[y * c + x] = v.spans[y * v.cols + x]
  }
  put({ ...v, cols: c, rows: r, cells, spans: fitSpans(c, r, cells, spans) })
}
/** Put a pane in a tile (null empties it); a pane already elsewhere in the view leaves its old tile. */
export function setCell(id: string, i: number, pane: string | null) {
  const v = get(id); if (!v || i < 0 || i >= v.cells.length || covered(v).has(i)) return
  const cells = v.cells.map((c) => (pane && c === pane ? null : c)); cells[i] = pane
  put({ ...v, cells })
}
export function swapCells(id: string, a: number, b: number) {
  const v = get(id); if (!v || a === b) return
  const cv = covered(v); if (cv.has(a) || cv.has(b)) return
  const cells = [...v.cells]; [cells[a], cells[b]] = [cells[b], cells[a]]
  put({ ...v, cells })
}
/** Bring a pane into the view in use: where it is already, else the first empty tile, else in place of the tile `instead`. */
export function bringIn(pane: string, instead?: string) {
  const v = activeView(); if (!v) return
  if (v.cells.includes(pane)) return
  const cv = covered(v)
  let i = v.cells.findIndex((c, k) => c === null && !cv.has(k))
  if (i < 0) i = instead ? v.cells.indexOf(instead) : -1
  if (i < 0) i = v.cells.length - 1
  setCell(v.id, i, pane)
}

/** Keep part of a tile's state in a view (saved a moment later, so scrolling or panning does not write on every step). */
let soon: ReturnType<typeof setTimeout> | null = null
// Untracked: it reads the view's state to write it back, so an effect that calls it (the map tile's position) must
// not come to depend on that state, or each write would run the effect again without end.
export function keepTile(id: string, pane: string, patch: Partial<TileState>) {
  untrack(() => {
    const v = get(id); if (!v || !v.cells.includes(pane)) return
    v.state = { ...v.state, [pane]: { ...(v.state[pane] || {}), ...patch } }
  })
  if (soon) clearTimeout(soon)
  soon = setTimeout(() => { soon = null; save() }, 800)
}
export const tileState = (id: string, pane: string): TileState => get(id)?.state?.[pane] || {}

/** How many columns and rows the tile at cell i covers (a pane in a cell it newly covers leaves the view). */
export function setSpan(id: string, i: number, w: number, h: number) {
  const v = get(id); if (!v || i < 0 || i >= v.cells.length || covered(v).has(i)) return
  const spans: Record<number, [number, number]> = { [i]: [w, h] }
  for (const [k, sp] of Object.entries(v.spans || {})) if (+k !== i) spans[+k] = sp
  const cells = [...v.cells]
  put({ ...v, cells, spans: fitSpans(v.cols, v.rows, cells, spans) })
}
export const spanOf = (v: View, i: number): [number, number] => v.spans?.[i] || [1, 1]
