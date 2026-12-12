<script lang="ts">
  // Connections: bridges between private channels on different radios, and TAK
  import { app, attempt, radioLabel, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import VoiceBridges from './VoiceBridges.svelte'

  const admin = $derived(app.me.role === 'admin')
  const privates = $derived(app.radios.flatMap((r) => r.channels.filter((c) => c.private).map((c) => ({ key: r.id + '|' + c.index, radio: r.id, index: c.index, name: c.name || c.title }))))
  let a = $state(''), b = $state(''), perMinute = $state(6), oneWay = $state(false)

  async function addBridge(e: Event) {
    e.preventDefault()
    const end = (k: string, send = true) => { const [radio, index] = k.split('|'); return { radio, index: Number(index), send } }
    if (await attempt(() => api('/api/bridges', 'POST', { a: end(a), b: end(b, !oneWay), per_minute: perMinute }))) { a = ''; b = '' }
  }
  const patch = (id: number, body: object) => attempt(() => api('/api/bridges/' + id, 'PATCH', body))
  // bridges sort by any of what they show; first in the order they were added
  const endName = (e: any) => radioLabel(e.radio) + ' ' + (e.name || 'Slot ' + e.index)
  const bridgeSort = sorter<any>('links-bridges', {
    added: { label: 'Added', get: (br) => br.id, kind: 'time' },
    a: { label: 'First channel', get: (br) => endName(br.ends[0]) },
    b: { label: 'Second channel', get: (br) => endName(br.ends[1]) },
    both: { label: 'Both ways', get: (br) => !!(br.ends[0].send && br.ends[1].send), kind: 'flag' },
    enabled: { label: 'Enabled', get: (br) => !!br.enabled, kind: 'flag' },
    problem: { label: 'Problems', get: (br) => br.ends.some((e: any) => e.problem), kind: 'flag' },
    rate: { label: 'Messages per minute', get: (br) => br.per_minute, kind: 'number' },
    carried: { label: 'Relayed', get: (br) => br.carried, kind: 'number' },
    dropped: { label: 'Dropped', get: (br) => br.dropped, kind: 'number' },
    note: { label: 'Note', get: (br) => br.note },
  }, 'added', 'asc')
  let takPort = $state<number | null>(null), relayHost = $state<string | null>(null), relayPort = $state<number | null>(null), callsign = $state<string | null>(null)
  const tak = $derived(app.tak)
  let device = $state('')
  // "1 TAK client connected: Alpha" or "3 TAK clients connected: …", each a whole sentence for translation
  function clientsLine(list: any[]): string {
    const names = list.map((c: any) => c.callsign || c.peer).join(', ')
    return list.length === 1 ? `1 TAK client connected: ${names}` : list.length ? `${list.length} TAK clients connected: ${names}` : '0 TAK clients connected'
  }
  const takPut = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', body)); if (v) app.tak = v }
</script>

<div class="page">
  <div class="row"><h2 class="grow" style="margin:0">Bridges</h2>{#if app.bridges.length > 1}<SortPick s={bridgeSort} />{/if}</div>
  <p class="small soft">A bridge relays messages from a private channel on one radio to a private channel on another. Open channels are never bridged. A relayed message reads “»MT Alice: message text”.</p>
  {#each bridgeSort.sort(app.bridges) as br (br.id)}
    <div class="card">
      <div class="row">
        <strong class="grow">
          {#each br.ends as e, i}{#if i} {br.ends[0].send && br.ends[1].send ? '⇄' : br.ends[1].send ? '→' : '←'} {/if}<span class="chip" style="background:{radioColor(e.radio)}">{radioLabel(e.radio)}</span> {e.name || 'Slot ' + e.index}{/each}
        </strong>
        {#if admin}
          <button onclick={() => patch(br.id, { enabled: !br.enabled })}>{br.enabled ? 'Disable' : 'Enable'}</button>
          <button class="danger" onclick={() => confirm('Remove this bridge?') && attempt(() => api('/api/bridges/' + br.id, 'DELETE'))}>Remove</button>
        {/if}
      </div>
      {#each br.ends as e}{#if e.problem}<div class="bad small">{radioLabel(e.radio)}: {e.problem}</div>{/if}{/each}
      <div class="small soft">{br.enabled ? 'Enabled' : 'Disabled'} · max {br.per_minute} per minute each way · relayed {br.carried}, dropped {br.dropped}{br.note ? ' · ' + br.note : ''}</div>
    </div>
  {:else}<p class="soft">No bridges.</p>{/each}
  {#if admin}
    <form class="card" onsubmit={addBridge}>
      <h3>Add bridge</h3>
      {#if privates.length < 2}
        <p class="soft small">A bridge requires two private channels, usually on two radios. {privates.length} found on the connected radios.</p>
      {:else}
        <div class="row">
          <select bind:value={a} required aria-label="First channel"><option value="">First channel…</option>{#each privates as c}<option value={c.key}>{radioLabel(c.radio)}: {c.name}</option>{/each}</select>
          <select bind:value={b} required aria-label="Second channel"><option value="">Second channel…</option>{#each privates.filter((c) => c.key !== a) as c}<option value={c.key}>{radioLabel(c.radio)}: {c.name}</option>{/each}</select>
        </div>
        <div class="row" style="margin-top:0.6em">
          <label class="row" style="margin:0">Messages per minute <input type="number" min="1" max="30" bind:value={perMinute} style="width:5em" /></label>
          <label class="row" style="margin:0"><input type="checkbox" bind:checked={oneWay} style="width:auto" /> One-way only (first to second)</label>
          <span class="grow"></span><button class="primary">Add</button>
        </div>
      {/if}
    </form>
  {/if}

  <VoiceBridges />

  <h2>TAK</h2>
  <p class="small soft">Shows mesh nodes as markers in ATAK, WinTAK and iTAK, and TAK users on the map here. Nothing is sent until a radio is selected below. With TLS enabled, only devices with a certificate issued here can connect; without it, the connection is plain TCP, for trusted networks only.</p>
  {#if tak}
    <div class="card">
      {#if admin}
        <div class="row" style="flex-wrap:wrap">
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.serve.on} onchange={(e) => takPut({ serve: { on: e.currentTarget.checked, port: takPort ?? tak.serve.port } })} style="width:auto" /> Allow TAK clients to connect to this server on port</label>
          <input type="number" value={takPort ?? tak.serve.port} oninput={(e) => (takPort = Number(e.currentTarget.value))} style="width:6em" aria-label="Port for TAK clients" />
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.serve.tls} onchange={(e) => takPut({ serve: { tls: e.currentTarget.checked } })} style="width:auto" /> TLS with certificates</label>
        </div>
        {#if tak.serve.tls}
          <div class="row small" style="margin-top:0.4em">Connection package for a TAK device: <input bind:value={device} placeholder="Device name" style="width:12em" maxlength="40" aria-label="TAK device name" />
            <a class:off={!device.trim()} href={'/api/tak/package?name=' + encodeURIComponent(device.trim())} download>Download</a><span class="soft">Import it in the TAK app. It contains that device's own certificate.</span></div>
        {/if}
        <div class="row" style="flex-wrap:wrap; margin-top:0.5em">
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.relay.on} onchange={(e) => takPut({ relay: { on: e.currentTarget.checked, host: relayHost ?? tak.relay.host, port: relayPort ?? tak.relay.port } })} style="width:auto" /> Also forward to a TAK server at</label>
          <input value={relayHost ?? tak.relay.host} oninput={(e) => (relayHost = e.currentTarget.value)} placeholder="Host" style="width:12em" aria-label="TAK server host" />
          <input type="number" value={relayPort ?? tak.relay.port} oninput={(e) => (relayPort = Number(e.currentTarget.value))} style="width:6em" aria-label="TAK server port" />
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.relay.tls} onchange={(e) => takPut({ relay: { tls: e.currentTarget.checked } })} style="width:auto" /> TLS</label>
        </div>
        <div class="row" style="margin-top:0.5em"><span>Name shown in TAK</span><input value={callsign ?? tak.callsign} oninput={(e) => (callsign = e.currentTarget.value)} style="width:12em" aria-label="Name shown in TAK" maxlength="30" /><button onclick={() => takPut({ callsign })} disabled={callsign == null}>Set</button></div>
        <div class="row" style="flex-wrap:wrap; margin-top:0.5em">Chat with TAK's “All Chat Rooms”:
          <select value={tak.chat.mode} onchange={(e) => takPut({ chat: { mode: e.currentTarget.value } })} style="width:auto" aria-label="Chat with TAK"><option value="off">Off</option><option value="out">Mesh channel to TAK</option><option value="both">Both directions</option></select>
          <select value={tak.chat.radio + '|' + tak.chat.channel} onchange={(e) => { const [radio, channel] = e.currentTarget.value.split('|'); takPut({ chat: { radio, channel: Number(channel) } }) }} style="width:auto" aria-label="Mesh channel for TAK chat">
            <option value="|0">Choose a channel…</option>{#each app.radios as r}{#each r.channels as c}<option value={r.id + '|' + c.index}>{r.label}: {c.name || c.title}</option>{/each}{/each}</select>
        </div>
        {#if tak.chat.mode === 'both'}<div class="small soft">Messages from TAK users in that room are sent over the air as “»TAK Name: message text”, at most one message every 10 seconds.</div>{/if}
        <div style="margin-top:0.6em">Radios whose nodes are sent to TAK:
          {#each app.radios as r}<label class="row" style="margin:0.2em 0;color:var(--ink)"><input type="checkbox" checked={!!tak.radios[r.id]} onchange={(e) => takPut({ radios: { ...tak.radios, [r.id]: e.currentTarget.checked } })} style="width:auto" /><span class="chip" style="background:{radioColor(r.id)}">{r.label}</span></label>{/each}
        </div>
      {/if}
      <div class="small soft" style="margin-top:0.5em">{tak.note.serve || 'Not listening for TAK clients.'}{tak.note.relay ? ' · ' + tak.note.relay : ''}{tak.note.chat ? ' · ' + tak.note.chat : ''}</div>
      <div class="small"><span>{clientsLine(tak.clients)}</span>
        · <span>{tak.units.length === 1 ? '1 TAK user on the map' : `${tak.units.length} TAK users on the map`}</span></div>
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 50em; }
  .off { pointer-events: none; opacity: 0.5; }
</style>
