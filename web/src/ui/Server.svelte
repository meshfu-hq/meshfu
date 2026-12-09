<script lang="ts">
  // The settings of the whole install (services/upkeep.py), for administrators: three sections of the Settings page.
  import { onDestroy } from 'svelte'
  import { app, attempt, say, nodeName, listed } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import NodeLink from './NodeLink.svelte'
  import { dateText, timeText } from '../lib/prefs.svelte'
  const stamp = (t: number) => { const x = new Date(t * 1000); return dateText(x) + ' ' + timeText(x) }

  let { part }: { part: 'server' | 'upkeep' | 'data' } = $props()
  // instance settings: one YAML file to carry this server's whole configuration to another (services/instance.py)
  let phraseOut = $state(''), phraseIn = $state(''), instText = $state(''), instName = $state(''), instPreview: any = $state(null), instConfirm = $state(''), instBusy = $state('')
  async function exportInstance() {
    if (phraseOut && phraseOut.length < 10) { say('Choose a passphrase of at least 10 characters, or none.'); return }
    instBusy = 'export'
    try {
      const r = await fetch('/api/instance/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ passphrase: phraseOut }) })
      if (!r.ok) { say((await r.json().catch(() => ({}))).detail || 'The export did not work.'); return }
      const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob())
      a.download = (r.headers.get('content-disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'meshfu-instance.yaml'; a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
      say(phraseOut ? 'Exported, with the secrets encrypted by your passphrase.' : 'Exported without secrets.')
    } finally { instBusy = '' }
  }
  async function pickInstance(e: Event) {
    const f = (e.currentTarget as HTMLInputElement).files?.[0]; if (!f) return
    instText = await f.text(); instName = f.name; instPreview = null; instConfirm = ''
    // a file with encrypted secrets is checked once its passphrase is given
    if (/^secrets:\s*\n\s+kdf:/m.test(instText) && !phraseIn) { say('This file holds encrypted secrets: type its passphrase, then press Check.'); return }
    await previewInstance()
  }
  async function previewInstance() {
    instPreview = await attempt(() => api('/api/instance/preview', 'POST', { yaml: instText, passphrase: phraseIn }))
  }
  async function importInstance() {
    instBusy = 'import'
    const out = await attempt(() => api('/api/instance/import', 'POST', { yaml: instText, passphrase: phraseIn, confirm: instConfirm.trim() }))
    if (!out) { instBusy = ''; return }
    say('Imported. MeshFu is restarting with the imported settings…')
    instBusy = 'restart'
    await new Promise((r) => setTimeout(r, 3000))
    for (let i = 0; i < 60; i++) {
      if (await fetch('/api/config').then((r) => r.ok).catch(() => false)) { location.reload(); return }
      await new Promise((r) => setTimeout(r, 1000))
    }
    instBusy = ''; say('MeshFu has not come back yet. Reload the page in a little while.')
  }
  let d: any = $state(null)                       // the settings as last read, edited in place and saved a section at a time
  const ADVERTS: Record<string, string> = { advert: 'Advert (zero hop)', advert_flood: 'Advert (flood)', announce: 'Announce' }
  const CLEARS: [string, string][] = [['messages', 'Messages'], ['nodes', 'Nodes, with their tracks and readings'], ['tracks', 'Movement tracks only'], ['readings', 'Telemetry readings only'],
    ['packets', 'The packet log'], ['incidents', 'The incident list'], ['waypoints', 'Waypoints']]
  async function load() { d = (await attempt(() => api('/api/upkeep'))) || d }
  async function save(keys: string[], done = 'Saved.') {
    const body: any = {}
    for (const k of keys) body[k] = d[k]
    const out = await attempt(() => api('/api/upkeep', 'PUT', body))
    if (out) { d = out; say(done) }
  }
  load()

  // ---- the log
  let lines: any[] = $state([]), level = $state('info'), follow = $state(true), box: HTMLElement | undefined = $state()
  async function readLog() {
    if (part !== 'server' || !follow) return
    const more = await api(`/api/upkeep/log?after=${lines.length ? lines[lines.length - 1].n : 0}`).catch(() => [])
    if (more.length) { lines = [...lines, ...more].slice(-600); setTimeout(() => box?.scrollTo(0, box.scrollHeight), 0) }
  }
  const timer = setInterval(readLog, 3000)
  readLog()
  onDestroy(() => clearInterval(timer))
  const RANK: Record<string, number> = { debug: 0, info: 1, warning: 2 }
  const shown = $derived(lines.filter((x) => RANK[x.level] >= RANK[level]))

  // ---- kinds of radio: switched on one by one
  let kindsList: any[] = $state([]), kindBusy = $state('')
  api('/api/kinds').then((v) => (kindsList = v)).catch(() => {})
  async function kindOn(k: any) {
    if (k.accept && !confirm(k.accept + '\n\nSwitch this kind of radio on?')) return
    kindBusy = k.id
    const out = await attempt(() => api('/api/kinds/' + k.id, 'POST', { accept: !!k.accept }))
    kindBusy = ''
    if (out) { kindsList = out; say(k.name + ' is switched on.') }
  }
  async function kindOff(k: any) {
    if (k.radios && !confirm(`Switch ${k.name} off? Its ${k.radios} radio(s) stop until it is switched on again.`)) return
    kindBusy = k.id
    const out = await attempt(() => api('/api/kinds/' + k.id, 'DELETE'))
    kindBusy = ''
    if (out) { kindsList = out; say(k.name + ' is switched off.') }
  }

  // ---- adverts
  const advertRadios = $derived(app.radios.filter((r: any) => (r.about?.actions || []).some((a: string[]) => a[0] in ADVERTS)))
  function setAdvert(rid: string, name: string, hours: number) {
    const next = { ...d.advert }
    if (name && hours > 0) next[rid] = { name, every_h: hours }; else delete next[rid]
    d.advert = next
  }

  // ---- saved locations
  let placeName = $state('')
  const fix = $derived(app.location?.fix)
  function keepPlace() {
    if (!fix || !placeName.trim()) return
    d.places = [...d.places, { name: placeName.trim(), lat: fix.lat, lon: fix.lon, alt: fix.alt ?? null }]
    placeName = ''
    save(['places'], 'Location saved.')
  }
  async function usePlace(p: any) {
    const v = await attempt(() => api('/api/location', 'PUT', { lat: p.lat, lon: p.lon, alt: p.alt ?? undefined, name: p.name }))
    if (v) { app.location = v; say(`Home base set to ${p.name}.`) }
  }

  // ---- retention
  let preview: any = $state(null)
  async function tidy(dry: boolean) {
    await save(['retention'], dry ? 'Saved. Counting…' : 'Saved.')
    const out = await attempt(() => api('/api/upkeep/tidy', 'POST', { dry_run: dry }))
    if (out) { preview = out; if (!dry) say('Retention applied.') }
  }

  // ---- choosing a node (blocked nodes, blocked MECP senders)
  let pickRadio = $state(''), pickNode = $state(''), pickRadio2 = $state(''), pickNode2 = $state('')
  const nodesOf = (rid: string) => (app.nodes[rid] || []).filter(listed).sort((a: any, b: any) => nodeName(rid, a.node_id).localeCompare(nodeName(rid, b.node_id)))

  // ---- alerts
  let calls = $state(''), recent: any[] = $state([])
  $effect(() => { if (d && !calls) calls = (d.alerts.callsigns || []).join(', ') })
  $effect(() => { if (part === 'upkeep') api('/api/upkeep/alerts').then((v) => (recent = v)).catch(() => {}) })
  function saveAlerts() { d.alerts.callsigns = calls.split(/[,\s]+/).filter(Boolean); save(['alerts']) }

  // ---- MECP rebroadcast targets
  let rbRadio = $state(''), rbChannel = $state(0)
  const chans = (rid: string) => (app.radios.find((r: any) => r.id === rid)?.channels || []) as any[]
  const chanName = (t: any) => { const r = app.radios.find((x: any) => x.id === t.radio); const c = chans(t.radio).find((x: any) => x.index === t.channel); return `${r?.label || t.radio} · ${c?.name || 'channel ' + t.channel}` }

  // ---- data
  let days = $state(0), merging = $state(false), merged: any = $state(null), what = $state('messages'), clearRadio = $state(''), word = $state('')
  async function merge(e: Event) {
    const input = e.currentTarget as HTMLInputElement, f = input.files?.[0]
    if (!f) return
    merging = true; merged = null
    try {
      const r = await fetch('/api/upkeep/merge', { method: 'POST', body: f, credentials: 'same-origin' })
      const out = await r.json()
      if (!r.ok) say(out.detail || 'The file could not be merged.'); else { merged = out; say('Merged.'); load() }
    } catch { say('The file could not be sent.') }
    merging = false; input.value = ''
  }
  async function clear() {
    const out = await attempt(() => api('/api/upkeep/clear', 'POST', { what, radio: clearRadio || null, confirm: word }))
    if (out) { d.counts = out.counts; word = ''; say(`${out.rows} rows deleted.`) }
  }
</script>

<div class="page">
  {#if !d}<p class="soft">Loading…</p>
  {:else if part === 'server'}
    <h2>Server</h2>
    <p class="small soft">These settings apply to the whole install and to everyone who signs in.</p>
    <div class="card">
      <h3>Radio types</h3>
      <p class="small soft">Every kind of radio is in MeshFu, but only the kinds switched on here can be used. A kind that is off has no radios running, so it costs no memory or processor time. Switching one off stops its radios; their history is kept.</p>
      {#each kindsList as k (k.id)}
        <div class="row line wrap"><span class="grow"><strong>{k.name}</strong> <span class="small soft">· {k.radios || 'no'} radio(s){k.note ? ' · ' + k.note : ''}</span></span>
          {#if k.on}<span class="small">On</span><button disabled={!!kindBusy} onclick={() => kindOff(k)}>Switch off</button>
          {:else}<button class="primary" disabled={!!kindBusy} onclick={() => kindOn(k)}>{k.accept ? 'Accept and switch on' : 'Switch on'}</button>{/if}</div>
        {#if k.accept && !k.on}<p class="small">{k.accept}</p>{/if}
      {/each}
    </div>
    <div class="card">
      <h3>Log</h3>
      <div class="row wrap">
        <label class="row pick">Record <select bind:value={d.log_level} onchange={() => save(['log_level'])} style="width:auto"><option value="warning">Warnings only</option><option value="info">Normal</option><option value="debug">Debug (everything)</option></select></label>
        <label class="row pick"><input type="checkbox" bind:checked={d.log_file} onchange={() => save(['log_file'])} /> Also write the log to a file</label>
      </div>
      {#if d.log_path}<p class="small soft">File: <code translate="no">{d.log_path}</code> (up to four files of 2 MB; older lines are dropped).</p>{/if}
      <div class="row wrap">
        <label class="row pick">Show <select bind:value={level} style="width:auto"><option value="warning">Warnings</option><option value="info">Normal and above</option><option value="debug">Everything</option></select></label>
        <label class="row pick"><input type="checkbox" bind:checked={follow} /> Follow</label>
        <a class="button" href="/api/upkeep/log.txt" download>Download</a>
        <button onclick={() => (lines = [])}>Clear view</button>
      </div>
      <div class="log" bind:this={box} translate="no">
        {#each shown as x (x.n)}<div class={x.level}><span class="soft">{stamp(x.t)}</span> <strong>{x.source}</strong> {x.text}</div>{:else}<div class="soft">Nothing recorded at this level since the server started.</div>{/each}
      </div>
      <p class="small soft">The server keeps the last 3,000 lines in memory. It records what the server and the radio drivers report, not message text.</p>
    </div>
    <div class="card">
      <h3>Scheduled adverts</h3>
      <p class="small soft">A radio that announces itself can do so on a schedule. Off by default. The first one goes out a full interval after saving. A flood advert is relayed across the whole mesh and uses everyone's airtime: no more often than every 6 hours.</p>
      {#each advertRadios as r (r.id)}
        {@const a = d.advert[r.id]}
        <div class="row line wrap"><span class="grow">{r.label || r.id}</span>
          <select value={a?.name || ''} aria-label="Advert type" style="width:auto" onchange={(e) => setAdvert(r.id, e.currentTarget.value, a?.every_h || 12)}>
            <option value="">Off</option>{#each (r.about.actions as string[][]).filter((x) => x[0] in ADVERTS) as x}<option value={x[0]}>{ADVERTS[x[0]]}</option>{/each}</select>
          {#if a}<span>every</span><input type="number" min="1" max="720" value={a.every_h} aria-label="Hours" style="width:5em" onchange={(e) => setAdvert(r.id, a.name, Number(e.currentTarget.value))} /><span>hours</span>
            {#if d.advert_last[r.id]}<span class="small soft">counted from {stamp(d.advert_last[r.id])}</span>{/if}{/if}
        </div>
      {:else}<p class="soft">No connected radio offers an advert.</p>{/each}
      {#if advertRadios.length}<button class="primary" onclick={() => save(['advert'])}>Save schedule</button>{/if}
    </div>
    <div class="card">
      <h3>Saved locations</h3>
      <p class="small soft">Positions to set the home base to with one click, for a server that moves between known places.</p>
      {#each d.places as p, i (i + p.name)}
        <div class="row line"><span class="grow" translate="no">{p.name}</span>
          <button onclick={() => usePlace(p)}>Use as home base</button>
          <button class="danger" onclick={() => { d.places = d.places.filter((_: any, k: number) => k !== i); save(['places'], 'Removed.') }}>Delete</button></div>
      {:else}<p class="soft">None saved.</p>{/each}
      <form class="row" onsubmit={(e) => { e.preventDefault(); keepPlace() }}>
        <input bind:value={placeName} maxlength="80" placeholder="Name for the current home base position" aria-label="Name for the current home base position" disabled={!fix} /><button class="primary" disabled={!fix || !placeName.trim()}>Save current position</button></form>
      {#if !fix}<p class="small soft">The server has no position yet. Set one under Location first.</p>{/if}
      <label class="row pick" style="margin-top:0.8em">Update radios that follow the server at most every
        <input type="number" min="1" max="1440" bind:value={d.follow_min} style="width:5em" onchange={() => save(['follow_min'])} /> minutes</label>
    </div>
  {:else if part === 'upkeep'}
    <h2>Upkeep and alerts</h2>
    <div class="card">
      <h3>Retention and limits</h3>
      <p class="small soft">Applied once an hour, for each radio. 0 means no limit. A node you marked (a name, a note, a color, a pin, one of ours, a team member, a person) is never forgotten. Nodes are forgotten from MeshFu's list, not from the radio's own memory.</p>
      <div class="grid">
        <label for="r1">Forget nodes that never sent a name, after (days)</label><input id="r1" type="number" min="0" bind:value={d.retention.unnamed_days} />
        <label for="r2">Forget nodes not heard for (days)</label><input id="r2" type="number" min="0" bind:value={d.retention.unheard_days} />
        <label for="r3">Most nodes kept per radio (50 or more)</label><input id="r3" type="number" min="0" bind:value={d.retention.max_nodes} />
        <label for="r4">Most messages kept per radio (50 or more)</label><input id="r4" type="number" min="0" bind:value={d.retention.max_messages} />
      </div>
      <div class="row wrap"><button class="primary" onclick={() => save(['retention'])}>Save</button><button onclick={() => tidy(true)}>Save and count what would go</button><button class="danger" onclick={() => tidy(false)}>Save and apply now</button></div>
      {#if preview}<p class="small">{preview.dry_run ? 'Would forget' : 'Forgot'}: {preview.unnamed} unnamed nodes, {preview.unheard} unheard nodes, {preview.over_limit} nodes over the limit, {preview.messages} old messages.</p>{/if}
    </div>
    <div class="card">
      <h3>Blocked nodes</h3>
      <p class="small soft">Messages from a blocked node are not stored, shown or alerted on, and its emergency reports are ignored. It stays on the node list and in the packet log. Messages already stored remain.</p>
      {#each d.blocked as key (key)}
        <div class="row line"><span class="grow"><NodeLink radio={key.split('|')[0]} node={key.split('|')[1]} /> <span class="small soft" translate="no">· {app.radios.find((x: any) => x.id === key.split('|')[0])?.label || key.split('|')[0]}</span></span><button onclick={() => { d.blocked = d.blocked.filter((x: string) => x !== key); save(['blocked'], 'Unblocked.') }}>Unblock</button></div>
      {:else}<p class="soft">None.</p>{/each}
      <div class="row wrap">
        <select bind:value={pickRadio} aria-label="Radio" style="width:auto" onchange={() => (pickNode = '')}><option value="">Radio…</option>{#each app.radios as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select>
        <select bind:value={pickNode} aria-label="Node" style="max-width:20em" disabled={!pickRadio} translate="no"><option value="">Node…</option>{#each nodesOf(pickRadio) as n (n.node_id)}<option value={n.node_id}>{nodeName(pickRadio, n.node_id)}</option>{/each}</select>
        <button class="primary" disabled={!pickNode} onclick={() => { d.blocked = [...new Set([...d.blocked, pickRadio + '|' + pickNode])]; pickNode = ''; save(['blocked'], 'Blocked.') }}>Block</button>
      </div>
    </div>
    <div class="card">
      <h3>Operational alerts</h3>
      <p class="small soft">Shown to everyone signed in, with the "Diagnostics error" sound, written to the log and sent to webhooks that ask for alerts. Each is said once, and again only after the condition has cleared.</p>
      <label class="row pick"><input type="checkbox" bind:checked={d.alerts.link_on} /> A radio link stays down for <input type="number" min="1" max="1440" bind:value={d.alerts.link_minutes} style="width:5em" aria-label="Minutes" /> minutes</label>
      <label class="row pick"><input type="checkbox" bind:checked={d.alerts.silence_on} /> One of our nodes or a team member is not heard for <input type="number" min="1" max="720" bind:value={d.alerts.silence_hours} style="width:5em" aria-label="Hours" /> hours</label>
      <label class="row pick"><input type="checkbox" bind:checked={d.alerts.diag_on} /> The mesh diagnostics find a degraded condition (a flooding node, a very busy channel)</label>
      <label for="cs">Callsign watchlist</label>
      <input id="cs" bind:value={calls} placeholder="Callsigns separated by commas, for example DL1ABC, OE3XYZ" translate="no" />
      <p class="small soft">An alert is raised when a station with one of these callsigns in its name is heard after at least 30 minutes of silence. Any suffix (-7, -12) matches.</p>
      <button class="primary" onclick={saveAlerts}>Save alerts</button>
      {#if recent.length}
        <h3>Recent alerts</h3>
        {#each recent.slice(0, 20) as a (a.t + a.key)}<div class="line small"><span class="soft">{stamp(a.t)}</span> <strong>{a.title}</strong> <span translate="no">{a.text}</span></div>{/each}
      {/if}
    </div>
    <div class="card">
      <h3>Emergency reports (MECP)</h3>
      <label class="row pick"><input type="checkbox" bind:checked={d.mecp.buttons} /> Show the emergency report button in chats</label>
      <label class="row pick long"><input type="checkbox" bind:checked={d.mecp.ic} /> This is an Incident Command station: a MAYDAY or URGENT report keeps sounding on every signed-in page until someone marks it seen, acknowledges it or resolves it</label>
      <label class="row pick">Repeat the alarm every <input type="number" min="15" max="3600" bind:value={d.mecp.repeat_s} style="width:6em" aria-label="Seconds" /> seconds</label>
      <h3>Senders whose reports are ignored</h3>
      {#each d.mecp.blocked as key (key)}
        <div class="row line"><span class="grow"><NodeLink radio={key.split('|')[0]} node={key.split('|')[1]} /> <span class="small soft" translate="no">· {app.radios.find((x: any) => x.id === key.split('|')[0])?.label || key.split('|')[0]}</span></span><button onclick={() => (d.mecp.blocked = d.mecp.blocked.filter((x: string) => x !== key))}>Remove</button></div>
      {:else}<p class="soft">None. Their ordinary messages are still shown; only their emergency reports are ignored.</p>{/each}
      <div class="row wrap">
        <select bind:value={pickRadio2} aria-label="Radio" style="width:auto" onchange={() => (pickNode2 = '')}><option value="">Radio…</option>{#each app.radios as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select>
        <select bind:value={pickNode2} aria-label="Node" style="max-width:20em" disabled={!pickRadio2} translate="no"><option value="">Node…</option>{#each nodesOf(pickRadio2) as n (n.node_id)}<option value={n.node_id}>{nodeName(pickRadio2, n.node_id)}</option>{/each}</select>
        <button disabled={!pickNode2} onclick={() => { d.mecp.blocked = [...new Set([...d.mecp.blocked, pickRadio2 + '|' + pickNode2])]; pickNode2 = '' }}>Add</button>
      </div>
      <h3>Rebroadcast bridge</h3>
      <p class="small soft">An emergency report heard on one radio is sent once, unchanged, on each channel listed here that belongs to another radio, so a report on one mesh reaches the others. It transmits: choose channels where that is welcome. The same report is not passed on again within 15 minutes.</p>
      {#each d.mecp.rebroadcast as t, i (t.radio + '|' + t.channel)}
        <div class="row line"><span class="grow" translate="no">{chanName(t)}</span><button onclick={() => (d.mecp.rebroadcast = d.mecp.rebroadcast.filter((_: any, k: number) => k !== i))}>Remove</button></div>
      {:else}<p class="soft">Off: no channel chosen.</p>{/each}
      <div class="row wrap">
        <select bind:value={rbRadio} aria-label="Radio" style="width:auto" onchange={() => (rbChannel = 0)}><option value="">Radio…</option>{#each app.radios.filter((r: any) => chans(r.id).length) as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select>
        <select bind:value={rbChannel} aria-label="Channel" style="width:auto" disabled={!rbRadio} translate="no">{#each chans(rbRadio) as c (c.index)}<option value={c.index}>{c.name || 'channel ' + c.index}</option>{/each}</select>
        <button disabled={!rbRadio} onclick={() => { if (!d.mecp.rebroadcast.some((t: any) => t.radio === rbRadio && t.channel === rbChannel)) d.mecp.rebroadcast = [...d.mecp.rebroadcast, { radio: rbRadio, channel: rbChannel }]; rbRadio = '' }}>Add channel</button>
      </div>
      <div class="row wrap" style="margin-top:0.8em"><button class="primary" onclick={() => save(['mecp'])}>Save emergency settings</button><a class="button" href="/api/incidents.csv" download>Export the incident log (CSV)</a></div>
    </div>
  {:else}
    <h2>Data</h2>
    <div class="card">
      <h3>Export and merge</h3>
      <p class="small soft">The export holds nodes (with your names, notes and marks), people and messages as one JSON file. It holds no channel keys, passwords or secrets. Another MeshFu can merge it in: nothing there is overwritten, a known node only gains what it lacked, and a message already stored is skipped. Rows are matched by radio, so they are merged only for radios with the same identifier and type.</p>
      <div class="row wrap">
        <label class="row pick">Messages from <select bind:value={days} style="width:auto"><option value={0}>all time</option><option value={7}>the last 7 days</option><option value={30}>the last 30 days</option><option value={365}>the last year</option></select></label>
        <a class="button" href={'/api/upkeep/export' + (days ? '?days=' + days : '')} download>Download export</a>
        <a class="button" href="/api/export?format=csv" download>Messages as a spreadsheet (CSV)</a>
      </div>
      <div class="row wrap" style="margin-top:0.6em"><label class="button filebtn">{merging ? 'Merging…' : 'Import and merge a MeshFu export…'}<input type="file" accept="application/json,.json" hidden disabled={merging} onchange={merge} /></label></div>
      {#if merged}<p class="small">{merged.nodes_added} nodes added, {merged.nodes_filled} nodes filled in, {merged.messages_added} messages added, {merged.skipped_other_radios} rows left out (other radios).</p>{/if}
      <p class="small soft">For a complete copy of this install, with keys and accounts, use Server backup on the Admin page.</p>
    </div>
    <div class="card">
      <h3>Instance settings</h3>
      <p class="small soft">This server's whole configuration as one YAML file: radios and their options, accounts and roles, plugins, hooks, bridges, scheduled messages, people, the channel library, drawings, routes, your notes on nodes, Handheld radios lists and every setting. No messages, history, map files or pictures. Import it into another MeshFu and that server continues as this one was.</p>
      <div class="row wrap"><input type="password" bind:value={phraseOut} placeholder="Passphrase for the secrets (optional)" autocomplete="new-password" style="width:18em" />
        <button disabled={!!instBusy} onclick={exportInstance}>{instBusy === 'export' ? 'Exporting…' : 'Export instance settings'}</button></div>
      <p class="small soft">With a passphrase (10 characters or more) the passwords, channel keys and other secrets go into the file encrypted with it; you need it again to import. Without one the file holds no secrets.</p>
      <div class="row wrap" style="margin-top:0.6em"><label class="button filebtn">{instName ? 'Another file…' : 'Import instance settings…'}<input type="file" accept=".yaml,.yml,application/yaml,text/yaml" hidden onchange={pickInstance} /></label>
        {#if instText}<input type="password" bind:value={phraseIn} placeholder="Its passphrase, if it has secrets" autocomplete="off" style="width:16em" /><button onclick={previewInstance}>Check</button>{/if}</div>
      {#if instPreview}
        <div class="small preview">
          <p><strong translate="no">{instName}</strong>: exported {instPreview.exported} from MeshFu {instPreview.meshfu}, {instPreview.secrets ? 'with its secrets' : 'without secrets'}.</p>
          <p>{instPreview.radios.length} radio{instPreview.radios.length === 1 ? '' : 's'} ({instPreview.radios.map((r: any) => r.label).join(', ') || 'none'}), {instPreview.counts.accounts} accounts, {instPreview.counts.plugins} plugin settings, {instPreview.counts.hooks} hooks, {instPreview.counts.bridges} bridges, {instPreview.counts.scheduled} scheduled messages, {instPreview.counts.routes} routes, {instPreview.node_notes} node notes, {instPreview.files.length} files, {instPreview.settings.length} groups of settings.</p>
          <p class="bad">Importing replaces this server's settings, radios and accounts with these. Messages and history stay. A full backup of this server is taken first, and MeshFu restarts; everyone signs in again.{instPreview.secrets ? '' : ' The file has no secrets: accounts keep this server\'s password where the name exists here, others cannot sign in until a password is set, and other secrets must be entered again.'}</p>
          <div class="row wrap"><input bind:value={instConfirm} placeholder="Type IMPORT" style="width:9em" /><button class="danger" disabled={instConfirm.trim() !== 'IMPORT' || !!instBusy} onclick={importInstance}>{instBusy === 'import' ? 'Importing…' : instBusy === 'restart' ? 'Restarting…' : 'Replace the settings and restart'}</button></div>
        </div>
      {/if}
    </div>
    <div class="card">
      <h3>Fault finding</h3>
      <p class="small soft">The snapshot holds versions, the state of each radio, row counts, these settings and the recent log. It holds no connection addresses, keys, passwords, names of people, messages or positions. The support bundle is the snapshot and the whole log in one zip. The log can name radios and nodes: read it before sending it to anyone.</p>
      <div class="row wrap"><a class="button" href="/api/upkeep/snapshot" download>Download debug snapshot</a><a class="button" href="/api/upkeep/bundle" download>Download support bundle</a></div>
    </div>
    <div class="card danger-zone">
      <h3>Danger zone</h3>
      <p class="small soft">Deletes stored data from this server for good. Radios, channels, accounts and settings are not touched. Download a server backup first if there is any doubt.</p>
      <div class="row wrap">
        <select bind:value={what} aria-label="What to delete" style="width:auto">{#each CLEARS as [id, title]}<option value={id}>{title} ({d.counts?.[id] ?? 0})</option>{/each}</select>
        <select bind:value={clearRadio} aria-label="Radio" style="width:auto"><option value="">of every radio</option>{#each app.radios as r (r.id)}<option value={r.id}>of {r.label || r.id}</option>{/each}</select>
        <input bind:value={word} placeholder="Type DELETE to confirm" aria-label="Type DELETE to confirm" style="max-width:14em" translate="no" />
        <button class="danger" disabled={word !== 'DELETE'} onclick={clear}>Delete</button>
      </div>
    </div>
    <p class="small soft">Version, licenses and acknowledgements are under the About tab.</p>
  {/if}
</div>

<style>
  .preview { border-left: 3px solid var(--line); padding: 0.2em 0.8em; margin-top: 0.6em; } .preview p { margin: 0.3em 0; }
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 56em; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); } .line button { padding: 0.15em 0.6em; }
  .wrap { flex-wrap: wrap; }
  .pick { color: var(--ink); margin: 0.3em 0; flex-wrap: wrap; } .pick input[type='checkbox'] { width: auto; }
  .pick.long { flex-wrap: nowrap; align-items: flex-start; }
  .grid { display: grid; grid-template-columns: 1fr 8em; gap: 0.4em 1em; align-items: center; margin-bottom: 0.6em; } .grid label { margin: 0; color: var(--ink); }
  .log { height: 22em; overflow: auto; border: 1px solid var(--line); border-radius: 6px; padding: 0.4em 0.6em; font-family: ui-monospace, monospace; font-size: 0.8em; background: var(--bg); margin-top: 0.5em; white-space: pre-wrap; word-break: break-word; }
  .log .warning { color: var(--warn, #d9822b); }
  .log .debug { opacity: 0.7; }
  .danger-zone { border-color: var(--bad, #c0392b); }
  .filebtn { cursor: pointer; margin: 0; color: var(--ink); }
  form { margin-top: 0.6em; }
</style>
