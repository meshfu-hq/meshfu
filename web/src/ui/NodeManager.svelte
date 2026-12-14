<script lang="ts">
  // Node manager (Network): this server's own nodes and the team's in one list, with what needs looking at flagged: not
  // heard for a while, a low battery, a weak signal, no position. Firmware is shown where a radio reports it; Meshtastic
  // nodes do not send their firmware version on their own (it comes with remote settings, a later step).
  import { app, radioLabel, nodeName, say } from '../lib/state.svelte'
  import { prefs } from '../lib/prefs.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import BulkRemote from './BulkRemote.svelte'

  const WHOSE: [string, string][] = [['mine', 'Personal and team nodes'], ['owned', 'Personal nodes'], ['team', 'Team nodes'], ['all', 'Every node heard']]
  const whose = $derived(prefs.nodeMgrWho || 'mine')
  const quietH = $derived(Number(prefs.nodeMgrQuietH) || 6), lowBatt = $derived(Number(prefs.nodeMgrLowBatt) || 20)
  const now = $derived(Date.now() / 1000)
  const NOT_NODES = ['adsb', 'ais']                   // aircraft and ships are not nodes to manage
  const all = $derived(Object.entries(app.nodes || {}).flatMap(([rid, list]) => {
    const r = app.radios.find((x) => x.id === rid)
    if (!r || NOT_NODES.includes(r.protocol)) return []
    const me = (r as any)?.status?.me?.id
    return (list as any[]).filter((n) => n.node_id !== me).map((n) => ({ ...n, radio_id: rid }))
  }))
  const chosen = $derived(all.filter((n) => whose === 'all' || (whose === 'owned' ? !!n.owned : whose === 'team' ? !!n.team : !!n.owned || !!n.team)))
  // what needs looking at, worst first
  function issues(n: any): string[] {
    const out: string[] = []
    const ago = n.last_heard ? now - n.last_heard : Infinity
    if (ago > quietH * 3600) out.push(n.last_heard ? `Not heard for ${span(ago)}` : 'Never heard')
    if (n.battery != null && n.battery <= 100 && n.battery < lowBatt) out.push(`Battery ${Math.round(n.battery)}%`)
    if (n.snr != null && n.hops === 0 && n.snr < -10) out.push(`Weak signal (${n.snr} dB)`)
    if (n.lat == null && !n.pin_lat) out.push('No position')
    return out
  }
  const span = (s: number) => (s < 5400 ? Math.round(s / 60) + ' min' : s < 172800 ? Math.round(s / 3600) + ' h' : Math.round(s / 86400) + ' days')
  const power = (n: any) => (n.battery == null ? '–' : n.battery > 100 ? 'Powered' : Math.round(n.battery) + '%')
  const sort = sorter<any>('node-manager', {
    issues: { label: 'Needs a look', get: (n) => issues(n).length, kind: 'number' },
    name: { label: 'Node', get: (n) => nodeName(n.radio_id, n.node_id) },
    group: { label: 'Group', get: (n) => (n.owned ? 'Personal' : n.team ? 'Team' : '') },
    radio: { label: 'Radio', get: (n) => radioLabel(n.radio_id) },
    hw: { label: 'Hardware', get: (n) => n.hw || '' },
    role: { label: 'Role', get: (n) => n.role || '' },
    battery: { label: 'Battery', get: (n) => n.battery, kind: 'number' },
    voltage: { label: 'Voltage', get: (n) => n.voltage, kind: 'number' },
    heard: { label: 'Last heard', get: (n) => n.last_heard, kind: 'time' },
    snr: { label: 'SNR', get: (n) => n.snr, kind: 'number' },
    hops: { label: 'Hops', get: (n) => n.hops, kind: 'number' },
    pos: { label: 'Position', get: (n) => n.pos_time, kind: 'time' },
    fw: { label: 'Firmware', get: (n) => n.firmware || '' },
  }, 'issues', 'desc')
  const rows = $derived(sort.sort(chosen))
  // remote settings (administrators): nodes of a connected radio that can change other nodes' settings over the air
  const admin = $derived(app.me?.role === 'admin')
  const remoteOk = (rid: string) => { const r: any = app.radios.find((x) => x.id === rid); return !!r && (r.about?.extras || []).includes('remote_set') && r.status?.state === 'connected' }
  let picked = $state<string[]>([]), bulk = $state(false)
  const keyOf = (n: any) => n.radio_id + '|' + n.node_id
  const targets = $derived(rows.filter((n) => picked.includes(keyOf(n))).map((n) => ({ radio_id: n.radio_id, node_id: n.node_id })))
  const flip = (n: any, on: boolean) => { picked = on ? [...new Set([...picked, keyOf(n)])] : picked.filter((k) => k !== keyOf(n)) }
  const pickable = $derived(rows.filter((n) => remoteOk(n.radio_id)))
  // the key a node must list as an admin key before this radio may change its settings: the radio's own public key
  const adminKeys = $derived(app.radios.filter((r: any) => (r.about?.extras || []).includes('remote_set')).map((r: any) => {
    const me = r.status?.me?.id, own = (app.nodes?.[r.id] || []).find((n: any) => n.node_id === me)
    return { id: r.id, key: own?.public_key || '' }
  }).filter((x) => x.key))
  let showKeys = $state(false)
  const copy = (k: string) => navigator.clipboard?.writeText(k).then(() => say('Key copied.'), () => say(k))
  const needing = $derived(chosen.filter((n) => issues(n).length).length)
  const hwCount = $derived(Object.entries(chosen.reduce((m: Record<string, number>, n) => ((m[n.hw || 'Unknown'] = (m[n.hw || 'Unknown'] || 0) + 1), m), {})).sort((a, b) => b[1] - a[1]))
