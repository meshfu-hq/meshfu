<script lang="ts">
  import NodeLink from './NodeLink.svelte'
  import { app, attempt, nodeName, radioLabel, radioColor, clock, findNode } from '../lib/state.svelte'
  import { locale, prefs } from '../lib/prefs.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'

  let rid = $state(''), kind = $state(''), older = $state<any[]>([]), open = $state<number | null>(null)
  let view = $state<'findings' | 'system' | 'stats' | 'rf' | 'graph' | 'packets'>('findings'), hours = $state(24), st = $state<any>(null), fi = $state<any>(null), gr = $state<any[]>([])
  let sys = $state<any>(null), rf = $state<any>(null), find = $state(''), dir = $state(''), paused = $state(false), frozen = $state<any[]>([])
  $effect(() => {
    const r = rid, h = hours, v = view
    if (!r || v === 'packets') return
    attempt(async () => {
      const [a, b, c] = await Promise.all([api(`/api/radios/${r}/stats?hours=${h}`), api(`/api/radios/${r}/findings?hours=${h}`), api(`/api/radios/${r}/graph?hours=${h}`)])
      if (r === rid) { st = a; fi = b; gr = c }
    })
  })
  $effect(() => { if (view === 'system') { const load = () => attempt(async () => { sys = await api('/api/diagnostics') }); load(); const t = setInterval(load, 10000); return () => clearInterval(t) } })
  $effect(() => { const r = rid, h = hours; if (r && view === 'rf') attempt(async () => { const x = await api(`/api/radios/${r}/rf?hours=${h}`); if (r === rid) rf = x }) })
  const span = (s: number | null) => (s == null ? '–' : s < 90 ? s + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : s < 172800 ? (s / 3600).toFixed(1) + ' h' : Math.round(s / 86400) + ' d')
  const bytes = (n: number) => (n < 1048576 ? Math.round(n / 1024) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(1) + ' GB')
  // a line chart as an SVG path: points [x, y] scaled into a 600 by 120 box; gaps where there is no value
  function line(points: (number | null)[], lo: number, hi: number): string {
    let d = '', pen = false
    points.forEach((v, i) => { if (v == null) { pen = false; return } const x = (i / Math.max(1, points.length - 1)) * 600, y = 115 - ((Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)) * 110; d += (pen ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1); pen = true })
    return d
  }
  // every list and table here sorts by any of what it shows; each starts in the order the server gives
  const LEVEL: Record<string, number> = { ok: 0, info: 0, attention: 1, warn: 1, degraded: 2, bad: 2 }
  const findSort = sorter<any>('monitor-findings', {
    level: { label: 'Severity', get: (f) => LEVEL[f.level] ?? 0, kind: 'number' },
    title: { label: 'Finding', get: (f) => f.title },
    node: { label: 'Node', get: (f) => (f.node_id ? nodeName(rid, f.node_id) : null) },
    why: { label: 'Explanation', get: (f) => f.why },
    try: { label: 'Suggestion', get: (f) => f.try },
  }, 'level', 'desc')
  // nodes by hop count: the rings follow the hop count (either way), the nodes in each ring the choice
  const hopSort = sorter<any>('monitor-hops', {
    hops: { label: 'Hops', get: (n) => n.hops, kind: 'number' },
    name: { label: 'Name', get: (n) => nodeName(rid, n.node_id) },
    snr: { label: 'SNR', get: (n) => n.snr, kind: 'number' },
  }, 'hops')
  const kindSort = sorter<any>('monitor-types', {
    kind: { label: 'Type', get: (k) => k.kind },
    count: { label: 'Packets', get: (k) => k.count, kind: 'number' },
  }, 'count', 'desc')
  const byNodeSort = sorter<any>('monitor-by-node', {
    name: { label: 'Node', get: (n) => nodeName(rid, n.node_id) },
    count: { label: 'Packets', get: (n) => n.count, kind: 'number' },
    duplicates: { label: 'Duplicates', get: (n) => n.duplicates, kind: 'number' },
    bytes: { label: 'Bytes', get: (n) => n.bytes, kind: 'number' },
  }, 'count', 'desc')
  const checkSort = sorter<any>('monitor-checks', {
    level: { label: 'Severity', get: (c) => LEVEL[c.level] ?? 0, kind: 'number' },
    text: { label: 'Check', get: (c) => c.text },
  }, 'level', 'desc')
  const diagSort = sorter<any>('monitor-radios', {
    radio: { label: 'Radio', get: (r) => r.label },
    type: { label: 'Type', get: (r) => r.protocol },
    state: { label: 'State', get: (r) => r.state || 'stopped' },
    up: { label: 'Connected for', get: (r) => r.connected_for_s, kind: 'number' },
    last: { label: 'Last packet', get: (r) => r.last_packet_s, kind: 'number' },
    packets: { label: 'Packets (5 min)', get: (r) => r.packets_5min, kind: 'number' },
    sent: { label: 'Sent (5 min)', get: (r) => r.sent_5min, kind: 'number' },
    nodes: { label: 'Nodes', get: (r) => r.nodes, kind: 'number' },
    restarts: { label: 'Driver restarts', get: (r) => r.restarts, kind: 'number' },
    memory: { label: 'Memory', get: (r) => r.process?.rss_mb, kind: 'number' },
    threads: { label: 'Threads', get: (r) => r.process?.threads, kind: 'number' },
    files: { label: 'Open files', get: (r) => r.process?.files, kind: 'number' },
  }, 'radio')
  const rfSort = sorter<any>('monitor-rf', {
    node: { label: 'Node', get: (n) => who(n.node_id) },
    packets: { label: 'Packets', get: (n) => n.packets, kind: 'number' },
    now: { label: 'SNR now', get: (n) => n.last_snr, kind: 'number' },
    snr: { label: 'SNR average', get: (n) => n.snr, kind: 'number' },
    range: { label: 'Range', get: (n) => n.snr_min, kind: 'number' },
    rssi: { label: 'RSSI average', get: (n) => n.rssi, kind: 'number' },
    hops: { label: 'Hops', get: (n) => n.hops, kind: 'number' },
    last: { label: 'Last heard', get: (n) => n.last, kind: 'time' },
  }, 'packets', 'desc')
  const pktSort = sorter<any>('monitor-packets', {
    t: { label: 'Time', get: (p) => p.t, kind: 'time' },
    dir: { label: 'Direction', get: (p) => p.dir === 'tx', kind: 'flag' },
    kind: { label: 'Type', get: (p) => p.kind || '?' },
    from: { label: 'From', get: (p) => who(p.src) },
    to: { label: 'To', get: (p) => who(p.dst) },
    channel: { label: 'Ch', get: (p) => p.channel, kind: 'number' },
    hops: { label: 'Hops', get: (p) => p.hops, kind: 'number' },
    snr: { label: 'SNR', get: (p) => p.snr, kind: 'number' },
    rssi: { label: 'RSSI', get: (p) => p.rssi, kind: 'number' },
    size: { label: 'Bytes', get: (p) => p.size, kind: 'number' },
    via: { label: 'Via', get: (p) => (p.via === 'mqtt' ? 'MQTT' : '') },
  }, 't')
  // which nodes the page is about: everyone heard, or only the Personal ones, the Team's, or both (set in each
  // node's details: Personal and Team); kept on this device
  const WHOSE: [string, string][] = [['all', 'Everyone on the mesh'], ['owned', 'Personal nodes'], ['team', 'Team nodes'], ['mine', 'Personal and team nodes']]
  const whose = $derived(prefs.statsNodes || 'all')
  function ours(id: string | null | undefined) {
    if (whose === 'all') return true
    if (!id || id === '^all') return false
    const n = findNode(rid, id)
    return !!n && (whose === 'owned' ? !!n.owned : whose === 'team' ? !!n.team : !!n.owned || !!n.team)
  }
  const grShown = $derived(gr.filter((n) => ours(n.node_id)))
  const rfNodes = $derived(rf ? rfSort.sort(rf.nodes.filter((n: any) => ours(n.node_id))) : [])
  const hopNodes = $derived(hopSort.sort(grShown))
  // a dot's tooltip on the mesh picture, as one whole phrase
  function dotTitle(n: any): string {
    const name = who(n.node_id)
    if (n.hops === 0) return n.snr != null ? `${name}: direct, ${n.snr} dB, ${n.packets} packets` : `${name}: direct, ${n.packets} packets`
    return n.hops === 1 ? `${name}: 1 hop, ${n.packets} packets` : `${name}: ${n.hops} hops, ${n.packets} packets`
  }
  const snrColor = (v: number | null) => (v == null ? 'var(--soft)' : v >= 5 ? 'var(--ok)' : v >= 0 ? '#84cc16' : v >= -7 ? '#d97706' : 'var(--bad)')
  // the mesh as a picture: this radio in the middle, nodes on rings by hop count
  const plot = $derived.by(() => {
    const out: { x: number; y: number; n: any }[] = [], byHop: Record<number, any[]> = {}
    for (const n of grShown.slice(0, 160)) (byHop[Math.min(n.hops, 5)] ||= []).push(n)
    for (const [h, list] of Object.entries(byHop)) list.forEach((n, i) => { const a = (i / list.length) * 2 * Math.PI + Number(h) * 0.5, r = 45 + Number(h) * 42; out.push({ x: 300 + r * Math.cos(a), y: 270 + r * Math.sin(a), n }) })
    return out
  })
  const HEALTH: Record<string, [string, string]> = { ok: ['Healthy', 'var(--ok)'], attention: ['Needs attention', '#b7791f'], degraded: ['Degraded', 'var(--bad)'] }
  const peak = (rows: any[]) => Math.max(1, ...rows.map((r) => r.count ?? r))
  const rings = $derived([...new Set(grShown.map((n) => n.hops))].sort((a, b) => (hopSort.key === 'hops' && hopSort.dir === 'desc' ? b - a : a - b)))
  // radios hidden on this device stay out of Monitor too (as on the map and in the inbox)
  const radios = $derived(app.radios.filter((r) => !prefs.hiddenRadios.includes(r.id)))
  $effect(() => { if ((!rid || !radios.some((r) => r.id === rid)) && radios.length) rid = radios[0].id })
  $effect(() => { if (rid) attempt(async () => { older = await api(`/api/radios/${rid}/packets?limit=300`) }) })
  const rows = $derived.by(() => {
    const seen = new Set<number>(), out: any[] = []
    for (const p of [...app.packets.filter((p) => p.radio_id === rid), ...older]) if (!seen.has(p.id)) { seen.add(p.id); out.push(p) }
    return out.sort((a, b) => b.id - a.id)
  })
  const kinds = $derived([...new Set(rows.map((p) => p.kind || '?'))].sort())
  const counts = $derived(rows.reduce((m: Record<string, number>, p) => ((m[p.kind || '?'] = (m[p.kind || '?'] || 0) + 1), m), {}))
  const match = (p: any) => { const q = find.trim().toLowerCase(); return !q || [p.kind, p.src, p.dst, who(p.src), who(p.dst), p.packet_id, JSON.stringify(p.info || '')].some((x) => String(x ?? '').toLowerCase().includes(q)) }
  // the radio's own reports to this computer (its battery and air time, about once a minute, over the cable): received
  // from the radio itself with no signal, hops or relay, so never on the air. Hidden unless asked for.
  const myId = $derived((app.radios.find((r) => r.id === rid) as any)?.status?.me?.id || '')
  const local = (p: any) => p.dir === 'rx' && !!myId && p.src === myId && p.snr == null && p.rssi == null && p.hops == null
  let showLocal = $state(false)
  const localCount = $derived(rows.filter(local).length)
  const live = $derived(pktSort.sort(rows.filter((p) => (showLocal || !local(p)) && (!kind || (p.kind || '?') === kind) && (!dir || p.dir === dir) && (whose === 'all' || ours(p.src) || ours(p.dst)) && match(p))).slice(0, 600))
  const shown = $derived(paused ? pktSort.sort(frozen) : live)
  function saveCsv() {
    // node names are set by anyone on the mesh: a leading = + - @ would run as a formula in a spreadsheet
    const q = (x: unknown) => { let v = String(x ?? ''); if (typeof x === 'string' && /^[=+\-@\t\r]/.test(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"' }
    const text = 'time_utc,direction,type,from,from_name,to,channel,hops,snr_db,rssi_dbm,bytes,via,packet_id\n' + shown.map((p) => [new Date(p.t * 1000).toISOString(), p.dir, p.kind, p.src, who(p.src), p.dst, p.channel, p.hops, p.snr, p.rssi, p.size, p.via, p.packet_id].map(q).join(',')).join('\n') + '\n'
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' })); a.download = 'packets.csv'; a.click()
  }
  const who = (id: string | null) => (!id ? '' : id === '^all' ? 'Everyone' : nodeName(rid, id))
</script>

<div class="page">
  <div class="row" style="flex-wrap:wrap">
    <select bind:value={rid} style="width:auto" aria-label="Radio">{#each radios as r}<option value={r.id}>{r.label}</option>{/each}</select>
    {#each [['findings', 'Health'], ['system', 'Diagnostics'], ['stats', 'Statistics'], ['rf', 'RF'], ['graph', 'Graph'], ['packets', 'Sniffer']] as [id, title]}<button class:on={view === id} onclick={() => (view = id as typeof view)}>{title}</button>{/each}
    {#if view !== 'packets' && view !== 'system'}<select bind:value={hours} style="width:auto" aria-label="Period"><option value={1}>Last hour</option><option value={6}>Last 6 hours</option><option value={24}>Last 24 hours</option><option value={168}>Last 7 days</option></select>{/if}
    {#if view !== 'system'}<select value={whose} onchange={(e) => (prefs.statsNodes = e.currentTarget.value)} style="width:auto" aria-label="Which nodes">{#each WHOSE as [id, title]}<option value={id}>{title}</option>{/each}</select>{/if}
  </div>
  {#if whose !== 'all' && view !== 'system'}
    <p class="small soft whose">Showing {WHOSE.find((w) => w[0] === whose)?.[1].toLowerCase()} only{view === 'stats' || view === 'findings' ? '; the totals, charts and health are for everything this radio heard' : view === 'rf' ? '; the charts are for everything this radio heard' : ''}.
      {#if view !== 'packets' && !grShown.length && !(rf?.nodes || []).some((n: any) => ours(n.node_id))}None were heard in this period. Mark a node as Personal or Team in its details (on the map, or wherever its name is shown).{/if}</p>
  {/if}
  {#if view === 'findings' && fi}
    <div class="card row"><span class="grow"><strong style="color:{HEALTH[fi.health][1]}">{HEALTH[fi.health][0]}</strong>
      <span class="small soft"> · <span>Based on {fi.checked.packets} packets and {fi.checked.nodes} nodes over {fi.checked.hours} h. These are indications with supporting evidence, not definitive diagnoses.</span></span></span>{#if fi.findings.length > 1}<SortPick s={findSort} />{/if}</div>
    {#each findSort.sort(fi.findings.filter((f: any) => !f.node_id || ours(f.node_id))) as f}
      <div class="card finding" style="border-left:5px solid {HEALTH[f.level][1]}">
        <strong>{f.title}</strong>{#if f.node_id} · <button class="link" translate="no" onclick={() => (app.nodeBox = { radio: rid, node: f.node_id })}>{nodeName(rid, f.node_id)}</button>{/if}
        <div class="small">{f.why}</div><div class="small soft">{f.try}</div>
      </div>
    {:else}<p class="soft">No issues found.</p>{/each}
    <div class="row"><h3 class="grow" style="margin:0">Nodes by hop count</h3>{#if gr.length > 1}<SortPick s={hopSort} />{/if}</div>
    <div class="card small">
      {#each rings as h}
        <div class="ring"><strong>{h === 0 ? 'Heard directly' : h === 1 ? '1 hop away' : `${h} hops away`}</strong> ({grShown.filter((n) => n.hops === h).length}):
          {#each hopNodes.filter((n) => n.hops === h).slice(0, 40) as n}<button class="link node" translate="no" onclick={() => (app.nodeBox = { radio: rid, node: n.node_id })}>{nodeName(rid, n.node_id)}{n.snr != null ? ` (${n.snr} dB)` : ''}</button>{/each}</div>
      {:else}<span class="soft">Nothing heard in this period.</span>{/each}
    </div>
  {:else if view === 'stats' && st}
    <div class="card small">{st.mqtt ? `${st.received} packets heard (${st.direct} direct, ${st.relayed} relayed, ${st.mqtt} via MQTT), ${st.sent} sent, in ${st.hours} h.` : `${st.received} packets heard (${st.direct} direct, ${st.relayed} relayed), ${st.sent} sent, in ${st.hours} h.`}</div>
    <div class="grid">
      <div class="card small"><h3>Per hour</h3><div class="bars tall">{#each st.per_hour as n}<span style="height:{(n / peak(st.per_hour)) * 100}%" title={n + ' packets'}></span>{/each}</div></div>
      <div class="card small"><div class="row"><h3 class="grow">By type</h3>{#if st.kinds.length > 1}<SortPick s={kindSort} />{/if}</div>{#each kindSort.sort(st.kinds) as k}<div class="bar"><span class="lbl">{k.kind}</span><span class="fill" style="width:{(k.count / peak(st.kinds)) * 60}%"></span> {k.count}</div>{/each}</div>
      <div class="card small"><h3>Signal-to-noise ratio (dB)</h3><div class="bars tall">{#each st.snr as b}<span style="height:{(b.count / peak(st.snr)) * 100}%" title={`${b.from} dB: ${b.count}`}></span>{/each}</div><div class="row soft"><span class="grow">−20</span><span>+12</span></div></div>
      <div class="card small"><h3>Signal strength (dBm)</h3><div class="bars tall">{#each st.rssi as b}<span style="height:{(b.count / peak(st.rssi)) * 100}%" title={`${b.from} dBm: ${b.count}`}></span>{/each}</div><div class="row soft"><span class="grow">−130</span><span>−40</span></div></div>
    </div>
    <div class="card small"><div class="row"><h3 class="grow">By node</h3>{#if st.nodes.length > 1}<SortPick s={byNodeSort} />{/if}</div>
      {#each byNodeSort.sort(st.nodes.filter((n: any) => ours(n.node_id))) as n}<div class="bar"><button class="link lbl ellipsis" translate="no" onclick={() => (app.nodeBox = { radio: rid, node: n.node_id })}>{nodeName(rid, n.node_id)}</button><span class="fill" style="width:{(n.count / peak(st.nodes)) * 50}%"></span> <span>{n.count}</span>{#if n.duplicates} <span>{`(${n.duplicates} duplicates)`}</span>{/if} · <span>{`${n.bytes} bytes`}</span></div>{/each}</div>
  {:else if view === 'system' && sys}
    <div class="grid">
      <div class="card"><h3>Server</h3>
        <div class="kv"><span>Version</span><strong>{sys.version}</strong><span>Up for</span><strong>{span(sys.uptime_s)}</strong><span>Connection</span><strong>{sys.https ? 'HTTPS' : 'HTTP (not encrypted)'}</strong>
          <span>Pages open</span><strong>{sys.pages_open}</strong><span>Plugins enabled</span><strong>{sys.plugins_enabled}</strong><span>Position</span><strong>{sys.position ? `${sys.position.source}, ${span(sys.position.age_s)} old` : 'none'}</strong>
          <span>System</span><strong>{sys.system}, Python {sys.python}</strong></div></div>
      <div class="card"><h3>Storage</h3>
        <div class="kv"><span>Database</span><strong>{bytes(sys.database_bytes)} (schema {sys.schema})</strong><span>Free disk space</span><strong class:bad={sys.disk_free_bytes < 1073741824}>{bytes(sys.disk_free_bytes)} of {bytes(sys.disk_total_bytes)}</strong>
          <span>Stored map tiles</span><strong>{sys.tile_cache.tiles.toLocaleString(locale())} ({bytes(sys.tile_cache.bytes)})</strong>
          {#each Object.entries(sys.tables) as [t, n]}<span>{t}</span><strong>{(n as number).toLocaleString(locale())} rows</strong>{/each}</div></div>
    </div>
    <div class="card"><div class="row"><h3 class="grow">Checks</h3>{#if sys.checks.length > 1}<SortPick s={checkSort} />{/if}</div>
      {#each checkSort.sort(sys.checks) as c}<div class="check {c.level}">{c.level === 'bad' ? '✖' : c.level === 'warn' ? '⚠' : 'ℹ'} {c.text}</div>{:else}<div class="check ok">✔ No problems found.</div>{/each}</div>
    <div class="card table" style="min-height:0"><table class="small">
      <thead><tr>{#each Object.keys(diagSort.cols) as k (k)}<SortTh s={diagSort} key={k} />{/each}</tr></thead>
      <tbody>{#each diagSort.sort(sys.radios) as r (r.id)}
        <tr><td><span class="chip" style="background:{radioColor(r.id)}">{r.label}</span></td><td>{r.protocol}</td><td class:bad={r.state === 'error'} title={r.error || ''}>{r.state || 'stopped'}</td><td>{span(r.connected_for_s)}</td>
          <td>{r.last_packet_s == null ? 'never' : span(r.last_packet_s) + ' ago'}</td><td>{r.packets_5min}</td><td>{r.sent_5min}</td><td>{r.nodes}</td><td class:bad={r.restarts > 3}>{r.restarts}</td>
          <td>{r.process ? r.process.rss_mb + ' MB' : '–'}</td><td>{r.process?.threads ?? '–'}</td><td>{r.process?.files ?? '–'}</td></tr>{/each}</tbody></table></div>
    <p class="small soft">Refreshes every 10 seconds. Each radio runs in its own driver process, which is restarted if it stops or exceeds its limits.</p>
  {:else if view === 'rf' && rf}
    <div class="grid">
      <div class="card"><h3>Signal-to-noise ratio over time</h3>
        <svg viewBox="0 0 600 120" class="chart" role="img" aria-label="SNR over time">
          <line x1="0" x2="600" y1={115 - ((0 + 20) / 32) * 110} y2={115 - ((0 + 20) / 32) * 110} class="axis" />
          <path d={line(rf.series.map((b: any) => b.snr_max), -20, 12)} class="thin" /><path d={line(rf.series.map((b: any) => b.snr_min), -20, 12)} class="thin" />
          <path d={line(rf.series.map((b: any) => b.snr), -20, 12)} class="main" /></svg>
        <div class="small soft">Average (bold), best and worst per interval, −20 to 12 dB. The line across is 0 dB. Overall average {rf.snr ?? '–'} dB; weakest packet {rf.margin ?? '–'} dB.</div></div>
      <div class="card"><h3>Received signal strength over time</h3>
        <svg viewBox="0 0 600 120" class="chart" role="img" aria-label="RSSI over time"><path d={line(rf.series.map((b: any) => b.rssi), -130, -40)} class="main" /></svg>
        <div class="small soft">Average RSSI per interval, −130 to −40 dBm.</div></div>
      <div class="card"><h3>Packets heard over time</h3>
        <div class="bars">{#each rf.series as b}<span style="height:{(b.count / Math.max(1, ...rf.series.map((x: any) => x.count))) * 100}%" title={`${b.count} packets`}></span>{/each}</div>
        <div class="small soft">{rf.packets.toLocaleString(locale())} packets with a signal reading in {rf.hours} h.</div></div>
      {#each Object.entries(rf.own) as [key, pts]}
        <div class="card"><h3>This radio: {key}</h3>
          <svg viewBox="0 0 600 120" class="chart" role="img" aria-label={key}><path d={line((pts as number[][]).map((p) => p[1]), Math.min(...(pts as number[][]).map((p) => p[1]), 0), Math.max(...(pts as number[][]).map((p) => p[1]), 1))} class="main" /></svg>
          <div class="small soft">Latest {(pts as number[][]).at(-1)?.[1]} · {(pts as number[][]).length} readings reported by the radio.</div></div>
      {/each}
    </div>
    <div class="row small"><strong>By node</strong></div>
    <div class="card table" style="min-height:0"><table class="small">
      <thead><tr>{#each Object.keys(rfSort.cols) as k (k)}<SortTh s={rfSort} key={k} />{/each}</tr></thead>
      <tbody>{#each rfNodes as n (n.node_id)}
        <tr onclick={() => (app.nodeBox = { radio: rid, node: n.node_id })}><td class="ellipsis">{who(n.node_id)}</td><td>{n.packets}</td><td style="color:{snrColor(n.last_snr)}">{n.last_snr ?? '–'}</td><td style="color:{snrColor(n.snr)};font-weight:600">{n.snr ?? '–'}</td>
          <td>{n.snr_min ?? '–'} to {n.snr_max ?? '–'}</td><td>{n.rssi ?? '–'}</td><td>{n.hops == null ? '–' : n.hops === 0 ? 'direct' : n.hops}</td><td>{clock(n.last)}</td></tr>
      {:else}<tr><td colspan="8" class="soft">No packets with a signal reading in this period.</td></tr>{/each}</tbody></table></div>
  {:else if view === 'graph'}
    <div class="card"><h3>Mesh around {radioLabel(rid)}</h3>
      <svg viewBox="0 0 600 540" class="mesh" role="img" aria-label="Nodes by hop count">
        {#each [1, 2, 3, 4, 5, 6] as k}<circle cx="300" cy="270" r={45 + (k - 1) * 42} class="ringline" /><text x={300 + 45 + (k - 1) * 42 + 3} y="266" class="ringtext">{k === 1 ? 'direct' : k === 6 ? '5+ hops' : k === 2 ? '1 hop' : `${k - 1} hops`}</text>{/each}
        {#each plot as d (d.n.node_id)}<line x1="300" y1="270" x2={d.x} y2={d.y} class="edge" style="opacity:{d.n.hops === 0 ? 0.5 : 0.12}" />{/each}
        {#each plot as d (d.n.node_id)}
          <g class="dotg" onclick={() => (app.nodeBox = { radio: rid, node: d.n.node_id })} role="button" tabindex="0" onkeydown={(e) => e.key === 'Enter' && (app.nodeBox = { radio: rid, node: d.n.node_id })}>
            <circle cx={d.x} cy={d.y} r={Math.min(11, 4 + Math.sqrt(d.n.packets))} fill={d.n.hops === 0 ? snrColor(d.n.snr) : 'var(--accent)'} stroke="var(--panel)" stroke-width="1.5"><title>{dotTitle(d.n)}</title></circle>
            {#if plot.length <= 40}<text x={d.x + 9} y={d.y + 4} class="nodetext">{who(d.n.node_id).slice(0, 14)}</text>{/if}</g>
        {/each}
        <rect x="290" y="260" width="20" height="20" rx="4" fill="var(--ink)" /><text x="300" y="300" text-anchor="middle" class="nodetext">this radio</text>
      </svg>
      <div class="small soft">{grShown.length} nodes in {hours} h. Ring = fewest hops a node was heard through; dot size = packets heard; direct nodes are colored by signal (green strong, red weak). Select a node for details.{#if gr.length > 160} <span>Showing the 160 most active.</span>{/if}</div></div>
  {:else if view === 'packets'}
  <div class="row" style="flex-wrap:wrap">
    <select bind:value={kind} style="width:auto" aria-label="Packet type"><option value="">All types ({rows.length})</option>{#each kinds as k}<option value={k}>{k} ({counts[k]})</option>{/each}</select>
    <select bind:value={dir} style="width:auto" aria-label="Direction"><option value="">Both directions</option><option value="rx">Received</option><option value="tx">Sent</option></select>
    <input bind:value={find} placeholder="Filter by node, type, ID or content" aria-label="Filter" style="max-width:18em" />
    <button class:on={paused} onclick={() => { frozen = live; paused = !paused }} title="Freeze the list while new packets keep being stored">{paused ? '▶ Resume' : '⏸ Pause'}</button>
    <button onclick={saveCsv}>Save as CSV</button>
    {#if localCount}<label class="row small" title="The radio tells this computer its own battery and air time about once a minute, over the cable. These reports are not sent on the air."><input type="checkbox" bind:checked={showLocal} style="width:auto" /> Show this radio's own reports ({localCount}, not on the air)</label>{/if}
    <span class="small soft">{shown.length} shown. Heard on: <span class="chip" style="background:{radioColor(rid)}">{radioLabel(rid)}</span></span>
  </div>
  <div class="table card">
    <table class="small">
      <thead><tr><SortTh s={pktSort} key="t" /><SortTh s={pktSort} key="dir" label="↕" title="Direction" />{#each ['kind', 'from', 'to', 'channel', 'hops', 'snr', 'rssi', 'size', 'via'] as k (k)}<SortTh s={pktSort} key={k} />{/each}</tr></thead>
      <tbody>
        {#each shown as p (p.id)}
          <tr onclick={() => (open = open === p.id ? null : p.id)} class:tx={p.dir === 'tx'}>
            <td>{clock(p.t)}</td><td>{p.dir === 'tx' ? '↑' : '↓'}</td><td>{p.kind || '?'}</td><td class="ellipsis">{#if p.src && p.src !== '^all'}<NodeLink radio={rid} node={p.src} />{:else}{who(p.src)}{/if}</td><td class="ellipsis">{#if p.dst && p.dst !== '^all'}<NodeLink radio={rid} node={p.dst} />{:else}{who(p.dst)}{/if}</td>
            <td>{p.channel ?? ''}</td><td>{p.hops ?? ''}</td><td>{p.snr ?? ''}</td><td>{p.rssi ?? ''}</td><td>{p.size ?? ''}</td><td>{local(p) ? 'this radio' : p.via === 'mqtt' ? 'MQTT' : ''}</td>
          </tr>
          {#if open === p.id}<tr><td colspan="11"><pre>{JSON.stringify({ packet_id: p.packet_id, from: p.src, to: p.dst, hop_limit: p.hop_limit, ...p.info }, null, 1)}</pre></td></tr>{/if}
        {:else}<tr><td colspan="11" class="soft">Nothing heard yet.</td></tr>{/each}
      </tbody>
    </table>
  </div>
  {/if}
</div>

<style>
  .page { flex: 1; display: flex; flex-direction: column; gap: 0.6em; padding: 1em; min-width: 0; overflow-y: auto; }
  button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  .link { border: 0; background: none; color: var(--accent); padding: 0; text-align: left; } .node { margin: 0 0.5em 0 0; } .ring { margin: 0.3em 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(16em, 1fr)); gap: 0.6em; }
  .bars { display: flex; align-items: flex-end; gap: 1px; height: 5em; } .bars span { flex: 1; background: var(--accent); min-height: 1px; }
  .bar { display: flex; align-items: center; gap: 0.4em; margin: 0.15em 0; } .lbl { width: 11em; flex: none; } .fill { height: 0.8em; background: var(--accent); border-radius: 2px; min-width: 2px; }
  .kv { display: grid; grid-template-columns: auto 1fr; gap: 0.2em 1em; } .kv span { color: var(--soft); }
  .check { padding: 0.2em 0; } .check.bad { color: var(--bad); font-weight: 600; } .check.warn { color: #b7791f; } .check.ok { color: var(--ok); }
  .chart { width: 100%; height: 7em; display: block; } .main { fill: none; stroke: var(--accent); stroke-width: 2.5; } .thin { fill: none; stroke: var(--accent); stroke-width: 1; opacity: 0.4; } .axis { stroke: var(--line); stroke-dasharray: 4 3; }
  .mesh { width: 100%; max-height: 70vh; } .ringline { fill: none; stroke: var(--line); } .ringtext { font-size: 9px; fill: var(--soft); } .edge { stroke: var(--soft); }
  .nodetext { font-size: 10px; fill: var(--ink); } .dotg { cursor: pointer; }
  .table { flex: 1; overflow: auto; padding: 0; min-height: 20em; }
  table { border-collapse: collapse; width: 100%; } table :global(th) { position: sticky; top: 0; background: var(--panel); text-align: left; }
  table :global(th), td { padding: 0.25em 0.6em; border-bottom: 1px solid var(--line); white-space: nowrap; max-width: 14em; }
  tr.tx { color: var(--accent); } tbody tr { cursor: pointer; } pre { margin: 0; white-space: pre-wrap; }
</style>
