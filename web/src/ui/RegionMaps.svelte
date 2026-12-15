<script lang="ts">
  // Map Settings, "Download a region": a base map for an area, cut from the Protomaps planet (OpenStreetMap data) and
  // kept on this server as one file, shown as two base maps, "<name> (light)" and "<name> (dark)", that work with no
  // internet (services/regions.py). Unlike the OpenStreetMap tile servers, whose terms forbid downloading areas ahead,
  // the Protomaps planet is published for exactly this.
  import { onMount } from 'svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { locale } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  const admin = $derived(app.me?.role === 'admin')
  let regions = $state<any[]>([]), job = $state<any>({ state: 'idle' })
  let name = $state(''), area = $state<'view' | 'district'>('view'), maxzoom = $state(14), plan = $state<any>(null), busy = $state(false)
  let divisions = $state<any[]>([]), districts = $state<any[]>([]), divCode = $state(''), distPick = $state('')
  const DETAIL: [number, string][] = [[12, 'Towns and main roads'], [13, 'All roads'], [14, 'Streets and paths (recommended)'], [15, 'Full detail: every building and path']]
  async function load() { const v = await api('/api/regions').catch(() => null); if (v) { regions = v.regions; job = v.job } }
  onMount(() => { load(); const id = setInterval(() => { if (job?.state === 'running') load() }, 1500); return () => clearInterval(id) })
  async function loadDivisions() { if (!divisions.length) divisions = (await api('/api/districts').catch(() => null))?.divisions || [] }
  async function pickDivision() { distPick = ''; districts = []; plan = null; if (divCode) districts = (await api('/api/districts?admin=' + encodeURIComponent(divCode)).catch(() => null))?.districts || [] }
  const bounds = $derived(area === 'view' ? app.mapView?.bounds || null : !divCode ? null : distPick === '' ? divisions.find((d) => d.admin === divCode)?.bounds || null : districts[Number(distPick)]?.bounds || null)
  const areaName = $derived(area !== 'district' || !divCode ? '' : distPick === '' ? divisions.find((d) => d.admin === divCode)?.name || '' : districts[Number(distPick)]?.name || '')
  const mb = (b: number) => (b < 1e9 ? (b / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 }) + ' MB' : (b / 1e9).toLocaleString(locale(), { maximumFractionDigits: 2 }) + ' GB')
  async function check() {
    if (!bounds) { say(area === 'view' ? 'Open the map and move to the area first.' : 'Choose a state or district.'); return }
    busy = true; plan = null
    plan = await attempt(() => api('/api/regions/plan', 'POST', { bounds, maxzoom }))
    busy = false
  }
  async function download() {
    if (!plan || !bounds) return
    const out = await attempt(() => api('/api/regions', 'POST', { name: name.trim() || areaName || 'Region', bounds, maxzoom, label: areaName }))
    if (out) { job = out; plan = null; say('Downloading. The new base maps appear when it is done.') }
  }
  async function remove(r: any) {
    if (!confirm(t('Remove the region "{name}" and its light and dark base maps?', { name: r.name }))) return
    if (await attempt(() => api('/api/regions/' + r.id, 'DELETE'))) { regions = regions.filter((x) => x.id !== r.id); say('Removed.') }
  }
  const sort = sorter<any>('regions', {
    name: { label: 'Region', get: (r) => r.name },
    detail: { label: 'Detail', get: (r) => r.maxzoom, kind: 'number' },
    size: { label: 'Size', get: (r) => r.bytes, kind: 'number' },
    t: { label: 'Downloaded', get: (r) => r.t, kind: 'time' },
    build: { label: 'Map data of', get: (r) => r.build },
  }, 't')
  const built = (b: string) => (/^(\d{4})(\d{2})(\d{2})/.exec(b || '') || []).slice(1).join('-')
  const pct = $derived(job?.total ? Math.round((100 * job.done) / job.total) : 0)
</script>

