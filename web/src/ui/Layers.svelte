<script lang="ts">
  import { askForPlugin, neededIn } from '../lib/needplugin.svelte'
  // The Map layers plugin: which maps this server offers, where they come from, and what is kept for offline use.
  import { onMount, onDestroy } from 'svelte'
  import { t } from '../lib/i18n.svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { locale } from '../lib/prefs.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import OfflineMaps from './OfflineMaps.svelte'
  import RegionMaps from './RegionMaps.svelte'
  import PluginPane2 from './PluginPane2.svelte'
  import MapPlugins from './MapPlugins.svelte'

  const admin = $derived(app.me.role === 'admin')
  let info = $state<any>(null), kind = $state('xyz'), name = $state(''), url = $state(''), role = $state('base'), ahead = $state(false), refresh = $state(0)
  let picker = $state<HTMLInputElement>(), fileRole = $state('overlay'), busy = $state(false)
  let job = $state<any>(null), aheadFor = $state(''), zmin = $state(6), zmax = $state(13)
  // sign-in to a secured map server: the secrets go to this server once and are never sent back
  type Auth = { kind: string; user: string; password: string; token: string; name: string; value: string }
  const noAuth = (): Auth => ({ kind: 'none', user: '', password: '', token: '', name: '', value: '' })
  let addAuth = $state<Auth>(noAuth()), signFor = $state(''), signEdit = $state<Auth>(noAuth())
  function authBody(a: Auth) {
    if (a.kind === 'basic') return { kind: a.kind, user: a.user, password: a.password }
    if (a.kind === 'bearer') return { kind: a.kind, token: a.token }
    if (a.kind === 'header' || a.kind === 'query') return { kind: a.kind, name: a.name, value: a.value }
    return { kind: 'none' }
  }
  const plainHttp = (u: string) => /^http:\/\//i.test(u.trim())
  function openSign(l: any) {
    signEdit = { ...noAuth(), kind: l.auth?.kind || 'basic', user: l.auth?.user || '', name: l.auth?.name || '' }
    signFor = signFor === l.id ? '' : l.id
  }
  async function saveSign(l: any, a: object) {
    if ((await attempt(() => api('/api/layers/' + l.id, 'PATCH', { auth: a }))) !== undefined) { say('Saved.'); signFor = ''; signEdit = noAuth() }
    load()
  }
  async function removeSign(l: any) { if (confirm(t('Remove the sign-in of "{name}"?', { name: l.name }))) saveSign(l, { kind: 'none' }) }
  async function load() { info = await attempt(() => api('/api/layers')); if (info) app.layers = info.layers }
  onMount(load)
  const size = (n: number) => (n < 1048576 ? Math.round(n / 1024) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB')
  const TYPE: Record<string, string> = { xyz: 'Tile server', wms: 'WMS', mbtiles: 'MBTiles file', geojson: 'GeoJSON file', kml: 'KML file', gpx: 'GPX file', pmtiles: 'PMTiles archive', geotiff: 'Georeferenced picture', 'gpkg-tiles': 'GeoPackage tiles', style: 'Vector map style' }
  // the list sorts by anything it shows; its own order is the draw order, the only one the arrows can change
  // Map Settings: the map sources, and the pages of the map plugins that are enabled, each as a tab of its own
  const MAP_TABS: [string, string, string][] = [['icons', 'structures', 'Place Icons'], ['contours', 'contours', 'Contour lines'], ['weather', 'weather', 'Weather']]
  const tabs = $derived(MAP_TABS.filter(([, id]) => app.plugins.some((p) => p.id === id && p.enabled)))
  let part = $state<string>(location.hash.startsWith('#layers-') ? location.hash.slice(8) : 'sources')
  const shown = $derived(tabs.find(([k]) => k === part))
  function openPlugin(id: string) { const tab = MAP_TABS.find(([, pid]) => pid === id); if (tab) part = tab[0]; else app.tab = 'plugin:' + id }
  const layerSort = sorter<any>('layers-list', {
    order: { label: 'Draw order', get: (l) => (info?.layers || []).indexOf(l), kind: 'order' },
    name: { label: 'Name', get: (l) => l.name },
    role: { label: 'Base or overlay', get: (l) => (l.role === 'base' ? 'Base map' : 'Overlay') },
    type: { label: 'Type', get: (l) => TYPE[l.type] || l.type },
    refresh: { label: 'Refresh', get: (l) => l.refresh_s || null, kind: 'number' },
    on: { label: 'Enabled', get: (l) => !!l.enabled, kind: 'flag' },
  }, 'order')

  async function addCatalogKey(key: string) { if (await attempt(() => api('/api/layers', 'POST', { catalog: key }))) { say('Layer added.'); load() } }
  async function addCustom(e: Event) {
    e.preventDefault()
    const body: any = { type: kind, name, url, role, ahead, refresh_s: refresh }
    if (addAuth.kind !== 'none') body.auth = authBody(addAuth)
    if (await attempt(() => api('/api/layers', 'POST', body))) { say('Layer added.'); name = ''; url = ''; addAuth = noAuth(); load() }
  }
  async function upload() {
    const f = picker?.files?.[0]
    if (!f) { say('Choose a file first.'); return }
    busy = true
    try {
      const send = () => fetch(`/api/layers/file?name=${encodeURIComponent(f.name)}&role=${fileRole}`, { method: 'POST', body: f, credentials: 'same-origin' })
      let r = await send()
      const needed = await neededIn(r)
      if (needed && (await askForPlugin(needed))) r = await send()          // the plugin that reads it is now there: once more
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
      say('Layer added.'); if (picker) picker.value = ''
    } catch (err) { say((err as Error).message) }
    busy = false; load()
  }
  // overlays drawn as lines and shapes take a color and a line width; pictures (tiles) only an opacity
  const lines = (l: any) => ['geojson', 'kml', 'gpx', 'live'].includes(l.type) || !!l.vector_layers?.length
  const WIDTHS: [number, string][] = [[0.5, 'Thinner'], [0.75, 'Thin'], [1, 'Normal'], [1.5, 'Thick'], [2, 'Thicker'], [3, 'Thickest']]
  const edit = async (l: any, body: object) => { await attempt(() => api('/api/layers/' + l.id, 'PATCH', body)); load() }
  async function remove(l: any) { if (confirm(`Remove the layer "${l.name}" and its stored tiles?`)) { await attempt(() => api('/api/layers/' + l.id, 'DELETE')); load() } }
  // the area of a download: the map's view, or an administrative district (a state, or a town or city in it) from the boundary files kept here
  let areaMode = $state<'view' | 'district'>('view'), divisions = $state<any[]>([]), districts = $state<any[]>([]), divCode = $state(''), distPick = $state('')
  let est = $state<any>(null), estErr = $state('')
  async function loadDivisions() { if (!divisions.length) divisions = (await api('/api/districts').catch(() => null))?.divisions || [] }
  async function pickDivision(l: any) {
    distPick = ''; districts = []
    if (divCode) districts = (await api('/api/districts?admin=' + encodeURIComponent(divCode)).catch(() => null))?.districts || []
    refreshEst(l)
  }
  function areaBounds(): number[] | null {
    if (areaMode === 'view') return app.mapView?.bounds || null
    if (!divCode) return null
    return distPick === '' ? divisions.find((d) => d.admin === divCode)?.bounds || null : districts[Number(distPick)]?.bounds || null
  }
  async function refreshEst(l: any) {
    est = null; estErr = ''
    const b = areaBounds()
    if (!b) return
    try { est = await api(`/api/layers/${l.id}/ahead`, 'POST', { bounds: b, minzoom: zmin, maxzoom: zmax, dry: true }) }
    catch (e) { estErr = (e as Error).message || '' }
  }
  // an area fetched before (same box, same zooms): its second download is a Refetch, which fetches again however fresh the copies are
  const sameArea = (l: any) => { const b = areaBounds(); return b ? (l.fetched || []).find((f: any) => f.bounds.every((v: number, i: number) => Math.abs(v - b[i]) < 1e-4) && f.z[0] === zmin && f.z[1] === zmax) : undefined }
  const areaLabel = () => (areaMode !== 'district' || !divCode ? '' : distPick === '' ? divisions.find((d) => d.admin === divCode)?.name || '' : districts[Number(distPick)]?.name || '')
  async function startAhead(l: any) {
    const bounds = areaBounds()
    if (!bounds) { say(areaMode === 'view' ? 'Open the map and move to the area first.' : 'Choose a state first.'); return }
    const again = !!sameArea(l)
    const started = await attempt(() => api(`/api/layers/${l.id}/ahead`, 'POST', { bounds, minzoom: zmin, maxzoom: zmax, refetch: again, label: areaLabel() }))
    if (!started) return
    job = started
    if (tick) clearInterval(tick)              // one job is followed at a time: a second one would write to the same `job`
    tick = setInterval(async () => {
      try { job = await api('/api/layers/jobs/' + started.id) }
      catch (err) { if ((err as any).status === 404) job = { ...job, state: 'stopped' } }     // gone (the server restarted): stop asking
      if (job.state !== 'working' && job.state !== 'stopping') { clearInterval(tick); tick = undefined; load() }
    }, 1500)
  }
  let tick: ReturnType<typeof setInterval> | undefined
  onDestroy(() => clearInterval(tick))
  async function clearTiles(l: any) {
    if (!confirm(t('Delete the stored tiles of "{name}"? Without internet they cannot be fetched again.', { name: l.name }))) return
    if ((await attempt(() => api(`/api/layers/${l.id}/cache`, 'DELETE'))) !== undefined) say('Stored tiles cleared.')
    load()
  }
</script>

{#snippet authFields(a: Auth, keep: boolean)}
  <div class="row wrap small auth">
    <label class="row" style="margin:0">Authentication <select bind:value={a.kind} style="width:auto">
      <option value="none">None</option><option value="basic">User name and password</option><option value="bearer">Token (Bearer)</option>
      <option value="header">Custom header</option><option value="query">Key in the address</option></select></label>
    {#if a.kind === 'basic'}
      <input bind:value={a.user} placeholder="User name" autocomplete="off" maxlength="256" aria-label="User name" />
      <input type="password" bind:value={a.password} placeholder={keep ? 'Unchanged' : 'Password'} autocomplete="new-password" maxlength="4096" aria-label="Password" />
    {:else if a.kind === 'bearer'}
      <input type="password" bind:value={a.token} placeholder={keep ? 'Unchanged' : 'Token'} autocomplete="new-password" maxlength="4096" aria-label="Token" />
    {:else if a.kind === 'header' || a.kind === 'query'}
      <input bind:value={a.name} placeholder={a.kind === 'header' ? 'Header name, such as X-Api-Key' : 'Parameter name, such as key'} autocomplete="off" maxlength="64" aria-label={a.kind === 'header' ? 'Header name' : 'Parameter name'} />
      <input type="password" bind:value={a.value} placeholder={keep ? 'Unchanged' : a.kind === 'header' ? 'Header value' : 'Key'} autocomplete="new-password" maxlength="4096" aria-label={a.kind === 'header' ? 'Header value' : 'Key'} />
    {/if}
  </div>
  {#if a.kind !== 'none'}<p class="small soft">Sign-in details are kept sealed on this server and never shown again.</p>{/if}
{/snippet}

{#snippet entry(l: any, i: number)}
        <div class="row">
          <strong class="grow ellipsis">{l.name}</strong>
          <span class="chip" style="background:var(--soft)">{l.role === 'base' ? 'Base map' : 'Overlay'}</span>{#if l.auth}<span class="chip" style="background:var(--accent)" title="This layer signs in to its server.">Sign-in</span>{/if}<span class="small soft">{TYPE[l.type]}{l.refresh_s ? ` · refreshes every ${Math.round(l.refresh_s / 60)} min` : ''}</span>
        </div>
        {#if l.attribution}<div class="small soft">{l.attribution}</div>{/if}
        {#if l.problem}<div class="small bad">{l.problem}</div>{/if}
        {#if admin && l.auth?.plain_http}<div class="small soft">Sign-in details are sent unencrypted (http).</div>{/if}
        {#if admin && !l.fixed}
          <div class="row small tools">
            {#if layerSort.natural()}<button onclick={() => edit(l, { move: -1 })} disabled={i === 0} aria-label="Move up">↑</button><button onclick={() => edit(l, { move: 1 })} aria-label="Move down">↓</button>{/if}
            {#if ['xyz', 'wms', 'mbtiles', 'pmtiles', 'geotiff', 'gpkg-tiles'].includes(l.type)}<select value={l.role} onchange={(e) => edit(l, { role: e.currentTarget.value })} style="width:auto" aria-label="Role"><option value="base">Base map</option><option value="overlay">Overlay</option></select>{/if}
            {#if l.online}<button onclick={() => (aheadFor = aheadFor === l.id ? '' : l.id)} disabled={!l.ahead} title={l.ahead ? '' : 'This source does not allow fetching areas ahead of time. Tiles you view are still stored.'}>Fetch area…</button>
              <button onclick={() => clearTiles(l)}>Clear stored tiles</button>
              <label class="row small" style="margin:0"><span>Fetch a tile again after</span> <input type="number" min="0" max="3650" value={l.max_age_d || 0} onchange={(e) => edit(l, { max_age_d: Number(e.currentTarget.value) })} style="width:5em" aria-label="Days before a stored tile is fetched again" /> <span>days</span></label>{/if}
            {#if l.url && !l.key}<button onclick={() => openSign(l)}>{l.auth ? 'Edit sign-in' : 'Add sign-in'}</button>{/if}
            <button class="danger" onclick={() => remove(l)}>Remove</button>
          </div>
          {#if signFor === l.id}
            <div class="ahead">
              {@render authFields(signEdit, !!l.auth && signEdit.kind === l.auth.kind)}
              {#if signEdit.kind !== 'none' && plainHttp(l.url)}<p class="small bad">Over http, sign-in details travel unencrypted. They are accepted only for addresses on this server or a private network.</p>{/if}
              <div class="row wrap small" style="margin-top:0.4em">
                <button class="primary" onclick={() => saveSign(l, authBody(signEdit))}>Save</button>
                {#if l.auth}<button class="danger" onclick={() => removeSign(l)}>Remove sign-in</button>{/if}
                <button onclick={() => { signFor = ''; signEdit = noAuth() }}>Cancel</button>
              </div>
            </div>
          {/if}
          {#if aheadFor === l.id}
            <div class="ahead">
              <p class="small soft">Tiles you view are stored on this server as you go. To have an area ready before you need it, fetch it here.</p>
              <div class="row small wrap" role="radiogroup" aria-label="Area to fetch">
                <label class="row" style="margin:0"><input type="radio" name={'area-' + l.id} value="view" bind:group={areaMode} onchange={() => refreshEst(l)} style="width:auto" /> <span>The map's current view</span>{#if !app.mapView}<span class="soft">(open the map first)</span>{/if}</label>
                <label class="row" style="margin:0"><input type="radio" name={'area-' + l.id} value="district" bind:group={areaMode} onchange={() => { loadDivisions(); refreshEst(l) }} style="width:auto" /> <span>An administrative district</span></label>
              </div>
              {#if areaMode === 'district'}
                {#if divisions.length}
                  <div class="row small wrap" style="margin-top:0.4em">
                    <select bind:value={divCode} onchange={() => pickDivision(l)} aria-label="Administrative district" style="width:auto;max-width:100%"><option value="">Administrative district…</option>
                      {#each divisions as d (d.admin)}<option value={d.admin}>{d.name}</option>{/each}</select>
                    {#if districts.length}<select bind:value={distPick} onchange={() => refreshEst(l)} aria-label="Municipality" style="width:auto;max-width:100%"><option value="">The whole district</option>
                      {#each districts as d, i (i)}<option value={String(i)}>{d.name} ({d.kind || d.level})</option>{/each}</select>{/if}
                  </div>
                {:else}<p class="small soft">No district boundaries are on this server yet. Fetch them under Settings, Place names.</p>{/if}
              {/if}
              <div class="row small wrap" style="margin-top:0.4em">
                <label class="row" style="margin:0">Zoom <input type="number" min="0" max="19" bind:value={zmin} onchange={() => refreshEst(l)} style="width:4.5em" /> to <input type="number" min="0" max="19" bind:value={zmax} onchange={() => refreshEst(l)} style="width:4.5em" /></label>
                <button class="primary" onclick={() => startAhead(l)} disabled={job?.state === 'working' || !est || est.tiles === 0}>{#if sameArea(l)}Refetch{:else}Fetch{/if}</button>
                {#if job && job.layer === l.id}<span>{job.state === 'working' ? t('Fetching: {done} of {total}', { done: job.done, total: job.total }) : job.state === 'done' ? t('Done: {n} of {total} tiles stored.', { n: job.total - job.failed, total: job.total }) : 'Stopped.'}</span>
                  {#if job.state === 'working'}<button onclick={() => attempt(() => api('/api/layers/jobs/' + job.id, 'DELETE'))}>Stop</button>{/if}
                  {#if job.note}<span class="soft">{job.note}</span>{/if}{/if}
              </div>
              {#if sameArea(l)}<p class="small soft">{t('Fetched {date}.', { date: new Date(sameArea(l).t * 1000).toLocaleString(locale()) })}</p>{/if}
              {#if est}
                {#if est.tiles === 0}<p class="small bad">There are no tiles for this area at those zooms.</p>
                {:else}<p class="small">{t('{n} tiles to fetch.', { n: est.tiles })}</p>
                  {#if est.limit_tiles}<p class="small soft">{t('This source allows {n} in one download.', { n: est.limit_tiles })}</p>{/if}{/if}
              {:else if estErr}<p class="small bad">{estErr}</p>{/if}
              {#if l.fetched?.length}<p class="small soft">Fetched before:</p>
                {#each l.fetched.slice(0, 5) as f (f.t)}<div class="small soft">{f.label || t('The map view')}: {t('zoom {a} to {b}', { a: f.z[0], b: f.z[1] })}, {new Date(f.t * 1000).toLocaleDateString(locale())}</div>{/each}{/if}
            </div>
          {/if}
        {:else if l.fixed && !l.plugin}<div class="small soft">Configured when the server starts (MESHFU_TILES).</div>{/if}
        {#if admin && l.role === 'overlay'}
          <div class="row small tools look">
            {#if lines(l)}
              <label class="row" style="margin:0">Color <input type="color" value={l.color && /^#[0-9a-f]{6}$/i.test(l.color) ? l.color : '#d0245a'} onchange={(e) => edit(l, { color: e.currentTarget.value })} style="width:2.6em;padding:0;height:1.8em" /></label>
              <label class="row" style="margin:0">Lines <select value={String(l.width || 1)} onchange={(e) => edit(l, { width: Number(e.currentTarget.value) })} style="width:auto">
                {#each WIDTHS as [v, label] (v)}<option value={String(v)}>{label}</option>{/each}</select></label>
            {/if}
            <label class="row" style="margin:0">Opacity <input type="range" min="0.1" max="1" step="0.05" value={l.opacity ?? 1} onchange={(e) => edit(l, { opacity: Number(e.currentTarget.value) })} style="width:7em;padding:0" /> {Math.round((l.opacity ?? 1) * 100)}%</label>
            {#if l.look}<button onclick={() => edit(l, { look_reset: true })} title="Back to how this layer is drawn by default">Reset</button>{/if}
          </div>
        {/if}
{/snippet}

<div class="page">
  <h2>{t('Map Settings')}</h2>
  {#if tabs.length}
    <div class="row parts" role="tablist" aria-label="Map Settings">
      <button role="tab" aria-selected={!shown} class:on={!shown} onclick={() => (part = 'sources')}>{t('Map sources')}</button>
      {#each tabs as [k, , label] (k)}<button role="tab" aria-selected={shown?.[0] === k} class:on={shown?.[0] === k} onclick={() => (part = k)}>{t(label)}</button>{/each}
    </div>
  {/if}
  {#if shown}
    {#key shown[1]}<div class="icons-part"><PluginPane2 id={shown[1]} /></div>{/key}
  {:else}
  <p class="small soft">All maps are fetched through this server and stored on it, so devices that can only reach this server still get them, and anything viewed once is available offline. Choose the base map and overlays from "Layers" on the map.</p>

  <MapPlugins onopen={openPlugin} />
  <RegionMaps />
  <OfflineMaps layers={info?.layers || []} />

  <div class="card">
    <div class="row" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">Layers on this server</h3><SortPick s={layerSort} /></div>
    {#if admin && !layerSort.natural() && info?.layers?.length}<p class="small soft">Sort by draw order to move items.</p>{/if}
  <h3>{t('Base maps')}</h3>
    <p class="small soft">{t('One base map is shown on the map at a time: choose it under Layers on the map. Tick the ones you want to offer there.')}</p>
    {#if (info?.layers || []).filter((l: any) => l.role === 'base' && l.enabled).length > 1}
      <p class="small bad">{t('More than one base map is ticked. The map may slow down: keep one ticked unless you need to switch between them.')}</p>
    {/if}
    {#each layerSort.sort((info?.layers || []).filter((l: any) => l.role === 'base')) as l, i (l.id)}
      <div class="lyr" class:off={!l.enabled}>
        <div class="lyrgrid">
          <input type="checkbox" class="tick" checked={!!l.enabled} onchange={(e) => edit(l, { enabled: e.currentTarget.checked })} aria-label={t('Enabled') + ': ' + l.name} />
          <div class="lyrbody">{@render entry(l, i)}</div>
        </div>
      </div>
    {:else}<p class="soft">{t('No base maps yet.')}</p>{/each}

    <h3>{t('Overlays')}</h3>
    {#each layerSort.sort((info?.layers || []).filter((l: any) => l.role !== 'base')) as l, i (l.id)}
      <div class="lyr" class:off={!l.enabled}>
        <div class="lyrgrid">
          <input type="checkbox" class="tick" checked={!!l.enabled} onchange={(e) => edit(l, { enabled: e.currentTarget.checked })} aria-label={t('Enabled') + ': ' + l.name} />
          <div class="lyrbody">{@render entry(l, i)}</div>
        </div>
      </div>
    {:else}<p class="soft">{t('No overlays yet.')}</p>{/each}
    {#if info?.cache}<p class="small soft">Stored for offline use: {info.cache.tiles.toLocaleString(locale())} tiles, {size(info.cache.bytes)}.</p>{/if}
  </div>

  {#if admin}
    <div class="card">
      <h3>Add a common online source</h3>
      {#each info?.catalog || [] as c (c.key)}
        {@const have = info.layers.some((l: any) => l.key === c.key)}
        <div class="row catrow">
          <div class="grow" style="min-width:0">
            <strong>{c.name}</strong> <span class="chip" style="background:var(--soft)">{c.role === 'base' ? 'Base map' : 'Overlay'}</span>{#if c.type === 'style'}<span class="chip" style="background:var(--soft)">Vector</span>{/if}{#if c.refresh_s}<span class="chip" style="background:var(--soft)">Live</span>{/if}{#if !c.ahead}<span class="chip" style="background:var(--soft)">View-only caching</span>{/if}
            {#if c.about}<div class="small soft">{c.about}</div>{/if}
          </div>
          {#if have}<span class="small soft">Added</span>{:else}<button class="primary" onclick={() => addCatalogKey(c.key)}>Add</button>{/if}
        </div>
      {/each}
      <p class="small soft">"View-only caching" means the source's terms do not allow fetching whole areas ahead of time; tiles you actually view are still stored for offline use.</p>
    </div>
    <form class="card" onsubmit={addCustom}>
      <h3>Add another online source</h3>
      <div class="row wrap">
        <select bind:value={kind} style="width:auto" aria-label="Type"><option value="xyz">Tile server (XYZ / TMS-style / WMTS)</option><option value="wms">WMS server</option><option value="pmtiles">PMTiles archive on the web</option><option value="style">Vector map style (style JSON)</option></select>
        <select bind:value={role} style="width:auto" aria-label="Role"><option value="base">Base map</option><option value="overlay">Overlay</option></select>
        <input bind:value={name} placeholder="Name" required maxlength="60" style="max-width:14em" aria-label="Name" />
      </div>
      <input bind:value={url} required placeholder={kind === 'xyz' ? 'https://example.org/tiles/{z}/{x}/{y}.png' : kind === 'wms' ? 'https://example.org/wms?LAYERS=name' : kind === 'pmtiles' ? 'https://example.org/maps/region.pmtiles' : 'https://example.org/styles/bright/style.json'} aria-label="Address" style="margin-top:0.5em" />
      <div style="margin-top:0.5em">{@render authFields(addAuth, false)}</div>
      {#if addAuth.kind !== 'none' && plainHttp(url)}<p class="small bad">Over http, sign-in details travel unencrypted. They are accepted only for addresses on this server or a private network.</p>{/if}
      <div class="row wrap small" style="margin-top:0.5em">
        <label class="row" style="margin:0">Refresh <select bind:value={refresh} style="width:auto"><option value={0}>Never (static map)</option><option value={300}>Every 5 minutes</option><option value={900}>Every 15 minutes</option><option value={3600}>Hourly</option><option value={86400}>Daily</option></select></label>
        <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" bind:checked={ahead} style="width:auto" /> This source allows fetching areas ahead of time</label>
        <span class="grow"></span><button class="primary">Add</button>
      </div>
      <p class="small soft">Use a refresh time for layers that change, such as weather. Check a source's terms before allowing fetching ahead of time.</p>
    </form>
    <div class="card">
      <h3>Add a file</h3>
      <div class="row wrap"><input type="file" accept=".mbtiles,.pmtiles,.tif,.tiff,.gpkg,.geojson,.json,.kml,.kmz,.gpx,.zip,.fgb,.gml,.dxf,.topojson" bind:this={picker} aria-label="Map file" style="width:auto" />
        <label class="row small" style="margin:0">Tiles and pictures as <select bind:value={fileRole} style="width:auto"><option value="base">Base map</option><option value="overlay">Overlay</option></select></label>
        <button class="primary" onclick={upload} disabled={busy}>{busy ? 'Uploading…' : 'Upload'}</button></div>
      <p class="small soft">Tiles: MBTiles and PMTiles, raster or vector. Pictures: GeoTIFF. Shapes: GeoPackage, GeoJSON, KML, KMZ, GPX, a zipped shapefile, FlatGeobuf, GML, DXF and TopoJSON. A vector map style (a MapLibre or Mapbox style JSON) can also be uploaded; it may name a tile file already added here as "mbtiles://its name" or "pmtiles://its name".</p>
      <p class="small soft">Vector tiles added without a style are drawn in plain colors without labels. A style's labels need its font address to be reachable from this server at least once for each area viewed.</p>
    </div>
  {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 60em; min-width: 0; }
  .lyrgrid { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0.6em; align-items: start; }
  .tick { width: auto; margin-top: 0.35em; }
  .lyrbody { min-width: 0; }
  .lyr { padding: 0.5em 0; border-bottom: 1px solid var(--line); } .lyr.off { opacity: 0.6; } .lyr:last-of-type { border: 0; }
  .tools, .ahead, .wrap { flex-wrap: wrap; } .tools { margin-top: 0.3em; } .tools button { padding: 0.2em 0.6em; }
  .catrow { padding: 0.4em 0; border-bottom: 1px solid var(--line); align-items: center; }
  .ahead { margin-top: 0.4em; padding: 0.5em; background: var(--bg); border-radius: 6px; }
  .auth { min-width: 0; } .auth input { flex: 1 1 10em; min-width: 0; width: auto; } .auth label { flex-wrap: wrap; }
  .parts { gap: 0.3em; margin: 0 0 0.6em; flex-wrap: wrap; } .parts button { border-radius: 16px; padding: 0.25em 0.9em; } .parts button.on { background: var(--accent); color: var(--bg); border-color: var(--accent); }
</style>
