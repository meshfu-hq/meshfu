<script lang="ts">
  // Back to the car, on the map: mark the car (or the tent) where the phone is, the trail walked since, and an arrow
  // back with the distance. All on this device (lib/car.svelte.ts); no internet needed. The mark and trail are drawn
  // on the map whenever a mark is set; the panel opens from the map's 🚗 button.
  import { onDestroy, untrack } from 'svelte'
  import type maplibregl from 'maplibre-gl'
  import { car, startWatch, stopWatch, markHere, forget, setSunset, way, startCompass, stopCompass, spell } from '../lib/car.svelte'
  import { nextSunset } from '../lib/sun'
  import FindArrow from './FindArrow.svelte'

  let { map, open = false, onclose }: { map: maplibregl.Map | undefined; open?: boolean; onclose: () => void } = $props()
  let name = $state('car')
  const SRC = 'back-to-car'
  const w = $derived(way())
  const sunset = $derived(car.here ? nextSunset(car.here.lat, car.here.lon) : null)

  $effect(() => { if (open) untrack(() => { startWatch(); startCompass() }) })
  onDestroy(() => stopCompass())

  function data(): any {
    const f: any[] = []
    if (car.trail.length > 1) f.push({ type: 'Feature', properties: { k: 'trail' }, geometry: { type: 'LineString', coordinates: car.trail.map((p) => [p[1], p[0]]) } })
    if (car.mark) f.push({ type: 'Feature', properties: { k: 'mark', name: car.mark.name }, geometry: { type: 'Point', coordinates: [car.mark.lon, car.mark.lat] } })
    return { type: 'FeatureCollection', features: f }
  }
  function draw() {
    if (!map || !map.isStyleLoaded()) return
    const src = map.getSource(SRC) as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data()); return }
    map.addSource(SRC, { type: 'geojson', data: data() })
    map.addLayer({ id: SRC + '-trail', type: 'line', source: SRC, filter: ['==', ['get', 'k'], 'trail'], paint: { 'line-color': '#e65100', 'line-width': 3, 'line-dasharray': [2, 1.5] } })
    map.addLayer({ id: SRC + '-mark', type: 'circle', source: SRC, filter: ['==', ['get', 'k'], 'mark'], paint: { 'circle-radius': 9, 'circle-color': '#e65100', 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } })
  }
  $effect(() => { car.trail.length; car.mark; draw() })
  $effect(() => { const m = map; if (!m) return; m.on('styledata', draw); return () => { m.off('styledata', draw) } })
  onDestroy(() => {
    if (!map) return
    for (const id of [SRC + '-trail', SRC + '-mark']) if (map.getLayer(id)) map.removeLayer(id)
    if (map.getSource(SRC)) map.removeSource(SRC)
  })
  function showAll() {
    if (!map || !car.mark) return
    const pts = [[car.mark.lon, car.mark.lat], ...(car.here ? [[car.here.lon, car.here.lat]] : [])]
    const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1])
    map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 80, maxZoom: 17 })
  }
  function mark() { if (markHere(name)) showAll() }
  function close() { stopCompass(); onclose() }
</script>

{#if open}
  <div class="small car" role="dialog" aria-label="Back to the car">
    <div class="row head"><span class="grow">Back to the car</span><button class="mini" onclick={close} aria-label="Close">✕</button></div>
    {#if car.error}<p class="small">{car.error}</p>{/if}
    {#if !car.mark}
      <p class="small soft">Mark where you leave the car or pitch the tent. Your trail is kept as you walk, and an arrow shows the way back. It stays on this phone and needs no internet.</p>
      <div class="row"><input bind:value={name} maxlength="30" aria-label="What to mark" placeholder="car, tent, camp" style="flex:1" />
        <button class="primary" onclick={mark} disabled={!car.here}>Mark it here</button></div>
      {#if !car.here && !car.error}<p class="small soft">Finding your position…</p>{/if}
    {:else}
      {#if w}
        <FindArrow toward={w.b} heading={car.heading} metres={w.d} name={car.mark.name} />
        <p class="small soft center">{w.d < 15 ? 'You are there.' : `About ${spell(w.d / (3000 / 3600))} at a slow walk.`}</p>
      {:else}<p class="small soft">Finding your position…</p>{/if}
      {#if car.compass === 'no'}<p class="small soft">This phone gives no compass reading here: the arrow points as on a map, north up.</p>{/if}
      {#if car.compass === 'ask'}<button onclick={startCompass}>Use the compass</button>{/if}
      <label class="row pick"><input type="checkbox" checked={car.sunset} onchange={(e) => setSunset(e.currentTarget.checked)} style="width:auto" /> Warn me if walking back would end after dark</label>
      {#if car.sunset && sunset}<p class="small soft">{`Sunset here at ${sunset.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.`}</p>{/if}
      <div class="row wrap">
        <button onclick={showAll}>Show on the map</button>
        <button class="danger" onclick={() => { if (confirm('Forget the mark and the trail?')) { forget(); stopWatch() } }}>Forget the mark</button>
      </div>
      <p class="small soft">{car.trail.length > 1 ? `Trail: ${car.trail.length} points kept on this phone.` : 'Your trail is kept as you walk while this is open.'}</p>
    {/if}
  </div>
{/if}

<style>
  .car { display: flex; flex-direction: column; gap: 0.4em; width: 21em; max-width: calc(100vw - 1.5em); order: 3; padding: 0.6em 0.8em; max-height: 72vh; overflow-y: auto;
    background: var(--panel); color: var(--ink); border: 1px solid var(--line); border-radius: 8px; box-shadow: 0 1px 6px rgba(0, 0, 0, 0.3); }
  .head { font-weight: 600; } .center { text-align: center; } .wrap { flex-wrap: wrap; gap: 0.4em; } .pick { margin: 0; gap: 0.5em; }
</style>
