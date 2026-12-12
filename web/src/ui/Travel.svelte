<script lang="ts">
  // Packet travel: everything known about how one message got here (or went out), from /api/messages/{id}/travel.
  // Only what the radios report is shown: Meshtastic names the last node that relayed a message by the last two
  // characters of its number; a radio that reports a route (MeshCore's path, Reticulum) gives its hops.
  import NodeLink from './NodeLink.svelte'
  import { app, attempt, clock, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { coords, dist } from '../lib/prefs.svelte'
  import { showTravel } from '../lib/history.svelte'

  let { id, onclose }: { id: number; onclose: () => void } = $props()
  let tr = $state<any>(null), failed = $state(false)
  $effect(() => { const want = id; tr = null; failed = false; attempt(() => api(`/api/messages/${want}/travel`)).then((out) => { if (want === id) { tr = out || null; failed = !out } }) })

  const where = (p: any) => (p ? coords(p.lat, p.lon) : '')
  const km = (k: number | null | undefined) => (k == null ? '' : dist(k * 1000))
  const hopsText = (h: any) => (h.hops == null ? '' : h.hops === 0 ? 'Direct: no other node on the way' : h.hop_start != null ? `${h.hops} hops of the ${h.hop_start} allowed` : h.hops === 1 ? '1 hop' : `${h.hops} hops`)
  const signal = (h: any) => [h.snr != null ? `SNR ${h.snr} dB` : '', h.rssi != null ? `RSSI ${h.rssi} dBm` : ''].filter(Boolean).join(', ')
  const SETTINGS: Record<string, string> = { preset: 'Preset', region: 'Region', frequency: 'Frequency', bandwidth: 'Bandwidth', spread_factor: 'Spreading factor', coding_rate: 'Coding rate' }
  function onMap() {
    if (!tr?.points?.length) return
    showTravel(tr.points, tr.sender?.name || tr.sender?.node_id || '')
    app.tab = 'map'
    onclose()
  }
</script>

<div class="veil" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) onclose() }}>
  <div class="card box" role="dialog" aria-label="Packet travel">
    <div class="row">
      <h2 class="grow" style="margin:0">Packet travel</h2>
      <button onclick={onclose} aria-label="Close">×</button>
    </div>
    {#if failed}<p class="soft">That message is no longer kept.</p>
    {:else if !tr}<p class="soft">Loading…</p>
    {:else}
      {@const m = tr.message}
      <table>
        <tbody>
          <tr><th>Network</th><td><span class="chip" style="background:{radioColor(m.radio_id)}">{tr.network.radio}</span> <span>{tr.network.title}</span>{#if tr.network.channel}{' · '}<span translate="no">{tr.network.channel}</span>{/if}</td></tr>
          {#each Object.entries(tr.network.settings || {}) as [k, v]}<tr><th>{SETTINGS[k] || k}</th><td translate="no">{v}</td></tr>{/each}
          <tr><th>{m.direction === 'tx' ? 'Sent' : 'Sent by'}</th><td>
            {#if m.direction === 'tx'}<span>You</span>{:else if tr.sender?.node_id}<NodeLink radio={m.radio_id} node={tr.sender.node_id} name={tr.sender.name || ''} />{:else}<span translate="no">{tr.sender?.name || 'Unknown'}</span>{/if}{' · ' + clock(m.t)}</td></tr>
          <tr><th>From</th><td>{#if tr.sender?.position}<span translate="no">{where(tr.sender.position)}</span>
            {#if tr.sender.position.pin}<div class="soft small">A pinned place</div>{:else if tr.sender.position.server}<div class="soft small">This server's position</div>{:else if tr.sender.position.t}<div class="soft small">{`Position given ${clock(tr.sender.position.t)}`}</div>{/if}
            {:else}<span class="soft">Location not known</span>{/if}</td></tr>
        </tbody>
      </table>

      {#if m.direction === 'tx' && tr.delivery}
        <h3>Delivery</h3>
        <table><tbody>
          {#if tr.delivery.to}<tr><th>To</th><td><NodeLink radio={m.radio_id} node={tr.delivery.to.node_id} name={tr.delivery.to.name || ''} /></td></tr>
            {#if tr.delivery.to.km != null}<tr><th>Distance</th><td translate="no">{km(tr.delivery.to.km)}</td></tr>{/if}{/if}
          <tr><th>Status</th><td>{#if tr.delivery.ack === 'delivered'}<span>Delivered to the recipient</span>{:else if tr.delivery.ack === 'sent'}<span>Sent by the radio</span>{:else if tr.delivery.ack?.startsWith('failed')}<span class="bad">Not delivered</span> <span translate="no" class="small">{tr.delivery.ack.slice(8)}</span>{:else if tr.delivery.ack?.startsWith('waiting')}<span>Waiting for its key</span>{:else}<span>Waiting for the radio</span>{/if}</td></tr>
          {#if tr.delivery.seconds != null}<tr><th>Answered</th><td>{`after ${tr.delivery.seconds} seconds`}</td></tr>{/if}
        </tbody></table>
      {/if}

      {#if tr.heard.length}
        <h3>{tr.heard.length > 1 ? `Heard by ${tr.heard.length} of your radios` : 'Heard by'}</h3>
        {#each tr.heard as h, i (h.radio_id + i)}
          <div class="heard">
            <div class="row"><span class="chip" style="background:{radioColor(h.radio_id)}">{h.radio}</span><span class="grow soft small">{clock(h.t)}</span>{#if h.via === 'mqtt'}<span class="small">Over the internet (MQTT)</span>{/if}</div>
            <table><tbody>
              {#if hopsText(h)}<tr><th>Hops</th><td>{hopsText(h)}</td></tr>{/if}
              {#if signal(h)}<tr><th>Signal</th><td translate="no">{signal(h)}</td></tr>{/if}
              {#if h.km != null}<tr><th>Distance</th><td>{`${km(h.km)} from the sender`}</td></tr>{/if}
              {#if h.delay != null}<tr><th>Time on the way</th><td>{`${h.delay} seconds`}</td></tr>{/if}
              {#if h.busy?.utilization != null}<tr><th>Channel use</th><td translate="no">{h.busy.utilization}%</td></tr>{/if}
              {#if h.busy?.air_tx != null}<tr><th>Your radio's airtime</th><td>{`${h.busy.air_tx}% of the last hour`}</td></tr>{/if}
              {#if h.rate}<tr><th>Link speed</th><td translate="no">{h.rate} bit/s</td></tr>{/if}
              {#if h.relay}<tr><th>Last relayed by</th><td>
                {#if h.relay.nodes.length === 1}<NodeLink radio={h.radio_id} node={h.relay.nodes[0].node_id} name={h.relay.nodes[0].name || ''} />
                {:else if h.relay.nodes.length}<span>{`one of ${h.relay.nodes.length} nodes whose number ends in ${h.relay.byte}:`}</span> {#each h.relay.nodes as n, j}{j ? ', ' : ''}<NodeLink radio={h.radio_id} node={n.node_id} name={n.name || ''} />{/each}
                {:else}<span>{`a node whose number ends in ${h.relay.byte}, not heard here`}</span>{/if}</td></tr>{/if}
              {#if h.here?.position && i === 0}<tr><th>Your radio</th><td translate="no">{where(h.here.position)}</td></tr>{/if}
            </tbody></table>
          </div>
        {/each}
      {/if}

      {#if tr.path.length}
        <h3>Route</h3>
        <ol class="path">
          {#each tr.path as p, i (i)}
            <li>{#if p.nodes.length === 1}<NodeLink radio={m.radio_id} node={p.nodes[0].node_id} name={p.nodes[0].name || ''} />{#if p.nodes[0].position}<span class="soft small" translate="no">{' · ' + where(p.nodes[0].position)}</span>{/if}
              {:else if p.nodes.length}<span>{`one of ${p.nodes.length} nodes:`}</span> {#each p.nodes as n, j}{j ? ', ' : ''}<NodeLink radio={m.radio_id} node={n.node_id} name={n.name || ''} />{/each}
              {:else}<span class="soft">{`a node not heard here (${p.hop})`}</span>{/if}</li>
          {/each}
        </ol>
      {/if}

      {#if m.direction === 'rx' && !tr.path.length && !tr.heard.some((h: any) => h.relay)}<p class="small soft">The radios did not report the nodes this message came through.</p>{/if}
      <div class="row" style="margin-top:0.6em">
        <span class="grow"></span>
        {#if tr.points.length}<button onclick={onMap}>Show on the map</button>{/if}
        <button onclick={onclose}>Close</button>
      </div>
    {/if}
  </div>
</div>

<style>
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); display: grid; place-items: center; z-index: 40; padding: 0.6em; }
  .box { width: min(34em, 100%); max-height: 92vh; overflow-y: auto; }
  h3 { margin: 0.8em 0 0.3em; font-size: 1em; }
  table { border-collapse: collapse; margin: 0.3em 0; }
  th { text-align: left; color: var(--soft); font-weight: normal; padding: 0.1em 0.8em 0.1em 0; vertical-align: top; white-space: nowrap; }
  td { overflow-wrap: anywhere; }
  .heard { border-top: 1px solid var(--line); padding-top: 0.4em; margin-top: 0.4em; }
  .chip { color: #fff; border-radius: 999px; padding: 0.05em 0.6em; font-size: 0.85em; font-weight: 600; text-shadow: 0 0 2px rgba(0, 0, 0, 0.6); }
  .path { margin: 0.2em 0; padding-left: 1.4em; }
  @media (max-width: 480px) { th { white-space: normal; } .box { max-height: 100vh; } }
</style>
