<script lang="ts">
  import NodeLink from './NodeLink.svelte'
  import { app, attempt, radioLabel, radioColor, nodeName, findNode, say, listed } from '../lib/state.svelte'
  import { api } from '../lib/api'

  const admin = $derived(app.me.role === 'admin'), can = $derived(app.me.role !== 'viewer')
  const privates = $derived(app.radios.flatMap((r) => r.channels.filter((c) => c.private).map((c) => ({ key: r.id + '|' + c.index, radio: r.id, index: c.index, name: c.name || c.title }))))
  let a = $state(''), b = $state(''), perMinute = $state(6), oneWay = $state(false)
  let person = $state(''), pick = $state<Record<number, string>>({})
  const allNodes = $derived(app.radios.flatMap((r) => (app.nodes[r.id] || []).filter(listed).map((n) => ({ key: r.id + '|' + n.node_id, radio: r.id, node_id: n.node_id, person_id: n.person_id }))))

  async function addBridge(e: Event) {
    e.preventDefault()
    const end = (k: string, send = true) => { const [radio, index] = k.split('|'); return { radio, index: Number(index), send } }
    if (await attempt(() => api('/api/bridges', 'POST', { a: end(a), b: end(b, !oneWay), per_minute: perMinute }))) { a = ''; b = '' }
  }
  const patch = (id: number, body: object) => attempt(() => api('/api/bridges/' + id, 'PATCH', body))
  let takPort = $state<number | null>(null), relayHost = $state<string | null>(null), relayPort = $state<number | null>(null), callsign = $state<string | null>(null)
  const tak = $derived(app.tak)
  let device = $state('')
  const takPut = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', body)); if (v) app.tak = v }
  const heard = (radio: string, id: string) => findNode(radio, id)?.last_heard || 0
  const present = (p: any) => p.nodes.some((n: any) => Date.now() / 1000 - heard(n.radio, n.node_id) < 900)
  async function messageAll(p: any) {
    const text = prompt(`Message to ${p.name} (sent to each of their ${p.nodes.length} node${p.nodes.length > 1 ? 's' : ''}):`)
    if (!text?.trim()) return
    let ok = 0
    for (const n of p.nodes) if (await attempt(() => api(`/api/radios/${n.radio}/messages`, 'POST', { text: text.trim(), peer: n.node_id }))) ok++
    say(`Sent to ${ok} of ${p.nodes.length} nodes.`)
  }
  async function reach(p: any) {
    const text = prompt(`Message to ${p.name} (sent the best way: the one they prefer, else the one heard last):`)
    if (!text?.trim()) return
    const r: any = await attempt(() => api(`/api/people/${p.id}/send`, 'POST', { text: text.trim() }))
    if (r) say(`Sent to ${p.name} by ${r.way.radio_label} (${r.way.protocol})${r.way.preferred ? ', as they prefer' : ''}.${r.others.length ? ' Other ways: ' + r.others.map((w: any) => w.radio_label).join(', ') + '.' : ''}`)
  }
  const prefer = (p: any, n: any) => attempt(() => api('/api/people/' + p.id, 'PATCH', { prefer: p.prefer?.radio === n.radio && p.prefer?.node_id === n.node_id ? null : { radio: n.radio, node_id: n.node_id } }))
  async function addPerson(e: Event) {
    e.preventDefault()
    if (await attempt(() => api('/api/people', 'POST', { name: person }))) person = ''
  }
  async function link(p: any, add: boolean, key: string) {
    const [radio, node_id] = [key.slice(0, key.indexOf('|')), key.slice(key.indexOf('|') + 1)]
    await attempt(() => api('/api/people/' + p.id, 'PATCH', add ? { add: [{ radio, node_id }] } : { remove: [{ radio, node_id }] }))
    pick[p.id] = ''
  }
</script>

<div class="page">
  <h2>Bridges</h2>
  <p class="small soft">A bridge relays messages from a private channel on one radio to a private channel on another. Open channels are never bridged. A relayed message reads “»MT Alice: message text”.</p>
  {#each app.bridges as br (br.id)}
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
      <div class="small">{tak.clients.length} TAK client{tak.clients.length === 1 ? '' : 's'} connected{tak.clients.length ? ': ' + tak.clients.map((c: any) => c.callsign || c.peer).join(', ') : ''} · {tak.units.length} TAK user{tak.units.length === 1 ? '' : 's'} on the map</div>
    </div>
  {/if}

  <h2>Contacts</h2>
  <p class="small soft">Link a contact's nodes across several radios. The dot shows whether any of their nodes was heard in the last 15 minutes. “Message” sends the best way (the one they prefer, else the one heard last) and says which it used; “Message all” sends to each of their nodes.</p>
  {#each app.people as p (p.id)}
    <div class="card">
      <div class="row"><span class="dot" style="background:{present(p) ? 'var(--ok)' : '#8a94a0'}" title={present(p) ? 'Heard in the last 15 minutes' : 'Not heard recently'}></span><strong class="grow">{p.name}</strong>
        {#if can && p.nodes.length}<button class="primary" onclick={() => reach(p)}>Message…</button><button onclick={() => messageAll(p)}>Message all…</button>{/if}{#if can}<button class="danger" onclick={() => confirm(`Remove ${p.name}? Their nodes are kept.`) && attempt(() => api('/api/people/' + p.id, 'DELETE'))}>Remove</button>{/if}</div>
      {#each p.nodes as n}
        <div class="row small"><span class="chip" style="background:{radioColor(n.radio)}">{radioLabel(n.radio)}</span><span class="grow ellipsis"><NodeLink radio={n.radio} node={n.node_id} /></span>
          {#if can && p.nodes.length > 1}<button onclick={() => prefer(p, n)} title="Messages to {p.name} go this way when it can">{p.prefer?.radio === n.radio && p.prefer?.node_id === n.node_id ? '★ preferred' : 'Prefer'}</button>{/if}
          {#if can}<button onclick={() => link(p, false, n.radio + '|' + n.node_id)}>Unlink</button>{/if}</div>
      {:else}<div class="small soft">No nodes linked yet.</div>{/each}
      {#if can}
        <div class="row" style="margin-top:0.5em">
          <select bind:value={pick[p.id]} aria-label="Node to link"><option value="">Link a node…</option>
            {#each allNodes.filter((n) => !n.person_id) as n}<option value={n.key}>{radioLabel(n.radio)}: {nodeName(n.radio, n.node_id)}</option>{/each}</select>
          <button disabled={!pick[p.id]} onclick={() => link(p, true, pick[p.id])}>Link</button>
        </div>
      {/if}
    </div>
  {:else}<p class="soft">No contacts.</p>{/each}
  {#if can}
    <form class="card row" onsubmit={addPerson}><input class="grow" bind:value={person} placeholder="Contact name" required maxlength="40" /><button class="primary">Add</button></form>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 50em; }
  .off { pointer-events: none; opacity: 0.5; }
</style>
