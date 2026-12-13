<script lang="ts">
  // A plain map for the simple view and the kids' screen: the chosen base map (map tiles only), the people given, and
  // you. No layers, drawing or radio details. Fits everyone in view; tap a name to find them.
  import { onDestroy, onMount } from 'svelte'
  import maplibregl from 'maplibre-gl'
  import { app } from '../lib/state.svelte'
  import { prefs } from '../lib/prefs.svelte'
  import { car } from '../lib/car.svelte'
  import type { Target } from '../lib/friends.svelte'
  import { t } from '../lib/i18n.svelte'

  let { people = [], onpick = null }: { people?: Target[]; onpick?: null | ((t: Target) => void) } = $props()
  let el = $state<HTMLDivElement>(), map: maplibregl.Map | undefined, ready = false, fitted = false

  // a base map that is plain map tiles (most are); vector styles and files are left to the full map
  const raster = (l: any) => !['geojson', 'kml', 'gpx', 'style', 'live'].includes(l.type) && !(l.vector_layers?.length)
  function base() {
    const bases = app.layers.filter((l: any) => l.enabled && l.role === 'base' && raster(l))
    return bases.find((l: any) => l.id === prefs.baseLayer) || bases[0]
  }
  const COLOR: Record<string, string> = { help: '#c62828', pickup: '#b45309', ok: '#2e7d32' }
  function data(): any {
    const f: any[] = people.map((p) => ({ type: 'Feature', properties: { key: p.key, name: p.name, color: COLOR[p.state || ''] || p.color || '#1565c0' }, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } }))
    if (car.here) f.push({ type: 'Feature', properties: { key: '', name: t('You'), color: '#111' }, geometry: { type: 'Point', coordinates: [car.here.lon, car.here.lat] } })
    return { type: 'FeatureCollection', features: f }
  }
  function draw() {
    if (!map || !ready) return
    const src = map.getSource('people') as maplibregl.GeoJSONSource | undefined
    if (src) src.setData(data())
    if (!fitted) fit()
  }
  function fit() {
    const pts = data().features.map((f: any) => f.geometry.coordinates)
    if (!map || !pts.length) return
    fitted = true
    const lons = pts.map((p: number[]) => p[0]), lats = pts.map((p: number[]) => p[1])
    map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 50, maxZoom: 15, duration: 0 })
  }
  onMount(() => {
    const b = base()
    const sources: any = { people: { type: 'geojson', data: { type: 'FeatureCollection', features: [] } } }
    const layers: any[] = [{ id: 'bg', type: 'background', paint: { 'background-color': '#dfe6ec' } }]
    if (b) {
      sources.base = { type: 'raster', tiles: [`${location.origin}/api/layers/${b.id}/{z}/{x}/{y}`], tileSize: 256, minzoom: b.minzoom || 0, maxzoom: b.maxzoom || 19, attribution: b.attribution || '' }
      layers.push({ id: 'base', type: 'raster', source: 'base' })
    }
    layers.push({ id: 'dot', type: 'circle', source: 'people', paint: { 'circle-radius': 10, 'circle-color': ['get', 'color'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } })
    layers.push({ id: 'name', type: 'symbol', source: 'people', layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 15, 'text-offset': [0, 1.3], 'text-anchor': 'top' },
      paint: { 'text-color': '#111', 'text-halo-color': '#fff', 'text-halo-width': 2 } })
    map = new maplibregl.Map({ container: el!, style: { version: 8, glyphs: `${location.origin}/glyphs/{fontstack}/{range}.pbf`, sources, layers }, center: [0, 20], zoom: 1.5, attributionControl: { compact: true } })
    map.on('load', () => { ready = true; draw() })
    map.on('click', 'dot', (e: any) => { const key = e.features?.[0]?.properties?.key; const p = people.find((x) => x.key === key); if (p) onpick?.(p) })
    map.on('mouseenter', 'dot', () => { if (map) map.getCanvas().style.cursor = 'pointer' })
    map.on('mouseleave', 'dot', () => { if (map) map.getCanvas().style.cursor = '' })
  })
  $effect(() => { people; car.here; draw() })
  onDestroy(() => { map?.remove(); map = undefined })
</script>

<div class="smap" bind:this={el} role="img" aria-label="Map of where everyone is"></div>
{#if !base()}<p class="small soft">No base map is set up here, so only the dots are shown.</p>{/if}

<style>
  .smap { width: 100%; height: min(55vh, 28em); border-radius: 10px; overflow: hidden; border: 1px solid var(--line); }
</style>
