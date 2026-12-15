<script lang="ts">
  // Map Settings, "Map plugins": the plugins that add to the map, so they can be found where maps are set up.
  // Each shows whether it is here and on, and one button: Open, Enable… or Install… (the same dialog as when something
  // needs a plugin: it installs, checks the signature and enables, in one press).
  import { onMount } from 'svelte'
  import { app } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { askForPlugin } from '../lib/needplugin.svelte'

  let { onopen = (_id: string) => {} }: { onopen?: (id: string) => void } = $props()
  const admin = $derived(app.me?.role === 'admin')
  // what each adds to the map, in the order a person setting up maps meets them
  const MAP_PLUGINS: [string, string][] = [
    ['contours', 'Contour lines from Contournado over any base map, downloaded for the areas you need'],
    ['structures', 'Police, fire, hospitals, shelters, fuel, water and more on the map'],
    ['weather', 'Rain radar, temperature, wind and warnings over the map, and weather maps you add'],
    ['mapfiles', 'GeoTIFF pictures, GeoPackages and shapefiles as map layers'],
    ['coverage', "Where each node should be heard, from the terrain, as a layer on the map"],
    ['wardrive', 'Where the mesh is really heard, measured while moving, as a layer on the map'],
    ['plan', 'Routes, maps printed on paper, and offline map exports'],
  ]
  let installed = $state<any[]>([]), avail = $state<any>(null), busy = $state('')
  async function load() {
    installed = (await api('/api/plugins/v2').catch(() => null))?.plugins || []
    if (admin) avail = await api('/api/plugins/v2-available').catch(() => null)
  }
  onMount(load)
  const rows = $derived(MAP_PLUGINS.map(([id, use]) => {
    const here = installed.find((p) => p.id === id), more = avail?.plugins?.find((p: any) => p.id === id)
    const state = here ? (here.enabled ? 'on' : here.reason ? 'broken' : 'off') : more ? (more.source === 'index' ? 'unreachable' : 'missing') : 'unknown'
    return { id, use, state, name: here?.name || more?.name || id, here, more }
  }).filter((r) => admin || r.state === 'on'))
  const LABEL: Record<string, string> = { on: 'Enabled', off: 'Disabled', missing: 'Not installed', unreachable: 'Not installed', broken: 'Cannot run', unknown: '' }
  async function get(r: any) {
    busy = r.id
    const src = r.here || r.more || {}
    const ok = await askForPlugin({ plugin: r.id, name: r.name, why: r.use.charAt(0).toLowerCase() + r.use.slice(1), installed: !!r.here, available: r.state !== 'unreachable',
      about: src.about || '', kind: src.kind || [], requires: src.requires || [], optional: (src.optional || []).map((o: any) => (typeof o === 'string' ? o : o.scope)),
      trust: 'official', source: r.more?.source === 'here' ? 'the plugin store on this machine' : 'the MeshFu project', bytes: r.more?.bytes, mode: '' })
    busy = ''
    if (ok) await load()
  }
</script>

<div class="card">
  <h3 style="margin:0 0 0.3em">{t('Map plugins')}</h3>
  <p class="small soft">{t('Plugins that add to the map. Each is installed and enabled here in one step.')}</p>
  {#each rows as r (r.id)}
    <div class="row prow">
      <div class="grow"><strong>{t(r.name)}</strong> {#if LABEL[r.state]}<span class="chip" class:on={r.state === 'on'} class:notin={r.state === 'missing' || r.state === 'unreachable'}>{t(LABEL[r.state])}</span>{/if}
        <div class="small soft">{t(r.use)}</div>
        {#if r.state === 'unreachable'}<div class="small soft">{t('Needs the internet or a plugin store on this machine to install.')}</div>{/if}
        {#if r.state === 'broken'}<div class="small bad">{r.here?.reason}</div>{/if}</div>
      {#if r.state === 'on'}<button onclick={() => onopen(r.id)}>{t('Open')}</button>
      {:else if admin && (r.state === 'off' || r.state === 'missing')}<button class="primary" onclick={() => get(r)} disabled={busy === r.id}>{r.state === 'off' ? t('Enable…') : t('Install…')}</button>
      {:else if admin && r.state === 'unreachable'}<button class="primary" disabled>{t('Install…')}</button>{/if}
    </div>
  {:else}<p class="small soft">{t('No map plugins are enabled.')}</p>{/each}
</div>

<style>
  .prow { gap: 0.6em; align-items: center; padding: 0.45em 0; border-bottom: 1px solid var(--line); }
  .prow:last-child { border-bottom: 0; }
  .grow { flex: 1; min-width: 0; }
  .chip { font-size: 0.75em; padding: 0.05em 0.5em; border-radius: 999px; background: var(--soft); color: #fff; margin-left: 0.3em; }
  .chip.on { background: var(--ok); } .chip.notin { background: transparent; color: var(--soft); border: 1px dashed var(--soft); }
  .bad { color: var(--bad); }
</style>
