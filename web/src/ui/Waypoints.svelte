<script lang="ts">
  // Pins (the pane's id is still "waypoints"): the sites people pin on this server (kept until removed, shown on everyone's map, and to TAK devices
  // when chosen: services/pins.py), and the waypoints heard on or sent to the mesh. In SifuTAK's section of the bar
  // when SifuTAK is installed.
  import { app, attempt, say, radioLabel, nodeName } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { prefs } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  const can = $derived(app.me?.role !== 'viewer')
  const tak = $derived(app.plugins.some((p) => p.bundle === 'tak' && p.enabled))
  const senders = $derived(app.radios.filter((r) => (r.about?.extras || []).includes('send_waypoint')))
  const ICONS = ['📌', '⛺', '🏠', '🚩', '💧', '⛽', '🏥', '🚗', '⚠️', '⭐']

  type Form = { id?: string; name: string; icon: string; lat: string; lon: string; note: string; tak: boolean }
  const blank = (): Form => ({ name: '', icon: '📌', lat: '', lon: '', note: '', tak: false })
  let form = $state<Form | null>(null), busy = $state(false)

  const pinSort = sorter<any>('pins', {
    name: { label: 'Name', get: (p) => p.name },
    where: { label: 'Where', get: (p) => p.lat },
    tak: { label: 'On TAK', get: (p) => p.tak, kind: 'flag' },
    added: { label: 'Added', get: (p) => p.t, kind: 'time' },
  }, 'name')
  const wpSort = sorter<any>('mesh-waypoints', {
    name: { label: 'Name', get: (w) => w.name || '' },
    radio: { label: 'Radio', get: (w) => radioLabel(w.radio_id) },
    from: { label: 'From', get: (w) => nodeName(w.radio_id, w.from_id) },
    until: { label: 'Until', get: (w) => w.expire || 0, kind: 'time' },
  }, 'name')

  const where = (lat: number, lon: number) => `${lat.toFixed(5)}, ${lon.toFixed(5)}`
  function here() {
    const c = app.mapView?.center
    if (c && form) { form.lon = (+c[0]).toFixed(6); form.lat = (+c[1]).toFixed(6) }
    else say('Open the map first: the site is put at its center.')
  }
  function edit(p: any) { form = { id: p.id, name: p.name, icon: p.icon || '📌', lat: String(p.lat), lon: String(p.lon), note: p.note || '', tak: !!p.tak } }
  async function save() {
    if (!form) return
    busy = true
    const body = { name: form.name, icon: form.icon, lat: +form.lat, lon: +form.lon, note: form.note, tak: form.tak }
    const out = await attempt(() => (form!.id ? api('/api/pins/' + form!.id, 'PUT', body) : api('/api/pins', 'POST', body)))
    busy = false
    if (out) { form = null; app.pins = await api('/api/pins') }
  }
  async function remove(p: any) {
    if (!confirm(t('Remove "{name}"?', { name: p.name }))) return
    if (await attempt(() => api('/api/pins/' + p.id, 'DELETE'))) app.pins = app.pins.filter((x) => x.id !== p.id)
  }
  async function setTak(p: any, on: boolean) {
    const out = await attempt(() => api('/api/pins/' + p.id, 'PUT', { tak: on }))
    if (out) app.pins = app.pins.map((x) => (x.id === p.id ? out : x))
  }
  // this device's own pins (dropped from the map's right-click menu): kept in this browser only, until shared
  const mineSort = sorter<any>('device-pins', { name: { label: 'Name', get: (p) => p.name || '' }, where: { label: 'Where', get: (p) => p.lat } }, 'name')
  async function share(p: any) {
    const out = await attempt(() => api('/api/pins', 'POST', { name: p.name || 'Pinned site', lat: p.lat, lon: p.lon, color: p.color }))
    if (out) { app.pins = [...app.pins, out]; prefs.pins = prefs.pins.filter((x) => x.id !== p.id); say('Shared. Everyone sees it on their map.') }
  }
  function show(p: any) { app.pinFocus = { id: p.id, n: Date.now() }; app.tab = 'map' }
  let sendTo = $state('')
  async function toMesh(p: any) {
    const rid = sendTo || senders[0]?.id
    if (!rid) return
    const out = await attempt(() => api(`/api/radios/${rid}/waypoints`, 'POST', { name: p.name, lat: p.lat, lon: p.lon, description: p.note || '', icon: p.icon || '', expire_hours: 24 }))
    if (out) say(t('Sent to the mesh through {radio}.', { radio: radioLabel(rid) }))
  }
