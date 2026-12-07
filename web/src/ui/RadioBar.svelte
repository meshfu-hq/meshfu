<script lang="ts">
  // The strip under the top bar: every radio, its state at a glance, and a menu to hide it on this device,
  // disconnect or connect it, or manage it.
  import { app, attempt, say, radioColor, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, showRadio } from '../lib/prefs.svelte'

  let open = $state('')
  const can = $derived(app.me.role !== 'viewer')
  const STATE: Record<string, string> = { connected: 'Connected', connecting: 'Connecting…', disconnected: 'Disconnected', error: 'Error' }
  const KIND: Record<string, string> = { meshtastic: 'Meshtastic', meshcore: 'MeshCore', 'meshtastic-mqtt': 'MQTT', reticulum: 'Reticulum', meshcom: 'MeshCom', 'lora-sdr': 'SDR', adsb: 'ADS-B', ais: 'AIS', demo: 'Demo' }
  // connected, but nothing heard for an hour (or ever): the link is up and the air, or the far end, is silent
  const quiet = (r: any) => r.status?.state === 'connected' && r.protocol !== 'demo' && (!r.last_heard || Date.now() / 1000 - r.last_heard > 3600)
  const heardText = (r: any) => (r.last_heard ? 'Last heard something ' + ago(r.last_heard) : 'Nothing has been heard on it yet')
  // the demo network holds only simulated data: one click takes it away, no questions
  async function removeDemo(r: any) {
    if (await attempt(() => api('/api/radios/' + r.id, 'DELETE'))) {
      app.radios = app.radios.filter((x: any) => x.id !== r.id)
      say('The demo network is removed, with its simulated nodes and messages. It can be added again under Radios.')
    }
  }
  async function power(r: any) {
    const on = r.status?.state === 'disconnected' || !r.enabled
    if (!on && !confirm(`Disconnect "${r.label}"? It stops sending and receiving for everyone until it is connected again.`)) return
    if (await attempt(() => api(`/api/radios/${r.id}/${on ? 'connect' : 'disconnect'}`, 'POST'))) say(`${r.label}: ${on ? 'connecting' : 'disconnected'}.`)
    app.radios = (await attempt(() => api('/api/radios'))) || app.radios
    open = ''
  }
</script>

<svelte:window onclick={() => (open = '')} />
<div class="bar" role="toolbar" aria-label="Radios">
  {#each app.radios as r (r.id)}
    {@const hidden = prefs.hiddenRadios.includes(r.id)}
    {@const st = r.status?.state || 'disconnected'}
    <div class="wrap">
      <button class="pill" class:hidden class:down={st !== 'connected'} style="--c:{radioColor(r.id)}" onclick={(e) => { e.stopPropagation(); open = open === r.id ? '' : r.id }}
        aria-haspopup="menu" aria-expanded={open === r.id} title={`${r.label}: ${st === 'connected' && quiet(r) ? (r.last_heard ? 'linked, last heard ' + ago(r.last_heard) : 'linked, nothing heard yet') : STATE[st] || st}${r.link?.how ? ' by ' + r.link.how : ''}${st === 'connected' ? '. ' + heardText(r) : ''}${hidden ? ' · hidden on this device' : ''}`}>
        <span class="lamp {st}" class:quiet={quiet(r)}></span><strong class="ellipsis">{r.label}</strong><span class="kind">{KIND[r.protocol] || r.protocol}</span>
        {#if hidden}<span aria-hidden="true">🚫</span>{/if}
      </button>
      {#if r.protocol === 'demo' && app.me.role === 'admin'}<button class="drop" title="Remove the demo network and its simulated data" aria-label="Remove the demo network" onclick={(e) => { e.stopPropagation(); removeDemo(r) }}>✕ Remove demo</button>{/if}
      {#if open === r.id}
        <div class="menu" role="menu">
          <div class="small soft">{st === 'connected' && quiet(r) ? (r.last_heard ? 'Linked, last heard ' + ago(r.last_heard) : 'Linked, nothing heard yet') : STATE[st] || st}{r.link?.how ? ' by ' + r.link.how : ''}{r.status?.error ? ': ' + r.status.error : ''}</div>
          {#if st === 'connected'}<div class="small" class:warn={quiet(r)}>{heardText(r)}.</div>{/if}
          {#if r.link?.note}<div class="small soft note">{r.link.note}</div>{/if}
          <button role="menuitem" onclick={() => showRadio(r.id, hidden)}>{hidden ? 'Show on this device' : 'Hide on this device'}</button>
          {#if can}<button role="menuitem" onclick={() => power(r)} disabled={app.dark.on}>{st === 'disconnected' || !r.enabled ? 'Connect' : 'Disconnect (for everyone)'}</button>{/if}
          <button role="menuitem" onclick={() => { app.manage = null; app.tab = 'radios' }}>Radio settings…</button>
        </div>
      {/if}
    </div>
  {:else}<span class="small soft">No radios yet. Add one under Radios.</span>{/each}
</div>

<style>
  .bar { display: flex; gap: 0.4em; padding: 0.25em 0.6em; background: var(--panel); border-bottom: 1px solid var(--line); overflow-x: auto; align-items: center; }
  .wrap { position: relative; flex: none; display: flex; align-items: center; gap: 0.25em; }
  .drop { font-size: 0.8em; padding: 0.1em 0.55em; border-radius: 999px; color: var(--soft); }
  .drop:hover { color: var(--bad); border-color: var(--bad); }
  .pill { display: flex; gap: 0.45em; align-items: center; border-radius: 999px; padding: 0.15em 0.8em 0.15em 0.5em; border: 2px solid var(--c); background: color-mix(in srgb, var(--c) 14%, transparent); max-width: 18em; font-size: 0.9em; }
  .pill.down { border-style: dashed; opacity: 0.75; } .pill.hidden { opacity: 0.45; text-decoration: line-through; }
  .kind { color: var(--soft); font-size: 0.85em; }
  .lamp { width: 0.7em; height: 0.7em; border-radius: 50%; background: var(--soft); flex: none; }
  .lamp.connected { background: var(--ok); box-shadow: 0 0 4px var(--ok); } .lamp.connected.quiet { background: #d9a400; box-shadow: none; }
  .note { max-width: 22em; white-space: normal; } .warn { color: #b7791f; }
  .lamp.error { background: var(--bad); } .lamp.connecting { background: #d9a400; }
  .menu { position: fixed; z-index: 60; margin-top: 0.3em; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 0.4em; display: flex; flex-direction: column; gap: 0.2em; min-width: 14em; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.3); }
  .menu button { text-align: left; border-color: transparent; } .menu button:hover { background: var(--bg); } .menu div { padding: 0.2em 0.6em; }
</style>
