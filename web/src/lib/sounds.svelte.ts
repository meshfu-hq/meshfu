// Notification sounds: a tone for each kind of event, each with its own volume, kept per browser. A tone is one
// of the built-in ones (made on the spot, no files), one of the 50 sounds that come with MeshFu (Android's
// ringtones, notification sounds and alarms, Apache-2.0: see public/sounds/NOTICE.txt), or a short audio file the
// person brought, kept in this browser. MAYDAY and URGENT ignore every mute and are never quieter than 10%.
// "Until acknowledged" (off unless chosen, per event): the sound comes again and again until someone presses
// Acknowledge on the banner.
import { prefs } from './prefs.svelte'

export const EVENTS: [string, string][] = [['channel', 'Channel messages'], ['direct', 'Direct messages'], ['mention', 'Replies and mentions'], ['mecp_routine', 'MECP ROUTINE'], ['mecp_safety', 'MECP SAFETY'],
  ['mecp_urgent', 'MECP URGENT'], ['mecp_mayday', 'MECP MAYDAY'], ['link_lost', 'Radio link lost'], ['battery_low', 'Node battery low'], ['diag_error', 'Diagnostics error'], ['call', 'Incoming call']]
export const TONES: [string, string][] = [['original', 'Original tone'], ['chime', 'Chime'], ['bell', 'Bell'], ['ping', 'Double ping'], ['rising', 'Rising alert'], ['none', 'Silent']]
const cap = (n: string) => n.charAt(0).toUpperCase() + n.slice(1)
const RINGS = ['andromeda', 'aquila', 'atria', 'callisto', 'cygnus', 'dione', 'ganymede', 'luna', 'oberon', 'orion', 'pegasus', 'phobos', 'rigel', 'sedna', 'titania', 'triton', 'umbriel', 'vespa']
const NOTES = ['altair', 'antares', 'arcturus', 'ariel', 'capella', 'carme', 'ceres', 'deneb', 'elara', 'europa', 'iapetus', 'io', 'polaris', 'pollux', 'procyon', 'rhea', 'salacia', 'spica', 'talitha', 'tethys', 'titan', 'vega']
const ALARMS = ['argon', 'carbon', 'helium', 'krypton', 'neon', 'osmium', 'oxygen', 'platinum', 'promethium', 'scandium']
/** The sounds that come with MeshFu, in groups for the chooser: [group title, [[tone id, name]]]. */
export const LIBRARY: [string, [string, string][]][] = [
  ['Notification sounds', NOTES.map((n) => ['lib:note-' + n, cap(n)])],
  ['Ringtones', RINGS.map((n) => ['lib:ring-' + n, cap(n)])],
  ['Alarms', ALARMS.map((n) => ['lib:alarm-' + n, cap(n)])],
]
const LOUD = new Set(['mecp_urgent', 'mecp_mayday'])
const SHAPE: Record<string, [number, number, number, OscillatorType?][]> = {      // [frequency, starts at (s), lasts (s), wave]
  original: [[880, 0, 0.18]], chime: [[1047, 0, 0.35, 'sine'], [1319, 0.12, 0.45, 'sine']], bell: [[660, 0, 0.9, 'triangle'], [1320, 0, 0.5, 'sine']],
  ping: [[1245, 0, 0.1], [1245, 0.18, 0.1]], rising: [[523, 0, 0.14, 'square'], [659, 0.15, 0.14, 'square'], [784, 0.3, 0.14, 'square'], [1047, 0.45, 0.25, 'square']],
}
let ctx: AudioContext | null = null
const urls: Record<string, string> = {}

