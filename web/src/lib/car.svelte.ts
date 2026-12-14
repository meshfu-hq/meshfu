// Back to the car: a place marked on this device (the car, the tent), the trail walked since, and the way back to it
// with the phone's own position and compass. Everything stays on this device and works with no internet.
// The optional sunset warning compares the time to sunset (lib/sun.ts) with the time to walk back at a slow pace.
import { say } from './state.svelte'
import { t } from './i18n.svelte'
import { bearing, distance, nextSunset } from './sun'

const KEY = 'meshfu-car'
const PACE = 3000 / 3600                 // metres a second: a slow walk, since the way back is rarely a straight line
const STEP = 10                          // metres between two points of the trail
const MAX_TRAIL = 5000

type Fix = { lat: number; lon: number; acc?: number; t: number }
type Saved = { mark: null | { lat: number; lon: number; name: string; t: number }; trail: [number, number, number][]; sunset: boolean; warned: number }

function load(): Saved {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || '{}')
    return { mark: v.mark || null, trail: Array.isArray(v.trail) ? v.trail : [], sunset: !!v.sunset, warned: v.warned || 0 }
  } catch { return { mark: null, trail: [], sunset: false, warned: 0 } }
}

export const car = $state({ ...load(), here: null as Fix | null, heading: null as number | null, watching: false, error: '', compass: '' as '' | 'yes' | 'no' | 'ask' })
const keep = () => localStorage.setItem(KEY, JSON.stringify({ mark: car.mark, trail: car.trail, sunset: car.sunset, warned: car.warned }))

let watch: number | null = null
let near = false

function heard(p: GeolocationPosition) {
  const fix = { lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy, t: p.timestamp }
  car.here = fix; car.error = ''
  if (car.mark) {
    const last = car.trail[car.trail.length - 1]
    if ((!last || distance({ lat: last[0], lon: last[1] }, fix) >= STEP) && (fix.acc ?? 0) < 60) {
      car.trail.push([+fix.lat.toFixed(6), +fix.lon.toFixed(6), Math.round(fix.t / 1000)])
      if (car.trail.length > MAX_TRAIL) car.trail.splice(0, car.trail.length - MAX_TRAIL)
      keep()
    }
    const d = distance(fix, car.mark)
    if (d < 25 && !near) { near = true; try { navigator.vibrate?.([200, 100, 200]) } catch {} }
    if (d > 50) near = false
    sunsetCheck(fix, d)
  }
}

/** The walk back and the sunset: one warning a day, when walking back would end less than half an hour before dark. */
function sunsetCheck(fix: Fix, d: number) {
  if (!car.sunset || !car.mark) return
  const set = nextSunset(fix.lat, fix.lon)
  if (!set) return
  const toSet = (set.getTime() - Date.now()) / 1000, walk = d / PACE
  if (toSet > 0 && toSet < walk + 1800 && Date.now() - car.warned > 12 * 3600 * 1000) {
    car.warned = Date.now(); keep()
    say(t('Sunset in {0}. Walking back to "{1}" takes about {2} at a slow pace.', { 0: spell(toSet), 1: car.mark.name, 2: spell(walk) }))
    try { navigator.vibrate?.([300, 150, 300, 150, 300]) } catch {}
  }
}

export function spell(s: number) {
  const m = Math.round(s / 60)
  if (m < 60) return m <= 1 ? t('a minute') : t('{0} minutes', { 0: m })
  const h = Math.floor(m / 60), r = m % 60
  return (h === 1 ? t('an hour') : t('{0} hours', { 0: h })) + (r >= 10 ? ' ' + t('{0} minutes', { 0: r }) : '')
}

export function startWatch() {
  if (watch !== null) return
  if (!('geolocation' in navigator)) { car.error = 'This browser cannot tell where you are.'; return }
  car.watching = true
  watch = navigator.geolocation.watchPosition(heard, (e) => {
    car.error = e.code === 1 ? 'This browser was not allowed to tell where you are. Allow location for this page in the browser settings.' : 'Your position is not known yet.'
  }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 })
}

export function stopWatch() {
  if (watch !== null) navigator.geolocation.clearWatch(watch)
  watch = null; car.watching = false
}

/** Mark where the phone is now as the car (or the tent, or anything named). The old trail is cleared. */
export function markHere(name: string) {
  const at = car.here
  if (!at) { say('Your position is not known yet.'); return false }
  car.mark = { lat: at.lat, lon: at.lon, name: name.trim() || 'car', t: Date.now() }
  car.trail = [[+at.lat.toFixed(6), +at.lon.toFixed(6), Math.round(Date.now() / 1000)]]
  car.warned = 0; keep()
  return true
}

export function markAt(lat: number, lon: number, name: string) {
  car.mark = { lat, lon, name: name.trim() || 'car', t: Date.now() }
  car.trail = []; car.warned = 0; keep()
}

export function forget() { car.mark = null; car.trail = []; keep() }
export function setSunset(on: boolean) { car.sunset = on; car.warned = 0; keep() }

export const way = () => (car.mark && car.here ? { d: distance(car.here, car.mark), b: bearing(car.here, car.mark) } : null)

// ---- the compass: the direction the top of the phone points, where the browser can tell
function oriented(e: any) {
  let h: number | null = null
  if (typeof e.webkitCompassHeading === 'number') h = e.webkitCompassHeading                    // Safari: degrees from north
  else if (e.absolute && typeof e.alpha === 'number') h = (360 - e.alpha) % 360                 // others: alpha turns the other way
  if (h === null) return
  const turn = (screen.orientation?.angle as number) || 0
  car.heading = (h + turn + 360) % 360; car.compass = 'yes'
}

export async function startCompass() {
  const D: any = (window as any).DeviceOrientationEvent
  if (!D) { car.compass = 'no'; return }
  if (typeof D.requestPermission === 'function') {                                              // Safari asks first, after a press
    try { if ((await D.requestPermission()) !== 'granted') { car.compass = 'no'; return } } catch { car.compass = 'ask'; return }
  }
  window.addEventListener('deviceorientationabsolute', oriented as any)
  window.addEventListener('deviceorientation', oriented as any)
  setTimeout(() => { if (car.heading === null) car.compass = 'no' }, 3000)
}

export function stopCompass() {
  window.removeEventListener('deviceorientationabsolute', oriented as any)
  window.removeEventListener('deviceorientation', oriented as any)
}
