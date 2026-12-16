<script lang="ts">
  import NodeLink from './NodeLink.svelte'
  import { onMount, onDestroy, untrack } from 'svelte'
  import maplibregl from 'maplibre-gl'
  import { app, radioColor, radioLabel, nodeName, findNode, nodeColor, ago, clock, motionText, voyageText, openConv, attempt, say, tagsOf, STANDARD_TAGS, listed, groups as nodeGroups, isPersonal, isTeam, batteryKnown, batteryLow, batteryText } from '../lib/state.svelte'
  import { chooseEmoji } from '../lib/emoji'
  import { t } from '../lib/i18n.svelte'
  import { api } from '../lib/api'
  import { prefs, coords, filteredOut, trackKey, toggleTrack, dist as inUnits, showRadio, paneOpt, mapLook, resetMapLook, setModeChange } from '../lib/prefs.svelte'
  import { MAP_MODES, modeOf, basePaint, redFilter, vectorPalette, recolorLayer } from '../lib/mapmodes'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import BackToCar from './BackToCar.svelte'
  import Friends from './Friends.svelte'
  import { car } from '../lib/car.svelte'
  import { distance as metresTo } from '../lib/sun'

  let el: HTMLDivElement
  let map: maplibregl.Map | undefined
  import { slots, mapAccess } from '../lib/pluginsdk.svelte'
  import { addPlaceActions, placeName } from '../lib/placeinfo'
  import { travelMap, clearTravel } from '../lib/history.svelte'
  let markers = new Map<string, maplibregl.Marker>()
  let fitted = false
  let scaleBar: maplibregl.ScaleControl | undefined
  $effect(() => { void ready; scaleBar?.setUnit(prefs.units) })
  let layersOpen = $state(false), carOpen = $state(false), friendsOpen = $state(false)
  let ready = $state(false)                        // the map has loaded: effects that draw on it wait for this
  let hours = $state(0)
  const hidden = $derived(Object.fromEntries(prefs.hiddenRadios.map((id) => [id, true])) as Record<string, boolean>)

  // With a private channel chosen, the map shows only the nodes heard on it, each where it said it is ON THAT CHANNEL:
  // an exact position given on a private channel is never drawn on another channel's map.
  let chan = $state(''), members = $state<Set<string> | null>(null), chanPos = $state<Record<string, any>>({})
  const chanChoices = $derived(app.radios.flatMap((r) => r.channels.map((c) => ({ key: r.id + '|' + c.index, label: r.label + ': ' + (c.name || c.title || 'Channel ' + c.index), private: c.private }))))
  $effect(() => {
    const key = chan
    if (!key) { members = null; chanPos = {}; return }
    const [radio, index] = key.split('|')
    attempt(async () => {
      const [m, p] = await Promise.all([api(`/api/radios/${radio}/channels/${index}/members`), api(`/api/radios/${radio}/channels/${index}/positions`)])
      if (chan === key) { members = new Set(m); chanPos = p }
    })
  })
  const chanRadio = $derived(chan.split('|')[0])
  const chanPrivate = $derived(!!chanChoices.find((c) => c.key === chan)?.private)

  // where a node is shown: the user's correction wins over what the node reports
  const place = (n: any): [number, number] | null => {
    if (n.pin_lat != null) return [n.pin_lon, n.pin_lat]
    if (chan) { const p = chanPos[n.node_id]; if (p) return [p.lon, p.lat]; if (chanPrivate && !(n.precision != null && n.precision < 32)) return null }
    return n.lat != null ? [n.lon, n.lat] : null
  }
  // the list beside the map draws this many rows at first: thousands of rows made the page slow
  let rows = $state(200)
  $effect(() => { void hours; void tagFilter; void chan; void JSON.stringify(hidden); void nodeSort.key; void nodeSort.dir; void paneOpt('map', 'only'); rows = 200 })
  // the tag filter's values: "group:personal", "group:team" or "tag:<the tag>", so a tag named like a group stays apart
  const hasTag = (n: any) => !tagFilter || (tagFilter === 'group:team' ? isTeam(n) : tagFilter === 'group:personal' ? isPersonal(n) : tagFilter.startsWith('tag:') ? tagsOf(n).includes(tagFilter.slice(4)) : true)
  // an aircraft is gone from the sky soon after it was last heard: by default it is shown for 30 minutes (this device's
  // choice, "Aircraft heard within" beside the map). The clock takes them off, not only the next report.
  const hasAircraft = $derived(app.radios.some((r) => r.protocol === 'adsb'))
  let airClock = $state(0)
  onMount(() => { const t = setInterval(() => airClock++, 30000); return () => clearInterval(t) })
  const shown = $derived.by(() => {
    void airClock
    const now = Date.now() / 1000
    const since = hours ? now - hours * 3600 : 0
    const airSince = prefs.aircraftMinutes ? now - prefs.aircraftMinutes * 60 : 0
    const out: any[] = []
    for (const r of app.radios) {
      if (hidden[r.id] || (chan && r.id !== chanRadio)) continue
      if (r.status?.state !== 'connected' && !prefs.keepOffline.includes(r.id)) continue      // a radio that is not connected: its nodes go, unless kept
      const from = r.protocol === 'adsb' ? Math.max(since, airSince) : since
      for (const n of app.nodes[r.id] || [])
        if ((n.last_heard || 0) >= from && (!chan || !chanPrivate || members?.has(n.node_id) || app.my[r.id]?.id === n.node_id) && hasTag(n) && listed(n) && !filteredOut(n, app.location?.fix)) out.push(n)
    }
    return nodeSort.sort(paneOpt('map', 'only') ? out.filter((n) => place(n)) : out)
  })
  // the node list sorts by any of what it shows (its "Sort" choice, which also orders the markers drawn)
  const far = (n: any) => { const at = place(n), here = app.location?.fix; return at && here ? dist({ lat: here.lat, lon: here.lon }, { lat: at[1], lon: at[0] }) : null }
  const tracking = (n: any) => prefs.tracked.includes(trackKey(n.radio_id, n.node_id))
  const nodeSort = sorter<any>('map-nodes', {
    heard: { label: 'Last heard', get: (n) => n.last_heard, kind: 'time' },
    name: { label: 'Name', get: (n) => nodeName(n.radio_id, n.node_id) },
    distance: { label: 'Distance', get: far, kind: 'number' },
    battery: { label: 'Battery', get: (n) => (batteryKnown(n.battery) ? n.battery : null), kind: 'number' },
    radio: { label: 'Radio', get: (n) => radioLabel(n.radio_id) },
    personal: { get label() { return nodeGroups().personal.name }, get: (n) => isPersonal(n), kind: 'flag' },
    team: { get label() { return nodeGroups().team.name }, get: (n) => isTeam(n), kind: 'flag' },
    tag: { label: 'Tag', get: (n) => tagsOf(n)[0] },
    trail: { label: 'Trail length', get: (n) => (tracking(n) ? trailInfo[trackKey(n.radio_id, n.node_id)]?.km : null), kind: 'number' },
    tracked: { label: 'Tracked', get: tracking, kind: 'flag' },
  }, 'heard')
  let tagFilter = $state('')
  // the groups first (as values that can't be a tag), then the tags
  const groupChoices = $derived([...(Object.values(app.nodes).flat().some(isPersonal) ? [['group:personal', nodeGroups().personal.name]] : []),
    ...(Object.values(app.nodes).flat().some(isTeam) ? [['group:team', nodeGroups().team.name]] : [])])
  const tagChoices = $derived([...new Set(Object.values(app.nodes).flat().flatMap((n) => tagsOf(n)))].sort())
  const allTags = $derived([...groupChoices, ...tagChoices])
  const placed = $derived(shown.filter((n) => place(n)))

  const BG = '#dfe6ec'
  function style(): maplibregl.StyleSpecification {
    return { version: 8, glyphs: `${location.origin}/glyphs/{fontstack}/{range}.pbf`, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': BG } }] }
  }

  // ---- map layers: one base map, any number of overlays, all fetched through this server (see the Map layers plugin)
  const bases = $derived(app.layers.filter((l) => l.enabled && l.role === 'base'))
  const overs = $derived(app.layers.filter((l) => l.enabled && l.role === 'overlay'))
  const base = $derived(bases.find((l) => l.id === prefs.baseLayer) || bases[0])
  let drawn: string[] = [], extra: { layers: string[]; sources: string[] } = { layers: [], sources: [] }, drawRun = 0
  // vector tiles with no style of their own are drawn plainly: each of their layers as areas, lines and points,
  // in a color that suits the common layer names (water, roads, buildings...) or else one picked from the name
  const TINT: [RegExp, string][] = [[/water|ocean|lake|river/i, '#7fb3e6'], [/park|forest|wood|landcover|landuse|green|veg/i, '#a8d5a2'], [/build/i, '#c9b8a6'], [/road|street|transport|highway|rail|path|trail/i, '#8a8f98'],
    [/bound|admin|border/i, '#9b5fc0'], [/contour|elev|hill/i, '#b98b5a'], [/place|poi|label|name|peak/i, '#444b55']]
  const tint = (name: string) => TINT.find(([re]) => re.test(name))?.[1] || `hsl(${[...name].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7)} 55% 45%)`
  async function drawLayers() {
    if (!map || !ready) return
    const run = ++drawRun
    for (const id of extra.layers) if (map.getLayer(id)) map.removeLayer(id)
    for (const id of drawn) { for (const suffix of ['', '-fill', '-line', '-dot', '-icon']) if (map.getLayer(id + suffix)) map.removeLayer(id + suffix); if (map.getSource(id)) map.removeSource(id) }
    for (const id of extra.sources) if (map.getSource(id)) map.removeSource(id)
    drawn = []; extra = { layers: [], sources: [] }
    map.setPaintProperty('bg', 'background-color', BG)
    const above = map.getStyle().layers.find((l) => l.id !== 'bg')?.id       // everything else stays on top of the maps
    const want = [...(base ? [base] : []), ...overs.filter((l) => prefs.overlays.includes(l.id))]
    for (const l of want) {
      const id = 'lyr-' + l.id
      if (l.type === 'live') {
        if (map.getSource(id)) continue
        map.addSource(id, { type: 'geojson', data: { type: 'FeatureCollection', features: [] }, attribution: l.attribution || '' })
        const lc: any = l.color_set ? l.color : ['coalesce', ['get', 'color'], l.color || '#1f6fd0'], wm = l.width || 1, op = l.opacity || 1
        map.addLayer({ id: id + '-fill', type: 'fill', source: id, filter: ['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]], paint: { 'fill-color': lc, 'fill-opacity': 0.2 * op } }, above)
        map.addLayer({ id: id + '-line', type: 'line', source: id, filter: ['!', ['in', ['geometry-type'], ['literal', ['Point', 'MultiPoint']]]], paint: { 'line-color': '#fff', 'line-width': 5 * wm, 'line-opacity': 0.7 * op } }, above)
        map.addLayer({ id, type: 'line', source: id, filter: ['!', ['in', ['geometry-type'], ['literal', ['Point', 'MultiPoint']]]], paint: { 'line-color': lc, 'line-width': 2.5 * wm, 'line-opacity': op } }, above)
        // a point with an "icon" property (one emoji, set by the plugin) is drawn as that emoji on a disc of its colour;
        // on a device set to dots (prefs.layerIcons off) it is a plain dot like the rest
        const icons = prefs.layerIcons !== false
        // an icon stands on the map by itself; it has a disc behind it only where a colour was chosen for it on purpose
        // (the plugin then sends "icon_bg"). The disc stays there, unseen, so the place is as easy to press.
        const iconOnly: any = ['all', ['has', 'icon'], ['!', ['has', 'icon_bg']]]
        map.addLayer({ id: id + '-dot', type: 'circle', source: id, filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': icons ? ['case', ['has', 'icon'], 11 * Math.sqrt(wm), 5 * Math.sqrt(wm)] : 5 * Math.sqrt(wm),
          'circle-color': icons ? ['case', ['has', 'icon_bg'], ['get', 'icon_bg'], lc] : lc, 'circle-opacity': icons ? ['case', iconOnly, 0, op] : op,
          'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5, 'circle-stroke-opacity': icons ? ['case', iconOnly, 0, op] : op } }, above)
        map.addLayer({ id: id + '-icon', type: 'symbol', source: id, filter: ['all', ['==', ['geometry-type'], 'Point'], ['has', 'icon']],
          layout: { 'icon-image': ['concat', 'emoji:', ['get', 'icon']], 'icon-allow-overlap': true, 'icon-ignore-placement': true, visibility: icons ? 'visible' : 'none' }, paint: { 'icon-opacity': op } }, above)
        for (const part of [id + '-icon', id + '-dot', id, id + '-fill']) featurePopup(part)
        drawn.push(id); liveSoon(); continue
      }
      if (l.type === 'geojson' || l.type === 'kml' || l.type === 'gpx') {
        const data = await api(`/api/layers/${l.id}/shapes`).catch(() => null)
        if (!data || !map || run !== drawRun || map.getSource(id)) continue      // unticked (or redrawn) while it was loading
        map.addSource(id, { type: 'geojson', data })
        const col: any = l.color_set ? l.color : ['coalesce', ['get', 'color'], ['get', 'stroke'], l.color || '#d0245a'], wm = l.width || 1, op = l.opacity || 1
        map.addLayer({ id: id + '-fill', type: 'fill', source: id, filter: ['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]], paint: { 'fill-color': col, 'fill-opacity': 0.2 * op } }, above)
        map.addLayer({ id: id + '-line', type: 'line', source: id, filter: ['!', ['in', ['geometry-type'], ['literal', ['Point', 'MultiPoint']]]], paint: { 'line-color': col, 'line-width': 2.5 * wm, 'line-opacity': op } }, above)
        map.addLayer({ id: id + '-dot', type: 'circle', source: id, filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 5 * Math.sqrt(wm), 'circle-color': col, 'circle-opacity': op, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5, 'circle-stroke-opacity': op } }, above)
        for (const part of [id + '-dot', id + '-line', id + '-fill']) featurePopup(part)      // a named feature: its popup
      } else if (l.type === 'style') {
        // a vector map style: its sources and layers are put under everything MeshFu draws; its fonts and icons come through this server
        const st = await api(`/api/layers/${l.id}/style`).catch(() => null)
        if (!st || !map || run !== drawRun) continue
        const abs = (u: string) => (u.startsWith('/') ? location.origin + u : u)
        if (st.glyphs) map.setGlyphs(abs(st.glyphs))
        if (st.sprite) { try { if (map.getSprite().some((sp) => sp.id === id)) map.removeSprite(id); map.addSprite(id, abs(st.sprite)) } catch { /* the style is drawn without its icons */ } }
        const icon = (v: any) => (typeof v === 'string' ? id + ':' + v : v)
        for (const [name, src] of Object.entries<any>(st.sources)) {
          const sid = id + '-' + name
          if (map.getSource(sid)) continue
          map.addSource(sid, src.tiles ? { ...src, tiles: src.tiles.map(abs) } : src)
          extra.sources.push(sid)
        }
        // a base style in a night mode: water, roads and names get colors that stand out against that mode's ground (lib/mapmodes.ts)
        const pal = l.role === 'base' ? vectorPalette(prefs.mapMode, prefs.mapLooks[prefs.mapMode] || {}) : null
        for (const ly of st.layers as any[]) {
          if (ly.type === 'background') { if (pal) map.setPaintProperty('bg', 'background-color', pal.land); else if (ly.paint?.['background-color']) map.setPaintProperty('bg', 'background-color', ly.paint['background-color']); continue }
          if (ly.type === 'symbol' && ((ly.layout?.['text-field'] && !st.glyphs) || (ly.layout?.['icon-image'] && !ly.layout?.['text-field'] && !st.sprite))) continue
          const lid = id + '-' + ly.id, layout = { ...(ly.layout || {}) }
          if (st.sprite && layout['icon-image']) layout['icon-image'] = icon(layout['icon-image']); else if (!st.sprite) delete layout['icon-image']
          const paint = { ...(ly.paint || {}) }
          for (const k of ['fill-pattern', 'line-pattern', 'fill-extrusion-pattern']) if (paint[k]) { if (st.sprite && typeof paint[k] === 'string') paint[k] = icon(paint[k]); else delete paint[k] }
          const tuned = pal ? recolorLayer(ly, pal) : null
          try { map.addLayer({ ...ly, id: lid, source: id + '-' + ly.source, layout: { ...layout, ...(tuned?.layout || {}) }, paint: { ...paint, ...(tuned?.paint || {}) } }, above); extra.layers.push(lid) } catch { /* one layer the style library cannot draw does not stop the rest */ }
        }
        continue
      } else if (l.vector_layers?.length) {
        if (map.getSource(id)) continue
        map.addSource(id, { type: 'vector', tiles: [`${location.origin}/api/layers/${l.id}/{z}/{x}/{y}`], minzoom: l.minzoom || 0, maxzoom: l.maxzoom || 14, attribution: l.attribution || '' })
        extra.sources.push(id)
        const o = l.role === 'base' ? 1 : l.opacity || 1
        for (const kind of ['fill', 'line', 'circle'] as const) for (const name of l.vector_layers as string[]) {
          const lid = `${id}-${kind}-${name}`, c = l.color_set ? l.color : tint(name)
          if (name === 'contours') {
            // contour lines (layer "contours", idx on every fifth line): thin and light, as on a topo map
            if (kind !== 'line') continue
            // the view mode in use gives the lines a color and strength worked out for it (lib/mapmodes.ts), or
            // what this device chose for that mode
            const lookNow = mapLook(l.color || '#a0826a'), strong = Math.max(0.2, Math.min(3, +lookNow.contourStrength || 1))
            const wm = (l.width || 1) * (strong > 1 ? 1 + (strong - 1) * 0.6 : strong), w = (lo: number, hi: number) => ['case', ['to-boolean', ['get', 'idx']], hi * wm, lo * wm], cc = lookNow.contourColor
            const co = Math.max(0.05, Math.min(1, o * strong))
            map.addLayer({ id: lid, source: id, 'source-layer': name, type: 'line', layout: { 'line-join': 'round' },
              paint: { 'line-color': cc, 'line-width': ['interpolate', ['linear'], ['zoom'], 9, w(0.25, 0.45), 14, w(0.45, 0.9), 17, w(0.7, 1.3)], 'line-opacity': co } } as any, above)
            extra.layers.push(lid)
            if ((prefs.contourHeights || []).includes(l.id)) {
              // the height on every fifth line, along it, from zoom 13
              // in feet: the lines at a multiple of the step; in meters (the lines are every 20 ft): the first line past each multiple, its height rounded
              const metric = prefs.units === 'metric', steps = l.contour_step || prefs.contourStep || {}, step = metric ? steps.m || 50 : steps.ft || 100
              const filter = metric ? ['!=', ['floor', ['/', ['get', 'ele_m'], step]], ['floor', ['/', ['-', ['get', 'ele_m'], 6.096], step]]] : ['==', ['%', ['get', 'ele'], step], 0]
              // the heights' own color and background, per view mode on this device (Settings for this mode)
              const mine = (prefs.mapLooks[prefs.mapMode] || {}) as any, hc = mine.heightColor || cc, hb = mine.heightBack || 'outline'
              const backColor = lookNow.dark ? 'rgba(0,0,0,0.8)' : 'rgba(255,255,255,0.85)'
              // a rounded box in the mode's background color (light or dark), stretched to fit each height's text
              const boxImg = lookNow.dark ? 'mf-label-box-dark' : 'mf-label-box-light'
              if (hb === 'box' && !map.hasImage(boxImg)) {
                const n = 16, c = document.createElement('canvas'); c.width = c.height = n
                const g = c.getContext('2d')!; g.fillStyle = backColor; g.beginPath(); (g as any).roundRect ? (g as any).roundRect(0, 0, n, n, 4) : g.rect(0, 0, n, n); g.fill()
                map.addImage(boxImg, g.getImageData(0, 0, n, n), { content: [4, 4, n - 4, n - 4], stretchX: [[4, n - 4]], stretchY: [[4, n - 4]] } as any)
              }
              map.addLayer({ id: lid + '-heights', source: id, 'source-layer': name, type: 'symbol', minzoom: 13, filter,
                layout: { 'symbol-placement': 'line', 'text-field': ['to-string', metric ? ['round', ['get', 'ele_m']] : ['get', 'ele']], 'text-font': ['Noto Sans Regular'], 'text-size': 10,
                  'symbol-spacing': 400, 'text-max-angle': 30, 'text-padding': 4, 'text-keep-upright': true,
                  ...(hb === 'box' ? { 'icon-image': boxImg, 'icon-text-fit': 'both', 'icon-text-fit-padding': [1, 3, 1, 3], 'icon-rotation-alignment': 'map', 'icon-allow-overlap': false } : {}) },
                paint: { 'text-color': hc, 'text-halo-color': backColor, 'text-halo-width': hb === 'outline' ? 1.2 : 0, 'text-opacity': Math.min(1, 0.4 + co),
                  ...(hb === 'box' ? { 'icon-opacity': Math.min(1, 0.4 + co) } : {}) } } as any, above)
              extra.layers.push(lid + '-heights')
            }
            continue
          }
          map.addLayer({ id: lid, source: id, 'source-layer': name, type: kind,
            filter: ['==', ['geometry-type'], kind === 'fill' ? 'Polygon' : kind === 'line' ? 'LineString' : 'Point'],
            paint: kind === 'fill' ? { 'fill-color': c, 'fill-opacity': 0.45 * o } : kind === 'line' ? { 'line-color': c, 'line-width': ['interpolate', ['linear'], ['zoom'], 6, 0.6 * (l.width || 1), 14, 2 * (l.width || 1)], 'line-opacity': o } : { 'circle-radius': 2.5, 'circle-color': c, 'circle-opacity': o } } as any, above)
          extra.layers.push(lid)
        }
        continue
      } else {
        if (map.getSource(id)) continue
        map.addSource(id, { type: 'raster', tiles: [`${location.origin}/api/layers/${l.id}/{z}/{x}/{y}`], tileSize: 256, minzoom: l.minzoom || 0, maxzoom: l.maxzoom || 19, attribution: l.attribution || '' })
        map.addLayer({ id, type: 'raster', source: id, paint: l.role === 'base' ? basePaint(mapLook()) : { 'raster-opacity': l.opacity || 1 } }, above)
      }
      drawn.push(id)
    }
  }
  $effect(() => { void ready; void base?.id; void JSON.stringify(overs.map((l) => [l.id, l.opacity, l.contour_step, l.color, l.width])); void prefs.overlays.join(); void prefs.layerIcons; void prefs.mapMode; void JSON.stringify(prefs.mapLooks); void (prefs.contourHeights || []).join(); void prefs.units; void JSON.stringify(prefs.contourStep); void prefs.darkMap; drawLayers() })
  // a layer that changes (weather) is asked for again when its refresh time has passed
  onMount(() => {
    const tick = setInterval(() => {
      for (const l of overs) if (l.refresh_s && prefs.overlays.includes(l.id)) { const src = map?.getSource('lyr-' + l.id) as any; if (src?.setTiles) src.setTiles([`${location.origin}/api/layers/${l.id}/{z}/{x}/{y}?t=${Math.floor(Date.now() / 1000 / l.refresh_s)}`]) }
    }, 60000)
    return () => clearInterval(tick)
  })
  // the catalog of ready-made layers, so one can be added without leaving the map
  let catalog = $state<any[]>([]), adding = $state(false)
  async function loadCatalog() { if (!catalog.length) catalog = (await api('/api/layers').catch(() => ({ catalog: [] }))).catalog || [] }
  async function addFromCatalog(key: string) {
    adding = true
    const row = await attempt(() => api('/api/layers', 'POST', { catalog: key }))
    adding = false
    if (!row) return
    app.layers = (await api('/api/layers')).layers
    if (row.role === 'overlay') prefs.overlays = [...prefs.overlays.filter((x) => x !== row.id), row.id]; else setBase(row.id)
    say(`Added "${row.name}".`)
  }
  const flipHeights = (id: string, on: boolean) => { const h = (prefs.contourHeights || []).filter((x) => x !== id); prefs.contourHeights = on ? [...h, id] : h }
  const isContours = (l: any) => (l.vector_layers || []).includes('contours')
  const look2 = $derived(modeOf(prefs.mapMode).id)                                 // the mode whose settings are shown
  const vpal = $derived(base?.type === 'style' ? vectorPalette(look2, prefs.mapLooks[look2] || {}) : null)      // a vector base in a night mode: the colors its water, roads and names get
  const vset = (k: string) => (prefs.mapLooks[look2] as any)?.[k]
  const lookShown = $derived.by(() => { void JSON.stringify(prefs.mapLooks); return mapLook() })
  // red night vision: the whole map, markers drawn on it included, in red
  $effect(() => { const f = redFilter(lookShown); if (ready && map) map.getCanvas().style.filter = f })
  // the day and night favorites: the ☀️/🌙 button switches between them (the app's own theme is left as it is)
  // Day and night: each side has its base map and its colors (a view mode); the side shown is kept on this device. The
  // toolbar's Day | Night switch and following the system's setting change the side; the app's own theme is not changed.
  if (prefs.mapSide !== 'day' && prefs.mapSide !== 'night') prefs.mapSide = prefs.mapMode === prefs.mapNight && prefs.mapMode !== prefs.mapDay ? 'night' : 'day'
  const atNight = $derived(prefs.mapSide === 'night')
  function toSide(night: boolean) {
    prefs.mapSide = night ? 'night' : 'day'
    prefs.mapMode = night ? prefs.mapNight : prefs.mapDay
    const b = night ? prefs.mapNightBase : prefs.mapDayBase
    if (b && bases.some((l) => l.id === b)) prefs.baseLayer = b
  }
  // a base map or colors chosen in the panel belong to the side shown
  function setBase(id: string) { prefs.baseLayer = id; if (atNight) prefs.mapNightBase = id; else prefs.mapDayBase = id }
  function setColors(id: string) { if (atNight) prefs.mapNight = id; else prefs.mapDay = id; prefs.mapMode = id }

  // following this device's light and dark setting: the night favorite while the device is dark, the day favorite while light
  $effect(() => {
    if (!prefs.mapFollow || typeof matchMedia !== 'function') return
    const q = matchMedia('(prefers-color-scheme: dark)'), go = () => toSide(q.matches)
    void prefs.mapDay; void prefs.mapNight
    go(); q.addEventListener('change', go); return () => q.removeEventListener('change', go)
  })
  const flipOverlay = (id: string, on: boolean) => { prefs.overlays = on ? [...prefs.overlays.filter((x) => x !== id), id] : prefs.overlays.filter((x) => x !== id) }

  // A Meshtastic position given at fewer than 32 bits is cut to a grid cell 2^(32 - bits) × 1e-7 degrees on a side, and
  // the firmware then moves it to the cell's middle: the true spot is anywhere in the cell, up to half a cell away
  // north-south and east-west (a box, not a circle). Distances are given north-south (a degree of latitude, 111.32 km);
  // east-west the cell is narrower by the cosine of the latitude.
  const halfCell = (bits: number) => 2 ** (31 - bits) * 1e-7
  const approx = (p: any) => p != null && p > 0 && p < 32
  const chanName = (rid: string, idx: number) => { const c = app.radios.find((r) => r.id === rid)?.channels.find((x: any) => x.index === idx); return c?.name || c?.title || `Channel ${idx}` }
  // what each channel was told, newest first, and which of them the map shows
  function fillChannels(box: HTMLElement, n: any, rows: any[]) {
    box.replaceChildren()
    if (!rows?.length) return
    const add = (t: string, cls = '') => { const p = document.createElement('div'); p.textContent = t; if (cls) p.className = cls; box.append(p); return p }
    add('Location by channel', 'pop-head')
    const shownCh = chan && chanRadio === n.radio_id ? +chan.split('|')[1] : null
    for (const r of rows) {
      // each a whole sentence, so a translation never mixes languages
      const d = approx(r.precision) ? inUnits(halfCell(r.precision) * 111320) : '', b = r.precision, when = ago(r.t)
      let text: string
      if (r.channel != null) { const where = chanName(n.radio_id, r.channel); text = d ? `On ${where}: within about ${d} (${b} bits), ${when}` : `On ${where}: exact, ${when}` }
      else if (r.source === 'nodedb') text = d ? `From the radio's node list: within about ${d} (${b} bits), ${when}` : `From the radio's node list: exact, ${when}`
      else if (r.source === 'advert') text = d ? `From its advert: within about ${d} (${b} bits), ${when}` : `From its advert: exact, ${when}`
      else text = d ? `From a report: within about ${d} (${b} bits), ${when}` : `From a report: exact, ${when}`
      const shown = n.pin_lat == null && (shownCh != null ? r.channel === shownCh : r.lat === n.lat && r.lon === n.lon && r.t === n.pos_time)
      const p = add(text)
      if (shown) { const s = document.createElement('span'); s.className = 'pop-shown'; s.textContent = 'Shown on the map'; p.append(' ', s) }
    }
  }

  // a node whose public key the radio has not received: newer Meshtastic firmware sends it no private message until
  // then, so MeshFu keeps those back (radios that use keys for direct messages say so; never this server's own node)
  const noKey = (n: any) => !n.public_key && app.my[n.radio_id]?.id !== n.node_id &&
    !!(app.radios.find((r) => r.id === n.radio_id) as any)?.status?.me?.pki

  function popup(n: any): HTMLElement {
    const d = document.createElement('div')
    const line = (t: string, cls = '') => { const p = document.createElement('div'); p.textContent = t; p.className = cls; d.append(p) }
    if (n.picture) { const im = document.createElement('img'); im.src = '/api/pictures/' + n.picture; im.className = 'pop-pic'; im.alt = ''; d.append(im) }
    line((n.icon ? n.icon + ' ' : '') + nodeName(n.radio_id, n.node_id), 'pop-name')
    line(radioLabel(n.radio_id) + ' · ' + t('Heard {when}', { when: ago(n.last_heard) }))
    const going = motionText(n)                    // which way it is going and how fast (aircraft and ships)
    if (going) line(going)
    const route = voyageText(n)                    // where it comes from and is going, and how that is known
    route.forEach((text, i) => line(text, i === route.length - 1 ? 'small soft' : undefined))
    if (batteryKnown(n.battery)) line(batteryLow(n.battery) ? `Battery ${batteryText(n.battery)} (low)` : `Battery ${batteryText(n.battery)}`)
    if (n.hops != null) line(n.hops === 0 ? 'Heard directly' : n.hops === 1 ? '1 hop away' : `${n.hops} hops away`)
    if (noKey(n)) line('No key yet: private messages to it wait for its key.', 'small soft')
    if (n.pin_lat != null) line('Position corrected manually')
    else if (approx(n.precision)) line(`Position is approximate: within about ${inUnits(halfCell(n.precision) * 111320)}`)
    // where each channel's position came from, and at what precision (asked for when the popup opens)
    const byCh = document.createElement('div')
    byCh.className = 'small pop-chans'
    d.append(byCh)
    api(`/api/radios/${n.radio_id}/nodes/${encodeURIComponent(n.node_id)}/positions/by-channel`).then((rows: any[]) => fillChannels(byCh, n, rows)).catch(() => {})
    // this server's own radio: the precision it sends at on each channel, to compare with what others receive
    if (app.my[n.radio_id]?.id === n.node_id) {
      const own = (app.radios.find((r) => r.id === n.radio_id)?.channels || []).filter((c: any) => c.used !== false && c.precision != null)
      for (const c of own) {
        const nm = c.name || c.title || `Channel ${c.index}`
        line(c.precision <= 0 ? `You do not share your position on ${nm}.` : approx(c.precision) ? `You share your position on ${nm} within about ${inUnits(halfCell(c.precision) * 111320)} (${c.precision} bits).` : `You share your exact position on ${nm}.`, 'small')
      }
    }
    if (app.my[n.radio_id]?.id !== n.node_id) {
      const b = document.createElement('button')
      b.textContent = 'Message'
      b.onclick = () => { app.tab = 'inbox'; openConv({ radio: n.radio_id, channel: null, peer: n.node_id }) }
      d.append(b)
    }
    if (app.me.role !== 'viewer') {              // quick options, right in the popup
      const path = `/api/radios/${n.radio_id}/nodes/${encodeURIComponent(n.node_id)}`
      // after a change the popup is drawn again from the saved node, so the next change starts from what is stored
      const set = async (body: object) => {
        const saved = await attempt(() => api(path, 'PATCH', body))
        if (saved) markers.get(n.radio_id + '|' + n.node_id)?.getPopup()?.setDOMContent(popup(saved))
      }
      const row = (label: string) => { const r = document.createElement('div'); r.className = 'pop-row'; const l = document.createElement('span'); l.textContent = label; l.className = 'pop-lbl'; r.append(l); d.append(r); return r }
      const colors = row('Color')
      for (const c of ['', '#2f7ed8', '#3aa35f', '#d8732f', '#c0392b', '#a04fd0', '#c9a227', '#1fa3a3']) {
        const b = document.createElement('button'); b.className = 'pop-sw' + ((n.color || '') === c ? ' on' : ''); b.style.background = c || 'transparent'; b.title = c ? c : 'Default color'; b.textContent = c ? '' : '↺'
        b.onclick = () => set({ color: c || null }); colors.append(b)
      }
      const icons = row('Icon')
      for (const i of ['', '👤', '🚗', '🚶', '🏠', '⛺', '📡', '🚑', '⭐', '❗']) {
        const b = document.createElement('button'); b.className = 'pop-ic' + ((n.icon || '') === i ? ' on' : ''); b.textContent = i || '•'; b.title = i ? 'Icon ' + i : 'No icon'
        b.onclick = () => set({ icon: i || null }); icons.append(b)
      }
      if (n.icon && !['👤', '🚗', '🚶', '🏠', '⛺', '📡', '🚑', '⭐', '❗'].includes(n.icon)) { const cur = document.createElement('button'); cur.className = 'pop-ic on'; cur.textContent = n.icon; icons.append(cur) }
      const any = document.createElement('button'); any.className = 'pop-ic'; any.textContent = 'All emoji…'; any.style.fontSize = '0.9em'
      any.onclick = () => chooseEmoji(any, (emoji) => set({ icon: emoji }))
      icons.append(any)
      const alias = row('Alias')
      const box = document.createElement('input'); box.className = 'pop-in'; box.value = n.nickname || ''; box.placeholder = n.long_name || n.short_name || 'Your name for it'; box.maxLength = 40
      if (n.long_name || n.short_name) box.setAttribute('translate', 'no')     // the node's own name is not a word to translate
      box.onchange = () => set({ nickname: box.value.trim() || null }); box.onkeydown = (e) => { if (e.key === 'Enter') box.blur() }
      alias.append(box)
      const have = tagsOf(n)
      const tagRow = row('Tags')
      const flip = (t: string) => set({ tags: have.some((x) => x.toLowerCase() === t.toLowerCase()) ? have.filter((x) => x.toLowerCase() !== t.toLowerCase()) : [...have, t] })
      for (const t of [...STANDARD_TAGS, ...have.filter((x) => !STANDARD_TAGS.some((s) => s.toLowerCase() === x.toLowerCase()))]) {
        const b = document.createElement('button'); b.className = 'pop-tag' + (have.some((x) => x.toLowerCase() === t.toLowerCase()) ? ' on' : ''); b.textContent = t; b.onclick = () => flip(t); tagRow.append(b)
      }
      const custom = document.createElement('input'); custom.className = 'pop-in short'; custom.placeholder = '+ custom tag'; custom.maxLength = 24
      custom.onkeydown = (e) => { if (e.key === 'Enter' && custom.value.trim()) flip(custom.value.trim()) }
      tagRow.append(custom)
      const g = nodeGroups(), on = ([['owned', g.personal], ['team', g.team]] as const).filter(([, x]) => x.on)
      const marks = on.length ? row('Mark as') : null
      for (const [key, label] of on.map(([k, x]) => [k, x.name] as const)) {
        const l = document.createElement('label'); l.className = 'pop-chk'; const c = document.createElement('input'); c.type = 'checkbox'; c.checked = !!n[key]
        c.onchange = () => set({ [key]: c.checked ? 1 : 0 }); l.append(c, ' ' + label); marks!.append(l)
      }
    }
    const more = document.createElement('button')
    more.textContent = 'More…'
    more.style.marginLeft = '0.4em'
    more.onclick = () => { app.nodeBox = { radio: n.radio_id, node: n.node_id } }
    d.append(more)
    if (app.me.role !== 'viewer') {              // a node's location put right by hand: click the map where it really is
      const loc = document.createElement('button')
      loc.textContent = n.pin_lat != null ? 'Move location…' : 'Set location…'
      loc.title = 'Click the map where this node really is. MeshFu keeps the correction; the node itself is not changed.'
      loc.style.marginLeft = '0.4em'
      loc.onclick = () => { app.placing = { radio: n.radio_id, node: n.node_id, name: nodeName(n.radio_id, n.node_id) }; closePopups() }
      d.append(loc)
      if (n.pin_lat != null) {
        const back = document.createElement('button')
        back.textContent = 'Use reported location'
        back.style.marginLeft = '0.4em'
        back.onclick = async () => {
          const saved = await attempt(() => api(`/api/radios/${n.radio_id}/nodes/${encodeURIComponent(n.node_id)}`, 'PATCH', { pin: null }))
          if (saved) { say('Back to the location the node reports.'); markers.get(n.radio_id + '|' + n.node_id)?.getPopup()?.setDOMContent(popup(saved)) }
        }
        d.append(back)
      }
    }
    for (const b of slots.popups) {                // buttons plugins add to a node's popup (lib/pluginsdk.svelte.ts)
      if ((b.positioned && !place(n)) || b.rolesNot.includes(n.role)) continue
      const x = document.createElement('button')
      x.textContent = b.label; x.title = b.title || ''; x.style.marginLeft = '0.4em'
      const at = place(n)
      x.onclick = () => { try { b.run({ radio: n.radio_id, id: n.node_id, name: nodeName(n.radio_id, n.node_id), lat: at ? at[1] : null, lon: at ? at[0] : null, role: n.role || null }) } catch (e) { console.warn(e) } }
      d.append(x)
    }
    return d
  }

  function draw() {
    if (!map) return
    const want = new Set<string>()
    for (const n of prefs.mapShow.nodes === false ? [] : placed) {
      const key = n.radio_id + '|' + n.node_id, at = place(n)!
      want.add(key)
      let m = markers.get(key)
      if (!m) {
        const dot = document.createElement('div')
        dot.className = 'node-dot'
        m = new maplibregl.Marker({ element: dot }).setLngLat(at).addTo(map)
        markers.set(key, m)
        dot.addEventListener('click', () => {
          const node = findNode(n.radio_id, n.node_id) || n, here = place(node)
          closePopups(key)
          peek = trackKey(node.radio_id, node.node_id)        // the node last clicked: its trail and its position's area show
        })
      }
      const dot = m.getElement()
      // a picture wins over an icon, an icon over the plain dot; aircraft and ships have an icon of their own
      const icon = n.icon || (n.role === 'aircraft' ? '✈️' : n.role === 'ship' ? '🚢' : '')
      dot.classList.toggle('pic', !!n.picture); dot.classList.toggle('ico', !n.picture && !!icon)
      dot.style.backgroundImage = n.picture ? `url(/api/pictures/${n.picture})` : ''
      // an aircraft's own symbol turns to point the way it flies (no separate arrow); other icons stay upright
      const plane = !n.picture && !n.icon && n.role === 'aircraft'
      if (plane) { if (!dot.querySelector('.craft')) { dot.textContent = ''; const c = document.createElement('span'); c.className = 'craft'; c.textContent = icon; dot.append(c) } }
      else dot.textContent = !n.picture && icon ? icon : ''
      dot.classList.toggle('plane', plane)
      dot.style.borderColor = n.picture || icon ? nodeColor(n) : ''
      dot.style.background = n.picture ? '' : icon ? 'transparent' : batteryLow(n.battery) ? '#c0392b' : nodeColor(n)
      if (n.picture) dot.style.backgroundImage = `url(/api/pictures/${n.picture})`
      dot.title = nodeName(n.radio_id, n.node_id); dot.setAttribute('translate', 'no')     // a node named 'Base' stays 'Base'
      // a small arrow beside the marker points the way it is going (turned with the map: see --map-bearing)
      const moving = typeof n.course === 'number' && !(typeof n.speed === 'number' && n.speed < 0.15)
      dot.classList.toggle('moving', moving)
      if (moving) dot.style.setProperty('--course', n.course + 'deg'); else dot.style.removeProperty('--course')
      dot.classList.toggle('mine', isPersonal(n) || app.my[n.radio_id]?.id === n.node_id)
      ;(m as any)._at = at                         // its own position; fan() places it (there, or fanned out of a pile)
      // the popup stays open until it is closed by its × (or by clicking its marker again), and is left alone while open
      const pop = m.getPopup()
      const sig = [n.nickname, n.long_name, n.color, n.icon, n.picture, n.owned, n.team, n.tags, n.battery, n.hops, n.course, n.speed, n.voyage, Math.round((n.last_heard || 0) / 60)].join('|')
      // a popup's contents are made when it opens, and made again while open only when the node changed
      if (!pop) {
        const p = new maplibregl.Popup({ offset: 14, closeOnClick: false, maxWidth: '300px' }).setDOMContent(document.createElement('div'))
        p.on('open', () => { p.setDOMContent(popup(untrack(() => findNode(n.radio_id, n.node_id)) || n)); keepInView(p) })
        m.setPopup(p)
      } else if ((dot as any)._sig !== sig && pop.isOpen() && !pop.getElement()?.contains(document.activeElement)) { pop.setDOMContent(untrack(() => popup(n))); keepInView(pop) }
      ;(dot as any)._sig = sig
    }
    for (const [key, m] of markers) if (!want.has(key)) { m.remove(); markers.delete(key) }
    fan()
    if (!fitted && homeView(0)) fitted = true
  }

  // Nodes that lie on top of each other on the screen fan out around a small central point (their shared spot), each
  // on a thin leg from it: a ring for up to 8, a spiral for more. Worked out again after every zoom and every update.
  let hubs: maplibregl.Marker[] = []
  // A node's popup is filled in only once it is open, so the map library places it by its empty size: a tall one could
  // then hang off the edge of the screen. Once it has its contents it is kept inside the part of the map that can be
  // seen (the map moves to make room), and it scrolls inside itself when it is taller than that.
  function keepInView(p: maplibregl.Popup, again = true) {
    requestAnimationFrame(() => {
      const el = p.getElement()
      if (!el || !map || !p.isOpen()) return
      const box = map.getContainer().getBoundingClientRect(), M = 8
      const view = { top: Math.max(box.top, 0), bottom: Math.min(box.bottom, window.visualViewport?.height ?? window.innerHeight), left: Math.max(box.left, 0), right: Math.min(box.right, window.innerWidth) }
      const content = el.querySelector('.maplibregl-popup-content') as HTMLElement | null
      if (content) { content.style.maxHeight = Math.max(140, view.bottom - view.top - 2 * M - 40) + 'px'; content.style.overflowY = 'auto' }
      const r = el.getBoundingClientRect()
      let dx = 0, dy = 0
      if (r.bottom > view.bottom - M) dy = r.bottom - (view.bottom - M)
      if (r.top - dy < view.top + M) dy = r.top - (view.top + M)
      if (r.right > view.right - M) dx = r.right - (view.right - M)
      if (r.left - dx < view.left + M) dx = r.left - (view.left + M)
      if (!dx && !dy) return
      map.panBy([dx, dy], { duration: 200 })
      if (again) map.once('moveend', () => keepInView(p, false))      // the library may turn it to the other side as it moves
    })
  }

  const POP = 14
  function popOffset(x: number, y: number): any {
    const d = POP * 0.7
    return { center: [x, y], top: [x, y + POP], bottom: [x, y - POP], left: [x + POP, y], right: [x - POP, y],
      'top-left': [x + d, y + d], 'top-right': [x - d, y + d], 'bottom-left': [x + d, y - d], 'bottom-right': [x - d, y - d] }
  }
  function fanSpots(n: number, gap: number): [number, number][] {
    if (n <= 8) {
      const r = Math.max(gap * 1.15, (gap * (2 + n)) / (2 * Math.PI))
      return Array.from({ length: n }, (_, i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n; return [r * Math.cos(a), r * Math.sin(a)] as [number, number] })
    }
    const out: [number, number][] = [], b = gap / (2 * Math.PI)        // turns of the spiral a dot's width apart
    let a = 0, r = gap * 1.6
    for (let i = 0; i < n; i++) { out.push([r * Math.cos(a), r * Math.sin(a)]); a += gap / r; r = gap * 1.6 + b * a }
    return out
  }
  // Piles: dots that would cover much of each other where they really are, found through a grid of the screen (so it
  // stays quick with many nodes). Dots that only touch are left where they are.
  const COVER = 0.6
  function piles() {
    const items = [...markers.values()].filter((m) => (m as any)._at).map((m) => {
      const at = (m as any)._at as [number, number], p = map!.project(at), el = m.getElement()
      return { m, at, x: p.x, y: p.y, size: Math.min(40, Math.max(14, el.offsetWidth || 14)), group: -1 }
    })
    const CELL = 40, grid = new Map<string, number[]>()
    items.forEach((it, i) => { const k = Math.floor(it.x / CELL) + ',' + Math.floor(it.y / CELL); (grid.get(k) || grid.set(k, []).get(k)!).push(i) })
    const parent = items.map((_, i) => i)
    const root = (i: number): number => (parent[i] === i ? i : (parent[i] = root(parent[i])))
    items.forEach((it, i) => {
      const cx = Math.floor(it.x / CELL), cy = Math.floor(it.y / CELL)
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (const j of grid.get(cx + dx + ',' + (cy + dy)) || []) {
        if (j <= i) continue
        const o = items[j]
        if (Math.hypot(it.x - o.x, it.y - o.y) < ((it.size + o.size) / 2) * COVER) parent[root(j)] = root(i)
      }
    })
    const out = new Map<number, typeof items>()
    items.forEach((it, i) => { const r = root(i); (out.get(r) || out.set(r, []).get(r)!).push(it) })
    return [...out.values()]
  }
  // which markers lie in which pile, as one string: while zooming the fan is worked out again only when this changes
  const pileSig = (ps: ReturnType<typeof piles>) =>
    ps.filter((p) => p.length > 1).map((p) => p.map((it) => it.m.getElement().title + '@' + it.at.join(',')).sort().join('|')).sort().join('/')
  let fanSig = '', fanFrame = 0
  function fanWhileZooming() {
    if (fanFrame || !map) return
    fanFrame = requestAnimationFrame(() => { fanFrame = 0; if (map && pileSig(piles()) !== fanSig) fan() })
  }
  function fan() {
    if (!map) return
    for (const h of hubs) h.remove()
    hubs = []
    const all = piles()
    fanSig = pileSig(all)
    for (const pile of all) {
      if (pile.length < 2) {
        const { m, at } = pile[0]
        m.setLngLat(at)
        if ((m as any)._fan) { m.setOffset([0, 0]); m.getPopup()?.setOffset(POP); (m as any)._fan = '' }
        continue
      }
      // the same order every time, so a dot keeps its place in the ring from one update to the next
      pile.sort((a, b) => ((a.m.getElement().title || '') < (b.m.getElement().title || '') ? -1 : 1))
      const cx = pile.reduce((t, it) => t + it.x, 0) / pile.length, cy = pile.reduce((t, it) => t + it.y, 0) / pile.length
      const centre = map.unproject([cx, cy]), spots = fanSpots(pile.length, Math.max(...pile.map((it) => it.size)) + 6)
      pile.forEach((it, i) => {
        const [x, y] = spots[i], sig = x.toFixed(1) + ',' + y.toFixed(1)
        it.m.setLngLat(centre)
        if ((it.m as any)._fan !== sig) { it.m.setOffset([x, y]); it.m.getPopup()?.setOffset(popOffset(x, y)); (it.m as any)._fan = sig }
      })
      // the central point and the legs, under every marker and popup
      const hub = document.createElement('div')
      hub.className = 'fan-hub'
      const reach = Math.ceil(Math.max(...spots.map(([x, y]) => Math.hypot(x, y)))) + 2
      hub.innerHTML = `<svg width="${reach * 2}" height="${reach * 2}" viewBox="${-reach} ${-reach} ${reach * 2} ${reach * 2}">` +
        spots.map(([x, y]) => `<line x1="0" y1="0" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="leg-edge"/><line x1="0" y1="0" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="leg"/>`).join('') +
        `<circle r="3.5" class="hub-dot"/></svg>`
      const h = new maplibregl.Marker({ element: hub }).setLngLat(centre).addTo(map)
      const box = map.getCanvasContainer()
      box.insertBefore(hub, map.getCanvas().nextSibling)
      hubs.push(h)
    }
  }

  /** Go to the default view: the chosen span around the home base (or this server's own radio), or every node. */
  function homeView(duration = 600): boolean {
    if (!map) return false
    const span = String(paneOpt('map', 'span'))
    const f = app.location?.fix
    const own = Object.entries(app.my).map(([rid, me]: [string, any]) => findNode(rid, me?.id)).find((n) => n && place(n))
    const center: [number, number] | null = f ? [f.lon, f.lat] : own ? place(own) : null
    if (span !== 'fit' && center) {
      const half = Number(span) / 2, dy = half / 110.54, dx = half / (111.32 * Math.max(0.2, Math.cos((center[1] * Math.PI) / 180)))
      map.fitBounds([[center[0] - dx, center[1] - dy], [center[0] + dx, center[1] + dy]], { padding: 10, duration })
      return true
    }
    if (!placed.length) return false
    const b = new maplibregl.LngLatBounds()
    for (const n of placed) b.extend(place(n)!)
    map.fitBounds(b, { padding: 60, maxZoom: 13, duration })
    return true
  }
  $effect(() => { void app.location?.fix; if (!fitted && ready && homeView(0)) fitted = true })

  let serverMark: maplibregl.Marker | undefined
  function drawServer() {
    const f = app.location?.fix
    if (!map) return
    if (!f || prefs.mapShow.home === false) { serverMark?.remove(); serverMark = undefined; return }
    if (!serverMark) {
      const el = document.createElement('div')
      el.className = 'node-dot home'; el.title = 'Home base (this server)'
      el.addEventListener('contextmenu', (e) => { e.preventDefault(); e.stopPropagation(); app.settingsTab = 'location'; app.tab = 'look' })
      el.addEventListener('click', () => { say('Home base. Right-click it (or open Settings, Location) to change its icon or position.') })
      serverMark = new maplibregl.Marker({ element: el }).setLngLat([f.lon, f.lat]).addTo(map)
    }
    serverMark.setLngLat([f.lon, f.lat])
    const el = serverMark.getElement(), pr = app.prefs || {}
    el.classList.remove('server-dot'); el.classList.add('node-dot', 'home'); el.classList.toggle('pic', !!pr.home_picture); el.classList.toggle('ico', !pr.home_picture)
    el.style.backgroundImage = pr.home_picture ? `url(/api/pictures/${pr.home_picture})` : ''
    el.textContent = pr.home_picture ? '' : pr.home_icon || '🚩'
  }

  // a marker's popup is made once and its content replaced only when its text changed: setPopup() closes an open
  // popup, and these are drawn again at every node report (names) or TAK update
  function keepPopup(mk: maplibregl.Marker, d: HTMLElement, offset: number) {
    let pop = mk.getPopup()
    if (!pop) { pop = new maplibregl.Popup({ offset }); mk.setPopup(pop) }
    const sig = d.textContent || ''
    if ((mk as any)._popSig !== sig) { (mk as any)._popSig = sig; pop.setDOMContent(d) }
  }
  let takMarks = new Map<string, maplibregl.Marker>()
  function drawTak() {
    if (!map) return
    const want = new Set<string>()
    for (const u of prefs.mapShow.tak === false ? [] : app.tak?.units || []) {
      want.add(u.uid)
      let mk = takMarks.get(u.uid)
      if (!mk) {
        const el = document.createElement('div')
        el.className = 'tak-dot'
        mk = new maplibregl.Marker({ element: el }).setLngLat([u.lon, u.lat]).addTo(map)
        takMarks.set(u.uid, mk)
      }
      mk.getElement().title = u.callsign + ' (TAK)'
      const d = document.createElement('div')
      d.textContent = u.team ? `${u.callsign} · TAK user · team ${u.team} · ${ago(u.t)}` : `${u.callsign} · TAK user · ${ago(u.t)}`
      mk.setLngLat([u.lon, u.lat]); keepPopup(mk, d, 12)
    }
    for (const [k, mk] of takMarks) if (!want.has(k)) { mk.remove(); takMarks.delete(k) }
  }

  // shapes and markers drawn by TAK users: shown, not changed here
  function drawTakShapes() {
    if (!map || !ready) return
    const data = { type: 'FeatureCollection', features: prefs.mapShow.tak === false ? [] : app.tak?.shapes_in || [] } as any
    const src = map.getSource('takshapes') as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data); return }
    map.addSource('takshapes', { type: 'geojson', data })
    const col: any = ['coalesce', ['get', 'color'], '#0b61d8']
    map.addLayer({ id: 'takshapes-fill', type: 'fill', source: 'takshapes', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': col, 'fill-opacity': 0.18 } })
    map.addLayer({ id: 'takshapes-line', type: 'line', source: 'takshapes', filter: ['!=', ['geometry-type'], 'Point'], paint: { 'line-color': col, 'line-width': 3, 'line-dasharray': [3, 1] } })
    map.addLayer({ id: 'takshapes-dot', type: 'circle', source: 'takshapes', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 7, 'circle-color': col, 'circle-stroke-color': '#0b61d8', 'circle-stroke-width': 3 } })
    for (const id of ['takshapes-dot', 'takshapes-line', 'takshapes-fill']) {         // topmost first: it gets the one popup
      map.on('click', id, (e) => {
        const p = e.features?.[0]?.properties as any
        if (!p || drawing || app.placing || !firstPopup(e)) return
        const d = document.createElement('div'), a = document.createElement('div'), b = document.createElement('div')
        a.className = 'pop-name'; a.textContent = p.name; b.textContent = 'Drawn in TAK' + (p.note ? ' · ' + p.note : '')
        d.append(a, b)
        addPlaceActions(d, { lat: e.lngLat.lat, lon: e.lngLat.lng }, p.name || '', p, Object.values(slots.menus), say)
        new maplibregl.Popup({ offset: 8 }).setLngLat(e.lngLat).setDOMContent(d).addTo(map!)
      })
    }
  }
  $effect(() => { void ready; void app.tak?.shapes_in; void prefs.mapShow.tak; drawTakShapes() })

  // waypoints: places people on a channel share with each other
  let wpMarks = new Map<string, maplibregl.Marker>()
  let wpAt = $state<null | { lat: number; lon: number }>(null), wpName = $state(''), wpRadio = $state(''), wpHours = $state(24)
  const wpRadios = $derived(app.radios.filter((r) => (r.about?.extras || []).includes('send_waypoint') && r.status?.state === 'connected'))
  function drawWaypoints() {
    if (!map) return
    const want = new Set<string>()
    for (const w of prefs.mapShow.waypoints === false ? [] : app.waypoints) {
      if (hidden[w.radio_id]) continue
      const key = w.radio_id + '|' + w.wp_id
      want.add(key)
      let mk = wpMarks.get(key)
      if (!mk) {
        const el = document.createElement('div'); el.className = 'wp-dot'
        mk = new maplibregl.Marker({ element: el, anchor: 'bottom' }).setLngLat([w.lon, w.lat]).addTo(map)
        wpMarks.set(key, mk)
      }
      mk.getElement().textContent = w.icon || '📍'
      const d = document.createElement('div')
      const line = (t: string, cls = '') => { const p = document.createElement('div'); p.textContent = t; p.className = cls; d.append(p) }
      line(w.name || 'Waypoint', 'pop-name')
      if (w.description) line(w.description)
      line(w.expire ? `${radioLabel(w.radio_id)} · from ${nodeName(w.radio_id, w.from_id)} · until ${clock(w.expire)}` : `${radioLabel(w.radio_id)} · from ${nodeName(w.radio_id, w.from_id)}`)
      if (app.me.role !== 'viewer') {
        const b = document.createElement('button'); b.textContent = 'Remove for everyone'
        b.onclick = () => { if (confirm(t('Remove "{name}" for everyone?', { name: w.name || 'Waypoint' }))) attempt(() => api(`/api/radios/${w.radio_id}/waypoints/${w.wp_id}?channel=${w.channel || 0}`, 'DELETE')) }
        d.append(b)
      }
      mk.setLngLat([w.lon, w.lat]); keepPopup(mk, d, 24)
    }
    for (const [k, mk] of wpMarks) if (!want.has(k)) { mk.remove(); wpMarks.delete(k) }
  }
  // pinned sites (the Pins pane): kept on the server, drawn with the mesh's waypoints (the same "Waypoints and pins" choice)
  let siteMarks = new Map<string, maplibregl.Marker>()
  function drawSites() {
    if (!map) return
    const want = new Set<string>()
    for (const p of prefs.mapShow.waypoints === false ? [] : app.pins) {
      want.add(p.id)
      let mk = siteMarks.get(p.id)
      if (!mk) {
        const el = document.createElement('div'); el.className = 'wp-dot site-dot'
        mk = new maplibregl.Marker({ element: el, anchor: 'bottom' }).setLngLat([p.lon, p.lat]).addTo(map)
        siteMarks.set(p.id, mk)
      }
      mk.getElement().textContent = p.icon || '📌'
      const d = document.createElement('div')
      const line = (t: string, cls = '') => { const x = document.createElement('div'); x.textContent = t; x.className = cls; d.append(x) }
      line(p.name, 'pop-name')
      if (p.note) line(p.note)
      line(t('Pinned site') + (p.by ? ' · ' + p.by : '') + (p.tak ? ' · ' + t('on TAK devices') : ''))
      const b = document.createElement('button'); b.textContent = t('Open in Pins'); b.onclick = () => { app.tab = 'waypoints' }; d.append(b)
      mk.setLngLat([p.lon, p.lat]); keepPopup(mk, d, 24)
    }
    for (const [k, mk] of siteMarks) if (!want.has(k)) { mk.remove(); siteMarks.delete(k) }
  }
  // asked from the Pins pane: go to a pinned site and open its box
  $effect(() => {
    const f = app.pinFocus
    if (!f || !ready || !map) return
    const p = app.pins.find((x) => x.id === f.id), mk = siteMarks.get(f.id)
    if (!p) return
    map.flyTo({ center: [p.lon, p.lat], zoom: Math.max(map.getZoom(), 14) })
    if (mk && !mk.getPopup()?.isOpen()) mk.togglePopup()
    app.pinFocus = null
  })
  async function addWaypoint(e: Event) {
    e.preventDefault()
    const rid = wpRadio || wpRadios[0]?.id
    if (!rid || !wpAt) return
    const ch = chan && chan.split('|')[0] === rid ? Number(chan.split('|')[1]) : 0
    if (await attempt(() => api(`/api/radios/${rid}/waypoints`, 'POST', { name: wpName, lat: wpAt!.lat, lon: wpAt!.lon, expire_hours: wpHours, channel: ch }))) { wpAt = null; wpName = '' }
  }

  let incMarks = new Map<number, maplibregl.Marker>()
  function drawIncidents() {
    if (!map) return
    const want = new Set<number>()
    for (const i of prefs.mapShow.incidents === false ? [] : app.incidents) {
      if (i.state !== 'open' || i.lat == null || hidden[i.radio_id]) continue
      want.add(i.id)
      let mk = incMarks.get(i.id)
      if (!mk) {
        const el = document.createElement('div'); el.className = 'inc-dot sev' + i.severity; el.textContent = i.drill ? 'D' : '!'
        el.onclick = () => { app.tab = 'incident' }
        mk = new maplibregl.Marker({ element: el }).setLngLat([i.lon, i.lat]).addTo(map)
        incMarks.set(i.id, mk)
      }
      mk.getElement().title = i.words
    }
    for (const [k, mk] of incMarks) if (!want.has(k)) { mk.remove(); incMarks.delete(k) }
  }

  // ---- tracking: the path of every tracked node (or of all of them), drawn from the positions the server has kept,
  // and "follow", which keeps one node in the middle of the map as it moves
  let peek = $state('')                            // the node last clicked: its trail shows too, until another is clicked
  let trailInfo = $state<Record<string, { km: number; points: number; first: number }>>({})
  let trailPts: Record<string, any[]> = {}
  const dist = (a: any, b: any) => {
    const r = Math.PI / 180, dp = (b.lat - a.lat) * r, dl = (b.lon - a.lon) * r
    const h = Math.sin(dp / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dl / 2) ** 2
    return 12742.0176 * Math.asin(Math.min(1, Math.sqrt(h)))
  }
  const wanted = $derived.by(() => {
    if (chan) return [] as string[]                // a trail holds every position ever given, so it is not drawn on a channel's map
    const all = prefs.trails === 'all' ? placed.map((n) => trackKey(n.radio_id, n.node_id)) : prefs.trails === 'tracked' ? prefs.tracked : []
    return [...new Set([...all, ...(peek ? [peek] : [])])].filter((k) => !hidden[k.split('|')[0]])
  })
  let trailTimer: ReturnType<typeof setTimeout> | null = null, trailRun = 0
  let trailDue = 0, trailLast = 0
  // an earlier call is not put off by a later one (nodes that move all the time would otherwise hold a redraw back)
  function trailsSoon(ms = 400) { const due = Date.now() + ms; if (trailTimer && trailDue <= due) return; if (trailTimer) clearTimeout(trailTimer); trailDue = due; trailTimer = setTimeout(drawTrails, ms) }
  async function drawTrails() {
    trailTimer = null
    if (!map) return                               // the map is gone (another pane): no retry loop
    if (!map.isStyleLoaded()) { trailsSoon(500); return }
    trailLast = Date.now()
    const run = ++trailRun, keys = wanted, by: Record<string, any[]> = {}
    const radios = [...new Set(keys.map((k) => k.split('|')[0]))]
    for (const rid of radios) {
      const mine = keys.filter((k) => k.startsWith(rid + '|')).map((k) => k.slice(rid.length + 1))
      // a few nodes are asked for one by one; many are cheaper as the radio's whole list
      const rows = mine.length > 6
        ? (await api(`/api/radios/${rid}/tracks?hours=${prefs.trailHours}`).catch(() => [])).filter((p: any) => mine.includes(p.node_id))
        : (await Promise.all(mine.map((id) => api(`/api/radios/${rid}/tracks?hours=${prefs.trailHours}&node_id=${encodeURIComponent(id)}`).then((r: any[]) => r.map((p) => ({ ...p, node_id: id }))).catch(() => [])))).flat()
      for (const p of rows) (by[trackKey(rid, p.node_id)] ||= []).push(p)
    }
    if (run !== trailRun || !map) return
    const info: typeof trailInfo = {}, lines: any[] = [], dots: any[] = []
    for (const [key, pts] of Object.entries(by)) {
      const [rid, nid] = [key.split('|')[0], key.slice(key.indexOf('|') + 1)]
      const n = findNode(rid, nid)
      const color = n ? nodeColor(n) : radioColor(rid)
      let km = 0
      for (let i = 1; i < pts.length; i++) km += dist(pts[i - 1], pts[i])
      info[key] = { km, points: pts.length, first: pts[0]?.t }
      if (pts.length > 1) lines.push({ type: 'Feature', properties: { color }, geometry: { type: 'LineString', coordinates: pts.map((p) => [p.lon, p.lat]) } })
      for (const p of pts) dots.push({ type: 'Feature', properties: { color }, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } })
    }
    trailInfo = info; trailPts = by
    const data: any = { type: 'FeatureCollection', features: [...lines, ...dots] }
    if (!map) return
    const src = map.getSource('trails') as maplibregl.GeoJSONSource | undefined
    if (src) src.setData(data)
    else {
      map.addSource('trails', { type: 'geojson', data })
      map.addLayer({ id: 'trails-edge', type: 'line', source: 'trails', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#fff', 'line-width': 5, 'line-opacity': 0.7 } })
      map.addLayer({ id: 'trails', type: 'line', source: 'trails', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': ['get', 'color'], 'line-width': 3 } })
      map.addLayer({ id: 'trails-dots', type: 'circle', source: 'trails', filter: ['==', ['geometry-type'], 'Point'], minzoom: 11,
        paint: { 'circle-radius': 3, 'circle-color': ['get', 'color'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 1 } })
    }
  }
  // where an approximate position could really be: its grid cell, faint and dashed, for the node last clicked, or for
  // every node with "Areas of approximate positions" ticked; on a channel's map, the precision given on that channel
  let areaTimer: ReturnType<typeof setTimeout> | null = null
  function areasSoon(ms = 200) { if (areaTimer) clearTimeout(areaTimer); areaTimer = setTimeout(drawAreas, ms) }
  function drawAreas() {
    areaTimer = null
    if (!map) return
    if (!map.isStyleLoaded()) { areasSoon(500); return }
    const every = prefs.mapShow.areas === true, feats: any[] = []
    for (const n of prefs.mapShow.nodes === false ? [] : placed) {
      if (n.pin_lat != null || (!every && trackKey(n.radio_id, n.node_id) !== peek)) continue
      const p = chan ? chanPos[n.node_id]?.precision ?? null : n.precision
      const at = place(n)
      if (!at || !approx(p)) continue
      const h = halfCell(p), [lon, lat] = at
      feats.push({ type: 'Feature', properties: { color: nodeColor(n) },
        geometry: { type: 'Polygon', coordinates: [[[lon - h, lat - h], [lon + h, lat - h], [lon + h, lat + h], [lon - h, lat + h], [lon - h, lat - h]]] } })
    }
    const data: any = { type: 'FeatureCollection', features: feats }
    const src = map.getSource('precision-areas') as maplibregl.GeoJSONSource | undefined
    if (src) src.setData(data)
    else {
      map.addSource('precision-areas', { type: 'geojson', data })
      map.addLayer({ id: 'precision-areas-fill', type: 'fill', source: 'precision-areas', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': 0.1 } })
      map.addLayer({ id: 'precision-areas-line', type: 'line', source: 'precision-areas', paint: { 'line-color': ['get', 'color'], 'line-width': 1.5, 'line-dasharray': [2, 2], 'line-opacity': 0.8 } })
    }
  }
  $effect(() => { void placed; void chan; void chanPos; void peek; void prefs.mapShow.areas; void prefs.mapShow.nodes; areasSoon() })
  // one message's way here, from Packet travel (ui/Travel.svelte): the sender, the hops known, the radio that heard it
  function drawTravel() {
    if (!map) return
    if (!map.isStyleLoaded()) { setTimeout(drawTravel, 500); return }
    const pts = travelMap.points
    const data: any = { type: 'FeatureCollection', features: [
      ...(pts.length > 1 ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: pts.map((p) => [p.lon, p.lat]) } }] : []),
      ...pts.map((p) => ({ type: 'Feature', properties: { kind: p.kind }, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } }))] }
    const src = map.getSource('travel') as maplibregl.GeoJSONSource | undefined
    if (src) src.setData(data)
    else {
      map.addSource('travel', { type: 'geojson', data })
      map.addLayer({ id: 'travel-line', type: 'line', source: 'travel', filter: ['==', '$type', 'LineString'], paint: { 'line-color': '#e8590c', 'line-width': 3, 'line-dasharray': [2, 1] } })
      map.addLayer({ id: 'travel-points', type: 'circle', source: 'travel', filter: ['==', '$type', 'Point'],
        paint: { 'circle-radius': ['match', ['get', 'kind'], 'hop', 5, 7], 'circle-color': ['match', ['get', 'kind'], 'sender', '#e8590c', 'radio', '#1f6fd0', '#f59f00'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
    }
    if (travelMap.fit && pts.length) {
      travelMap.fit = false
      const b = new maplibregl.LngLatBounds()
      for (const p of pts) b.extend([p.lon, p.lat])
      map.fitBounds(b, { padding: 80, maxZoom: 14, duration: 600 })
    }
  }
  $effect(() => { void travelMap.n; if (ready) untrack(drawTravel) })
  // drawn again when the choice changes, and a little after a tracked node reports a new place
  const trailSig = $derived(wanted.join(',') + '@' + prefs.trailHours)
  const trailMoves = $derived(wanted.map((k) => { const n = findNode(k.split('|')[0], k.slice(k.indexOf('|') + 1)); return n ? n.lat + ',' + n.lon : '' }).join(';'))
  $effect(() => { void trailSig; trailsSoon() })
  // a node that moved only lengthens its path: the tracks are fetched again at most every few seconds (every 15 s for
  // every node, where an aircraft feed or a busy mesh has some node moving at nearly every report)
  $effect(() => { void trailMoves; const gap = untrack(() => (prefs.trails === 'all' ? 15000 : 3000)); trailsSoon(Math.max(400, trailLast + gap - Date.now())) })
  $effect(() => {                                  // follow
    const k = prefs.follow
    if (!ready || !k || !map) return
    const n = findNode(k.split('|')[0], k.slice(k.indexOf('|') + 1))
    const at = n && place(n)
    if (at) map.easeTo({ center: at, duration: 600 })
  })
  function saveGpx(key: string, name: string) {
    const pts = trailPts[key] || []
    const esc = (t: string) => t.replace(/[<>&"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' } as Record<string, string>)[c])
    const body = `<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="MeshFu" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>${esc(name)}</name><trkseg>\n` +
      pts.map((p) => `<trkpt lat="${p.lat}" lon="${p.lon}">${p.alt != null ? `<ele>${p.alt}</ele>` : ''}<time>${new Date(p.t * 1000).toISOString()}</time></trkpt>`).join('\n') + '\n</trkseg></trk></gpx>\n'
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([body], { type: 'application/gpx+xml' }))
    a.download = name.replace(/[^A-Za-z0-9_-]+/g, '_') + '.gpx'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 5000)
  }
  // ---- what plugins draw: their own shapes, a place to show, and the Weather plugin's rain radar
  function drawOverlays() {
    if (!map || !ready) return
    const feats: any[] = []
    for (const g of Object.values(app.overlays)) feats.push(...(g.type === 'FeatureCollection' ? g.features || [] : [g]))
    const data: any = { type: 'FeatureCollection', features: feats.filter((f) => f && f.type === 'Feature' && f.geometry) }
    const src = map.getSource('plug') as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data); return }
    map.addSource('plug', { type: 'geojson', data })
    const col: any = ['coalesce', ['get', 'color'], '#d0245a']
    map.addLayer({ id: 'plug-fill', type: 'fill', source: 'plug', filter: ['in', ['geometry-type'], ['literal', ['Polygon', 'MultiPolygon']]], paint: { 'fill-color': col, 'fill-opacity': 0.2 } })
    map.addLayer({ id: 'plug-line', type: 'line', source: 'plug', filter: ['!', ['in', ['geometry-type'], ['literal', ['Point', 'MultiPoint']]]], paint: { 'line-color': col, 'line-width': 2.5 } })
    map.addLayer({ id: 'plug-dot', type: 'circle', source: 'plug', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 6, 'circle-color': col, 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
    // names are not drawn: a style without a font server cannot draw text; a plugin that wants labels uses open({ place })
  }
  $effect(() => { void ready; void JSON.stringify(app.overlays); drawOverlays() })
  // ---- layers that plugins add through the page interface (lib/pluginsdk.svelte.ts): GeoJSON or a same-site image
  const LAYER_TYPES = ['fill', 'line', 'circle', 'heatmap', 'fill-extrusion', 'raster', 'symbol']
  let plugDrawn: Record<string, { n: number; layers: string[] }> = {}
  function drawPluginLayers() {
    if (!map || !ready) return
    const want = slots.layers
    for (const k of Object.keys(plugDrawn)) {
      if (want[k] && want[k].n === plugDrawn[k].n) continue
      for (const l of plugDrawn[k].layers) if (map.getLayer(l)) map.removeLayer(l)
      if (!want[k] || want[k].data?.image || plugDrawn[k].layers.length === 0) { const sid = 'plg-' + k; if (map.getSource(sid)) map.removeSource(sid) }
      if (!want[k]) delete plugDrawn[k]
    }
    for (const [k, l] of Object.entries(want)) {
      if (plugDrawn[k]?.n === l.n) continue
      const sid = 'plg-' + k
      try {
        const img = l.data?.image
        if (img) {
          if (typeof img !== 'string' || !(img.startsWith('/plugins/') || img.startsWith('/api/p/') || img.startsWith('/api/'))) continue
          if (map.getSource(sid)) map.removeSource(sid)
          map.addSource(sid, { type: 'image', url: img, coordinates: l.data.corners })
        } else {
          const data = l.data?.type === 'FeatureCollection' ? l.data : { type: 'FeatureCollection', features: [] }
          const src = map.getSource(sid) as maplibregl.GeoJSONSource | undefined
          if (src) src.setData(data); else map.addSource(sid, { type: 'geojson', data })
        }
        const ids: string[] = []
        ;(Array.isArray(l.style) ? l.style : [l.style]).slice(0, 6).forEach((st: any, i: number) => {
          if (!st || !LAYER_TYPES.includes(st.type) || (st.type === 'raster') !== !!img) return
          const id = sid + '-' + i
          if (map!.getLayer(id)) map!.removeLayer(id)
          const spec: any = { id, type: st.type, source: sid, paint: st.paint || {}, layout: st.layout || {} }
          if (st.filter) spec.filter = st.filter
          if (st.minzoom != null) spec.minzoom = +st.minzoom
          if (st.maxzoom != null) spec.maxzoom = +st.maxzoom
          map!.addLayer(spec)
          ids.push(id)
        })
        plugDrawn[k] = { n: l.n, layers: ids }
      } catch (e) { console.warn('plugin layer', k, e) }
    }
  }
  $effect(() => { void ready; void JSON.stringify(Object.keys(slots.layers).map((k) => [k, slots.layers[k].n])); drawPluginLayers() })
  let spotMark: maplibregl.Marker | undefined
  $effect(() => {
    const sp = app.spot
    if (!ready || !map || !sp) return
    spotMark?.remove()
    const box = document.createElement('div'), label = document.createElement('div'), rm = document.createElement('button')
    label.textContent = sp.name || 'Here'; label.className = 'pop-name'; rm.textContent = 'Remove this pin'
    const clearSpot = () => { spotMark?.remove(); spotMark = undefined; app.spot = null }
    rm.onclick = clearSpot; box.append(label, rm)
    const pop = new maplibregl.Popup({ offset: 30, closeOnClick: false }).setDOMContent(box)
    pop.on('close', clearSpot)
    spotMark = new maplibregl.Marker({ color: '#d0245a' }).setLngLat([sp.lon, sp.lat]).setPopup(pop).addTo(map)
    map.flyTo({ center: [sp.lon, sp.lat], zoom: Math.max(map.getZoom(), 11) })
    spotMark.togglePopup()
  })
  // ---- heatmaps: where the nodes are, or where packets were heard on wardrive sessions
  const plugHeat = $derived(prefs.heat.startsWith('p:') ? slots.heats[prefs.heat.slice(2)] : undefined)
  // A heat map a plugin offers can be points (drawn as a heatmap here) or a picture for the stretch of map asked for
  // (a coverage estimate, for example). One that follows the view is asked for half again as much as the view, and asked
  // again only when the map moves well away or the zoom changes a lot, at most every 15 seconds.
  let heatNote = $state(''), heatLegend = $state<{ label: string; color: string }[]>([]), heatButtons = $state<{ id: string; label: string }[]>([])
  let heatHave: null | { key: string; w: number; s: number; e: number; n: number; zoom: number; t: number } = null, heatTimer: ReturnType<typeof setTimeout> | null = null, heatRun = 0
  function heatSoon(ms = 2500) { if (heatTimer) clearTimeout(heatTimer); heatTimer = setTimeout(() => drawHeat(false), ms) }
  function pictureClear() { if (map?.getLayer('plgheat')) map.removeLayer('plgheat'); if (map?.getSource('plgheat')) map.removeSource('plgheat') }
  function setHeatPoints(data: any) {
    if (!map) return
    const src = map.getSource('heat') as maplibregl.GeoJSONSource | undefined
    if (src) src.setData(data)
    else {
      map.addSource('heat', { type: 'geojson', data })
      map.addLayer({ id: 'heat', type: 'heatmap', source: 'heat', maxzoom: 17, paint: {
        'heatmap-weight': ['get', 'w'], 'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 0, 0.6, 14, 2.5], 'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 0, 4, 10, 18, 15, 40], 'heatmap-opacity': 0.75,
        'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, 'rgba(0,0,255,0)', 0.2, '#2563eb', 0.45, '#16a34a', 0.7, '#facc15', 0.9, '#f97316', 1, '#dc2626'] } },
        map.getLayer('trails-edge') ? 'trails-edge' : undefined)
    }
  }
  async function drawHeat(force = true) {
    if (!map || !ready) return
    const empty = { type: 'FeatureCollection', features: [] as any[] }
    const h = plugHeat
    if (!h) {
      pictureClear(); heatNote = ''; heatLegend = []; heatButtons = []; heatHave = null
      setHeatPoints(prefs.heat === 'nodes' ? { ...empty, features: placed.map((n) => ({ type: 'Feature', properties: { w: 1 }, geometry: { type: 'Point', coordinates: place(n) } })) } : empty)
      return
    }
    const b = map.getBounds(), zoom = map.getZoom(), key = prefs.heat + '|' + h.n
    if (h.follow && !force && heatHave && heatHave.key === key && Math.abs(zoom - heatHave.zoom) < 1.2 && b.getWest() >= heatHave.w && b.getEast() <= heatHave.e && b.getSouth() >= heatHave.s && b.getNorth() <= heatHave.n) return
    if (h.follow && heatHave && heatHave.key === key && Date.now() - heatHave.t < 15000) { heatSoon(15000 - (Date.now() - heatHave.t)); return }
    const dw = (b.getEast() - b.getWest()) * 0.25, dh = (b.getNorth() - b.getSouth()) * 0.25
    const view = { w: b.getWest() - dw, e: b.getEast() + dw, s: Math.max(-85, b.getSouth() - dh), n: Math.min(85, b.getNorth() + dh), zoom }
    const run = ++heatRun
    heatNote = 'Working… (the rest of the page stays usable)'
    let out: any
    try { out = await Promise.resolve(h.data(view)) } catch (err) { if (run === heatRun) { heatNote = (err as Error).message || String(err); heatLegend = [] } return }
    if (run !== heatRun || !map) return
    if (out?.busy) { heatNote = out.note || 'The server is still working on the last one; trying again shortly.'; heatSoon(6000); return }
    heatHave = { key, ...view, t: Date.now() }
    heatNote = String(out?.note || ''); heatLegend = (out?.legend || []).slice(0, 12); heatButtons = (out?.buttons || []).slice(0, 4)
    const img = out?.image
    if (typeof img === 'string' && (img.startsWith('data:image/png;base64,') || img.startsWith('/api/') || img.startsWith('/plugins/')) && Array.isArray(out.corners)) {
      setHeatPoints(empty)
      const src = map.getSource('plgheat') as maplibregl.ImageSource | undefined
      if (src) src.updateImage({ url: img, coordinates: out.corners })
      else {
        map.addSource('plgheat', { type: 'image', url: img, coordinates: out.corners })
        map.addLayer({ id: 'plgheat', type: 'raster', source: 'plgheat', paint: { 'raster-opacity': 0.8, 'raster-fade-duration': 0 } }, map.getLayer('trails-edge') ? 'trails-edge' : undefined)
      }
    } else {
      pictureClear()
      setHeatPoints(out?.type === 'FeatureCollection' ? { ...empty, features: (out.features || []).filter((f: any) => f?.geometry?.type === 'Point').slice(0, 100000)
        .map((f: any) => ({ type: 'Feature', properties: { w: Math.max(0, Math.min(1, Number(f.properties?.w ?? 0.5))) }, geometry: f.geometry })) } : empty)
    }
  }
  $effect(() => { void ready; void prefs.heat; void plugHeat?.n; if (prefs.heat === 'nodes') void placed.length; drawHeat(true) })
  $effect(() => { if (app.layersOpen) { layersOpen = true; app.layersOpen = false } })


  // ---- boundaries and marks drawn on the map by people (a flood, a fire line, a damage path): shown to everyone
  let drawing = $state<null | { shape: 'Polygon' | 'LineString' | 'Point'; kind: string; name: string; pts: [number, number][] }>(null)
  const canDraw = $derived(app.me.role !== 'viewer')
  function showDrawings() {
    if (!map || !ready) return
    const feats = prefs.mapShow.drawings === false ? [] : [...(app.drawings.features || [])]
    if (drawing?.pts.length) {                      // the shape being drawn, as far as it has got
      const c = app.drawings.kinds?.[drawing.kind]?.color || '#d0245a', p = drawing.pts
      feats.push({ type: 'Feature', properties: { color: c, draft: 1 }, geometry: p.length === 1 || drawing.shape === 'Point' ? { type: 'Point', coordinates: p[p.length - 1] } : { type: 'LineString', coordinates: drawing.shape === 'Polygon' && p.length > 2 ? [...p, p[0]] : p } })
      for (const q of p) feats.push({ type: 'Feature', properties: { color: c, draft: 1 }, geometry: { type: 'Point', coordinates: q } })
    }
    const data: any = { type: 'FeatureCollection', features: feats }
    const src = map.getSource('drawn') as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data); return }
    map.addSource('drawn', { type: 'geojson', data })
    const col: any = ['coalesce', ['get', 'color'], '#d0245a']
    map.addLayer({ id: 'drawn-fill', type: 'fill', source: 'drawn', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': col, 'fill-opacity': 0.22 } })
    map.addLayer({ id: 'drawn-line', type: 'line', source: 'drawn', filter: ['all', ['!=', ['geometry-type'], 'Point'], ['!', ['has', 'draft']]], paint: { 'line-color': col, 'line-width': 3 } })
    map.addLayer({ id: 'drawn-draft', type: 'line', source: 'drawn', filter: ['all', ['!=', ['geometry-type'], 'Point'], ['has', 'draft']], paint: { 'line-color': col, 'line-width': 3, 'line-dasharray': [2, 1.5] } })
    map.addLayer({ id: 'drawn-dot', type: 'circle', source: 'drawn', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': ['case', ['has', 'draft'], 4, 8], 'circle-color': col, 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
    for (const id of ['drawn-dot', 'drawn-line', 'drawn-fill']) {                     // topmost first: it gets the one popup
      map.on('click', id, (e) => {
        const f = e.features?.[0]
        if (!f || f.properties?.draft || drawing || app.placing || !firstPopup(e)) return
        const p = f.properties as any, d = document.createElement('div')
        const line = (t: string, cls = '') => { const x = document.createElement('div'); x.textContent = t; x.className = cls; d.append(x) }
        line(p.name, 'pop-name'); line(p.kind_name + ' · drawn by ' + (p.who || 'someone') + ' · ' + clock(Number(p.updated || p.t)))
        if (p.note) line(p.note)
        const g = f.geometry?.type === 'Point' ? (f.geometry as any).coordinates : null           // a drawn point: getting there
        if (g) addPlaceActions(d, { lat: g[1], lon: g[0] }, p.name || '', p, Object.values(slots.menus), say)
        if (canDraw) {
          const ren = document.createElement('button'); ren.textContent = 'Rename'
          ren.onclick = async () => { const n = prompt('Name', p.name); if (n) await attempt(() => api('/api/drawings/' + p.id, 'PATCH', { name: n })) }
          const del = document.createElement('button'); del.textContent = 'Delete'; del.style.marginLeft = '0.4em'
          del.onclick = async () => { if (confirm(`Delete "${p.name}" for everyone?`)) { await attempt(() => api('/api/drawings/' + p.id, 'DELETE')); pop.remove() } }
          d.append(ren, del)
        }
        const pop = new maplibregl.Popup({ offset: 8, closeOnClick: false, maxWidth: '280px' }).setLngLat(e.lngLat).setDOMContent(d).addTo(map!)
      })
    }
  }
  $effect(() => { void ready; void app.drawings; void prefs.mapShow.drawings; void JSON.stringify(drawing?.pts); void drawing?.kind; showDrawings() })
  async function finishDrawing() {
    if (!drawing) return
    const p = drawing.pts, need = drawing.shape === 'Polygon' ? 3 : drawing.shape === 'LineString' ? 2 : 1
    if (p.length < need) { say(drawing.shape === 'Polygon' ? 'An area needs at least three points.' : drawing.shape === 'LineString' ? 'A line needs at least two points.' : 'Click the map to place the point.'); return }
    const geometry = drawing.shape === 'Polygon' ? { type: 'Polygon', coordinates: [[...p, p[0]]] } : drawing.shape === 'LineString' ? { type: 'LineString', coordinates: p } : { type: 'Point', coordinates: p[p.length - 1] }
    const out = await attempt(() => api('/api/drawings', 'POST', { name: drawing!.name, kind: drawing!.kind, geometry }))
    if (out) { app.drawings = out; drawing = null; say('Saved. Everyone sees it on their map.') }
  }

  // ---- node popups: one at a time, closed by a click elsewhere; while picking the two ends of a route they stay
  function closePopups(except = '') { for (const [k, m] of markers) if (k !== except && m.getPopup()?.isOpen()) m.togglePopup() }

  // ---- pins (kept on this device) and the map's right-click menu
  let ctx = $state<null | { x: number; y: number; lat: number; lon: number; pin?: string }>(null)
  let pinMarks = new Map<string, maplibregl.Marker>()
  function drawPins() {
    if (!map || !ready) return
    const want = new Set(prefs.pins.map((p) => p.id))
    for (const [id, m] of pinMarks) if (!want.has(id)) { m.remove(); pinMarks.delete(id) }
    for (const p of prefs.pins) {
      let m = pinMarks.get(p.id)
      if (!m) {
        m = new maplibregl.Marker({ color: p.color || '#d0245a', draggable: true }).setLngLat([p.lon, p.lat]).addTo(map)
        m.on('dragend', () => { const at = m!.getLngLat(); prefs.pins = prefs.pins.map((q) => (q.id === p.id ? { ...q, lat: at.lat, lon: at.lng } : q)) })
        const el = m.getElement()
        el.addEventListener('contextmenu', (e) => { e.preventDefault(); e.stopPropagation(); const r = (e.currentTarget as HTMLElement).getBoundingClientRect(), box = map!.getContainer().getBoundingClientRect(); const at = m!.getLngLat(); ctx = { x: r.left - box.left + 14, y: r.bottom - box.top, lat: at.lat, lon: at.lng, pin: p.id } })
        pinMarks.set(p.id, m)
      }
      m.setLngLat([p.lon, p.lat]); m.getElement().title = p.name + ' (right-click for options, drag to move)'
    }
  }
  $effect(() => { void ready; void JSON.stringify(prefs.pins); drawPins() })
  const pinOf = (id?: string) => prefs.pins.find((p) => p.id === id)
  function addPin(lat: number, lon: number) { const name = prompt('Name for this pin', 'Pin ' + (prefs.pins.length + 1)); if (name !== null) prefs.pins = [...prefs.pins, { id: Math.random().toString(36).slice(2, 10), lat, lon, name: name.trim() || 'Pin', color: '#d0245a' }] }
  function renamePin(id: string) { const p = pinOf(id); if (!p) return; const name = prompt('Name', p.name); if (name) prefs.pins = prefs.pins.map((q) => (q.id === id ? { ...q, name: name.trim() } : q)) }
  const recolorPin = (id: string, color: string) => { prefs.pins = prefs.pins.map((q) => (q.id === id ? { ...q, color } : q)); pinMarks.get(id)?.remove(); pinMarks.delete(id); drawPins() }
  const removePin = (id: string) => { prefs.pins = prefs.pins.filter((q) => q.id !== id) }
  // a pin is this device's own; shared, it becomes a mark on everyone's map (and in TAK, when drawings are sent there)
  async function sharePin(id: string) {
    const p = pinOf(id); if (!p) return
    // a pin of this device becomes a pinned site (the Pins pane), which everyone sees
    const out = await attempt(() => api('/api/pins', 'POST', { name: p.name || 'Pinned site', lat: p.lat, lon: p.lon, color: p.color }))
    if (out) { app.pins = [...app.pins.filter((x) => x.id !== out.id), out]; removePin(id); say('Shared. Everyone sees it on their map and in Pins.') }
  }
  async function siteHere(lat: number, lon: number) {
    const name = prompt(t('Name of the site'), '')
    if (!name?.trim()) return
    const out = await attempt(() => api('/api/pins', 'POST', { name: name.trim(), lat, lon }))
    if (out) { app.pins = [...app.pins, out]; say('Pinned. Everyone sees it on their map and in Pins.') }
  }
  const copyCoords = (lat: number, lon: number) => { navigator.clipboard?.writeText(coords(lat, lon)).then(() => say('Coordinates copied.'), () => say(coords(lat, lon))) }
  async function homeHere(lat: number, lon: number) { if (!confirm('Set the home base to this spot?')) return; const v = await attempt(() => api('/api/location', 'PUT', { lat, lon, name: 'Set on the map' })); if (v) { app.location = v; say('Home base set here.') } }

  // live layers (a plugin's, for example wind arrows) follow the view: asked for again a moment after the map stops moving
  let liveTimer: ReturnType<typeof setTimeout> | null = null
  // one click on a place drawn by several layers (an icon over its dot, an area's fill and outline) fires each layer's
  // handler with the same browser event: only the first opens a popup
  function firstPopup(e: any): boolean { const o = e?.originalEvent; if (!o) return true; if (o._mfPopup) return false; o._mfPopup = true; return true }
  // a feature of a plugin's overlay with a "title" (and "lines"): its details in a popup when clicked
  function featurePopup(layer: string) {
    if (!map) return
    const popped: Set<string> = ((map as any)._mfPopped ||= new Set<string>())       // once per layer id and map
    if (popped.has(layer)) return
    popped.add(layer)
    map.on('click', layer, (e: any) => {
      // a plugin's place ("title" and "lines") or a map layer's feature (its "name", as GeoJSON, KML and GPX files have it)
      const f = e.features?.find((x: any) => placeName(x.properties || {}))
      if (!f || !map || drawing || app.placing || !firstPopup(e)) return
      let lines: string[] = []
      try { lines = typeof f.properties.lines === 'string' ? JSON.parse(f.properties.lines) : f.properties.lines || [] } catch { lines = [] }
      if (!lines.length) for (const k of ['description', 'desc', 'note', 'notes', 'comment']) if (typeof f.properties[k] === 'string' && f.properties[k].trim()) lines.push(f.properties[k].replace(/<[^>]*>/g, ' ').trim().slice(0, 300))
      const el = document.createElement('div')
      const name = placeName(f.properties)
      const t = document.createElement('strong'); t.textContent = name; el.appendChild(t)
      for (const l of lines) { const d = document.createElement('div'); d.className = 'small'; d.textContent = String(l); el.appendChild(d) }
      const g = f.geometry?.type === 'Point' ? f.geometry.coordinates : null
      const at = g ? { lat: g[1], lon: g[0] } : { lat: e.lngLat.lat, lon: e.lngLat.lng }
      addPlaceActions(el, at, name, f.properties, Object.values(slots.menus), say)
      new maplibregl.Popup({ offset: 8, maxWidth: '280px' }).setLngLat(e.lngLat).setDOMContent(el).addTo(map)
    })
    map.on('mouseenter', layer, () => { if (map) map.getCanvas().style.cursor = 'pointer' })
    map.on('mouseleave', layer, () => { if (map) map.getCanvas().style.cursor = '' })
  }
  function liveSoon() {
    if (liveTimer) clearTimeout(liveTimer)
    liveTimer = setTimeout(async () => {
      if (!map) return
      const b = map.getBounds()
      for (const l of overs.filter((x) => x.type === 'live' && prefs.overlays.includes(x.id))) {
        const data = await api(`/api/layers/${encodeURIComponent(l.id)}/shapes?w=${b.getWest().toFixed(3)}&s=${b.getSouth().toFixed(3)}&e=${b.getEast().toFixed(3)}&n=${b.getNorth().toFixed(3)}`).catch(() => null)
        const src = map?.getSource('lyr-' + l.id) as maplibregl.GeoJSONSource | undefined
        if (data && src) src.setData(data)
      }
    }, 900)
  }
  // what a plugin's map panel may ask of the map (lib/pluginsdk.svelte.ts)
  mapAccess.center = () => (map ? { lat: map.getCenter().lat, lon: map.getCenter().lng } : null)
  mapAccess.bounds = () => { if (!map) return null; const b = map.getBounds(); return { w: b.getWest(), s: b.getSouth(), e: b.getEast(), n: b.getNorth() } }
  mapAccess.zoom = () => (map ? map.getZoom() : null)
  function plugPanel(node: HTMLElement, p: any) {
    let done: any = null
    try { done = p.mount(node, mapAccess) } catch (e) { console.warn('plugin panel', p.plugin, e) }
    return { destroy() { try { if (typeof done === 'function') done() } catch { /* the plugin tidies up as it can */ } } }
  }
  // overlays offered by plugins are listed under the plugin's name
  const groups = $derived([...new Set(overs.filter((l) => l.group).map((l) => l.group as string))])
  // the Layers panel: which folds are open (kept while the page is open), the look's detail page, counts shown
  let openSet = $state(new Set<string>(['nodes'])), adjusting = $state(false)
  const flipOpen = (id: string) => { const n = new Set(openSet); if (n.has(id)) n.delete(id); else n.add(id); openSet = n }
  const shownOf = (xs: boolean[]) => t('{n} of {all}', { n: xs.filter(Boolean).length, all: xs.length })
  const setMany = (ls: any[], on: boolean) => { const ids = ls.map((l) => l.id); prefs.overlays = on ? [...new Set([...prefs.overlays, ...ids])] : prefs.overlays.filter((x) => !ids.includes(x)) }
  // Places as a tree: its layers in a few kinds (by the layer's own id); one not listed is under Other
  const PLACES = 'Places'
  const PLACE_KINDS: [string, string, string[]][] = [
    ['health', 'Emergency and health', ['numbers', 'emergency', 'hospitals', 'clinics', 'pharmacies', 'equipment', 'shelters', 'hydrants']],
    ['supplies', 'Supplies and services', ['water', 'fuel', 'groceries', 'charging', 'power']],
    ['community', 'Community and government', ['schools', 'community', 'government']],
    ['land', 'Land, water and terrain', ['features', 'outdoors', 'lands', 'dams', 'gauges', 'outlines']],
  ]
  const placeLayers = $derived(overs.filter((l) => l.group === PLACES))
  const placeTree = $derived.by(() => {
    const tail = (l: any) => String(l.id).split('.').pop() || ''
    const out = PLACE_KINDS.map(([id, name, ids]) => ({ id, name, layers: placeLayers.filter((l) => ids.includes(tail(l))) })).filter((k) => k.layers.length)
    const rest = placeLayers.filter((l) => !PLACE_KINDS.some(([, , ids]) => ids.includes(tail(l))))
    return rest.length ? [...out, { id: 'other', name: 'Other', layers: rest }] : out
  })

  // a jump from elsewhere ("show on the map")
  $effect(() => {
    const f = app.focus
    if (!ready || !f || !map) return
    const n = findNode(f.radio, f.node)
    if (n && place(n)) show(n)
  })

  function show(n: any) {
    const at = place(n)
    if (!map || !at) return
    map.flyTo({ center: at, zoom: Math.max(map.getZoom(), 12) })
    markers.get(n.radio_id + '|' + n.node_id)?.togglePopup()
    peek = trackKey(n.radio_id, n.node_id)
  }

  onMount(() => {
    // back on the map after another pane: where it was left, not the home view again
    const was = app.mapView?.center ? app.mapView : null
    if (was) fitted = true
    map = new maplibregl.Map({ container: el, style: style(), center: (was?.center as [number, number]) || [0, 20], zoom: was ? was.zoom : 1.5, bearing: was?.bearing || 0, pitch: was?.pitch || 0, attributionControl: { compact: true } })
    map.addControl(new maplibregl.NavigationControl(), 'top-right')
    scaleBar = new maplibregl.ScaleControl({ unit: prefs.units })
    map.addControl(scaleBar)
    map.on('load', () => { draw(); drawServer(); drawTak(); drawWaypoints(); drawSites(); drawIncidents(); trailsSoon(0); areasSoon(0); ready = true })
    // an emoji is drawn into an image the first time a layer asks for it: map text cannot show emoji without a glyph
    // server on the internet, while the browser's own emoji font is always here
    map.on('styleimagemissing', (e: any) => {
      const name = String(e?.id || '')
      if (!name.startsWith('emoji:') || !map || map.hasImage(name)) return
      const px = 2, size = 18 * px, c = document.createElement('canvas')
      c.width = c.height = size
      const g = c.getContext('2d')
      if (!g) return
      g.font = `${Math.round(size * 0.8)}px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif`
      g.textAlign = 'center'; g.textBaseline = 'middle'
      g.shadowColor = 'rgba(0, 0, 0, 0.5)'; g.shadowBlur = 1.5 * px
      g.fillText(name.slice(6), size / 2, size / 2 + px)
      map.addImage(name, g.getImageData(0, 0, size, size), { pixelRatio: px })
    })
    // the map's credits (the ⓘ button) start closed: MapLibre opens the box when the first credit arrives (once a map
    // layer is drawn) and closes it only on the first drag, so it is closed here the moment it first opens
    const attrib = el.querySelector('.maplibregl-ctrl-attrib')
    if (attrib) {
      const once = new MutationObserver(() => { if (attrib.classList.contains('maplibregl-compact-show')) { attrib.classList.remove('maplibregl-compact-show'); once.disconnect() } })
      once.observe(attrib, { attributes: true, attributeFilter: ['class'] })
    }
    const seen = () => { if (map) { const b = map.getBounds(), c = map.getCenter(); app.mapView = { bounds: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], zoom: map.getZoom(), center: [c.lng, c.lat], bearing: map.getBearing(), pitch: map.getPitch() } } }
    map.on('moveend', () => { seen(); liveSoon(); if (plugHeat?.follow) heatSoon() }); map.on('load', seen)
    map.on('rotate', () => el?.style.setProperty('--map-bearing', (map?.getBearing() || 0) + 'deg'))     // for the arrows of moving nodes
    // what lies on top of what changes with the view: a pile opens or closes as soon as zooming makes it so, and is
    // placed exactly once the view settles
    map.on('zoom', fanWhileZooming)
    map.on('zoomend', fan); map.on('rotateend', fan); map.on('pitchend', fan); map.on('resize', fan)
    map.on('dragstart', () => { prefs.follow = '' })           // moving the map by hand ends following
    map.on('click', (e) => { if (drawing) { drawing.pts = drawing.shape === 'Point' ? [[e.lngLat.lng, e.lngLat.lat]] : [...drawing.pts, [e.lngLat.lng, e.lngLat.lat]] } })
    map.on('dblclick', (e) => { if (drawing && drawing.shape !== 'Point') { e.preventDefault(); drawing.pts = drawing.pts.slice(0, -1); finishDrawing() } })
    map.on('click', async (e) => {              // "Set on the map": the next click plants the home base flag, or a node
      const what = app.placing
      if (!what) return
      app.placing = false
      if (what === true) {
        const v = await attempt(() => api('/api/location', 'PUT', { lat: e.lngLat.lat, lon: e.lngLat.lng, name: 'Set on the map' }))
        if (v) { app.location = v; say('Home base set here.') }
        return
      }
      const saved = await attempt(() => api(`/api/radios/${what.radio}/nodes/${encodeURIComponent(what.node)}`, 'PATCH', { pin: { lat: +e.lngLat.lat.toFixed(6), lon: +e.lngLat.lng.toFixed(6) } }))
      if (saved) say(`${what.name}: location set here. "Use reported location" in its popup undoes it.`)
    })
    map.on('contextmenu', (e) => { e.preventDefault(); ctx = { x: e.point.x, y: e.point.y, lat: e.lngLat.lat, lon: e.lngLat.lng } })
    map.on('click', (e) => { ctx = null; if (!(e.originalEvent.target as HTMLElement)?.closest?.('.maplibregl-marker, .maplibregl-popup')) closePopups() }); map.on('movestart', () => { ctx = null })
  })
  onDestroy(() => { for (const x of [trailTimer, areaTimer, liveTimer, heatTimer]) if (x) clearTimeout(x); trailTimer = areaTimer = liveTimer = heatTimer = null; map?.remove(); map = undefined })       // work that was waiting for data sees there is no map any more and stops
  $effect(() => { void placed; void app.radios.length; void prefs.mapShow.nodes; draw() })
  $effect(() => { void JSON.stringify(prefs.mapShow); drawServer(); drawTak(); drawWaypoints(); drawSites(); drawIncidents() })
  $effect(() => { void JSON.stringify(app.pins); drawSites() })
  $effect(() => { void app.location?.fix; void app.prefs?.home_icon; void app.prefs?.home_picture; drawServer() })
  $effect(() => { void app.tak?.units; drawTak() })
  $effect(() => { void app.incidents; void JSON.stringify(hidden); drawIncidents() })
  $effect(() => { void app.waypoints; void JSON.stringify(hidden); drawWaypoints() })
</script>

<div class="wrap">
  <div class="mapbox">
    <div class="map" bind:this={el}></div>
    {#if Object.keys(slots.controls).length}
      <div class="plugctl">{#each Object.values(slots.controls) as c (c.plugin + c.id)}<div class="card small"><strong>{c.title}</strong>{#each c.rows as [a, b]}<div class="row"><span class="grow">{a}</span><span>{b}</span></div>{/each}</div>{/each}</div>
    {/if}
    {#if ctx}
      {@const pin = pinOf(ctx.pin)}
      <div class="ctxmenu small" role="menu" style="left:{Math.min(ctx.x, (el?.clientWidth || 600) - 230)}px;top:{Math.min(ctx.y, (el?.clientHeight || 500) - 300)}px">
        <div class="soft">{pin ? pin.name : coords(ctx.lat, ctx.lon)}</div>
        {#if pin}
          <button role="menuitem" onclick={() => { renamePin(pin.id); ctx = null }}>Rename pin</button>
          <div class="row sw">{#each ['#d0245a', '#1f6fd0', '#16a34a', '#d97706', '#7c3aed', '#111827'] as c}<button class="dotbtn" style="background:{c}" aria-label={'Color ' + c} onclick={() => { recolorPin(pin.id, c); ctx = null }}></button>{/each}</div>
          {#if canDraw}<button role="menuitem" onclick={() => { sharePin(pin.id); ctx = null }}>Share with everyone</button>{/if}
          <button role="menuitem" class="danger" onclick={() => { removePin(pin.id); ctx = null }}>Remove pin</button>
        {:else}
          <button role="menuitem" onclick={() => { addPin(ctx!.lat, ctx!.lon); ctx = null }}>Drop a pin here</button>
          {#if canDraw}<button role="menuitem" onclick={() => { const at = ctx!; ctx = null; siteHere(at.lat, at.lon) }}>Pin a site here for everyone</button>{/if}
        {/if}
        <button role="menuitem" onclick={() => { copyCoords(ctx!.lat, ctx!.lon); ctx = null }}>Copy coordinates</button>
        {#each Object.values(slots.menus) as m (m.plugin + m.id)}<button role="menuitem" onclick={() => { const at = { lat: ctx!.lat, lon: ctx!.lon, name: pin?.name || '' }; ctx = null; try { m.run(at) } catch (e) { console.warn('plugin menu', m.plugin, e) } }}>{m.label}</button>{/each}
        {#if app.me.role !== 'viewer' && wpRadios.length}<button role="menuitem" onclick={() => { wpAt = { lat: ctx!.lat, lon: ctx!.lon }; wpName = pin?.name || ''; ctx = null }}>Share as a waypoint…</button>{/if}
        {#if canDraw}<button role="menuitem" onclick={() => { drawing = { shape: 'Polygon', kind: 'hazard', name: '', pts: [[ctx!.lon, ctx!.lat]] }; ctx = null }}>Start a boundary here</button>{/if}
        {#if app.me.role === 'admin'}<button role="menuitem" onclick={() => { homeHere(ctx!.lat, ctx!.lon); ctx = null }}>Set the home base here</button>{/if}
        {#if prefs.pins.length > 1 && !pin}<button role="menuitem" class="danger" onclick={() => { if (confirm(`Remove all ${prefs.pins.length} pins from this device?`)) prefs.pins = []; ctx = null }}>Remove all pins</button>{/if}
      </div>
    {/if}
    {#if app.placing === true}<div class="placing">🚩 <span>Click the map where the home base is.</span> <button onclick={() => (app.placing = false)}>Cancel</button></div>
    {:else if app.placing}<div class="placing">📍 <span>{t('Click the map where {name} really is.', { name: app.placing.name })}</span> <button onclick={() => (app.placing = false)}>Cancel</button></div>
    {:else if travelMap.points.length}<div class="placing"><span>{travelMap.title ? `Packet travel of a message from ${travelMap.title}` : 'Packet travel'}</span> <button onclick={clearTravel}>Close</button></div>{/if}
    <div class="mapctl">
      <button class="ctl" onclick={() => homeView()} title="Back to the default view" aria-label="Default view">🏠</button>
      {#if canDraw}<button class="ctl" class:on={!!drawing} onclick={() => (drawing = drawing ? null : { shape: 'Polygon', kind: 'flood', name: '', pts: [] })} aria-label="Draw a boundary or mark" title="Draw a boundary, a line or a mark for everyone to see">✏️ Draw</button>{/if}
      <button class="ctl" class:on={layersOpen} onclick={() => (layersOpen = !layersOpen)} aria-expanded={layersOpen} aria-label="Map layers">🗺️ Layers</button>
      <div class="ctl daynight" role="group" aria-label={t('Day or night')}>
        <button class:on={!atNight} aria-pressed={!atNight} onclick={() => toSide(false)} title={t('Day: {base}, {colors}', { base: bases.find((l) => l.id === (prefs.mapDayBase || base?.id))?.name || '', colors: t(modeOf(prefs.mapDay).name) })}>☀️ {t('Day')}</button>
        <button class:on={atNight} aria-pressed={atNight} onclick={() => toSide(true)} title={t('Night: {base}, {colors}', { base: bases.find((l) => l.id === (prefs.mapNightBase || base?.id))?.name || '', colors: t(modeOf(prefs.mapNight).name) })}>🌙 {t('Night')}</button>
      </div>
      <button class="ctl" class:on={carOpen} onclick={() => (carOpen = !carOpen)} aria-expanded={carOpen} aria-label="Back to the car" title="Mark the car or the tent, and find the way back">🚗{car.mark && car.here ? ' ' + inUnits(metresTo(car.here, car.mark)) : ''}</button>
      {#if carOpen || car.mark}<BackToCar {map} open={carOpen} onclose={() => (carOpen = false)} />{/if}
      <button class="ctl" class:on={friendsOpen} onclick={() => (friendsOpen = !friendsOpen)} aria-expanded={friendsOpen} aria-label="Where are my friends" title="Your friends on the map, and the way to each">👥</button>
      {#if friendsOpen}<Friends {map} open={friendsOpen} onclose={() => (friendsOpen = false)} />{/if}
      {#if drawing}
        <div class="layers small" role="dialog" aria-label="Draw on the map">
          <div class="head">Draw on the map</div>
          <div class="row"><select bind:value={drawing.shape} onchange={() => (drawing!.pts = [])} aria-label="Shape"><option value="Polygon">Area (boundary)</option><option value="LineString">Line</option><option value="Point">Point</option></select>
            <select bind:value={drawing.kind} aria-label="Marks">{#each Object.entries(app.drawings.kinds || {}) as [k, v]}<option value={k}>{(v as any).name}</option>{/each}</select></div>
          <input bind:value={drawing.name} placeholder="Name (for example: River flood, east side)" maxlength="60" aria-label="Name" style="margin-top:0.4em" />
          <div class="soft" style="margin:0.4em 0">{drawing.shape === 'Point' ? 'Click the map to place the point.' : `Click the map to add points (${drawing.pts.length} so far). Double-click or choose Save to finish.`}</div>
          <div class="row"><button class="primary" onclick={finishDrawing}>Save</button><button onclick={() => (drawing!.pts = drawing!.pts.slice(0, -1))} disabled={!drawing.pts.length}>Undo point</button><button onclick={() => (drawing = null)}>Cancel</button></div>
          <div class="soft" style="margin-top:0.4em">Saved drawings are shown to everyone. Click one on the map to rename or delete it.</div>
        </div>
      {/if}
      {#if layersOpen}
        <div class="layers small" role="dialog" aria-label="Map layers">
          <button class="mini lclose" onclick={() => { layersOpen = false; adjusting = false }} aria-label={t('Close')} title={t('Close')}>×</button>
          {#if adjusting}
            <!-- the look of the side shown, in detail: what applies to this base map, for this side only -->
            <div class="lhead"><button class="mini back" onclick={() => (adjusting = false)}>‹ {t('Map')}</button></div>
            <h3 class="ltitle">{atNight ? t('Adjust the night look') : t('Adjust the day look')}</h3>
            <p class="soft lnote">{base?.name || ''} · {t(modeOf(look2).name)}. {t('Kept on this device, for this side only.')}</p>
            {#if vpal}
              <div class="head">{t('Map features')}</div>
              {#each [['Water', 'waterColor', 'waterStrength', vpal.water], ['Roads', 'roadColor', 'roadStrength', vpal.roadMajor], ['Place names', 'nameColor', 'nameStrength', vpal.text]] as [name, ck, sk, now] (ck)}
                <div class="feat"><span>{t(name)}</span>
                  <input type="color" value={now} onchange={(e) => setModeChange(look2, ck as any, e.currentTarget.value)} aria-label={t(name) + ' ' + t('color')} />
                  <label class="strength"><input type="range" min="0.3" max="2.5" step="0.1" value={vset(sk) ?? 1} onchange={(e) => setModeChange(look2, sk as any, +e.currentTarget.value)} aria-label={t(name) + ' ' + t('strength')} /><span class="ends"><span>{t('Softer')}</span><span>{t('Stronger')}</span></span></label></div>
              {/each}
            {/if}
            {#if base && base.type !== 'style'}
              <div class="head">{t('Picture map')}</div>
              <label class="row pick"><span class="grow">{t('Brightness')}</span> <input type="range" min="0.2" max="1.2" step="0.05" value={lookShown.brightness} oninput={(e) => setModeChange(look2, 'brightness', +e.currentTarget.value)} aria-label={t('Base map brightness')} style="width:9em" /></label>
              <label class="row pick"><span class="grow">{t('Contrast')}</span> <input type="range" min="-0.5" max="0.6" step="0.05" value={lookShown.contrast} oninput={(e) => setModeChange(look2, 'contrast', +e.currentTarget.value)} aria-label={t('Base map contrast')} style="width:9em" /></label>
            {:else if base}
              <p class="soft lnote">{t('Brightness and contrast are for picture base maps (topo, satellite). This base map is drawn from data, so the colors above are used instead.')}</p>
            {/if}
            <div class="row lfoot"><button class="mini" onclick={() => resetMapLook(look2)} disabled={!lookShown.changed}>{atNight ? t('Reset night look') : t('Reset day look')}</button><span class="grow"></span><button class="primary" onclick={() => (adjusting = false)}>{t('Done')}</button></div>
          {:else}
            <!-- the look of the side shown: its base map and its colors -->
            <div class="head">{atNight ? t('Night look') : t('Day look')}</div>
            <div class="lookgrid">
              <label for="mf-base">{t('Base map')}</label>
              <select id="mf-base" value={base?.id || ''} onchange={(e) => setBase(e.currentTarget.value)}>{#each bases as l (l.id)}<option value={l.id}>{l.name}</option>{:else}<option value="">{t('None configured')}</option>{/each}</select>
              <label for="mf-colors">{t('Colors')}</label>
              <select id="mf-colors" value={look2} onchange={(e) => setColors(e.currentTarget.value)}>{#each MAP_MODES as m (m.id)}<option value={m.id}>{t(m.name)}</option>{/each}</select>
            </div>
            <p class="soft lnote">{t(modeOf(look2).about)}</p>
            <button class="mini link" onclick={() => (adjusting = true)}>{atNight ? t('Adjust the night look…') : t('Adjust the day look…')}</button>
            <label class="row pick"><input type="checkbox" checked={prefs.mapFollow} onchange={(e) => (prefs.mapFollow = e.currentTarget.checked)} style="width:auto" /> <span>{t("Switch day and night with this device's light and dark setting")}</span></label>

            <div class="head">{t('On the map')}</div>
            {#snippet fold(id: string, name: string, count: string)}
              <button class="fold" onclick={() => flipOpen(id)} aria-expanded={openSet.has(id)}><span class="grow">{name}</span><span class="soft">{count}</span><span aria-hidden="true" class="arrow">{openSet.has(id) ? '▾' : '▸'}</span></button>
            {/snippet}
            {#snippet contourLook()}
              <div class="clook">
                <div class="soft cnote">{atNight ? t('Contour lines in the night look') : t('Contour lines in the day look')}</div>
                <div class="feat"><span>{t('Lines')}</span>
                  <input type="color" value={lookShown.contourColor} oninput={(e) => setModeChange(look2, 'contourColor', e.currentTarget.value)} aria-label={t('Contour line color')} />
                  <label class="strength"><input type="range" min="0.3" max="2.5" step="0.1" value={lookShown.contourStrength} oninput={(e) => setModeChange(look2, 'contourStrength', +e.currentTarget.value)} aria-label={t('Contour line strength')} /><span class="ends"><span>{t('Softer')}</span><span>{t('Stronger')}</span></span></label></div>
                <div class="feat"><span>{t('Heights')}</span>
                  <input type="color" value={vset('heightColor') || lookShown.contourColor} oninput={(e) => setModeChange(look2, 'heightColor', e.currentTarget.value)} aria-label={t('Height text color')} />
                  <div class="seg" role="group" aria-label={t('Behind the heights')}>{#each [['none', 'None'], ['outline', 'Outline'], ['box', 'Box']] as [id, name] (id)}<button class:on={(vset('heightBack') || 'outline') === id} aria-pressed={(vset('heightBack') || 'outline') === id} onclick={() => setModeChange(look2, 'heightBack', id === 'outline' ? undefined : id)}>{t(name)}</button>{/each}</div></div>
                {#if prefs.mapLooks[look2]?.contourColor || prefs.mapLooks[look2]?.contourStrength !== undefined || vset('heightColor') || vset('heightBack')}<button class="mini link" onclick={() => { for (const k of ['contourColor', 'contourStrength', 'heightColor', 'heightBack'] as const) setModeChange(look2, k, undefined) }}>{t('Calculated contour colors')}</button>{/if}
              </div>
            {/snippet}
            {#snippet layerRow(l: any)}
              <div class="pair"><label class="row pick"><input type="checkbox" checked={prefs.overlays.includes(l.id)} onchange={(e) => flipOverlay(l.id, e.currentTarget.checked)} /> {l.name}{l.refresh_s && l.type !== 'live' ? ' (' + t('live') + ')' : ''}</label>{#if isContours(l)}<label class="pick sub" title={t('Heights on the contour lines')}><input type="checkbox" disabled={!prefs.overlays.includes(l.id)} checked={(prefs.contourHeights || []).includes(l.id)} onchange={(e) => flipHeights(l.id, e.currentTarget.checked)} /> {t('heights')}</label>{/if}</div>
            {/snippet}

            {@render fold('nodes', t('Nodes and tracks'), shownOf([prefs.mapShow.nodes, prefs.mapShow.areas, prefs.trails !== 'off', prefs.mapShow.home]))}
            {#if openSet.has('nodes')}<div class="foldbody">
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.nodes} /> {t('Node markers')}</label>
              <label class="row pick" title={t('A node that shares a rounded position could be anywhere in its box. The node you click always shows its box.')}><input type="checkbox" bind:checked={prefs.mapShow.areas} /> {t('Areas of approximate positions')}</label>
              <label class="row pick"><input type="checkbox" checked={prefs.trails !== 'off'} onchange={(e) => (prefs.trails = e.currentTarget.checked ? 'tracked' : 'off')} /> {t('Movement paths')}</label>
              {#if prefs.trails !== 'off'}<div class="row sub2"><select bind:value={prefs.trails} class="sub" aria-label={t('Show paths for')}><option value="tracked">{t('tracked nodes')}</option><option value="all">{t('every node')}</option></select>
                <select bind:value={prefs.trailHours} class="sub" aria-label={t('Path length')}><option value={1}>1 h</option><option value={4}>4 h</option><option value={6}>6 h</option><option value={24}>24 h</option><option value={72}>3 d</option><option value={168}>7 d</option><option value={720}>30 d</option></select></div>{/if}
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.home} /> {t('Home base')}</label>
            </div>{/if}

            {@render fold('marks', t('Pins, incidents and drawings'), shownOf([prefs.mapShow.waypoints, prefs.mapShow.incidents, prefs.mapShow.tak, prefs.mapShow.drawings]))}
            {#if openSet.has('marks')}<div class="foldbody">
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.waypoints} /> {t('Waypoints and pins')}</label>
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.incidents} /> {t('Emergency incidents')}</label>
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.tak} /> {t('TAK units and drawings')}</label>
              <label class="row pick"><input type="checkbox" bind:checked={prefs.mapShow.drawings} /> {t('Drawn boundaries and marks')} ({app.drawings.features?.length || 0})</label>
            </div>{/if}

            <!-- Places: a tree, its layers in a few kinds, each kind ticked whole or opened -->
            {#if placeLayers.length}
              {@render fold('places', t('Places'), shownOf(placeLayers.map((l) => prefs.overlays.includes(l.id))))}
              {#if openSet.has('places')}<div class="foldbody tree">
                {#each placeTree as k (k.id)}
                  {@const on = k.layers.filter((l) => prefs.overlays.includes(l.id)).length}
                  <div class="treerow">
                    <button class="twist" onclick={() => flipOpen('pl:' + k.id)} aria-expanded={openSet.has('pl:' + k.id)} aria-label={(openSet.has('pl:' + k.id) ? t('Close') : t('Open')) + ' ' + t(k.name)}>{openSet.has('pl:' + k.id) ? '▾' : '▸'}</button>
                    <label class="row pick grow"><input type="checkbox" checked={on === k.layers.length} indeterminate={on > 0 && on < k.layers.length} onchange={(e) => setMany(k.layers, e.currentTarget.checked)} /> {t(k.name)}</label>
                    <span class="soft">{on} / {k.layers.length}</span>
                  </div>
                  {#if openSet.has('pl:' + k.id)}<div class="treekids">{#each k.layers as l (l.id)}{@render layerRow(l)}{/each}</div>{/if}
                {/each}
              </div>{/if}
            {/if}

            {#each groups.filter((g) => g !== PLACES) as g (g)}
              {@render fold('g:' + g, t(g), shownOf(overs.filter((l) => l.group === g).map((l) => prefs.overlays.includes(l.id))))}
              {#if openSet.has('g:' + g)}<div class="foldbody">{#each overs.filter((l) => l.group === g) as l (l.id)}{@render layerRow(l)}{/each}{#if overs.some((l) => l.group === g && isContours(l))}{@render contourLook()}{/if}</div>{/if}
            {/each}

            {#if overs.some((l) => !l.group)}
              {@render fold('other', t('Your map layers'), shownOf(overs.filter((l) => !l.group).map((l) => prefs.overlays.includes(l.id))))}
              {#if openSet.has('other')}<div class="foldbody">{#each overs.filter((l) => !l.group) as l (l.id)}{@render layerRow(l)}{/each}{#if overs.some((l) => !l.group && isContours(l))}{@render contourLook()}{/if}</div>{/if}
            {/if}

            {@render fold('heat', t('Network coverage'), prefs.heat === 'off' ? t('None') : prefs.heat === 'nodes' ? t('Node density') : (slots.heats[prefs.heat.slice(2)]?.label || ''))}
            {#if openSet.has('heat')}<div class="foldbody">
              <label class="row pick"><input type="radio" name="heat" checked={prefs.heat === 'off'} onchange={() => (prefs.heat = 'off')} /> {t('None')}</label>
              {#each Object.entries(slots.heats) as [k, h] (k)}<label class="row pick"><input type="radio" name="heat" checked={prefs.heat === 'p:' + k} onchange={() => (prefs.heat = 'p:' + k)} /> {h.label}</label>{/each}
              <label class="row pick"><input type="radio" name="heat" checked={prefs.heat === 'nodes'} onchange={() => (prefs.heat = 'nodes')} /> {t('Node density')}</label>
              {#if plugHeat && (heatNote || heatLegend.length || plugHeat.about)}
                <div class="soft">{heatNote}{#each heatButtons as x}<button class="mini" onclick={() => { try { plugHeat?.press?.(x.id) } catch {} }}>{x.label}</button>{/each}</div>
                {#if heatLegend.length}<div class="legend">{#each heatLegend as l}<span style="background:{l.color}"></span>{l.label}{/each}</div>{/if}
                {#if plugHeat.follow}<button class="mini" style="color:var(--accent);padding-left:0" onclick={() => drawHeat(true)}>{t('Recalculate now')}</button>{/if}
                {#if plugHeat.about}<div class="soft">{plugHeat.about}</div>{/if}
              {/if}
            </div>{/if}

            <div class="lfoot2">
              {#if app.me.role === 'admin'}
                <select value="" onchange={(e) => { const k = e.currentTarget.value; e.currentTarget.value = ''; if (k) addFromCatalog(k) }} aria-label={t('Add a layer')} onfocus={loadCatalog}>
                  <option value="">{adding ? t('Adding…') : t('Add a layer: lidar terrain, borders, maps…')}</option>
                  {#each catalog.filter((c) => !app.layers.some((l) => l.key === c.key)) as c}<option value={c.key}>{c.name}</option>{/each}
                </select>
              {/if}
              <button class="mini link" onclick={() => (app.tab = 'layers')}>{t('Map sources, offline maps and place icons')}</button>
            </div>
          {/if}
        </div>
      {/if}
    </div>
  </div>
  <aside class:nolist={!paneOpt('map', 'list')}>
    <div class="row filters">
      <select bind:value={hours} aria-label="Nodes heard within">
        <option value={0}>All nodes</option><option value={1}>Last hour</option><option value={12}>Last 12 hours</option>
        <option value={24}>Last 24 hours</option><option value={48}>Last 48 hours</option><option value={168}>Last 7 days</option><option value={720}>Last 30 days</option>
      </select>
    </div>
    {#if hasAircraft}
      <div class="filters"><label class="small soft" for="airfor">Aircraft heard within</label>
        <select id="airfor" bind:value={prefs.aircraftMinutes}>
          <option value={10}>Last 10 minutes</option><option value={30}>Last 30 minutes</option><option value={60}>Last hour</option>
          <option value={360}>Last 6 hours</option><option value={1440}>Last 24 hours</option><option value={0}>All aircraft</option>
        </select></div>
    {/if}
    {#if allTags.length}
      <div class="filters"><select bind:value={tagFilter} aria-label="Tag shown on the map"><option value="">All tags</option>{#if groupChoices.length}<optgroup label="Groups">{#each groupChoices as [v, name] (v)}<option value={v}>{name}</option>{/each}</optgroup>{/if}{#if tagChoices.length}<optgroup label="Tags">{#each tagChoices as t (t)}<option value={'tag:' + t}>{t}</option>{/each}</optgroup>{/if}</select></div>
    {/if}
    <div class="filters">
      <select bind:value={chan} aria-label="Channel shown on the map">
        <option value="">All channels</option>{#each app.radios.filter((r) => r.channels.length) as r (r.id)}<optgroup label={r.label}>{#each r.channels as c (c.index)}<option value={r.id + '|' + c.index}>{c.private ? '🔒' : '🌐'} {c.name || c.title || 'Channel ' + c.index} · {r.label}</option>{/each}</optgroup>{/each}
      </select>
      {#if chan && chanPrivate}<div class="small soft">Shows only nodes heard on this channel, at the positions they reported on it.</div>{/if}
    </div>
    {#each Object.entries(slots.panels) as [k, p] (k + p.n)}<div class="filters small" use:plugPanel={p}></div>{/each}
    {#if chan && prefs.trails !== 'off'}<div class="filters small soft">Trails are not shown when a single channel is selected.</div>{/if}
    <div class="radios small">
      {#each app.radios as r}
        <label class="row"><input type="checkbox" checked={!hidden[r.id]} onchange={(e) => showRadio(r.id, e.currentTarget.checked)} style="width:auto" />
          <span class="dot" style="background:{radioColor(r.id)}"></span>{r.label}</label>
        {#if r.status?.state !== 'connected'}
          <label class="row offline soft" title="While this radio is not connected its nodes are not drawn. Tick to keep showing the nodes it last heard."><input type="checkbox" checked={prefs.keepOffline.includes(r.id)} onchange={(e) => (prefs.keepOffline = e.currentTarget.checked ? [...prefs.keepOffline.filter((x) => x !== r.id), r.id] : prefs.keepOffline.filter((x) => x !== r.id))} style="width:auto" /> Not connected: keep its nodes on the map</label>
        {/if}
      {/each}
    </div>
    <div class="small soft count"><span>{shown.length === 1 ? `1 node, ${placed.length} with a position` : `${shown.length} nodes, ${placed.length} with a position`}</span>{#if app.tak?.units?.length} · <span>{app.tak.units.length === 1 ? '1 TAK user' : `${app.tak.units.length} TAK users`}</span>{/if}{#if !base} · <span>no map tiles are configured, so only nodes are shown</span>{/if}</div>
    {#if wpAt}
      <form class="filters small wp" onsubmit={addWaypoint}>
        <strong>{`New waypoint at ${wpAt.lat.toFixed(5)}, ${wpAt.lon.toFixed(5)}`}</strong>
        <input bind:value={wpName} placeholder="Name" required maxlength="29" aria-label="Waypoint name" />
        <div class="row"><select bind:value={wpRadio} aria-label="Radio to send it on">{#each wpRadios as r}<option value={r.id}>{r.label}</option>{/each}</select>
          <select bind:value={wpHours} style="width:auto" aria-label="Expires after"><option value={2}>2 h</option><option value={24}>1 day</option><option value={168}>1 week</option><option value={8760}>1 year</option></select></div>
        <div class="row"><button class="primary">Send to channel</button><button type="button" onclick={() => (wpAt = null)}>Cancel</button></div>
        <div class="soft">{chan && chanRadio === (wpRadio || wpRadios[0]?.id) && chanChoices.find((c) => c.key === chan) ? t('It is sent to everyone on {channel}.', { channel: chanChoices.find((c) => c.key === chan)!.label }) : 'It is sent to everyone on the first channel of that radio.'}</div>
      </form>
    {:else if app.me.role !== 'viewer' && wpRadios.length}<div class="filters small soft">Right-click (or long-press) the map to share a waypoint.</div>{/if}
    {#if shown.length > 1}<div class="row listhead small"><span class="grow"></span><SortPick s={nodeSort} /></div>{/if}
    <div class="nodes">
      {#each shown.slice(0, rows) as n (n.radio_id + '|' + n.node_id)}
        {@const key = trackKey(n.radio_id, n.node_id)}
        {@const tracked = prefs.tracked.includes(key)}
        <div class="noderow" class:tracked>
          <button class="node grow" onclick={() => (place(n) ? show(n) : (app.nodeBox = { radio: n.radio_id, node: n.node_id }))}>
            <span class="row"><span class="dot" style="background:{nodeColor(n)}"></span><strong class="grow ellipsis">{n.icon ? n.icon + ' ' : ''}<NodeLink radio={n.radio_id} node={n.node_id} /></strong>{#if isTeam(n)}<span class="tag">{nodeGroups().team.name}</span>{/if}{#if isPersonal(n)}<span class="tag mine">{nodeGroups().personal.name}</span>{/if}{#each tagsOf(n).slice(0, 2) as t}<span class="tag other">{t}</span>{/each}</span>
            <span class="small soft">{ago(n.last_heard)}{#if !place(n)} · <span>no position</span>{/if}{#if noKey(n)} · <span title="Private messages to it wait for its key">no key yet</span>{/if}{#if batteryKnown(n.battery)} · <span>{batteryText(n.battery)}</span>{/if}{#if tracked && trailInfo[key]} · <span>{trailInfo[key].points === 1 ? `trail ${inUnits(trailInfo[key].km * 1000)}, 1 point` : `trail ${inUnits(trailInfo[key].km * 1000)}, ${trailInfo[key].points} points`}</span>{/if}</span>
          </button>
          {#if tracked}
            <button class="mini" class:on={prefs.follow === key} onclick={() => (prefs.follow = prefs.follow === key ? '' : key)} disabled={!place(n)} aria-pressed={prefs.follow === key}
              title={prefs.follow === key ? 'Stop centering the map on this node' : 'Keep the map centered on this node'} aria-label="Follow">🎯</button>
            <button class="mini" onclick={() => saveGpx(key, nodeName(n.radio_id, n.node_id))} disabled={!trailInfo[key]?.points} title="Download trail as a GPX file" aria-label="Download trail as GPX">⬇</button>
          {/if}
          <button class="mini" class:on={tracked} onclick={() => toggleTrack(key)} aria-pressed={tracked} title={tracked ? 'Stop tracking this node' : 'Track this node and show its trail'} aria-label="Track">{tracked ? '★' : '☆'}</button>
        </div>
      {/each}
      {#if shown.length > rows}<button class="more" onclick={() => (rows += 500)}>Show {Math.min(500, shown.length - rows)} more</button>{/if}
    </div>
  </aside>
</div>

<style>
  .wrap { flex: 1; display: flex; min-width: 0; }
  .map { flex: 1; min-width: 0; }
  aside { width: 18em; display: flex; flex-direction: column; border-left: 1px solid var(--line); background: var(--panel); }
  .filters, .radios, .count { padding: 0.5em 0.7em 0; }
  .more { margin: 0.5em 0.7em; }
  .offline { margin-left: 1.4em; font-size: 0.92em; }
  .radios label { margin: 0.2em 0; color: var(--ink); }
  .nodes { flex: 1; overflow-y: auto; margin-top: 0.5em; border-top: 1px solid var(--line); }
  aside.nolist .nodes, aside.nolist .listhead { display: none; } aside.nolist { height: auto; }
  .listhead { padding: 0.5em 0.7em 0; }
  .tag { font-size: 0.7em; border: 1px solid var(--accent); color: var(--accent); border-radius: 999px; padding: 0 0.45em; } .tag.mine { border-color: var(--ok); color: var(--ok); } .tag.other { border-color: var(--soft); color: var(--soft); }
  .noderow { display: flex; align-items: center; border-bottom: 1px solid var(--line); } .noderow.tracked { background: color-mix(in srgb, var(--accent) 8%, transparent); }
  .node { display: flex; flex-direction: column; text-align: left; border: 0; border-radius: 0; background: none; padding: 0.45em 0.3em 0.45em 0.7em; }
  .legend { display: flex; align-items: center; gap: 0.3em; margin: 0.2em 0; } .legend span { width: 1em; height: 0.7em; border-radius: 2px; margin-left: 0.5em; opacity: 0.8; } .legend span:first-child { margin-left: 0; }
  .pick { margin: 0.15em 0; color: var(--ink); } .pick input { width: auto; }
  .pair { display: flex; align-items: center; gap: 0.8em; } .pair .sub { font-size: 0.85em; color: var(--muted, var(--ink)); white-space: nowrap; }
  .mini { border: 0; background: none; padding: 0.3em 0.35em; font-size: 1.05em; } .mini.on { color: var(--accent); }
  :global(:root[data-side="left"]) .wrap { flex-direction: row-reverse; } :global(:root[data-side="left"]) aside { border-left: 0; border-right: 1px solid var(--line); }
  :global(.node-dot) { width: 14px; height: 14px; border-radius: 50%; border: 2px solid #fff; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.5); cursor: pointer; }
  :global(.node-dot.mine) { width: 18px; height: 18px; border-color: #111; }
  /* the way a moving node is going: a small arrow at the marker's edge, on that side */
  :global(.node-dot.moving)::after { content: ''; position: absolute; left: 50%; top: 50%; width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent;
    border-bottom: 9px solid var(--accent); transform: translate(-50%, -50%) rotate(calc(var(--course, 0deg) - var(--map-bearing, 0deg))) translateY(-19px);
    filter: drop-shadow(0 0 1px #fff) drop-shadow(0 0 1px #000); pointer-events: none; }
  /* an aircraft points its nose along its course; the ✈️ symbol points up and to the right (45°), hence the turn back */
  :global(.node-dot .craft) { display: inline-block; transform: rotate(calc(var(--course, 45deg) - var(--map-bearing, 0deg) - 45deg)); transition: transform 0.4s; }
  :global(.node-dot.plane.moving)::after { display: none; }
  /* nodes fanned out of a pile: their legs and the central point (their shared spot) */
  :global(.fan-hub) { width: 0; height: 0; pointer-events: none; }
  :global(.fan-hub svg) { position: absolute; transform: translate(-50%, -50%); overflow: visible; }
  :global(.fan-hub .leg-edge) { stroke: #fff; stroke-width: 3.5; stroke-opacity: 0.8; stroke-linecap: round; }
  :global(.fan-hub .leg) { stroke: #333; stroke-width: 1.5; stroke-linecap: round; }
  :global(.fan-hub .hub-dot) { fill: #333; stroke: #fff; stroke-width: 1.5; }
  :global(.server-dot) { width: 16px; height: 16px; background: #111; border: 3px solid #fff; box-shadow: 0 0 0 2px #111; transform: rotate(45deg); }
  :global(.tak-dot) { width: 0; height: 0; border-left: 9px solid transparent; border-right: 9px solid transparent; border-bottom: 16px solid #0b61d8; filter: drop-shadow(0 0 1px #fff) drop-shadow(0 0 1px #000); cursor: pointer; }
  :global(.inc-dot) { width: 26px; height: 26px; border-radius: 50%; color: #fff; font: 700 16px/26px system-ui; text-align: center; border: 2px solid #fff; box-shadow: 0 0 0 2px #000; cursor: pointer; background: #5d6b7a; }
  :global(.inc-dot.sev0) { background: #c0392b; } :global(.inc-dot.sev1) { background: #d35400; } :global(.inc-dot.sev2) { background: #b7950b; }
  :global(.wp-dot) { font-size: 22px; line-height: 1; cursor: pointer; filter: drop-shadow(0 0 2px #fff); }
  .wp { display: flex; flex-direction: column; gap: 0.3em; border-top: 1px solid var(--line); padding-top: 0.5em; }
  :global(.pop-name) { font-weight: 600; }
  :global(.pop-chans) { margin-top: 0.3em; } :global(.pop-head) { font-weight: 600; margin-top: 0.2em; }
  :global(.pop-shown) { font-size: 0.85em; padding: 0 0.4em; border-radius: 999px; background: color-mix(in srgb, var(--accent) 18%, transparent); white-space: nowrap; }
  :global(.pop-actions) { display: flex; gap: 0.3em 0.6em; flex-wrap: wrap; align-items: center; margin-top: 0.4em; }
  :global(.pop-actions button) { margin-top: 0 !important; } :global(.pop-link) { white-space: nowrap; } :global(.pop-addr) { margin-top: 0.3em; }
  :global(.pop-row) { display: flex; align-items: center; gap: 3px; flex-wrap: wrap; margin-top: 0.35em; } :global(.pop-lbl) { width: 4.2em; color: var(--soft); font-size: 12px; }
  :global(.maplibregl-popup-content .pop-sw) { width: 20px; height: 20px; padding: 0; margin: 0; border-radius: 50%; font-size: 11px; line-height: 1; }
  :global(.maplibregl-popup-content .pop-ic) { padding: 0 3px; margin: 0; font-size: 15px; border-color: transparent; background: none; }
  :global(.maplibregl-popup-content .pop-sw.on), :global(.maplibregl-popup-content .pop-ic.on) { outline: 2px solid var(--accent); outline-offset: 1px; }
  :global(.maplibregl-popup-content .pop-in) { flex: 1; min-width: 0; padding: 2px 6px; font-size: 12.5px; background: var(--bg); color: var(--ink); border: 1px solid var(--line); border-radius: 5px; } :global(.maplibregl-popup-content .pop-in.short) { flex: none; width: 8em; }
  :global(.maplibregl-popup-content .pop-tag) { padding: 0 7px; margin: 0; font-size: 11.5px; border-radius: 999px; } :global(.maplibregl-popup-content .pop-tag.on) { background: var(--accent); border-color: var(--accent); color: #fff; }
  :global(.pop-chk) { display: inline-flex; align-items: center; gap: 0.2em; margin: 0 0.6em 0 0; color: var(--ink); font-size: 12.5px; } :global(.pop-chk input) { width: auto; }
  :global(.pop-pic) { display: block; width: 96px; height: 96px; object-fit: cover; border-radius: 8px; margin-bottom: 0.3em; }
  :global(.node-dot.pic) { width: 34px; height: 34px; background-size: cover; background-position: center; border-width: 3px; border-style: solid; }
  :global(.node-dot.ico) { width: auto; height: auto; border: 0; box-shadow: none; font-size: 22px; line-height: 1; filter: drop-shadow(0 0 2px #fff) drop-shadow(0 0 1px #000); }
  :global(.node-dot.pic.home) { outline: 2px solid #111; outline-offset: 1px; }
  :global(.node-dot.ico) { border-radius: 0; outline: none; }
  .placing button { color: var(--ink); }
  .placing { position: absolute; top: 10px; left: 50%; transform: translateX(-50%); z-index: 4; background: var(--accent); color: #fff; padding: 0.5em 0.9em; border-radius: 8px; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.4); display: flex; gap: 0.8em; align-items: center; }
  .ctxmenu { position: absolute; z-index: 6; width: 220px; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 0.35em; box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35); display: flex; flex-direction: column; gap: 0.1em; }
  .ctxmenu > button { text-align: left; border-color: transparent; background: none; padding: 0.3em 0.6em; } .ctxmenu > button:hover { background: var(--bg); } .ctxmenu .soft { padding: 0.2em 0.6em; } .ctxmenu .sw { padding: 0.2em 0.6em; gap: 0.3em; }
  .dotbtn { width: 1.3em; height: 1.3em; border-radius: 50%; padding: 0; border: 2px solid #fff; box-shadow: 0 0 0 1px var(--line); }
  .mapbox { flex: 1; min-width: 0; position: relative; display: flex; }
  .mapctl { position: absolute; top: 10px; right: 50px; z-index: 3; display: flex; gap: 6px; align-items: flex-start; flex-wrap: wrap; justify-content: flex-end; max-width: calc(100% - 70px); }
  /* the row grows to the size of an open panel (Layers, drawing): its empty part must not take the map's wheel, drag and touch */
  .mapctl { pointer-events: none; } .mapctl > :global(*) { pointer-events: auto; }
  .ctl.on { border-color: var(--accent); } .layers { width: 21em; order: 3; } .layers .head { font-weight: 600; margin: 0.6em 0 0.2em; color: var(--soft); text-transform: uppercase; font-size: 0.85em; letter-spacing: 0.04em; } .layers .head:first-child { margin-top: 0; }
  .layers select { padding: 0.25em 0.4em; } .layers .sub { width: auto; padding: 0.05em 0.3em; margin-left: 0.3em; }
  .ctl, .layers { background: var(--panel); color: var(--ink); border: 1px solid var(--line); border-radius: 8px; box-shadow: 0 1px 6px rgba(0, 0, 0, 0.3); }
  /* the background is 1% see-through on purpose: Chrome takes a solid scrolling panel to hide the map down to the
     full height of its content (not its own height), skips painting the map there, and leaves a dark block under the
     panel until the map is clicked. A panel that is not quite solid makes Chrome paint the map behind it. */
  .ctl { padding: 0.3em 0.5em; } .layers { padding: 0.6em 0.8em; max-height: 72vh; overflow-y: auto; background: color-mix(in srgb, var(--panel) 99%, transparent); }
  /* a row with its own choices (Movement paths) wraps instead of widening the panel */
  @media (max-width: 700px) { .wrap { flex-direction: column; } aside { width: 100%; height: 40%; border-left: 0; border-top: 1px solid var(--line); } }
  .plugctl { position: absolute; left: 0.6em; bottom: 2.2em; display: flex; flex-direction: column; gap: 0.4em; z-index: 3; max-width: 16em; }
  .plugctl .card { padding: 0.4em 0.6em; }
  /* the Layers panel (Option A): the look of the side shown, folds of what is on the map, Places as a tree */
  .daynight { display: flex; padding: 0; overflow: hidden; } .daynight button { border: 0; border-radius: 0; background: transparent; padding: 0.3em 0.65em; color: var(--ink); }
  .daynight button.on { background: var(--accent); color: #fff; font-weight: 600; }
  .lookgrid { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0.35em 0.6em; align-items: center; } .lookgrid label { color: var(--soft); } .lookgrid select { width: 100%; min-width: 0; }
  .lnote { margin: 0.3em 0; line-height: 1.4; } .ltitle { margin: 0.1em 0 0.2em; font-size: 1.1em; } .lhead { margin-bottom: 0.2em; } .back { padding-left: 0; color: var(--accent); }
  button.link { color: var(--accent); padding: 0.2em 0; text-align: left; font-weight: 600; background: none; border: 0; }
  .fold { display: flex; width: 100%; align-items: center; gap: 0.5em; padding: 0.55em 0.1em; border: 0; border-top: 1px solid var(--line); border-radius: 0; background: none; text-align: left; font-weight: 600; color: var(--ink); min-height: 2.6em; }
  .fold .soft { font-weight: 400; } .fold .arrow { color: var(--soft); width: 1em; text-align: center; }
  .foldbody { padding: 0 0 0.4em 0.2em; }
  .treerow { display: flex; align-items: center; gap: 0.3em; } .twist { width: 1.9em; min-height: 1.9em; padding: 0; border: 0; background: none; color: var(--soft); }
  .treekids { padding-left: 2.2em; border-left: 1px solid var(--line); margin-left: 0.9em; }
  .sub2 { padding-left: 1.6em; gap: 0.3em; }
  .feat { display: grid; grid-template-columns: 6em 2.4em minmax(0, 1fr); gap: 0.5em; align-items: center; margin: 0.3em 0; } .feat input[type=color] { width: 2.2em; height: 2.2em; padding: 0; }
  .strength { display: flex; flex-direction: column; } .strength input { width: 100%; } .ends { display: flex; justify-content: space-between; color: var(--soft); font-size: 0.85em; }
  .seg { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border: 1px solid var(--line); border-radius: 6px; overflow: hidden; } .seg button { border: 0; border-radius: 0; background: transparent; padding: 0.35em 0; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
  .lfoot { margin-top: 0.8em; gap: 0.4em; } .lfoot2 { border-top: 1px solid var(--line); margin-top: 0.4em; padding-top: 0.5em; display: flex; flex-direction: column; gap: 0.3em; }
  .layers { position: relative; } .lclose { position: absolute; top: 0.3em; right: 0.3em; font-size: 1.2em; line-height: 1; padding: 0.2em 0.45em; color: var(--soft); background: none; border: 0; }
  /* on a phone the panel is a sheet at the bottom of the screen, over the map and what is under it */
  @media (max-width: 700px) {
    .layers { position: fixed; left: 0; right: 0; bottom: 0; width: auto; max-height: 75vh; border-radius: 14px 14px 0 0; z-index: 30; padding: 0.8em 1em 1.2em; font-size: 1em; }
    .fold { min-height: 3em; }
  }
  .clook { margin-top: 0.4em; padding: 0.4em 0.5em; border-radius: 8px; background: color-mix(in srgb, var(--line) 35%, transparent); } .cnote { font-size: 0.9em; }
</style>
