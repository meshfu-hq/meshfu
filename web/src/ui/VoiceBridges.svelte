<script lang="ts">
  // Voice bridges (services/voice_bridges.py): push-to-talk on a Meshtastic channel, a Reticulum voice room and an
  // analog radio joined, as text bridges join channels. Everyone signed in sees them; administrators change them.
  import { app, attempt, radioLabel, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  const admin = $derived(app.me.role === 'admin')
  // what a radio can be in a voice bridge, as the server decides it (kind_of)
  function kindOf(r: any): string | null {
    const ex = new Set<string>(r.about?.extras || []), caps = new Set<string>(r.about?.capabilities || [])
    if (caps.has('receive_only')) return null
    if (ex.has('ptt_begin') && ex.has('ptt_audio') && ex.has('ptt_end')) return caps.has('licensed') ? 'analog' : 'ptt'
    if (ex.has('rooms_talk') && ex.has('loom_endpoint') && ex.has('rooms_status')) return 'room'
    return 'text'
  }
  const ICON: Record<string, string> = { ptt: '🎙️', room: '🕸️', analog: '📻', text: '💬' }
  const KIND: Record<string, string> = { ptt: 'push-to-talk', room: 'voice room', analog: 'analog radio', text: 'text only' }
  // every end that could be chosen: a private channel (push-to-talk or text), a radio's voice room, an analog radio
  const choices = $derived(app.radios.flatMap((r: any) => {
    const k = kindOf(r)
    if (!k) return []
    if (k === 'room') return [{ key: r.id + '|', radio: r.id, channel: null, kind: k, name: 'Its Loom voice room' }]
    if (k === 'analog') return [{ key: r.id + '|0', radio: r.id, channel: 0, kind: k, name: r.channels?.[0]?.name || 'Analog' }]
    return (r.channels || []).filter((c: any) => c.private).map((c: any) => ({ key: r.id + '|' + c.index, radio: r.id, channel: c.index, kind: k, name: c.name || c.title }))
  }))
  let a = $state(''), b = $state(''), oneWay = $state(false), maxS = $state(30), perMin = $state(40), speak = $state(false)
  const pick = (k: string) => choices.find((c) => c.key === k)
  const anyAnalog = $derived(pick(a)?.kind === 'analog' || pick(b)?.kind === 'analog')

  async function add(e: Event) {
    e.preventDefault()
    const end = (k: string, send = true) => { const c = pick(k)!; return { radio: c.radio, channel: c.channel, send } }
    // an end's `send` says MeshFu may transmit into it: one way, first to second, means nothing is sent into the first
    if (await attempt(() => api('/api/voice-bridges', 'POST', { a: end(a, !oneWay), b: end(b), max_s: maxS, per_minute_s: perMin, speak: speak && anyAnalog }))) { a = ''; b = ''; speak = false }
  }
  const patch = (id: number, body: object) => attempt(() => api('/api/voice-bridges/' + id, 'PATCH', body))
  const endName = (e: any) => radioLabel(e.radio) + ' ' + (e.name || '')
  const s = sorter<any>('links-voice-bridges', {
    added: { label: 'Added', get: (br) => br.id, kind: 'time' },
    a: { label: 'First end', get: (br) => endName(br.ends[0]) },
    b: { label: 'Second end', get: (br) => endName(br.ends[1]) },
    both: { label: 'Both ways', get: (br) => !!(br.ends[0].send && br.ends[1].send), kind: 'flag' },
    enabled: { label: 'Enabled', get: (br) => !!br.enabled, kind: 'flag' },
    talking: { label: 'Talking now', get: (br) => !!br.talking, kind: 'flag' },
    problem: { label: 'Problems', get: (br) => br.ends.some((e: any) => e.problem), kind: 'flag' },
    carried: { label: 'Transmissions carried', get: (br) => br.carried, kind: 'number' },
    seconds: { label: 'Seconds carried', get: (br) => br.seconds, kind: 'number' },
    dropped: { label: 'Dropped', get: (br) => br.dropped, kind: 'number' },
    note: { label: 'Note', get: (br) => br.note },
  }, 'added', 'asc')
</script>

<div class="row"><h2 class="grow" style="margin:0">Voice bridges</h2>{#if app.voiceBridges.length > 1}<SortPick {s} />{/if}</div>
<p class="small soft">A voice bridge carries what is said at one end to the other, one person at a time: push-to-talk on a private Meshtastic channel, a Reticulum voice room locked with a password, or an analog radio on this server's sound card. Text messages on a channel can be spoken on an analog radio. Speech is never turned into text.</p>
{#each s.sort(app.voiceBridges) as br (br.id)}
  <div class="card">
    <div class="row wrap">
      <strong class="ends">
        {#each br.ends as e, i}{#if i}<span class="dir">{br.ends[0].send && br.ends[1].send ? '⇄' : br.ends[1].send ? '→' : '←'}</span>{/if}<span class="end"><span class="chip" style="background:{radioColor(e.radio)}">{radioLabel(e.radio)}</span> <span title={KIND[e.kind]}>{ICON[e.kind]}</span> {e.name}</span>{/each}
      </strong>
      {#if admin}
        <button onclick={() => patch(br.id, { enabled: !br.enabled })}>{br.enabled ? 'Disable' : 'Enable'}</button>
        <button class="danger" onclick={() => confirm('Remove this voice bridge?') && attempt(() => api('/api/voice-bridges/' + br.id, 'DELETE'))}>Remove</button>
      {/if}
    </div>
    {#each br.ends as e}{#if e.problem}<div class="bad small">{radioLabel(e.radio)}: {e.problem}</div>{/if}{/each}
    {#if br.talking}<div class="small"><span>🔴 Carrying voice now</span></div>{/if}
    <div class="small soft">{br.enabled ? 'Enabled' : 'Disabled'} · <span>{`at most ${br.max_s} s a transmission, ${br.per_minute_s} s a minute each way`}</span> · <span>{`carried ${br.carried} (${br.seconds} s), dropped ${br.dropped}`}</span>{br.note ? ' · ' + br.note : ''}</div>
    {#if admin && br.ends.some((e: any) => e.kind === 'analog')}
      <label class="row small" style="margin:0.3em 0 0;color:var(--ink)"><input type="checkbox" checked={br.speak} onchange={(e) => patch(br.id, { speak: e.currentTarget.checked })} style="width:auto" /> Speak text messages on the analog radio</label>
    {/if}
  </div>
{:else}<p class="soft">No voice bridges.</p>{/each}
{#if admin}
  <form class="card" onsubmit={add}>
    <h3>Add voice bridge</h3>
    {#if choices.length < 2}
      <p class="soft small">A voice bridge needs two ends: a private channel on a Meshtastic radio, a Reticulum radio in a voice room, or an analog radio. {choices.length} found.</p>
    {:else}
      <div class="row wrap">
        <select bind:value={a} required aria-label="First end"><option value="">First end…</option>{#each choices as c}<option value={c.key}>{ICON[c.kind]} {radioLabel(c.radio)}: {c.name}</option>{/each}</select>
        <select bind:value={b} required aria-label="Second end"><option value="">Second end…</option>{#each choices.filter((c) => c.key !== a) as c}<option value={c.key}>{ICON[c.kind]} {radioLabel(c.radio)}: {c.name}</option>{/each}</select>
      </div>
      <div class="row wrap" style="margin-top:0.6em">
        <label class="row" style="margin:0">Longest transmission (s) <input type="number" min="5" max="120" bind:value={maxS} style="width:5em" /></label>
        <label class="row" style="margin:0">Seconds a minute <input type="number" min="10" max="60" bind:value={perMin} style="width:5em" /></label>
        <label class="row" style="margin:0"><input type="checkbox" bind:checked={oneWay} style="width:auto" /> One way only (first to second)</label>
        {#if anyAnalog}<label class="row" style="margin:0"><input type="checkbox" bind:checked={speak} style="width:auto" /> Speak text messages on the analog radio</label>{/if}
      </div>
      {#if anyAnalog}<p class="small soft">An analog radio transmits under your license: it needs station identification enabled, with your call sign, and its own settings must say it is yours to use. MeshFu sends the identification itself, in Morse code or spoken.</p>{/if}
      <p class="small soft">A new voice bridge starts disabled.</p>
      <div class="row"><span class="grow"></span><button class="primary">Add</button></div>
    {/if}
  </form>
{/if}

<style>
  .wrap { flex-wrap: wrap; }
  .ends { flex: 1 1 16em; display: flex; flex-wrap: wrap; align-items: center; gap: 0.2em 0.4em; }
  .end { white-space: nowrap; }
  .dir { color: var(--soft); }
  select { min-width: 0; max-width: 100%; }
</style>