</script>

<div class="page">
  <h2>{t('Node manager')}</h2>
  <p class="small soft">Your nodes in one list, with what needs a look first. Mark a node as Personal or Team in its details (click its name, on the map or anywhere it is shown). Administrators can change nodes' settings over the air: one node from its details, or several at once by ticking them.</p>
  <div class="row wrap">
    <select value={whose} onchange={(e) => (prefs.nodeMgrWho = e.currentTarget.value)} aria-label="Which nodes" style="width:auto">{#each WHOSE as [id, title]}<option value={id}>{title}</option>{/each}</select>
    <label class="row small">Not heard after <input type="number" min="1" max="720" value={quietH} onchange={(e) => (prefs.nodeMgrQuietH = Math.max(1, Math.min(720, +e.currentTarget.value || 6)))} style="width:4.5em" aria-label="Hours before a node counts as not heard" /> h</label>
    <label class="row small">Low battery below <input type="number" min="1" max="99" value={lowBatt} onchange={(e) => (prefs.nodeMgrLowBatt = Math.max(1, Math.min(99, +e.currentTarget.value || 20)))} style="width:4em" aria-label="Battery percentage counted as low" /> %</label>
  </div>
  <div class="row wrap figs">
    <div class="card fig"><strong>{chosen.length}</strong><span class="small soft">nodes</span></div>
    <div class="card fig" class:warn={needing}><strong>{needing}</strong><span class="small soft">need a look</span></div>
    <div class="card fig"><strong>{chosen.filter((n) => n.last_heard && now - n.last_heard < 3600).length}</strong><span class="small soft">heard in the last hour</span></div>
  </div>

  {#if admin && pickable.length}
    <div class="row wrap small">
      <span class="soft">Remote settings: tick nodes, then</span>
      <button onclick={() => (bulk = true)} disabled={!targets.length}>Change {targets.length || ''} chosen node{targets.length === 1 ? '' : 's'}…</button>
      {#if targets.length}<button onclick={() => (picked = [])}>Clear</button>{/if}
    </div>
  {/if}
  {#if bulk && targets.length}<BulkRemote {targets} done={() => (bulk = false)} />{/if}
  {#if admin && adminKeys.length}
    <details class="card keys" bind:open={showKeys}>
      <summary>Admin key to put on your nodes</summary>
      <p class="small soft">A node takes settings over the air only from a radio whose public key it lists as an admin key. In the Meshtastic app, connected to the node: Settings, Security, Admin key. Paste the key below there and save. See Help, Managing your nodes.</p>
      {#each adminKeys as k (k.id)}<div class="row wrap small"><span class="soft">{radioLabel(k.id)}:</span> <code class="key">{k.key}</code> <button class="mini" onclick={() => copy(k.key)}>Copy</button></div>{/each}
    </details>
  {/if}

  <div class="card">
    {#if rows.length}
      <div class="scroll"><table class="small">
        <thead><tr>{#if admin && pickable.length}<th><input type="checkbox" aria-label="Choose every node that can be changed" checked={pickable.length > 0 && pickable.every((n) => picked.includes(keyOf(n)))} onchange={(e) => (picked = e.currentTarget.checked ? pickable.map(keyOf) : [])} style="width:auto" /></th>{/if}{#each Object.keys(sort.cols) as k (k)}<SortTh s={sort} key={k} />{/each}</tr></thead>
        <tbody>
          {#each rows as n (n.radio_id + '|' + n.node_id)}
            {@const why = issues(n)}
            <tr class:warn={why.length} onclick={() => (app.nodeBox = { radio: n.radio_id, node: n.node_id })} title="Open the node's details">
              {#if admin && pickable.length}<td onclick={(e) => e.stopPropagation()}>{#if remoteOk(n.radio_id)}<input type="checkbox" checked={picked.includes(keyOf(n))} onchange={(e) => flip(n, e.currentTarget.checked)} aria-label={'Choose ' + nodeName(n.radio_id, n.node_id)} style="width:auto" />{/if}</td>{/if}
              <td>{#if why.length}<span class="flag">⚠ {why.join(' · ')}</span>{:else}<span class="ok">✓</span>{/if}</td>
              <td class="name">{n.icon ? n.icon + ' ' : ''}{nodeName(n.radio_id, n.node_id)}</td>
              <td>{n.owned ? 'Personal' : n.team ? 'Team' : ''}</td>
              <td>{radioLabel(n.radio_id)}</td>
              <td>{n.hw || '–'}</td><td>{n.role || '–'}</td>
              <td>{power(n)}</td><td>{n.voltage ? n.voltage.toFixed(2) + ' V' : '–'}</td>
              <td class="nowrap">{n.last_heard ? span(Math.max(0, now - n.last_heard)) + ' ago' : 'never'}</td>
              <td>{n.snr ?? '–'}</td><td>{n.hops == null ? '–' : n.hops === 0 ? 'direct' : n.hops}</td>
              <td class="nowrap">{n.pos_time ? span(Math.max(0, now - n.pos_time)) + ' old' : n.lat != null ? 'yes' : '–'}</td>
              <td class="soft">{n.firmware || 'not reported'}</td>
            </tr>
          {/each}
        </tbody>
      </table></div>
    {:else}<p class="soft">{whose === 'all' ? 'No nodes heard yet.' : 'No Personal or Team nodes yet. Mark a node as Personal or Team in its details.'}</p>{/if}
  </div>

  {#if hwCount.length}
    <div class="card">
      <h3>Hardware and firmware</h3>
      <p class="small soft">Meshtastic nodes do not send their firmware version on their own; it is asked for with remote settings, a later step. Until then this shows the hardware of each node, so you know which flasher fits it.</p>
      <div class="row wrap">{#each hwCount as [hw, n] (hw)}<span class="hwchip">{hw}: {n}</span>{/each}</div>
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; min-width: 0; }
  .page h2, .page h3 { margin: 0; } .wrap { flex-wrap: wrap; gap: 0.6em; align-items: center; }
  .figs .fig { display: flex; flex-direction: column; align-items: flex-start; padding: 0.5em 0.9em; min-width: 7em; } .figs strong { font-size: 1.5em; } .fig.warn strong { color: var(--bad); }
  .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } td { padding: 0.3em 0.4em; border-bottom: 1px solid var(--line, #8883); vertical-align: top; }
  tr { cursor: pointer; } tr:hover td { background: color-mix(in srgb, var(--accent) 7%, transparent); }
  tr.warn td:first-child { color: var(--bad); } .flag { white-space: normal; } .ok { color: var(--ok); }
  .nowrap { white-space: nowrap; } .name { font-weight: 600; min-width: 8em; }
  .keys summary { cursor: pointer; font-weight: 600; } .key { overflow-wrap: anywhere; user-select: all; }
  .hwchip { padding: 0.15em 0.6em; border-radius: 10px; background: var(--panel); border: 1px solid var(--line); color: var(--ink); }
</style>
