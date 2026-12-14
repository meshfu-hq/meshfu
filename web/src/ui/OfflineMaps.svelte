<script lang="ts">
  // Offline maps in one press (services/offline_maps.py): an area's whole base map fetched once and kept on this
  // server. The size is shown before anything is fetched; fetching goes on where it stopped; nothing while dark.
  import { onMount, onDestroy } from 'svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { prefs } from '../lib/prefs.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let { layers = [] }: { layers?: any[] } = $props()
  const admin = $derived(app.me.role === 'admin')
  let regions = $state<any[]>([]), est = $state<any>(null), pick = $state(0), name = $state(''), layer = $state(''), busy = $state(false)
  const allowed = $derived(layers.filter((l: any) => l.role === 'base' && l.online && l.ahead && l.enabled))
  const shown = $derived(allowed.find((l: any) => l.id === prefs.baseLayer) || allowed[0])
  const size = (n: number) => (n < 1048576 ? Math.round(n / 1024) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB')
  const STATE: Record<string, string> = { waiting: 'Waiting', working: 'Fetching', stopping: 'Stopping', stopped: 'Stopped', done: 'Saved offline' }
  const stateText = (r: any) => (r.note === 'dark' && r.state === 'waiting' ? 'Waiting: MeshFu is dark' : r.state === 'stopped' && r.note && r.note !== 'dark' ? r.note : STATE[r.state] || r.state)   // a stopped region's note is the server's whole sentence (disk full, layer removed, tiles failing)
  const sort = sorter<any>('offline-maps', {
    name: { label: 'Name', get: (r) => r.name },
    map: { label: 'Map', get: (r) => r.layer_name },
    detail: { label: 'Detail', get: (r) => r.maxzoom, kind: 'number' },
    size: { label: 'Size', get: (r) => r.bytes_est, kind: 'number' },
    done: { label: 'Progress', get: (r) => r.percent, kind: 'number' },
    state: { label: 'State', get: (r) => stateText(r) },
    made: { label: 'Started', get: (r) => r.created, kind: 'number' },
  }, 'made')

  async function load() { const v = await api('/api/offline-maps').catch(() => null); if (v) regions = v.regions }
  let tick: any
  onMount(() => { load(); tick = setInterval(() => { if (regions.some((r) => ['waiting', 'working', 'stopping'].includes(r.state))) load() }, 2000) })
  onDestroy(() => clearInterval(tick))

  async function measure(maxzoom?: number) {
    if (!app.mapView) { say('Open the map and move to the area first.'); return }
    const lid = layer || shown?.id
    if (!lid) return
    busy = true
    est = await attempt(() => api('/api/offline-maps/estimate', 'POST', { layer: lid, bounds: app.mapView!.bounds, maxzoom }))
    busy = false
    if (est) { pick = est.choices.some((c: any) => c.maxzoom === est.maxzoom && c.allowed) ? est.maxzoom : -1; layer = lid }
  }
  const chosen = $derived(est?.choices?.find((c: any) => c.maxzoom === pick) || est)
  async function start() {
    if (!est || !chosen?.allowed) return
    const r = await attempt(() => api('/api/offline-maps', 'POST', { name: name || 'Offline map', layer: est.layer, bounds: est.bounds, maxzoom: pick }))
    if (r) { say('Fetching in the background. It goes on where it stopped if MeshFu restarts.'); est = null; name = ''; load() }
  }
  const act = async (r: any, what: string) => { await attempt(() => api(`/api/offline-maps/${r.id}/${what}`, 'POST')); load() }
  async function forget(r: any) {
    if (!confirm(`Forget the offline map "${r.name}"?`)) return
    // the map is forgotten either way; this second question is only about the tiles, so it says what each button does
    const tiles = confirm('Remove its stored tiles too? OK removes them (tiles another offline map needs are kept); Cancel keeps them.')
    await attempt(() => api(`/api/offline-maps/${r.id}?tiles=${tiles}`, 'DELETE')); load()
  }
</script>

<div class="card">
  <div class="row" style="margin-bottom:0.4em"><h3 class="grow" style="margin:0">Offline maps</h3>{#if regions.length > 1}<SortPick s={sort} />{/if}</div>
  <p class="small soft">An area's whole map, fetched once and kept on this server, so the map works there with no internet. Only maps whose source allows it can be fetched.</p>
  {#if admin}
    {#if !allowed.length}
      <p class="small soft">No base map here allows fetching whole areas. Add one from the list below, such as USGS Topo.</p>
    {:else if !est}
      <div class="row wrap">
        {#if allowed.length > 1}<select value={layer || shown?.id} onchange={(e) => (layer = e.currentTarget.value)} style="width:auto" aria-label="Map">{#each allowed as l (l.id)}<option value={l.id}>{l.name}</option>{/each}</select>{/if}
        <button class="primary" onclick={() => measure()} disabled={busy}>Save this area for offline use…</button>
      </div>
      <p class="small soft">{app.mapView ? 'The area is what the main map shows now.' : 'Open the map and move to the area first.'}</p>
    {:else}
      <div class="est">
        <p class="small">{`Map: ${est.layer_name}.`}</p>
        {#each est.choices as c (c.maxzoom)}
          <label class="row choice" class:no={!c.allowed}>
            <input type="radio" name="detail" value={c.maxzoom} bind:group={pick} disabled={!c.allowed} style="width:auto" />
            <span class="grow">{c.label}</span>
            <span class="small soft">{c.tiles.toLocaleString(prefs.lang || undefined)} tiles, about {size(c.bytes)}</span>
          </label>
        {/each}
        <p class="small soft">{est.measured ? 'Sizes are worked out from the tiles of this map already stored.' : 'Sizes are a rough guess until some tiles of this map are stored.'} {`Free space on this server: ${size(est.free_bytes)}.`}</p>
        {#if est.choices.some((c: any) => !c.allowed)}<p class="small soft">{`Choices over ${est.max_tiles.toLocaleString(prefs.lang || undefined)} tiles, or bigger than the free space, cannot be chosen. Zoom the map in to a smaller area for more detail.`}</p>{/if}
        <div class="row wrap">
          <input bind:value={name} placeholder="Name, such as Home or Camp" maxlength="60" style="flex:1;min-width:10em" />
          <button class="primary" onclick={start} disabled={!chosen?.allowed}>Fetch</button>
          <button onclick={() => (est = null)}>Cancel</button>
        </div>
      </div>
    {/if}
  {/if}
  {#each sort.sort(regions) as r (r.id)}
    <div class="reg">
      <div class="row wrap">
        <strong class="grow ellipsis">{r.name}</strong>
        <span class="chip" class:ok={r.state === 'done'}>{stateText(r)}</span>
      </div>
      <div class="small soft">{`${r.layer_name}, detail to zoom ${r.maxzoom}, about ${size(r.bytes_est)}.`}</div>
      {#if r.state !== 'done'}
        <div class="bar" role="progressbar" aria-valuenow={r.percent} aria-valuemin="0" aria-valuemax="100"><div style="width:{r.percent}%"></div></div>
        <div class="small soft">{`${r.done.toLocaleString(prefs.lang || undefined)} of ${r.total.toLocaleString(prefs.lang || undefined)} tiles (${r.percent}%).`}{r.failed ? ` ${r.failed} could not be fetched.` : ''}</div>
      {:else if r.failed}<div class="small soft">{`${r.failed} tiles could not be fetched.`}</div>{/if}
      {#if admin}
        <div class="row small tools">
          {#if r.state === 'working' || r.state === 'waiting'}<button onclick={() => act(r, 'stop')}>Stop</button>{/if}
          {#if r.state === 'stopped'}<button onclick={() => act(r, 'resume')}>Resume</button>{/if}
          {#if r.state === 'done' && r.failed}<button onclick={() => act(r, 'resume')} title="Fetch again the tiles that failed">Try again</button>{/if}
          <button class="danger" onclick={() => forget(r)}>Forget…</button>
        </div>
      {/if}
    </div>
  {/each}
</div>

<style>
  .wrap { flex-wrap: wrap; }
  .est { padding: 0.5em; background: var(--bg); border-radius: 6px; display: flex; flex-direction: column; gap: 0.3em; }
  .choice { margin: 0; gap: 0.5em; flex-wrap: wrap; } .choice.no { opacity: 0.55; }
  .reg { border-top: 1px solid var(--line); padding: 0.5em 0; display: flex; flex-direction: column; gap: 0.25em; }
  .chip.ok { background: var(--ok); color: #fff; }
  .bar { height: 6px; border-radius: 3px; background: var(--soft); overflow: hidden; } .bar div { height: 100%; background: var(--accent); }
  .tools { gap: 0.4em; flex-wrap: wrap; } .tools button { padding: 0.2em 0.6em; }
</style>