<div class="card">
  <h3 style="margin:0 0 0.3em">{t('Download a region')}</h3>
  <p class="small soft">A full base map for an area, with every zoom level, kept on this server and shown with no internet: as two base maps, light and dark, that the night colors work with too. The map data is OpenStreetMap's, from the Protomaps planet, which is published for downloading areas. The OpenStreetMap tile servers themselves may not be downloaded ahead.</p>

  {#if job?.state === 'running'}
    <div class="prog" role="status"><strong>{job.name}</strong>: {job.step}{#if job.total} · {mb(job.done)} of {mb(job.total)}{/if}
      {#if job.total}<div class="bar"><span style="width:{pct}%"></span></div>{/if}</div>
  {:else if job?.state === 'failed'}<p class="small bad">{t('The last download failed')}: {job.error}</p>
  {/if}

  {#if admin}
    <div class="form">
      <label>{t('Name')} <input bind:value={name} maxlength="50" placeholder={areaName || 'For example: Vermont'} /></label>
      <div class="row wrap">
        <label class="row pick"><input type="radio" name="rg-area" checked={area === 'view'} onchange={() => { area = 'view'; plan = null }} style="width:auto" /> {t('The area the map shows')}</label>
        <label class="row pick"><input type="radio" name="rg-area" checked={area === 'district'} onchange={() => { area = 'district'; plan = null; loadDivisions() }} style="width:auto" /> {t('A state or a town')}</label>
      </div>
      {#if area === 'district'}
        <div class="row wrap">
          <select bind:value={divCode} onchange={pickDivision} aria-label={t('State')} style="width:auto"><option value="">{t('State…')}</option>{#each divisions as d (d.admin)}<option value={d.admin}>{d.name}</option>{/each}</select>
          {#if districts.length}<select bind:value={distPick} onchange={() => (plan = null)} aria-label={t('District')} style="width:auto"><option value="">{t('The whole state')}</option>{#each districts as d, i (i)}<option value={String(i)}>{d.name} ({d.kind || d.level})</option>{/each}</select>{/if}
        </div>
        {#if !divisions.length}<p class="small soft">{t('States and towns come from the place names on this server (Settings, Place names).')}</p>{/if}
      {:else}<p class="small soft">{app.mapView ? t('The area the main map shows now.') : t('Open the map and move to the area first.')}</p>{/if}
      <label>{t('Detail')} <select bind:value={maxzoom} onchange={() => (plan = null)} style="width:auto">{#each DETAIL as [z, label] (z)}<option value={z}>{t(label)}</option>{/each}</select></label>
      <div class="row wrap">
        <button onclick={check} disabled={busy || job?.state === 'running'}>{busy ? t('Checking…') : t('Check the size')}</button>
        {#if plan}<span class="small">{plan.tiles.toLocaleString(locale())} {t('tiles')}, <strong>{mb(plan.bytes)}</strong>, {t('map data of')} {built(plan.build)}</span>
          <button class="primary" onclick={download} disabled={job?.state === 'running' || !plan.tiles}>{t('Download')}</button>{/if}
      </div>
    </div>
  {/if}

  {#if regions.length}
    <div class="scroll"><table class="small">
      <thead><tr>{#each Object.keys(sort.cols) as k (k)}<SortTh s={sort} key={k} />{/each}{#if admin}<th></th>{/if}</tr></thead>
      <tbody>{#each sort.sort(regions) as r (r.id)}
        <tr><td><strong>{r.name}</strong><div class="soft">{r.styles.map((s: any) => s.name).join(', ')}</div></td>
          <td>{DETAIL.find((d) => d[0] === r.maxzoom)?.[1] || r.maxzoom}</td><td class="nowrap">{mb(r.bytes)}</td>
          <td class="nowrap">{new Date(r.t * 1000).toLocaleDateString(locale())}</td><td class="nowrap">{built(r.build)}</td>
          {#if admin}<td><button class="mini" onclick={() => remove(r)}>{t('Remove')}</button></td>{/if}</tr>
      {/each}</tbody>
    </table></div>
    <p class="small soft">{t('Choose a region\'s light or dark base map under Base maps, or for day and night in the map\'s Layers panel.')}</p>
  {/if}
</div>

<style>
  .form { display: flex; flex-direction: column; gap: 0.5em; margin: 0.4em 0 0.6em; } .form label { display: flex; flex-direction: column; gap: 0.2em; } .form label.pick { flex-direction: row; align-items: center; gap: 0.4em; }
  .wrap { flex-wrap: wrap; gap: 0.5em; align-items: center; }
  .prog { margin: 0.4em 0; } .bar { height: 8px; border-radius: 4px; background: var(--line); overflow: hidden; margin-top: 0.3em; } .bar span { display: block; height: 100%; background: var(--accent); }
  .bad { color: var(--bad); } .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } td { padding: 0.3em 0.4em; border-bottom: 1px solid var(--line); vertical-align: top; } .nowrap { white-space: nowrap; }
</style>
