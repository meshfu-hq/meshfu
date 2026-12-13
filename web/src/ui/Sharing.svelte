<script lang="ts">
  // Position sharing, in one place and as fine as each network allows: what every radio is given, how exactly each
  // channel shares it, what TAK users see, and which devices and plugins may use the position.
  import { app, attempt, say, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'

  const admin = $derived(app.me.role === 'admin')
  const loc = $derived(app.location)
  const PREC: [number, string][] = [[0, 'Not shared'], [10, 'Within about 23 km'], [11, 'Within about 12 km'], [12, 'Within about 6 km'], [13, 'Within about 3 km'], [14, 'Within about 1.5 km'], [15, 'Within about 730 m'], [16, 'Within about 360 m'], [17, 'Within about 180 m'], [18, 'Within about 90 m'], [19, 'Within about 45 m'], [32, 'Exact']]
  const BLUR: [number, string][] = [[0, 'Exact'], [100, 'To about 100 m'], [1000, 'To about 1 km'], [5000, 'To about 5 km'], [10000, 'To about 10 km']]
  const NOTE: Record<string, string> = {
    meshtastic: 'The radio broadcasts the position it holds. Each channel has its own precision.',
    meshcore: 'The radio includes the position it holds in its adverts.',
    'meshtastic-mqtt': 'Nothing is published as a position on its own. Messages you send go to the broker unless the connection is receive-only.',
    reticulum: 'Sent only while location sharing is enabled on the node page (Reticulum, Open the node page, Settings). There each contact has their own precision; each group has its own below.', meshcom: 'No position is sent over MeshCom.', adsb: 'Receive only: nothing is sent.', ais: 'Receive only: nothing is sent.', demo: 'A simulated radio.',
  }
  const canHold = (r: any) => ['meshtastic', 'meshcore', 'reticulum', 'demo'].includes(r.protocol)
  let busy = $state('')
  // a choice not saved (cancelled or refused) is put back on the dropdown itself: the data did not change, so nothing redraws it
  async function give(r: any, mode: string, blur?: number, el?: HTMLSelectElement, was?: string | number) {
    busy = r.id
    const v = await attempt(() => api(`/api/radios/${r.id}/position`, 'POST', { mode, ...(blur === undefined ? {} : { blur_m: blur }) }))
    if (v) { app.location = v; say(blur !== undefined ? `Rounding saved for ${r.label}.` : mode === 'off' ? `${r.label} no longer follows the home base. It keeps the last position it was given until that is changed on the radio.` : `${r.label} updated.`) }
    else if (el && was !== undefined) el.value = String(was)
    busy = ''
  }
  async function precision(r: any, c: any, value: number, el: HTMLSelectElement) {
    const was = PREC.some((p) => p[0] === c.precision) ? c.precision : 32
    if (value === 32 && !c.private && !confirm(`Share the exact position on the public channel "${c.name || c.title}"? Anyone in range can read it.`)) { el.value = String(was); return }
    busy = r.id + c.index
    if (await attempt(() => api(`/api/radios/${r.id}/channels/${c.index}/precision`, 'PUT', { precision: value }))) say('Saved to the radio.')
    else el.value = String(was)
    app.radios = (await attempt(() => api('/api/radios'))) || app.radios
    busy = ''
  }
  const takPut = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', body)); if (v) { app.tak = v; say('Saved.') } }
  const src = async (kind: string, on: boolean) => { const v = await attempt(() => api('/api/location', 'PUT', { [kind]: { on } })); if (v) app.location = v }
  const users = $derived(app.plugins.filter((p) => p.enabled && p.needs.includes('location')))
  // the radios, each radio's channels and the radios passed to TAK sort by what they show
  const radioSort = sorter<any>('sharing-radios', {
    order: { label: 'Default order', get: (r) => app.radios.indexOf(r), kind: 'order' },
    name: { label: 'Radio', get: (r) => r.label },
    follow: { label: 'Fixed at the home base', get: (r) => (canHold(r) ? !!loc?.follow?.[r.id] : null), kind: 'flag' },
    blur: { label: 'Rounding', get: (r) => (canHold(r) ? loc?.blur?.[r.id] || 0 : null), kind: 'number' },
    note: { label: 'Note', get: (r) => NOTE[r.protocol] },
  }, 'order')
  const channelSort = sorter<any>('sharing-channels', {
    slot: { label: 'Slot', get: (c) => c.index, kind: 'order' },
    name: { label: 'Channel', get: (c) => c.name || c.title || 'Channel ' + c.index },
    precision: { label: 'Shares its position', get: (c) => (PREC.some((p) => p[0] === c.precision) ? c.precision : 32), kind: 'number' },
  }, 'slot')
  const takSort = sorter<any>('sharing-tak-radios', {
    order: { label: 'Default order', get: (r) => app.radios.indexOf(r), kind: 'order' },
    name: { label: 'Radio', get: (r) => r.label },
    on: { label: 'Passed to TAK', get: (r) => !!app.tak?.radios?.[r.id], kind: 'flag' },
  }, 'order')
</script>

<div class="page">
  <h2>Position sharing</h2>
  <p class="small soft">Who gets this server's position, and how exactly. Each row is separate, so one network can get an exact position while another gets a rough one or none.{admin ? '' : ' An administrator can change these.'}</p>

  <div class="card">
    <div class="row" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">Radios</h3>{#if app.radios.length}<SortPick s={radioSort} />{/if}</div>
    <p class="small soft">What each radio is given as its own position. A radio shares what it holds, on the channels and at the precision set below.</p>
    {#each radioSort.sort(app.radios) as r (r.id)}
      <div class="radio">
        <div class="row wrap">
          <span class="chip" style="background:{radioColor(r.id)}">{r.label}</span>
          {#if canHold(r)}
            <select value={loc?.follow?.[r.id] ? 'follow' : 'off'} disabled={!admin || busy === r.id} onchange={(e) => give(r, e.currentTarget.value, undefined, e.currentTarget, loc?.follow?.[r.id] ? 'follow' : 'off')} aria-label={'Position source for ' + r.label}>
              <option value="off">Not updated by this server</option><option value="follow">Fixed at the home base position</option></select>
            <select value={loc?.blur?.[r.id] || 0} disabled={!admin || busy === r.id} onchange={(e) => give(r, loc?.follow?.[r.id] ? 'follow' : 'off', Number(e.currentTarget.value), e.currentTarget, loc?.blur?.[r.id] || 0)} aria-label={'Rounding for ' + r.label}>{#each BLUR as [v, w]}<option value={v}>{w}</option>{/each}</select>
            {#if admin}<button onclick={() => give(r, 'once')} disabled={busy === r.id || !loc?.fix || r.status?.state !== 'connected'}>Send once now</button>{/if}
          {/if}
        </div>
        <div class="small soft">{NOTE[r.protocol] || ''}</div>
        {#if r.channels.some((c: any) => c.precision != null)}
          <table class="small"><thead><tr><SortTh s={channelSort} key="slot" /><SortTh s={channelSort} key="name" /><SortTh s={channelSort} key="precision" /></tr></thead><tbody>
            {#each channelSort.sort(r.channels.filter((c: any) => c.precision != null)) as c (c.index)}
              <tr><td>{c.index}</td><td>{c.private ? '🔒' : '🌐'} {c.name || c.title || 'Channel ' + c.index}</td>
                <td><select value={PREC.some((p) => p[0] === c.precision) ? c.precision : 32} disabled={!admin || busy === r.id + c.index || r.status?.state !== 'connected'} onchange={(e) => precision(r, c, Number(e.currentTarget.value), e.currentTarget)} aria-label={'Precision on ' + (c.name || c.title)}>
                  {#each PREC as [v, w]}<option value={v}>{w}</option>{/each}</select></td></tr>
            {/each}</tbody></table>
        {/if}
        {#if r.protocol === 'meshtastic' && admin}<button class="link" onclick={() => { app.manage = r.id; app.tab = 'radios' }}>Position broadcast interval and smart broadcast: open the radio's Position settings…</button>{/if}
      </div>
    {:else}<p class="soft">No radios yet.</p>{/each}
  </div>

  <div class="card">
    <h3>TAK</h3>
    <label for="st">Home base position shown to TAK users</label>
    <select id="st" value={app.tak?.share_self || 'exact'} disabled={!admin} onchange={(e) => takPut({ share_self: e.currentTarget.value })}>
      <option value="exact">Exact</option><option value="1km">To about 1 km</option><option value="10km">To about 10 km</option><option value="off">Not shared (TAK users see that MeshFu is connected, not where)</option></select>
    <div class="row"><span class="lbl grow">Radios whose nodes are passed to TAK</span>{#if app.radios.length}<SortPick s={takSort} />{/if}</div>
    {#each takSort.sort(app.radios) as r (r.id)}
      <label class="row check"><input type="checkbox" checked={!!app.tak?.radios?.[r.id]} disabled={!admin} onchange={(e) => takPut({ radios: { ...(app.tak?.radios || {}), [r.id]: e.currentTarget.checked } })} /> {r.label}</label>
    {/each}
    <label class="row check"><input type="checkbox" checked={app.tak?.shapes !== false} disabled={!admin} onchange={(e) => takPut({ shapes: e.currentTarget.checked })} /> Send map drawings and shared pins to TAK</label>
    <p class="small soft">Applies to TAK devices connected to this server and to an external TAK server. Nodes are passed on with the position they reported. Drawings appear in TAK as shapes and markers, and are removed there when they are deleted here.</p>
  </div>

  <div class="card">
    <h3>Devices and programs</h3>
    <label class="row check"><input type="checkbox" checked={!!loc?.sources?.find((s: any) => s.kind === 'browser')?.on} disabled={!admin} onchange={(e) => src('browser', e.currentTarget.checked)} /> Signed-in devices may offer their position to this server</label>
    <label class="row check"><input type="checkbox" checked={!!loc?.sources?.find((s: any) => s.kind === 'radio')?.on} disabled={!admin} onchange={(e) => src('radio', e.currentTarget.checked)} /> A radio's own GPS may set the home base</label>
    <span class="lbl">Plugins that can read the home base position</span>
    <p class="small">{users.length ? users.map((p) => p.name).join(', ') : 'None.'} <span class="soft">Disable a plugin in the Plugin manager to withdraw it.</span></p>
    <p class="small soft">Weather and online map layers never send the position: only the map area being viewed. "Weather here" rounds the map center to a tenth of a degree before asking.</p>
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 56em; }
  .radio { padding: 0.6em 0; border-bottom: 1px solid var(--line); } .radio:last-child { border: 0; }
  .wrap { flex-wrap: wrap; } .radio select { width: auto; max-width: 100%; } table { border-collapse: collapse; margin: 0.4em 0; } td, table :global(th) { padding: 0.2em 0.8em 0.2em 0; text-align: left; } table :global(th) { color: var(--soft); font-weight: normal; }
  .lbl { display: block; font-size: 0.9em; color: var(--soft); margin: 0.7em 0 0.2em; } .check { color: var(--ink); margin: 0.2em 0; } .check input { width: auto; }
  .link { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; font-size: 0.9em; }
</style>
