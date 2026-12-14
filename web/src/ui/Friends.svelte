<script lang="ts">
  // Where are my friends, on the map: the people in Contacts whose radios are heard here (and those who said where they
  // are through the Safety plugin), each with when their radio was last heard and how old their position is, a button
  // to show them on the map and the Find arrow to them. Drawn on the map while the panel is open.
  import { onDestroy, untrack } from 'svelte'
  import type maplibregl from 'maplibre-gl'
  import { friends, loadBoard, away, age, stateWords, type Target } from '../lib/friends.svelte'
  import { t } from '../lib/i18n.svelte'
  import { startWatch } from '../lib/car.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { dist } from '../lib/prefs.svelte'
  import { ago } from '../lib/state.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'
  import FindPanel from './FindPanel.svelte'

  let { map, open = false, onclose }: { map: maplibregl.Map | undefined; open?: boolean; onclose: () => void } = $props()
  let finding = $state('')
  const SRC = 'friends'
  const list = $derived(friends())
  const sort = sorter<Target>('friends', {
    name: { label: 'Name', get: (x) => x.name },
    far: { label: 'Distance', get: (x) => away(x), kind: 'number' },
    heard: { label: 'Heard', get: (x) => x.heard, kind: 'time' },
    t: { label: 'Position', get: (x) => x.t, kind: 'time' },
  }, 'name')
  const rows = $derived(sort.sort(list))

  $effect(() => { if (open) untrack(() => { loadBoard(); startWatch() }) })      // distances need this phone's position
  const every = setInterval(() => { if (open) loadBoard() }, 60000)
  onDestroy(() => clearInterval(every))

  const COLOR: Record<string, string> = { help: '#c62828', pickup: '#b45309', ok: '#2e7d32' }
  function data(): any {
    return { type: 'FeatureCollection', features: open ? list.map((f) => ({ type: 'Feature', properties: { name: f.name, color: COLOR[f.state || ''] || f.color || '#1565c0' },
      geometry: { type: 'Point', coordinates: [f.lon, f.lat] } })) : [] }
  }
  function draw() {
    if (!map || !map.isStyleLoaded()) return
    const src = map.getSource(SRC) as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data()); return }
    map.addSource(SRC, { type: 'geojson', data: data() })
    map.addLayer({ id: SRC + '-dot', type: 'circle', source: SRC, paint: { 'circle-radius': 8, 'circle-color': ['get', 'color'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 } })
    map.addLayer({ id: SRC + '-name', type: 'symbol', source: SRC, layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 13, 'text-offset': [0, 1.3], 'text-anchor': 'top' },
      paint: { 'text-color': '#111', 'text-halo-color': '#fff', 'text-halo-width': 1.5 } })
  }
  $effect(() => { list; open; draw() })
  $effect(() => { const m = map; if (!m) return; m.on('styledata', draw); return () => { m.off('styledata', draw) } })
  onDestroy(() => {
    if (!map) return
    for (const id of [SRC + '-dot', SRC + '-name']) if (map.getLayer(id)) map.removeLayer(id)
    if (map.getSource(SRC)) map.removeSource(SRC)
  })
  function show(f: Target) { map?.flyTo({ center: [f.lon, f.lat], zoom: Math.max(map.getZoom(), 14) }) }
  function showAll() {
    if (!map || !list.length) return
    const lons = list.map((f) => f.lon), lats = list.map((f) => f.lat)
    map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 80, maxZoom: 15 })
  }
</script>

{#if open}
  <div class="small friends" role="dialog" aria-label="Where are my friends">
    <div class="row head"><span class="grow">Where are my friends</span><button class="mini" onclick={onclose} aria-label="Close">✕</button></div>
    {#if finding}
      <FindPanel pick={finding} onpicked={(x) => { if (!x) finding = '' }} />
    {:else if !list.length}
      <p class="soft">No friends with a position yet. Link a person's radio to them under Contacts, and they appear here once their radio sends a position.</p>
    {:else}
      <div class="row"><button onclick={showAll}>Show them all</button><span class="grow"></span><span class="narrowonly"><SortPick s={sort} /></span></div>
      <table class="wide">
        <thead><tr><SortTh s={sort} key="name" /><SortTh s={sort} key="far" /><SortTh s={sort} key="heard" /><SortTh s={sort} key="t" /><th></th></tr></thead>
        <tbody>{#each rows as f (f.key)}{@const d = away(f)}
          <tr><td><strong>{f.name}</strong>{#if f.state}<div class="state {f.state}">{stateWords(f.state)}</div>{/if}</td>
            <td>{d != null ? dist(d) : '—'}</td><td>{f.heard ? ago(f.heard) : '—'}</td><td>{f.t ? age(f.t) : '—'}</td>
            <td class="acts"><button class="mini" onclick={() => show(f)}>Show</button><button class="mini" onclick={() => (finding = f.key)}>Find</button></td></tr>
        {/each}</tbody>
      </table>
      <ul class="cards">{#each rows as f (f.key)}{@const d = away(f)}
        <li><div><strong>{f.name}</strong>{#if f.state} <span class="state {f.state}">{stateWords(f.state)}</span>{/if}</div>
          <div class="soft">{#if d != null}<span>{dist(d)}</span> · {/if}<span>{f.heard ? t('Radio heard {when}', { when: ago(f.heard) }) : t('No radio heard')}</span>{#if f.t} · <span>{t('Position {when}', { when: age(f.t) })}</span>{/if}</div>
          <div class="row"><button onclick={() => show(f)}>Show</button><button onclick={() => (finding = f.key)}>Find</button></div></li>
      {/each}</ul>
      <p class="soft">Positions are as each person's radio last gave them; an old one may be far from where they are now.</p>
    {/if}
  </div>
{/if}

<style>
  .friends { display: flex; flex-direction: column; gap: 0.4em; width: 31em; max-width: calc(100vw - 1.5em); order: 3; padding: 0.6em 0.8em; max-height: 72vh; overflow-y: auto;
    background: var(--panel); color: var(--ink); border: 1px solid var(--line); border-radius: 8px; box-shadow: 0 1px 6px rgba(0, 0, 0, 0.3); }
  .head { font-weight: 600; }
  table.wide { width: 100%; border-collapse: collapse; } table.wide td { padding: 0.25em 0.3em; vertical-align: top; } .acts { white-space: nowrap; }
  .cards { display: none; list-style: none; margin: 0; padding: 0; flex-direction: column; gap: 0.5em; }
  .cards li { border: 1px solid var(--line); border-radius: 6px; padding: 0.4em 0.6em; display: flex; flex-direction: column; gap: 0.25em; }
  .cards button { min-height: 44px; flex: 1; }
  .narrowonly { display: none; }
  .state { display: inline-block; font-size: 0.85em; padding: 0 0.5em; border-radius: 999px; background: var(--ok, #2e7d32); color: #fff; }
  .state.help { background: var(--bad, #c62828); } .state.pickup { background: #b45309; }
  @media (max-width: 560px) { table.wide { display: none; } .cards { display: flex; } .narrowonly { display: inline; } }
</style>
