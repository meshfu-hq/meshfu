// A call's sound: the browser is microphone and speaker. 16-bit mono PCM at 48 kHz goes both ways over
// /api/radios/<id>/voice/audio, which MeshFu passes to the Reticulum radio's Voice plugin (LXST).
const WORKLET = `
class Mic extends AudioWorkletProcessor { process(inputs) { const c = inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; } }
class Speaker extends AudioWorkletProcessor {
  constructor() { super(); this.q = []; this.cur = null; this.pos = 0; this.port.onmessage = (e) => { if (this.q.length < 40) this.q.push(e.data); }; }
  process(_, outputs) { const out = outputs[0][0]; for (let i = 0; i < out.length; i++) {
      if (!this.cur || this.pos >= this.cur.length) { this.cur = this.q.shift() || null; this.pos = 0; }
      out[i] = this.cur ? this.cur[this.pos++] : 0; } return true; } }
registerProcessor("mic", Mic); registerProcessor("speaker", Speaker);`
const FRAME = 960                                        // 20 ms at 48 kHz per message

// ptt: send sound only while held (a call with push to talk); inRoom: a voice room uses the sound, a call ending must not close it
export const voiceAudio = $state({ radio: '', level: 0, muted: false, error: '', open: false, ptt: false, held: false, inRoom: false })
let ctx: AudioContext | null = null, ws: WebSocket | null = null, stream: MediaStream | null = null
let pending: Float32Array[] = [], pendingLen = 0

/** Opens microphone, speaker and the sound's connection for a call on a radio (once). */
export async function startCallAudio(radio: string) {
  if (ctx && voiceAudio.radio === radio) return
  stopCallAudio()
  voiceAudio.radio = radio; voiceAudio.error = ''
  ctx = new AudioContext({ sampleRate: 48000 })
  await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' })))
  const speaker = new AudioWorkletNode(ctx, 'speaker'); speaker.connect(ctx.destination)
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    const mic = new AudioWorkletNode(ctx, 'mic'); ctx.createMediaStreamSource(stream).connect(mic)
    mic.port.onmessage = (e) => {
      const f = e.data as Float32Array
      let peak = 0; for (const v of f) peak = Math.max(peak, Math.abs(v)); voiceAudio.level = peak
      if (voiceAudio.muted || (voiceAudio.ptt && !voiceAudio.held) || !ws || ws.readyState !== 1) return
      pending.push(f); pendingLen += f.length
      if (pendingLen >= FRAME) {
        const pcm = new Int16Array(pendingLen); let o = 0
        for (const b of pending) for (const v of b) pcm[o++] = Math.max(-1, Math.min(1, v)) * 32767
        pending = []; pendingLen = 0; ws.send(pcm.buffer)
      }
    }
  } catch (e: any) {
    voiceAudio.error = 'No microphone: ' + e.message + (location.protocol !== 'https:' ? ' (browsers allow it only over https)' : '')
  }
  ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + `/api/radios/${encodeURIComponent(radio)}/voice/audio`)
  ws.binaryType = 'arraybuffer'
  ws.onmessage = (e) => {
    if (typeof e.data === 'string') return
    const s = new Int16Array(e.data), f = new Float32Array(s.length)
    for (let i = 0; i < s.length; i++) f[i] = s[i] / 32768
    speaker.port.postMessage(f, [f.buffer])
  }
  ws.onclose = () => { ws = null; voiceAudio.open = false }
  ws.onopen = () => { voiceAudio.open = true }
}

export function stopCallAudio() {
  stream?.getTracks().forEach((t) => t.stop())
  ws?.close(); ctx?.close()
  ctx = null; ws = null; stream = null; pending = []; pendingLen = 0
  voiceAudio.level = 0; voiceAudio.open = false; voiceAudio.radio = ''; voiceAudio.held = false
}
