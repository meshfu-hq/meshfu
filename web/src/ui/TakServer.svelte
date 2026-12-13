<script lang="ts">
  // The TAK Server plugin's pane: connect MeshFu to a standard TAK Server as one of its users, then work with
  // its groups, contacts, data packages and missions.
  import { onMount } from 'svelte'
  import { app, attempt, say, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import TakShared from './TakShared.svelte'
  import TakUplink from './TakUplink.svelte'

  const admin = $derived(app.me.role === 'admin'), can = $derived(app.me.role !== 'viewer')
  let v = $state<any>(null), info = $state<any>(null), tab = $state<'connect' | 'people' | 'packages' | 'missions'>('connect')
  let host = $state(''), ports = $state({ stream_port: 8089, api_port: 8443, enroll_port: 8446 }), shown = $state<any>(null), user = $state(''), password = $state(''), busy = $state(false)
  let p12 = $state<HTMLInputElement>(), p12pass = $state('atakatak'), trust = $state<HTMLInputElement>(), trustpass = $state('atakatak')
  let packages = $state<any[] | null>(null), missions = $state<any[] | null>(null), mission = $state<any>(null), routes = $state<any[]>([]), pick = $state<HTMLInputElement>(), newMission = $state('')
  async function load() {
    v = (await attempt(() => api('/api/takserver'))) || v
    if (v) { host = v.host; ports = { stream_port: v.stream_port, api_port: v.api_port, enroll_port: v.enroll_port } }
    if (v?.has_certificate) info = await api('/api/takserver/info').catch(() => null)
  }
  onMount(load)
  const run = async (job: () => Promise<any>, done = '') => { busy = true; const out = await attempt(job); busy = false; if (out !== undefined && done) say(done); return out }
  async function saveServer() { if (await run(() => api('/api/takserver', 'PUT', { host, ...ports }), 'Saved.')) { shown = null; load() } }
  async function check() { shown = await run(() => api('/api/takserver/probe', 'POST', {})) }
  async function accept() { if (await run(() => api('/api/takserver/accept', 'POST', { fingerprint: shown.fingerprint }), 'Certificate accepted.')) load() }
  async function enroll() { if (await run(() => api('/api/takserver/enroll', 'POST', { user, password }), 'Enrolled. MeshFu now has a certificate for this server.')) { password = ''; load() } }
  async function upload(kind: 'client' | 'trust') {
    const f = (kind === 'client' ? p12 : trust)?.files?.[0]
    if (!f) { say('Choose a file first.'); return }
    busy = true
    try {
      // the password goes in a header, not the address: addresses end up in the server's access log
      const r = await fetch(`/api/takserver/files?kind=${kind}`, { method: 'POST', body: f, credentials: 'same-origin', headers: { 'X-Password': encodeURIComponent(kind === 'client' ? p12pass : trustpass) } })
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
      say('Uploaded.')
    } catch (e) { say((e as Error).message) }
    busy = false; load()
  }
  // an outside TAK server and the devices connected here run together (the uplink, below)
  async function stream(on: boolean) { const out = await run(() => api('/api/takserver/stream', 'POST', { on }), on ? 'Stream started.' : 'Stream stopped.'); if (out) { v = out; refreshTak() } }
  const refreshTak = async () => { app.tak = (await api('/api/tak').catch(() => null)) || app.tak }
  // a server that takes the stream without a sign-in: the same connection out, with no certificate of ours
  const signedStream = $derived(!!(v?.has_certificate && v.stream?.on && v.stream.host === v.host))
  const plainOn = $derived(!!app.tak?.relay?.on && !signedStream)
  let plainHost = $state<string | null>(null), plainPort = $state<number | null>(null), plainTls = $state<boolean | null>(null)
  const plainNow = $derived({ host: plainHost ?? (signedStream ? '' : app.tak?.relay?.host || ''), port: plainPort ?? (signedStream ? 8087 : app.tak?.relay?.port || 8087), tls: plainTls ?? (signedStream ? false : !!app.tak?.relay?.tls) })
  async function plain(on: boolean) {
    const out = await run(() => api('/api/tak', 'PUT', { relay: { on, ...plainNow } }), on ? 'Connecting.' : 'Disconnected.')
    if (out) { app.tak = out; load() }
  }
  async function loadPackages() { packages = (await attempt(() => api('/api/takserver/packages'))) || []; routes = (await attempt(() => api('/api/routes'))) || [] }
  async function sendFile() {
    const f = pick?.files?.[0]
    if (!f) { say('Choose a data package (.zip) first.'); return }
    busy = true
    try {
      const r = await fetch('/api/takserver/packages?name=' + encodeURIComponent(f.name), { method: 'POST', body: f, credentials: 'same-origin' })
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
      say('Uploaded to the TAK Server.')
    } catch (e) { say((e as Error).message) }
    busy = false; if (pick) pick.value = ''; loadPackages()
  }
  async function sendRoute(id: number) { if (await run(() => api('/api/takserver/packages?route=' + id, 'POST', {}), 'Route uploaded as a data package.')) loadPackages() }
  async function loadMissions() { missions = (await attempt(() => api('/api/takserver/missions'))) || []; if (!packages) loadPackages() }
  const openMission = async (name: string) => { mission = await attempt(() => api('/api/takserver/missions/' + encodeURIComponent(name))) }
  const size = (n: number) => (n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB')
  $effect(() => { if (tab === 'packages' && v?.has_certificate && !packages) loadPackages(); if (tab === 'missions' && v?.has_certificate && !missions) loadMissions() })

  // every list sorts by what it shows; a mission's changes also by their time, newest first
  const when = (t: unknown) => (typeof t === 'number' ? t : t ? Date.parse(String(t)) : null)
  const DIRECTION: Record<string, string> = { IN: 'send to', OUT: 'receive from' }
  const groupSort = sorter<any>('takserver-groups', {
    name: { label: 'Name', get: (g) => g.name },
    direction: { label: 'Direction', get: (g) => DIRECTION[g.direction] || g.direction },
    active: { label: 'Active', get: (g) => !!g.active, kind: 'flag' },
  }, 'name')
  const contactSort = sorter<any>('takserver-contacts', {
    name: { label: 'Callsign', get: (c) => c.callsign || c.uid },
    team: { label: 'Team', get: (c) => c.team },
    role: { label: 'Role', get: (c) => c.role },
  }, 'name')
  const packageSort = sorter<any>('takserver-packages', {
    name: { label: 'Name', get: (p) => p.name },
    size: { label: 'Size', get: (p) => p.size, kind: 'number' },
    by: { label: 'Uploaded by', get: (p) => p.by },
  }, 'name')
  const missionSort = sorter<any>('takserver-missions', {
    name: { label: 'Name', get: (m) => m.name },
    files: { label: 'Files', get: (m) => m.contents.length, kind: 'number' },
    items: { label: 'Map items', get: (m) => m.items, kind: 'number' },
    password: { label: 'Password', get: (m) => !!m.protected, kind: 'flag' },
  }, 'name')
  const fileSort = sorter<any>('takserver-mission-files', {
    name: { label: 'Name', get: (f) => f.name },
  }, 'name')
  const changeSort = sorter<any>('takserver-mission-changes', {
    t: { label: 'Time', get: (ch) => when(ch.time), kind: 'time' },
    type: { label: 'Change', get: (ch) => ch.type },
    what: { label: 'What', get: (ch) => ch.what },
    by: { label: 'By', get: (ch) => ch.by },
  }, 't')
</script>

<div class="page">
  <div class="row wrap"><h2 style="margin:0">TAK Server</h2><span class="grow"></span>
    {#each [['connect', 'Connection'], ['people', 'Groups and contacts'], ['packages', 'Data packages'], ['missions', 'Missions']] as [id, title]}<button class:primary={tab === id} onclick={() => (tab = id as typeof tab)} disabled={id !== 'connect' && !v?.has_certificate}>{title}</button>{/each}</div>
  {#if app.dark.on}<p class="bad">MeshFu is dark: nothing is sent to the TAK Server.</p>{/if}
  {#if !v}<p class="soft">Loading…</p>
  {:else if tab === 'connect'}
    <div class="card">
      <h3>Status</h3>
      {#if v.has_certificate}
        <p><span class="chip" style="background:var(--ok)">{`Signed in as ${v.user} on ${v.host}`}</span>{#if info?.version?.version} <span>{`server version ${info.version.version}`}</span>{/if}</p>
        <p class="small soft"><span>{t('Certificate: {subject}, issued by {issuer}.', { subject: v.certificate?.subject ?? '', issuer: v.certificate?.issuer ?? '' })}</span> <span class:bad={v.certificate?.days_left < 30}>{t('{n} days left.', { n: v.certificate?.days_left ?? '' })}</span> <span>{t('Device ID {uid}.', { uid: v.uid ?? '' })}</span></p>
        {#if info?.problem}<p class="bad small">{info.problem}</p>{/if}
        <p><strong>CoT stream:</strong> {v.stream?.on && v.stream.host === v.host ? v.stream_note || 'starting…' : 'off'}
          {#if admin}{#if v.stream?.on && v.stream.host === v.host}<button onclick={() => stream(false)} disabled={busy}>Stop</button>{:else}<button class="primary" onclick={() => stream(true)} disabled={busy || app.dark.on}>Start</button>{/if}{/if}</p>
        <p class="small soft">With the stream on, mesh nodes and positions appear to TAK users as contacts, TAK users appear on MeshFu's map, and chat is passed on as set under Shared with TAK, below.</p>
      {:else}<p><span class="chip" style="background:var(--soft)">Not connected</span> MeshFu has no certificate for a TAK Server yet.</p>{/if}
    </div>
    {#if admin}
      <div class="card">
        <h3>1. Server</h3>
        <div class="row wrap"><label class="grow">Address<input bind:value={host} placeholder="tak.example.org" /></label>
          <label>Stream port<input type="number" bind:value={ports.stream_port} style="width:7em" /></label><label>Web port<input type="number" bind:value={ports.api_port} style="width:7em" /></label><label>Enrollment port<input type="number" bind:value={ports.enroll_port} style="width:7em" /></label>
          <button onclick={saveServer} disabled={busy || !host.trim()}>Save</button></div>
        <p class="small soft">The standard ports are 8089 (stream), 8443 (web) and 8446 (enrollment).</p>
      </div>
      <div class="card">
        <h3>2. Trust the server</h3>
        <p class="small soft">A TAK Server's certificate is usually signed by its own authority. Either accept the certificate it shows, or upload the trust store file from its administrator.</p>
        <p class="row wrap"><button onclick={check} disabled={busy || !v.host}>Check the server</button>
          {#if v.fingerprint}<span class="small">Accepted fingerprint: <code>{v.fingerprint.slice(0, 23)}…</code></span>{/if}{#if v.has_trust_store}<span class="chip" style="background:var(--ok)">Trust store installed</span>{/if}</p>
        {#if shown}
          <div class="shown small"><div>{`${shown.subject}, issued by ${shown.issuer}, valid until ${clock(shown.expires)}`}</div><div>SHA-256 fingerprint: <code>{shown.fingerprint}</code></div>
            <div>Compare the fingerprint with the server administrator's before accepting. <button class="primary" onclick={accept} disabled={busy}>Accept this certificate</button></div></div>
        {/if}
        <div class="row wrap small"><span>Or upload a trust store (.p12 or .pem):</span><input type="file" accept=".p12,.pem,.crt" bind:this={trust} style="width:auto" /><input bind:value={trustpass} placeholder="Password" style="width:9em" aria-label="Trust store password" /><button onclick={() => upload('trust')} disabled={busy}>Upload</button></div>
      </div>
      <div class="card">
        <h3>3. Sign in</h3>
        <form class="row wrap" onsubmit={(e) => { e.preventDefault(); enroll() }}>
          <label>User name<input bind:value={user} autocomplete="off" /></label><label>Password<input type="password" bind:value={password} autocomplete="new-password" /></label>
          <button class="primary" disabled={busy || !user || !password || !(v.fingerprint || v.has_trust_store)}>Enroll for a certificate</button></form>
        <p class="small soft">The password is used once to request a certificate and is not stored.</p>
        <div class="row wrap small"><span>Or upload a client certificate (.p12) from the administrator:</span><input type="file" accept=".p12" bind:this={p12} style="width:auto" /><input bind:value={p12pass} placeholder="Password" style="width:9em" aria-label="Certificate password" /><button onclick={() => upload('client')} disabled={busy}>Upload</button></div>
        {#if v.has_certificate}<p><button class="danger" onclick={async () => { if (confirm('Remove MeshFu\'s certificate and trust settings for this server?')) { const out = await attempt(() => api('/api/takserver', 'DELETE')); if (out) { v = out; info = null } } }}>Remove certificate</button></p>{/if}
      </div>
      <div class="card">
        <h3>Without signing in</h3>
        <p class="small soft">For a TAK server that takes the stream without a certificate, such as FreeTAKServer on a trusted network. Mesh nodes are sent and TAK users appear on MeshFu's map. Groups, data packages and missions need the sign-in above.</p>
        <div class="row wrap"><label class="grow">Address<input value={plainNow.host} oninput={(e) => (plainHost = e.currentTarget.value)} placeholder="tak.example.org" disabled={plainOn} /></label>
          <label>Port<input type="number" value={plainNow.port} oninput={(e) => (plainPort = Number(e.currentTarget.value))} style="width:7em" disabled={plainOn} /></label>
          <label class="row check"><input type="checkbox" checked={plainNow.tls} onchange={(e) => (plainTls = e.currentTarget.checked)} disabled={plainOn} /> TLS</label>
          {#if plainOn}<button onclick={() => plain(false)} disabled={busy}>Disconnect</button>{:else}<button class="primary" onclick={() => plain(true)} disabled={busy || app.dark.on || !plainNow.host.trim()}>Connect</button>{/if}</div>
        {#if plainOn && app.tak?.note?.relay}<p class="small soft">{app.tak.note.relay}</p>{/if}
      </div>
    {:else}<p class="small soft">An administrator sets up the connection.</p>{/if}
    {#if admin}<TakUplink />{/if}
    <TakShared />
  {:else if tab === 'people'}
    <div class="card"><div class="row hd"><h3 class="grow">Groups</h3>{#if info?.groups?.length}<SortPick s={groupSort} />{/if}</div>
      {#each groupSort.sort(info?.groups || []) as g (g.name + g.direction)}
        <label class="row line check"><input type="checkbox" checked={g.active} disabled={!admin} onchange={async (e) => { const groups = info.groups.map((x: any) => (x === g ? { ...x, active: e.currentTarget.checked } : x)); info.groups = (await attempt(() => api('/api/takserver/groups', 'PUT', { groups }))) || info.groups }} />
          <span class="grow">{g.name}</span><span class="small soft">{g.direction === 'IN' ? 'send to' : g.direction === 'OUT' ? 'receive from' : g.direction}</span></label>
      {:else}<p class="soft">No groups listed for MeshFu's user.</p>{/each}
      <p class="small soft">Groups are assigned to MeshFu's user on the TAK Server. Checking a group makes it active for this connection.</p></div>
    <div class="card"><div class="row hd"><h3 class="grow">Contacts ({info?.contacts?.length || 0})</h3>{#if info?.contacts?.length}<SortPick s={contactSort} />{/if}</div>
      {#each contactSort.sort(info?.contacts || []) as c (c.uid)}<div class="row line"><strong class="grow">{c.callsign || c.uid}</strong><span class="small soft">{[c.team, c.role].filter(Boolean).join(' · ')}</span></div>{:else}<p class="soft">Nobody is connected.</p>{/each}
      <p><button onclick={load}>Refresh</button></p></div>
  {:else if tab === 'packages'}
    {#if can}
      <div class="card"><h3>Upload</h3>
        <div class="row wrap"><input type="file" accept=".zip,.dpk" bind:this={pick} style="width:auto" /><button class="primary" onclick={sendFile} disabled={busy}>Upload data package</button></div>
        {#if routes.length}<div class="row wrap small" style="margin-top:0.6em"><span>Or send a saved route:</span>{#each routes.slice(0, 12) as r}<button onclick={() => sendRoute(r.id)} disabled={busy}>{r.name}</button>{/each}</div>{/if}
        <p class="small soft">Uploaded packages are made available to everyone in MeshFu's groups on the server.</p></div>
    {/if}
    <div class="card"><div class="row hd"><h3 class="grow">On the server</h3>{#if packages?.length}<SortPick s={packageSort} />{/if}</div>
      {#each packageSort.sort(packages || []) as p (p.hash)}<div class="row line"><span class="grow ellipsis">{p.name}</span><span class="small soft">{size(p.size)}{p.by ? ' · ' + p.by : ''}</span>
        <a class="button" href={`/api/takserver/packages/${p.hash}?name=${encodeURIComponent(p.name || 'package.zip')}`} download={p.name}>Download</a></div>{:else}<p class="soft">{packages ? 'No data packages.' : 'Loading…'}</p>{/each}
      <p><button onclick={loadPackages}>Refresh</button></p></div>
  {:else}
    <div class="cols">
      <div class="card list"><h3>Missions</h3>
        {#if missions?.length}<div class="sortrow"><SortPick s={missionSort} /></div>{/if}
        {#each missionSort.sort(missions || []) as m (m.name)}<button class="mis" class:on={mission?.name === m.name} onclick={() => openMission(m.name)}><strong>{m.name}</strong><span class="small soft">{t('{files} files · {items} map items', { files: m.contents.length, items: m.items })}{m.protected ? ' · password' : ''}</span></button>{:else}<p class="soft">{missions ? 'No missions.' : 'Loading…'}</p>{/each}
        {#if can}<form class="row" onsubmit={async (e) => { e.preventDefault(); const m = await run(() => api('/api/takserver/missions', 'POST', { name: newMission }), 'Mission created.'); if (m) { newMission = ''; mission = m; loadMissions() } }}>
          <input bind:value={newMission} placeholder="New mission name" maxlength="60" /><button disabled={busy || !newMission.trim()}>Create</button></form>{/if}</div>
      <div class="card grow">
        {#if mission}
          <div class="row wrap"><h3 class="grow" style="margin:0">{mission.name}</h3>{#if can}<button onclick={async () => { if (await run(() => api(`/api/takserver/missions/${encodeURIComponent(mission.name)}/subscription`, 'PUT', { on: true }), 'Subscribed.')) openMission(mission.name) }}>Subscribe</button>{/if}</div>
          <p class="small soft">{mission.description || 'No description.'}{mission.creator ? ' · created by ' + mission.creator : ''}</p>
          <div class="row hd"><h3 class="grow">Files</h3>{#if mission.contents.length}<SortPick s={fileSort} />{/if}</div>
          {#each fileSort.sort(mission.contents) as f}<div class="row line"><span class="grow ellipsis">{f.name}</span><a class="button" href={`/api/takserver/packages/${f.hash}?name=${encodeURIComponent(f.name || 'file')}`} download={f.name}>Download</a></div>{:else}<p class="soft">No files.</p>{/each}
          {#if can && packages?.length}<div class="row small" style="margin-top:0.5em"><select aria-label="Data package to add" onchange={async (e) => { const h = e.currentTarget.value; e.currentTarget.value = ''; if (h) mission = (await run(() => api(`/api/takserver/missions/${encodeURIComponent(mission.name)}/contents`, 'PUT', { hash: h }), 'Added to the mission.')) || mission }}>
            <option value="">Add a data package from the server…</option>{#each packages as p}<option value={p.hash}>{p.name}</option>{/each}</select></div>{/if}
          <div class="row hd" style="margin-top:0.8em"><h3 class="grow">Recent changes</h3>{#if mission.changes?.length}<SortPick s={changeSort} />{/if}</div>
          {#each changeSort.sort(mission.changes || []) as ch}<div class="small line">{ch.type}{ch.what ? ': ' + ch.what : ''}{ch.by ? ' · ' + ch.by : ''}</div>{:else}<p class="soft small">None.</p>{/each}
        {:else}<p class="soft">Select a mission.</p>{/if}
      </div>
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 68em; min-width: 0; }
  .wrap { flex-wrap: wrap; align-items: flex-end; } .card label { margin: 0; }
  .shown { background: var(--bg); border-radius: 6px; padding: 0.6em; display: flex; flex-direction: column; gap: 0.3em; margin: 0.5em 0; overflow-wrap: anywhere; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); } .check { color: var(--ink); } .check input { width: auto; }
  .button { border: 1px solid var(--line); border-radius: 6px; padding: 0.3em 0.7em; text-decoration: none; color: var(--ink); background: var(--panel); }
  .cols { display: flex; gap: 0.8em; align-items: flex-start; } .list { width: 19em; flex: none; }
  .sortrow { margin-bottom: 0.4em; } .hd { margin-bottom: 0.5em; } .hd h3 { margin: 0; }
  .mis { display: flex; flex-direction: column; width: 100%; text-align: left; margin-bottom: 0.3em; } .mis.on { border-color: var(--accent); }
  @media (max-width: 800px) { .cols { flex-direction: column; } .list { width: 100%; } }
</style>
