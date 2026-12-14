<script lang="ts">
  // The strip under the top bar: every radio, its state at a glance, and a menu to hide it on this device,
  // disconnect or connect it, or manage it.
  import { app, attempt, say, radioColor, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, showRadio } from '../lib/prefs.svelte'

  let at = $state({ x: 0, y: 0 }), open = $state(''), editing = $state(''), name = $state(''), beside = $state('kind'), words = $state(''), color = $state('')
  const can = $derived(app.me.role !== 'viewer')
  const admin = $derived(app.me.role === 'admin')
  const STATE: Record<string, string> = { connected: 'Connected', connecting: 'Connecting…', disconnected: 'Disconnected', error: 'Error' }
  const KIND: Record<string, string> = { meshtastic: 'Meshtastic', meshcore: 'MeshCore', 'meshtastic-mqtt': 'MQTT', reticulum: 'Reticulum', meshcom: 'MeshCom', 'lora-sdr': 'SDR', adsb: 'ADS-B', ais: 'AIS', rtl433: 'Sensors', same: 'Weather radio', demo: 'Demo' }
  // connected, but nothing heard for an hour (or ever): the link is up and the air, or the far end, is silent
  const quiet = (r: any) => r.status?.state === 'connected' && r.protocol !== 'demo' && (!r.last_heard || Date.now() / 1000 - r.last_heard > 3600)
  const heardText = (r: any) => (r.last_heard ? 'Last heard ' + ago(r.last_heard) : 'Nothing has been heard on it yet')
  // the demo network holds only simulated data: one click takes it away, no questions
  async function removeDemo(r: any) {
    if (await attempt(() => api('/api/radios/' + r.id, 'DELETE'))) {
      app.radios = app.radios.filter((x: any) => x.id !== r.id)
      say('The demo network is removed, with its simulated nodes and messages. It can be added again under Radios.')
    }
  }
  // the words beside the name: the kind of network (default), the radio's first channel, nothing, or the operator's own
  const firstChannel = (r: any) => (r.channels || []).find((c: any) => c?.name)?.name || ''
  function besideText(r: any) {
    const b = r.bar || 'kind'
    if (b === 'none') return ''
    if (b === 'kind') return KIND[r.protocol] || r.protocol
    if (b === 'channel') return firstChannel(r) || KIND[r.protocol] || r.protocol
    return b
  }
  function startEdit(r: any) {
    editing = r.id; name = r.label; color = radioColor(r.id)
    const b = r.bar || 'kind'
    beside = ['kind', 'channel', 'none'].includes(b) ? b : 'own'; words = beside === 'own' ? b : ''
  }
  async function saveEdit(r: any, reset = false) {
    if (!name.trim()) return say('A radio needs a name.')
    const body: any = { label: name.trim(), bar: beside === 'own' ? (words.trim() || null) : beside === 'kind' ? null : beside, color: reset ? null : color }
    if (await attempt(() => api('/api/radios/' + r.id, 'PATCH', body))) {
      app.radios = (await attempt(() => api('/api/radios'))) || app.radios
      editing = ''; open = ''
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

<svelte:window onclick={() => { open = ''; editing = '' }} />
<div class="bar" role="toolbar" aria-label="Radios">
  {#each app.radios as r (r.id)}
    {@const hidden = prefs.hiddenRadios.includes(r.id)}
    {@const st = r.status?.state || 'disconnected'}
    <div class="wrap">
      <button class="pill" class:hidden class:down={st !== 'connected'} style="--c:{radioColor(r.id)}" onclick={(e) => { e.stopPropagation(); const b = e.currentTarget.getBoundingClientRect(); at = { x: Math.max(4, Math.min(b.left, innerWidth - 470)), y: b.bottom + 4 }; open = open === r.id ? '' : r.id; editing = '' }}
        aria-haspopup="menu" aria-expanded={open === r.id} title={`${r.label}: ${st === 'connected' && quiet(r) ? (r.last_heard ? 'linked, last heard ' + ago(r.last_heard) : 'linked, nothing heard yet') : STATE[st] || st}${r.link?.how ? ' by ' + r.link.how : ''}${st === 'connected' ? '. ' + heardText(r) : ''}${hidden ? ' · hidden on this device' : ''}`}>
        <span class="lamp {st}" class:quiet={quiet(r)}></span><strong class="ellipsis">{r.label}</strong>{#if besideText(r)}<span class="kind ellipsis">{besideText(r)}</span>{/if}
        {#if hidden}<span aria-hidden="true">🚫</span>{/if}
      </button>
      {#if r.protocol === 'demo' && app.me.role === 'admin'}<button class="drop" title="Remove the demo network and its simulated data" aria-label="Remove the demo network" onclick={(e) => { e.stopPropagation(); removeDemo(r) }}>✕ Remove demo</button>{/if}
      {#if open === r.id}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <div class="menu" role="menu" tabindex="-1" style="left:{at.x}px;top:{at.y}px;max-height:calc(100vh - {at.y + 8}px)" onclick={(e) => e.stopPropagation()}>
          <div class="small soft">{st === 'connected' && quiet(r) ? (r.last_heard ? 'Linked, last heard ' + ago(r.last_heard) : 'Linked, nothing heard yet') : STATE[st] || st}{r.link?.how ? ' by ' + r.link.how : ''}{r.status?.error ? ': ' + r.status.error : ''}</div>
          {#if st === 'connected'}<div class="small" class:warn={quiet(r)}>{heardText(r)}.</div>{/if}
          {#if r.link?.note}<div class="small soft note">{r.link.note}</div>{/if}
          <button role="menuitem" onclick={() => showRadio(r.id, hidden)}>{hidden ? 'Show on this device' : 'Hide on this device'}</button>
          {#if can}<button role="menuitem" onclick={() => power(r)} disabled={app.dark.on}>{st === 'disconnected' || !r.enabled ? 'Connect' : 'Disconnect (for everyone)'}</button>{/if}
          {#if admin && editing !== r.id}<button role="menuitem" onclick={() => startEdit(r)}>Edit name and color…</button>{/if}
          {#if editing === r.id}
            <form class="edit" onsubmit={(e) => { e.preventDefault(); saveEdit(r) }}>
              <label>Name <input bind:value={name} maxlength="60" /></label>
              <label>Label
                <select bind:value={beside}>
                  <option value="kind">Network type ({KIND[r.protocol] || r.protocol})</option>
                  <option value="channel" disabled={!firstChannel(r)}>Primary channel{firstChannel(r) ? ` (${firstChannel(r)})` : ' (not known yet)'}</option>
                  <option value="own">Custom text</option>
                  <option value="none">None</option>
                </select></label>
              {#if beside === 'own'}<input bind:value={words} maxlength="40" placeholder="For example: Home mesh" aria-label="Custom label" />{/if}
              <label class="row">Color <input type="color" bind:value={color} style="width:3em;padding:0.1em" />{#if r.color}<button type="button" onclick={() => saveEdit(r, true)} title="Use the original color">Reset</button>{/if}</label>
              <span class="pill sample" style="--c:{color}"><strong class="ellipsis">{name || '…'}</strong>{#if beside !== 'none'}<span class="kind">{beside === 'own' ? words : beside === 'channel' ? firstChannel(r) : KIND[r.protocol] || r.protocol}</span>{/if}</span>
              <p class="small soft">Applies to everyone. The color is also used for this radio's nodes on the map.</p>
              <div class="row"><button type="submit" class="primary">Save</button><button type="button" onclick={() => (editing = '')}>Cancel</button></div>
            </form>
          {/if}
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
  /* the same shape, border and tint as the selected item in the side list, in the radio's own color */
  .pill { display: flex; gap: 0.45em; align-items: center; border-radius: 6px; padding: 0.3em 0.6em; border: 1px solid color-mix(in srgb, var(--c) 55%, transparent); background: color-mix(in srgb, var(--c) 16%, transparent); max-width: 20em; font-size: 0.9em; }
  .pill:hover { background: color-mix(in srgb, var(--c) 24%, transparent); }
  .pill strong { font-weight: 600; } .sample { align-self: flex-start; cursor: default; }
  .edit { display: flex; flex-direction: column; gap: 0.4em; padding: 0.3em 0.6em; min-width: 17em; } .edit label { display: flex; flex-direction: column; gap: 0.15em; font-size: 0.9em; } .edit label.row { flex-direction: row; align-items: center; gap: 0.5em; }
  .pill.down { border-style: dashed; opacity: 0.75; } .pill.hidden { opacity: 0.45; text-decoration: line-through; }
  .kind { color: var(--soft); font-size: 0.85em; max-width: 9em; }
  .lamp { width: 0.7em; height: 0.7em; border-radius: 50%; background: var(--soft); flex: none; }
  .lamp.connected { background: var(--ok); box-shadow: 0 0 4px var(--ok); } .lamp.connected.quiet { background: color-mix(in srgb, var(--ok) 45%, var(--bad)); box-shadow: none; }
  .note { max-width: 22em; white-space: normal; } .warn { color: color-mix(in srgb, var(--ok) 40%, var(--bad)); }
  .lamp.error { background: var(--bad); } .lamp.connecting { background: var(--accent); }
  .menu { position: fixed; z-index: 60; overflow-y: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 0.4em; display: flex; flex-direction: column; gap: 0.2em; min-width: 14em; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.3); }
  .menu button { text-align: left; border-color: transparent; } .menu button:hover { background: var(--bg); } .menu div { padding: 0.2em 0.6em; }
</style>
