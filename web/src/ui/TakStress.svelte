<script lang="ts">
  // The TAK stress test plugin's pane: simulated devices connect to a TAK server and report positions; MeshFu times
  // what comes back through the server. Administrators only.
  import { onMount, onDestroy } from 'svelte'
  import { app, attempt, say, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'

  const admin = $derived(app.me.role === 'admin')
  let v = $state<any>(null), host = $state(''), port = $state(8089), tls = $state(true), clients = $state(25), perMinute = $state(30), seconds = $state(30), servers = $state<any[]>([])
  let timer: ReturnType<typeof setInterval>, gone = false
  async function load() { v = (await api('/api/takstress').catch(() => null)) || v }
  onMount(async () => {
    await load()
    if (v?.account.host) { host = v.account.host; port = v.account.port || 8089 }
    for (const base of ['takadmin', 'otsadmin', 'ftsadmin']) { const got = await api('/api/' + base).catch(() => null); if (got) servers = [...servers, ...got.servers] }
    if (gone) return                               // closed while the first answers were coming
    timer = setInterval(() => { if (v?.running?.state === 'running' || v?.running?.state === 'stopping') load() }, 1000)
  })
  onDestroy(() => { gone = true; clearInterval(timer) })
  const pick = (s: any) => { host = s.host; port = s.stream_port; tls = !(s.kind === 'freetakserver' && s.stream_port % 10 === 7) }
  async function start() {
    if (!confirm(`Start ${clients} simulated devices on ${host}? Users connected to that server will see them on their maps (LT-001 and so on) until about half a minute after the test.`)) return
    const out = await attempt(() => api('/api/takstress', 'POST', { host, port, tls, clients, per_minute: perMinute, seconds }))
    if (out) v = out
  }
  const r = $derived(v?.running?.state === 'running' || v?.running?.state === 'stopping' ? v.running : v?.last)
  const live = $derived(v?.running?.state === 'running' || v?.running?.state === 'stopping')
  const peak = $derived(Math.max(1, ...(r?.timeline || []).map((sec: number[]) => Math.max(sec[1], sec[2]))))
</script>

<div class="page">
  <h2>TAK stress test</h2>
  {#if !admin}<p class="soft">Only administrators run the stress test.</p>
  {:else if !v}<p class="soft">Loading…</p>
  {:else}
    <div class="card">
      <p class="small">Simulated devices connect to the server and each reports a position at the pace you set. One more connection listens and times every report that comes back. The devices are real traffic on that server: users connected to it see them (LT-001, LT-002…) until about half a minute after the test.</p>
      {#if servers.length}<div class="row wrap small">Servers on this machine: {#each servers as s}<button class="mini" onclick={() => pick(s)}>{s.name}</button>{/each}</div>{/if}
      <div class="row wrap" style="margin-top:0.5em">
        <label class="row" style="margin:0">Server <input bind:value={host} style="width:13em" placeholder="192.168.1.10" translate="no" /></label>
        <label class="row" style="margin:0">Stream port <input type="number" bind:value={port} style="width:6.5em" /></label>
        <label class="row" style="margin:0"><input type="checkbox" bind:checked={tls} style="width:auto" /> TLS with MeshFu's certificate for this server</label>
      </div>
      {#if tls && !(v.account.has_certificate && v.account.host === host)}<p class="small warn"><span>Over TLS the test uses the certificate MeshFu holds for a server.</span> <span>{host ? t('Connect the TAK Server plugin to {host} first, or clear TLS for a plain TCP port (FreeTAKServer 8087).', { host }) : 'Connect the TAK Server plugin to this server first, or clear TLS for a plain TCP port (FreeTAKServer 8087).'}</span></p>{/if}
      <div class="row wrap" style="margin-top:0.5em">
        <label class="row" style="margin:0">Devices <input type="number" min={v.limits.clients[0]} max={v.limits.clients[1]} bind:value={clients} style="width:5.5em" /></label>
        <label class="row" style="margin:0">Reports per minute (each device) <input type="number" min={v.limits.per_minute[0]} max={v.limits.per_minute[1]} bind:value={perMinute} style="width:5.5em" /></label>
        <label class="row" style="margin:0">Seconds <input type="number" min={v.limits.seconds[0]} max={v.limits.seconds[1]} bind:value={seconds} style="width:5.5em" /></label>
        <span class="grow"></span>
        {#if live}<button onclick={async () => { v = (await attempt(() => api('/api/takstress', 'DELETE'))) || v }}>Stop</button>
        {:else}<button class="primary" onclick={start} disabled={!host}>Start the test</button>{/if}
      </div>
      <p class="small soft"><span>{t('Up to {clients} devices, {per_minute} reports per minute each, {seconds} seconds.', { clients: v.limits.clients[1], per_minute: v.limits.per_minute[1], seconds: v.limits.seconds[1] })}</span> <span>{t('That is about {n} reports per second.', { n: Math.round(clients * perMinute / 60) })}</span></p>
    </div>
    {#if r}
      <div class="card">
        <h3>{live ? 'Running…' : 'Result'} <span class="small soft" translate="no">{r.host}:{r.port}{r.tls ? ' TLS' : ''} · {clock(r.started)}</span></h3>
        {#if r.verdict}<p><strong>{r.verdict}</strong></p>{/if}
        {#if r.note}<p class="small warn">{r.note}</p>{/if}
        <div class="kv small">
          <span>Devices connected</span><strong>{t('{connected} of {clients}', { connected: r.connected, clients: r.clients })}{r.failed ? t(', {n} could not connect', { n: r.failed }) : ''}{r.dropped ? t(', {n} lost the connection', { n: r.dropped }) : ''}</strong>
          <span>Reports sent</span><strong>{r.sent}</strong>
          <span>Reports received</span><strong>{r.received}{r.delivered_percent != null ? ` (${r.delivered_percent}%)` : ''}</strong>
          {#if r.latency_ms}<span>Time through the server</span><strong>{t('{median} ms typical, {p95} ms for 95 in 100, {worst} ms worst', { median: r.latency_ms.median ?? '–', p95: r.latency_ms.p95 ?? '–', worst: r.latency_ms.worst ?? '–' })}</strong>
            <span>Time to connect</span><strong>{t('{median} ms typical, {worst} ms worst', { median: r.connect_ms.median ?? '–', worst: r.connect_ms.worst ?? '–' })}</strong>{/if}
        </div>
        {#if r.timeline?.length}
          <div class="bars" aria-label="Reports sent and received each second">{#each r.timeline as sec}<div class="sec" title={t('Second {n}: {sent} sent, {got} received', { n: sec[0], sent: sec[1], got: sec[2] })}><div class="s" style="height:{(sec[1] / peak) * 100}%"></div><div class="g" style="height:{(sec[2] / peak) * 100}%"></div></div>{/each}</div>
          <div class="small soft"><span class="key s"></span> <span>Sent each second</span> <span class="key g"></span> <span>Received each second</span></div>
        {/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 60em; min-width: 0; } .wrap { flex-wrap: wrap; }
  .kv { display: grid; grid-template-columns: max-content 1fr; gap: 0.25em 1em; margin: 0.5em 0; } .warn { color: var(--bad); }
  .bars { display: flex; align-items: flex-end; gap: 1px; height: 90px; margin-top: 0.6em; border-bottom: 1px solid var(--line); } .sec { flex: 1; display: flex; align-items: flex-end; gap: 0; height: 100%; min-width: 2px; }
  .sec div { flex: 1; } .s, .key.s { background: var(--accent); } .g, .key.g { background: var(--ok); } .key { display: inline-block; width: 0.8em; height: 0.8em; margin-left: 0.6em; }
</style>
