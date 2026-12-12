// What a place on a map overlay offers beyond its name: getting there, and reaching it. Used by the map's popups for
// plugins' overlays, map layers (GeoJSON, KML, GPX) and drawings.
//
// Getting there: the plugins' "on a map point" actions (Plan and print's "Route to here"), and the phone's own map app
// through a geo: link, which works with no internet in apps such as Organic Maps and OsmAnd.
// Reaching it: a phone number, an email address, a website and the address, found under the names data commonly uses
// (OpenStreetMap's phone, contact:phone, email, website, addr:*; datasets' PHONE, TELEPHONE, ADDRESS, CITY, ZIP...).
// Data without them (the USGS structures carry no phone numbers) simply shows fewer links.

type Props = Record<string, unknown>
export type Contact = { phones: string[]; emails: string[]; sites: string[]; address: string }

const pick = (p: Props, names: string[]) => {
  const out: string[] = []
  for (const [k, v] of Object.entries(p || {})) {
    if (v == null || typeof v === 'object') continue
    if (names.includes(k.toLowerCase())) for (const part of String(v).split(/[;|]/)) if (part.trim()) out.push(part.trim())
  }
  return [...new Set(out)]
}

/** A feature's own name, under the names data commonly uses. */
export function placeName(p: Props): string {
  for (const k of ['title', 'name', 'NAME', 'Name', 'label', 'LABEL']) if (p?.[k] != null && String(p[k]).trim()) return String(p[k]).trim()
  return ''
}

export function placeContact(p: Props): Contact {
  const phones = pick(p, ['phone', 'telephone', 'tel', 'contact:phone', 'phone_number', 'phonenumber', 'contact:mobile', 'mobile'])
    .filter((x) => /\d{3}/.test(x) && x.replace(/[^\d+]/g, '').length >= 6)
  const emails = pick(p, ['email', 'e-mail', 'contact:email', 'mail']).filter((x) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(x))
  const sites = pick(p, ['website', 'url', 'contact:website', 'web', 'homepage']).filter((x) => /^https?:\/\//i.test(x))
  let address = pick(p, ['address', 'addr:full', 'full_address'])[0] || ''
  const osm = [pick(p, ['addr:housenumber'])[0], pick(p, ['addr:street'])[0]].filter(Boolean).join(' ')
  const town = [pick(p, ['city', 'addr:city', 'town'])[0], pick(p, ['state', 'addr:state'])[0], pick(p, ['zip', 'zipcode', 'postcode', 'addr:postcode'])[0]].filter(Boolean).join(' ')
  if (!address && osm) address = osm
  if (address && town && !address.includes(town.split(' ')[0])) address += ', ' + town
  return { phones, emails, sites, address }
}

const touch = () => typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches

/**
 * Adds to a popup the ways to get to a place and to reach it. `actions` are the map-point actions plugins offer
 * ({label, run}); `say` reports a copied address.
 */
export function addPlaceActions(el: HTMLElement, at: { lat: number; lon: number }, name: string, props: Props,
  actions: { label: string; run: (at: { lat: number; lon: number; name: string }) => void }[], say: (t: string) => void) {
  const c = placeContact(props)
  const row = document.createElement('div')
  row.className = 'pop-actions'
  const button = (text: string, fn: () => void) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = text; b.onclick = fn; row.append(b) }
  const link = (text: string, href: string, outside = false) => {
    const a = document.createElement('a'); a.className = 'pop-link'; a.textContent = text; a.href = href
    if (outside) { a.target = '_blank'; a.rel = 'noopener noreferrer' }
    row.append(a)
  }
  for (const a of actions) button(a.label, () => { try { a.run({ lat: at.lat, lon: at.lon, name }) } catch (e) { console.warn('map action', e) } })
  // the phone's own map app: geo: works offline in apps that have the area's maps
  if (touch()) link('Open in map app', `geo:${at.lat.toFixed(6)},${at.lon.toFixed(6)}?q=${at.lat.toFixed(6)},${at.lon.toFixed(6)}(${encodeURIComponent(name || 'Place')})`)
  for (const p of c.phones) link('📞 ' + p, 'tel:' + p.replace(/[^\d+]/g, ''))
  for (const m of c.emails) link('✉ ' + m, 'mailto:' + m)
  for (const s of c.sites) link('🌐 ' + s.replace(/^https?:\/\//i, '').replace(/\/$/, '').slice(0, 40), s, true)
  if (c.address) {
    const a = document.createElement('div'); a.className = 'small pop-addr'; a.textContent = c.address
    el.append(a)
    button('Copy address', () => { navigator.clipboard?.writeText(c.address).then(() => say('Address copied.'), () => say(c.address)) })
  }
  if (row.childElementCount) el.append(row)
}
