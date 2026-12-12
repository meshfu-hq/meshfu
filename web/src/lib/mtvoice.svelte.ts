// Push-to-talk voice on Meshtastic radios, as stock Meshtastic's Audio module does it (the radio plugin turns sound
// into Codec2 packets and back, driver/mfdrv_meshtastic/voice.py). The browser is the microphone while the button is
// held: its sound, brought down to 8 kHz 16-bit mono, goes to the radio in pieces of about a third of a second. What is
// heard arrives as "ptt" events and is kept here, transmission by transmission, to be played.
import { api } from './api'

const MIC = `class Mic extends AudioWorkletProcessor { process(inputs) { const c = inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; } }
registerProcessor("ptt-mic", Mic);`
const RATE = 8000, PIECE = 2560                            // samples at 8 kHz sent at a time (320 ms)
const GAP = 3000                                         // ms of quiet after which the next packet is a new transmission
const KEEP = 12                                          // transmissions kept to be played

export type Heard = { key: string; radio: string; from: string; channel: number; t: number; ms: number; error: string; pcm: Int16Array[]; playing: boolean }
// pressing: the button is down but the radio has not said yes yet (a let-go then ends it as soon as it does)
export const ptt = $state({
  radio: '', channel: 0, held: false, pressing: false, error: '', level: 0, seconds: 0, session: '',
  heard: [] as Heard[],
  autoplay: localStorage.getItem('meshfu-ptt-autoplay') === '1',          // off unless chosen (each browser)
})
export function setAutoplay(on: boolean) { ptt.autoplay = on; localStorage.setItem('meshfu-ptt-autoplay', on ? '1' : '0') }

let ctx: AudioContext | null = null, stream: MediaStream | null = null, node: AudioWorkletNode | null = null
let pending: number[] = [], acc = 0, accN = 0, frac = 0, ratio = 6, loaded = false, letGo = false, chain: Promise<unknown> = Promise.resolve()
const call = (radio: string, method: string, args: object = {}) => api(`/api/radios/${encodeURIComponent(radio)}/call`, 'POST', { method, args })

function b64(pcm: Int16Array) {
  const u = new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength)
  let s = ''
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000))
  return btoa(s)
}
function piece(n: number): Int16Array {
  const out = Int16Array.from(pending.splice(0, n), (v) => Math.max(-32768, Math.min(32767, Math.round(v * 32767))))
  return out
}
// the pieces go out one after another, in order, whatever the network does
function send(method: string, args: object = {}) {
  const radio = ptt.radio, session = ptt.session
  chain = chain.then(() => call(radio, method, { ...args, session })).catch((e) => { ptt.error = e?.message || String(e); release(true) })
  return chain
}

/** Whether a radio may send voice now (its region and channel speed): {ok, why}. */
export async function pttCheck(radio: string): Promise<{ ok: boolean; why: string }> {
  try { return await call(radio, 'ptt_check') } catch (e: any) { return { ok: false, why: e?.message || String(e) } }
}

/** The button pressed: the radio is told, the microphone opens, sound flows until release(). */
export async function press(radio: string, channel: number) {
  if (ptt.held || ptt.pressing) return
  ptt.error = ''; ptt.radio = radio; ptt.channel = channel; ptt.seconds = 0; pending = []; acc = 0; accN = 0; frac = 0
  ptt.pressing = true; letGo = false
  try {
    const begun: any = await call(radio, 'ptt_begin', { channel })
    ptt.session = begun?.session || ''
    ptt.held = true
    if (letGo) { release(); return }                       // let go before the radio said yes: end it now
    ctx = ctx || new AudioContext()
    if (ctx.state === 'suspended') await ctx.resume()
    ratio = ctx.sampleRate / RATE
    if (!loaded) { await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([MIC], { type: 'application/javascript' }))); loaded = true }
    const s = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    if (!ptt.held || letGo) { s.getTracks().forEach((t) => t.stop()); if (ptt.held) release(); return }    // let go while the browser asked
    stream = s
    node = new AudioWorkletNode(ctx, 'ptt-mic')
    ctx.createMediaStreamSource(stream).connect(node)
    node.port.onmessage = (e) => {
      if (!ptt.held) return
      const f = e.data as Float32Array
      let peak = 0
      for (const v of f) {                                 // down to 8 kHz: the average of each stretch (enough for speech),
        peak = Math.max(peak, Math.abs(v)); acc += v; accN++; frac++          // keeping time at rates like 44.1 kHz too
        if (frac >= ratio) { pending.push(acc / accN); acc = 0; accN = 0; frac -= ratio }
      }
      ptt.level = peak
      while (pending.length >= PIECE) { const p = piece(PIECE); ptt.seconds += PIECE / RATE; send('ptt_audio', { pcm: b64(p) }) }
    }
  } catch (e: any) {
    ptt.error = e?.name === 'NotAllowedError' || e?.name === 'NotFoundError' || /getUserMedia|mediaDevices/.test(String(e))
      ? 'No microphone: ' + (e?.message || e) + (location.protocol !== 'https:' && location.hostname !== 'localhost' ? ' (browsers allow it only over https)' : '')
      : e?.message || String(e)
    release(true)
  } finally {
    ptt.pressing = false
  }
}