function db(): Promise<IDBDatabase> {
  return new Promise((ok, no) => { const r = indexedDB.open('meshfu-sounds', 1); r.onupgradeneeded = () => r.result.createObjectStore('files'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error) })
}
async function file(event: string): Promise<Blob | null> {
  try { const d = await db(); return await new Promise((ok) => { const q = d.transaction('files').objectStore('files').get(event); q.onsuccess = () => ok(q.result || null); q.onerror = () => ok(null) }) } catch { return null }
}
/** Keeps an audio file for one event: up to 10 seconds and 2 MiB. Returns why not, or ''. */
export async function importSound(event: string, f: File): Promise<string> {
  if (f.size > 2 * 1024 * 1024) return 'That file is larger than 2 MiB.'
  const url = URL.createObjectURL(f)
  const secs = await new Promise<number>((ok) => { const a = new Audio(url); a.onloadedmetadata = () => ok(a.duration); a.onerror = () => ok(-1) })
  URL.revokeObjectURL(url)
  if (secs < 0) return 'That file is not a sound this browser can play.'
  if (secs > 10.5) return 'That sound is longer than 10 seconds.'
  const d = await db()
  await new Promise((ok, no) => { const tx = d.transaction('files', 'readwrite'); tx.objectStore('files').put(f, event); tx.oncomplete = () => ok(null); tx.onerror = () => no(tx.error) })
  delete urls[event]
  prefs.sounds = { ...prefs.sounds, [event]: { ...(prefs.sounds[event] || { volume: 100 }), tone: 'file', name: f.name.slice(0, 60) } }
  return ''
}
export async function resetSound(event: string) {
  try { const d = await db(); d.transaction('files', 'readwrite').objectStore('files').delete(event) } catch { /* nothing kept */ }
  delete urls[event]
  const next = { ...prefs.sounds }; delete next[event]; prefs.sounds = next
}
export const soundOf = (event: string) => ({ tone: event === 'call' ? 'lib:ring-atria' : event.startsWith('mecp_u') || event === 'mecp_mayday' ? 'rising' : event === 'direct' || event === 'mention' ? 'chime' : 'original', volume: 100, name: '', repeat: false, ...(prefs.sounds[event] || {}) })

// ---- until acknowledged: the events sounding again and again, shown on a banner with an Acknowledge button
export const ringing = $state<{ list: { event: string; title: string; detail: string; t: number }[] }>({ list: [] })
const timers: Record<string, ReturnType<typeof setTimeout>> = {}
let playing: HTMLAudioElement | null = null

/** Stops an event that sounds until acknowledged (all of them with no event). */
export function acknowledge(event?: string) {
  for (const e of event ? [event] : Object.keys(timers)) { clearTimeout(timers[e]); delete timers[e] }
  ringing.list = event ? ringing.list.filter((r) => r.event !== event) : []
  if (!ringing.list.length && playing) { playing.pause(); playing = null }
}

/** Plays the sound of an event. preview: play it even when sounds are switched off (and only once). detail: what
 *  happened, shown on the banner when the event sounds until acknowledged. */
export async function play(event: string, preview = false, detail = '') {
  const s = soundOf(event), loud = LOUD.has(event)
  if (!preview && !loud && !prefs.soundOn) return
  if (s.tone === 'none' && !loud) return
  const seconds = await once(event, s, loud)
  if (preview || !s.repeat) return
  const title = (EVENTS.find((e) => e[0] === event) || [event, event])[1]
  const was = ringing.list.find((r) => r.event === event)
  ringing.list = [{ event, title, detail: detail || was?.detail || '', t: Date.now() }, ...ringing.list.filter((r) => r.event !== event)]
  if (timers[event]) return                                 // already sounding: the banner shows the latest
  const again = (after: number) => { timers[event] = setTimeout(async () => { if (!timers[event]) return; again(await once(event, soundOf(event), loud)) }, Math.max(after, 1) * 1000 + 2000) }
  again(seconds)
}

/** Plays a sound once; returns how long it lasts in seconds (about). */
async function once(event: string, s: ReturnType<typeof soundOf>, loud: boolean): Promise<number> {
  const volume = Math.max(loud ? 0.1 : 0, Math.min(1, (s.volume ?? 100) / 100))
  try {
    if (s.tone === 'file' || String(s.tone).startsWith('lib:')) {
      const url = s.tone === 'file' ? (urls[event] ||= await file(event).then((b) => (b ? URL.createObjectURL(b) : ''))) : '/sounds/' + String(s.tone).slice(4) + '.ogg'
      if (url) {
        const a = new Audio(url); a.volume = volume
        const len = await new Promise<number>((ok) => { a.onloadedmetadata = () => ok(isFinite(a.duration) ? a.duration : 3); a.onerror = () => ok(-1) })
        if (len >= 0) { playing = a; await a.play(); return Math.min(len, 40) }
      }
    }
    ctx ||= new AudioContext()
    const at = ctx.currentTime
    const shape = SHAPE[s.tone] || SHAPE.original
    for (const [hz, start, len, wave] of shape) {
      const o = ctx.createOscillator(), g = ctx.createGain()
      o.type = wave || 'sine'; o.frequency.value = hz
      g.gain.setValueAtTime(0.0001, at + start); g.gain.exponentialRampToValueAtTime(0.25 * volume + 0.0001, at + start + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, at + start + len)
      o.connect(g); g.connect(ctx.destination); o.start(at + start); o.stop(at + start + len + 0.05)
    }
    return Math.max(...shape.map(([, start, len]) => start + len))
  } catch { return 1 /* no sound available */ }
}
