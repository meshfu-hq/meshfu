<script lang="ts">
  // A call on a Reticulum radio (Loom's Voice plugin): who, its state, answer, hang up, mute. Shown while a call is on.
  // An incoming call rings with the "Incoming call" sound until it is answered or ends.
  import { onDestroy } from 'svelte'
  import { app, attempt, nodeName, radioLabel, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { play } from '../lib/sounds.svelte'
  import { voiceAudio, startCallAudio, stopCallAudio } from '../lib/voice.svelte'

  const c = $derived(app.call)
  const can = $derived(app.me?.role !== 'viewer')
  const WORDS: Record<string, string> = { ringing: 'Incoming call', calling: 'Calling…', 'in call': 'In a call', voicemail: 'Voicemail is taking a message' }
  const call = (method: string, args: object = {}) => attempt(async () => (await api(`/api/radios/${c!.radio}/call`, 'POST', { method, args })).result)

  let ringer: ReturnType<typeof setInterval> | null = null
  $effect(() => {
    const ringing = c?.status === 'ringing'
    if (ringing && !ringer) { play('call', false, c?.name || ''); ringer = setInterval(() => play('call', false, c?.name || ''), 4000) }
    if (!ringing && ringer) { clearInterval(ringer); ringer = null }
    if (c && c.status === 'in call' && voiceAudio.radio !== c.radio) startCallAudio(c.radio)
    if ((!c || c.status === 'idle') && voiceAudio.radio && !voiceAudio.inRoom) stopCallAudio()
  })
  onDestroy(() => { if (ringer) clearInterval(ringer); stopCallAudio() })

  async function answer() { await startCallAudio(c!.radio); const r = await call('voice_answer'); if (r) app.call = { ...r, radio: c!.radio } }
  async function hangup() { const r = await call('voice_hangup'); app.call = r ? { ...r, radio: c!.radio } : null; stopCallAudio() }
  async function mute(on: boolean) { voiceAudio.muted = on; await call('voice_mute', { muted: on }) }
  $effect(() => { if (c?.status === 'idle' && c.text) { say(c.text); app.call = null } })
</script>

{#if c && c.status !== 'idle'}
  <div class="callbar" role="region" aria-label="Call">
    <span class="chip">{radioLabel(c.radio)}</span>
    <span class="grow"><b class:ringing={c.status === 'ringing'}>{WORDS[c.status] || c.status}</b>
      {c.peer ? ' · ' + (c.name || nodeName(c.radio, c.peer)) : ''}{c.profile ? ' · ' + c.profile : ''}</span>
    {#if c.status === 'in call'}
      <label class="mute"><input type="checkbox" checked={voiceAudio.muted} onchange={(e) => mute(e.currentTarget.checked)} /> mute</label>
      <label class="mute"><input type="checkbox" bind:checked={voiceAudio.ptt} /> push to talk</label>
      {#if voiceAudio.ptt}<button class="ptt" class:on={voiceAudio.held} onpointerdown={(e) => { e.preventDefault(); voiceAudio.held = true }} onpointerup={() => (voiceAudio.held = false)} onpointerleave={() => (voiceAudio.held = false)}>Hold to talk</button>{/if}
      <meter min="0" max="1" value={voiceAudio.level} title="Your microphone"></meter>
    {/if}
    {#if can && c.status === 'ringing'}<button class="go" onclick={answer}>Answer</button>{/if}
    {#if can}<button class="stop" onclick={hangup}>{c.status === 'ringing' ? 'Decline' : 'Hang up'}</button>{/if}
    {#if voiceAudio.error}<span class="err small">{voiceAudio.error}</span>{/if}
  </div>
{/if}

<style>
  .callbar { position: fixed; bottom: 0.8em; right: 0.8em; z-index: 55; display: flex; gap: 0.6em; align-items: center; flex-wrap: wrap; max-width: min(40em, 94vw);
    background: var(--card, #fff); color: var(--ink); border: 2px solid #1e8449; border-radius: 10px; padding: 0.5em 0.8em; box-shadow: 0 4px 18px rgba(0,0,0,.25); }
  .grow { flex: 1; } .ringing { animation: pulse 1s infinite; } @keyframes pulse { 50% { opacity: .4 } }
  .go { background: #1e8449; color: #fff; border-color: #1e8449; } .stop { background: #c0392b; color: #fff; border-color: #c0392b; }
  .ptt { border-radius: 20px; padding: 0.4em 1.2em; user-select: none; touch-action: none; } .ptt.on { background: #c0392b; color: #fff; border-color: #c0392b; }
  .mute { display: flex; gap: 0.2em; align-items: center; } .mute input { width: auto; } meter { width: 5em; } .err { color: #c0392b; } .small { font-size: 0.85em; }
</style>