/** The button let go: what is left goes out, then the radio sends its last packet. */
export function release(failed = false) {
  if (ptt.pressing && !ptt.held) { letGo = true; return }   // the radio has not answered yet: press() ends it when it does
  if (!ptt.held && !failed) return
  const was = ptt.held
  ptt.held = false; ptt.level = 0
  stream?.getTracks().forEach((t) => t.stop()); stream = null
  node?.disconnect(); node = null
  if (was && !failed && pending.length) { const p = piece(pending.length); ptt.seconds += p.length / RATE; send('ptt_audio', { pcm: b64(p) }) }
  pending = []
  if (was && ptt.radio) send('ptt_end')
  letGo = false
}

// ---- what is heard
/** A "ptt" event from a radio: added to its transmission (or a new one), played at once when chosen. */
export function heardVoice(radio: string, d: any) {
  const now = Date.now()
  let h = ptt.heard.find((x) => x.radio === radio && x.from === d.from && x.channel === d.channel && !x.error && now - (x.t + x.ms) < GAP)
  if (!h || d.error) {
    h = { key: radio + d.from + now, radio, from: String(d.from), channel: Number(d.channel) || 0, t: now, ms: 0, error: d.error || '', pcm: [], playing: false }
    ptt.heard = [h, ...ptt.heard].slice(0, KEEP)
    h = ptt.heard[0]
  }
  if (d.pcm) {
    const raw = atob(d.pcm), u = new Uint8Array(raw.length)
    for (let i = 0; i < raw.length; i++) u[i] = raw.charCodeAt(i)
    const pcm = new Int16Array(u.buffer, 0, u.length >> 1)
    h.pcm.push(pcm); h.ms += Math.round((pcm.length / RATE) * 1000); h.t = now - h.ms
    if (ptt.autoplay) playPiece(h, pcm)
  }
}

let playAt = 0, sources: AudioBufferSourceNode[] = []
const ends = new Map<string, number>()                    // when each transmission's last queued piece ends
function playPiece(h: Heard, pcm: Int16Array) {
  ctx = ctx || new AudioContext()
  if (ctx.state === 'suspended') ctx.resume().catch(() => {})
  const buf = ctx.createBuffer(1, pcm.length, RATE), ch = buf.getChannelData(0)
  for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768
  const src = ctx.createBufferSource()
  src.buffer = buf; src.connect(ctx.destination)
  playAt = Math.max(playAt, ctx.currentTime + 0.05)
  src.start(playAt); playAt += buf.duration
  ends.set(h.key, playAt)
  sources.push(src)
  h.playing = true
  src.onended = () => {
    sources = sources.filter((x) => x !== src)
    if (ctx && ctx.currentTime >= (ends.get(h.key) || 0) - 0.02) h.playing = false
  }
}

/** Play a transmission from its start, in place of whatever is playing. */
export function play(h: Heard) {
  for (const s of sources) { try { s.stop() } catch { /* already ended */ } }
  sources = []; ends.clear(); playAt = 0
  for (const x of ptt.heard) x.playing = false
  for (const p of h.pcm) playPiece(h, p)
}
