// Sunrise, sunset and the sun's height, worked out on the device with no internet, by NOAA's "General Solar Position
// Calculations" (NOAA Global Monitoring Laboratory): the fractional year, the equation of time and the sun's
// declination as Fourier series, and a zenith of 90.833° for sunrise and sunset (refraction and the sun's disc).
// Good to about a minute away from the poles.
const RAD = Math.PI / 180

function parts(date: Date) {
  const start = Date.UTC(date.getUTCFullYear(), 0, 1)
  const doy = Math.floor((date.getTime() - start) / 86400000) + 1
  const leap = new Date(Date.UTC(date.getUTCFullYear(), 1, 29)).getUTCMonth() === 1
  const hour = date.getUTCHours() + date.getUTCMinutes() / 60 + date.getUTCSeconds() / 3600
  const g = (2 * Math.PI / (leap ? 366 : 365)) * (doy - 1 + (hour - 12) / 24)
  const eqtime = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g))
  const decl = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g) - 0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g)
  return { eqtime, decl }
}

/** The sun's height above the horizon in degrees at a place and time (negative: below it). */
export function sunHeight(lat: number, lon: number, date = new Date()): number {
  const { eqtime, decl } = parts(date)
  const tst = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60 + eqtime + 4 * lon
  const ha = (tst / 4 - 180) * RAD
  const cz = Math.sin(lat * RAD) * Math.sin(decl) + Math.cos(lat * RAD) * Math.cos(decl) * Math.cos(ha)
  return 90 - Math.acos(Math.max(-1, Math.min(1, cz))) / RAD
}

/** Sunrise and sunset (as Dates) for the UTC day containing `date`; null for each on a day with no sunrise or sunset. */
export function sunTimes(lat: number, lon: number, date = new Date()): { rise: Date | null; set: Date | null; polar: 'day' | 'night' | '' } {
  const noon = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate(), 12))
  const { eqtime, decl } = parts(noon)
  const c = Math.cos(90.833 * RAD) / (Math.cos(lat * RAD) * Math.cos(decl)) - Math.tan(lat * RAD) * Math.tan(decl)
  if (c > 1) return { rise: null, set: null, polar: 'night' }
  if (c < -1) return { rise: null, set: null, polar: 'day' }
  const ha = Math.acos(c) / RAD
  const day = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate())
  return { rise: new Date(day + (720 - 4 * (lon + ha) - eqtime) * 60000), set: new Date(day + (720 - 4 * (lon - ha) - eqtime) * 60000), polar: '' }
}

/** The next sunset after `date` at a place (looking a few days ahead), or null near the poles. */
export function nextSunset(lat: number, lon: number, date = new Date()): Date | null {
  for (let d = -1; d < 3; d++) {
    const s = sunTimes(lat, lon, new Date(date.getTime() + d * 86400000)).set
    if (s && s.getTime() > date.getTime()) return s
  }
  return null
}

/** Metres between two places (haversine, on a sphere of 6,371 km). */
export function distance(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const dLat = (b.lat - a.lat) * RAD, dLon = (b.lon - a.lon) * RAD
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * RAD) * Math.cos(b.lat * RAD) * Math.sin(dLon / 2) ** 2
  return 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(h)))
}

/** The compass bearing in degrees from a towards b (the initial great-circle bearing). */
export function bearing(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const y = Math.sin((b.lon - a.lon) * RAD) * Math.cos(b.lat * RAD)
  const x = Math.cos(a.lat * RAD) * Math.sin(b.lat * RAD) - Math.sin(a.lat * RAD) * Math.cos(b.lat * RAD) * Math.cos((b.lon - a.lon) * RAD)
  return (Math.atan2(y, x) / RAD + 360) % 360
}