</script>

<div class="page">
  <h2>{t('Pins')}</h2>
  <p class="small soft">Pinned sites stay on this server until someone removes them, and everyone sees them on the map.
    {#if tak}Tick "On TAK" to show a site on the TAK devices connected to SifuTAK.{/if}
    Waypoints on the mesh last until they expire.</p>

  <div class="card">
    <div class="row wrap" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">{t('Pinned sites')}</h3>
      {#if can && !form}<button class="primary" onclick={() => { form = blank(); here() }}>{t('Pin a site')}</button>{/if}</div>

    {#if form}
      <div class="form">
        <label>Name <input bind:value={form.name} maxlength="60" placeholder="For example: Rally point north" /></label>
        <div class="row wrap icons" role="radiogroup" aria-label="Icon">{#each ICONS as i}<button type="button" class:on={form.icon === i} onclick={() => (form!.icon = i)} aria-pressed={form.icon === i}>{i}</button>{/each}</div>
        <div class="row wrap">
          <label class="grow">Latitude <input bind:value={form.lat} inputmode="decimal" /></label>
          <label class="grow">Longitude <input bind:value={form.lon} inputmode="decimal" /></label>
          <button type="button" onclick={here} title="The center of the map as it is now">Use the map's center</button>
        </div>
        <label>Note <textarea bind:value={form.note} maxlength="400" rows="2"></textarea></label>
        {#if tak}<label class="row check"><input type="checkbox" bind:checked={form.tak} /> <span>Show on TAK devices (SifuTAK)</span></label>{/if}
        <div class="row end"><button onclick={() => (form = null)}>Cancel</button><button class="primary" onclick={save} disabled={busy || !form.name.trim()}>Save</button></div>
      </div>
    {/if}

    {#if app.pins.length}
      <div class="scroll"><table>
        <thead><tr><SortTh s={pinSort} key="name" /><SortTh s={pinSort} key="where" />{#if tak}<SortTh s={pinSort} key="tak" />{/if}<th class="wide"><button type="button" class="sorth" onclick={() => pinSort.by('added')}>{pinSort.cols.added.label}</button></th></tr></thead>
        <tbody>
          {#each pinSort.sort(app.pins) as p (p.id)}
            <tr>
              <td class="name"><span aria-hidden="true">{p.icon}</span> {p.name}
                {#if p.note}<div class="small soft note">{p.note}</div>{/if}
                {#if can}<div class="acts"><button class="mini" onclick={() => edit(p)}>Edit</button>{#if senders.length}<button class="mini" onclick={() => toMesh(p)} title="Send this site to the mesh as a waypoint for 24 hours">Send to mesh</button>{/if}<button class="mini" onclick={() => remove(p)}>Remove</button></div>{/if}</td>
              <td><button class="link" onclick={() => show(p)} title="Show on the map">{p.lat.toFixed(5)},<wbr> {p.lon.toFixed(5)}</button></td>
              {#if tak}<td><input type="checkbox" checked={p.tak} disabled={!can} onchange={(e) => setTak(p, e.currentTarget.checked)} aria-label={t('Show {name} on TAK devices', { name: p.name })} /></td>{/if}
              <td class="wide small soft">{new Date(p.t * 1000).toLocaleDateString()}{p.by ? ' · ' + p.by : ''}</td>
            </tr>
          {/each}
        </tbody>
      </table></div>
      {#if can && senders.length > 1}<label class="row small">Send to the mesh through <select bind:value={sendTo} style="width:auto">{#each senders as r (r.id)}<option value={r.id}>{radioLabel(r.id)}</option>{/each}</select></label>{/if}
    {:else if !form}<p class="soft">No pinned sites yet.</p>{/if}
  </div>

  {#if prefs.pins.length}
    <div class="card">
      <h3 style="margin:0 0 0.3em">{t('Pins on this device')}</h3>
      <p class="small soft">Dropped from the map's right-click menu and kept in this browser only. Share one to make it a pinned site everyone sees.</p>
      <div class="scroll"><table>
        <thead><tr><SortTh s={mineSort} key="name" /><SortTh s={mineSort} key="where" /><th></th></tr></thead>
        <tbody>{#each mineSort.sort(prefs.pins) as p (p.id)}
          <tr><td><span class="swatch" style="background:{p.color || '#d0245a'}"></span> {p.name || 'Pin'}</td><td class="nowrap">{where(p.lat, p.lon)}</td>
            <td class="nowrap">{#if can}<button class="mini" onclick={() => share(p)}>Share with everyone</button>{/if}<button class="mini" onclick={() => (prefs.pins = prefs.pins.filter((x) => x.id !== p.id))}>Remove</button></td></tr>
        {/each}</tbody>
      </table></div>
    </div>
  {/if}

  <div class="card">
    <h3 style="margin:0 0 0.5em">{t('Waypoints on the mesh')}</h3>
    {#if app.waypoints.length}
      <div class="scroll"><table>
        <thead><tr><SortTh s={wpSort} key="name" /><SortTh s={wpSort} key="radio" /><SortTh s={wpSort} key="from" /><SortTh s={wpSort} key="until" /></tr></thead>
        <tbody>{#each wpSort.sort(app.waypoints) as w (w.radio_id + '|' + w.wp_id)}
          <tr><td>{w.icon || '📍'} {w.name || 'Waypoint'}</td><td>{radioLabel(w.radio_id)}</td><td>{nodeName(w.radio_id, w.from_id)}</td><td class="small">{w.expire ? new Date(w.expire * 1000).toLocaleString() : '—'}</td></tr>
        {/each}</tbody>
      </table></div>
    {:else}<p class="soft">No waypoints heard or sent.</p>{/if}
  </div>
</div>

<style>
  .form { display: flex; flex-direction: column; gap: 0.5em; margin-bottom: 0.8em; padding: 0.6em; border: 1px solid var(--line, #8884); border-radius: 8px; }
  .form label { display: flex; flex-direction: column; gap: 0.2em; }
  .form label.check { flex-direction: row; align-items: center; } .form label.check input { width: auto; }
  .icons button { font-size: 1.2em; padding: 0.1em 0.35em; } .icons button.on { outline: 2px solid var(--accent); }
  .end { justify-content: flex-end; gap: 0.4em; } .grow { flex: 1; min-width: 7em; }
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 60em; min-width: 0; } .page h2 { margin: 0; }
  .card { min-width: 0; max-width: 100%; } .scroll { overflow-x: auto; max-width: 100%; }
  .acts { display: flex; flex-wrap: wrap; gap: 0.25em; margin-top: 0.25em; } .acts .mini { margin: 0; } .name { min-width: 8em; }
  .sorth { background: none; border: 0; padding: 0; font: inherit; font-weight: 700; color: inherit; cursor: pointer; }
  @media (max-width: 560px) { .wide { display: none; } } table { width: 100%; border-collapse: collapse; } td { padding: 0.3em 0.4em; vertical-align: top; border-bottom: 1px solid var(--line, #8883); }
  .nowrap { white-space: nowrap; } .note { max-width: 18em; overflow-wrap: anywhere; }
  button.link { background: none; border: 0; padding: 0; color: var(--accent); text-decoration: underline; cursor: pointer; }
  .mini { margin-left: 0.25em; } .swatch { display: inline-block; width: 0.8em; height: 0.8em; border-radius: 50%; vertical-align: middle; }
</style>
