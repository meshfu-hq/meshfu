<script lang="ts">
  // A plugin whose screen is one HTML file (kind "frame"), in its locked frame, and the door it talks through
  // (docs/PLUGINS.md). Every request is checked here against what the plugin was granted (which an administrator saw
  // when enabling it) and against the account's own level. A built-in feature with no screen of its own lands here too.
  import { onDestroy } from 'svelte'
  import { app, say, nodeName, nodeColor, radioLabel, taps, openConv, setChip } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { look, themeVars, prefs, zone, trackKey } from '../lib/prefs.svelte'
  import { frameDoc, MAY } from '../lib/plugins'
  import { scopeFind, param, precisionBits, blur } from '../lib/pluginsdk.svelte'
  import { lang, t } from '../lib/i18n.svelte'
  import OptionsForm from './OptionsForm.svelte'

  let { id }: { id: string } = $props()
  const plugin = $derived(app.plugins.find((p) => p.id === id))
  let doc = $state(''), failed = $state(''), frame = $state<HTMLIFrameElement>()
  let listening = new Set<string>(), sendOk = false, sent = 0
  // the frame MeshFu made, told apart from a page it navigated to: a random word in its door, and only its first load
  let token = '', loads = 0

  $effect(() => {
    const pid = id
    void lang.n                                  // a change of language makes the frame again, in that language
    doc = ''; failed = ''; listening = new Set(); sendOk = false; token = ''
    if (app.plugins.find((p) => p.id === pid)?.source === 'built') return      // a built-in plugin this page does not have yet: nothing to fetch
    const p = app.plugins.find((p) => p.id === pid && p.frame)
    if (!p) { if (app.plugins.some((x) => x.id === pid)) failed = 'The plugin could not be loaded.'; return }      // not enabled: the pane says so
    fetch(`/plugins/${pid}/${p.version}/index.html`, { credentials: 'same-origin', cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error('The plugin could not be loaded.'); return r.text() })
      .then((code) => {
        if (pid !== id) return
        token = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join(''); loads = 0
        doc = frameDoc(code, themeVars(), look.theme, prefs.lang, prefs.units, prefs.hour12, zone() || '', lang.words, token)
      }, (e) => { failed = e.message })
  })
  $effect(() => { void look.n; tell('theme', { name: look.theme, vars: themeVars() }) })
  $effect(() => { tell('options', plugin?.values || {}) })

  const may = (need: string) => !!plugin?.needs.includes(need)
  function tell(event: string, data: unknown) { if (token) frame?.contentWindow?.postMessage({ event, data: JSON.parse(JSON.stringify(data ?? null)) }, '*') }
  // the scopes themselves, not only their names: the radios, channels and precision an administrator granted
  const granted = (scope: string, target?: string | null) => scopeFind(plugin?.mine || [], scope + (target ? '@' + target : ''))
  const bits = (scope: string, target?: string | null) => { const g = granted(scope, target); return g ? precisionBits(param(g, 'precision')) : 0 }
  const msgTarget = (radio: string, m: { channel?: any; peer?: any }) => radio + (m.peer ? '/direct/' + m.peer : m.channel != null ? '/channel/' + Number(m.channel) : '')

  const nodeOut = (n: any) => {
    const b = bits('positions:read', n.radio_id)
    const [lat, lon] = blur(n.pin_lat ?? n.lat ?? null, n.pin_lon ?? n.lon ?? null, b)
    return {
      radio: n.radio_id, id: n.node_id, name: nodeName(n.radio_id, n.node_id), short: n.short_name || '', mine: !!n.owned || app.my[n.radio_id]?.id === n.node_id,
      lat, lon, alt: b >= 32 ? n.alt ?? null : null, exact: b >= 32 && (n.pin_lat != null || n.precision == null || n.precision >= 32),
      heard: n.last_heard || null, snr: n.snr ?? null, rssi: n.rssi ?? null, hops: n.hops ?? null, battery: n.battery ?? null, color: nodeColor(n),
      starred: prefs.tracked.includes(trackKey(n.radio_id, n.node_id)),        // the ★ of the map's node list (tracked)
    }
  }
  const hereOut = () => {
    const f = app.location?.fix
    if (!f) return null
    const b = bits('location:read'), [lat, lon] = blur(f.lat ?? null, f.lon ?? null, b)
    return { lat, lon, alt: b >= 32 ? f.alt ?? null : null, source: f.source, t: f.t ?? null, speed: b >= 32 ? f.speed ?? null : null, course: b >= 32 ? f.track ?? f.course ?? null : null }
  }
  const KIND_NEED: Record<string, string> = { node: 'nodes', location: 'location', message: 'messages', packet: 'packets' }
  // meshfu.download(name, text, type): the frame's sandbox cannot save a file itself, so this page saves it to the
  // person's device. Bounded: a plain file name with a data extension, a few MB, data types only (never a page that
  // could run), and one file every few seconds so a frame cannot pour files onto the device.
  const SAVE_TYPES: Record<string, string[]> = { 'text/csv': ['csv'], 'text/plain': ['txt', 'log', 'csv', 'md'], 'text/tab-separated-values': ['tsv', 'txt'], 'text/markdown': ['md', 'txt'],
    'text/calendar': ['ics'], 'application/json': ['json'], 'application/geo+json': ['geojson', 'json'], 'application/gpx+xml': ['gpx'], 'application/vnd.google-earth.kml+xml': ['kml'] }
  let saved = 0
  function saveFile(name: unknown, text: unknown, type: unknown) {
    const n = String(name ?? ''), kind = String(type || 'text/plain').split(';')[0].trim().toLowerCase(), ext = n.split('.').pop()!.toLowerCase()
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$/.test(n) || !n.includes('.')) throw new Error('A file is saved under a plain file name with an extension, such as log.csv.')
    if (!SAVE_TYPES[kind]) throw new Error('This kind of file cannot be saved: ' + kind + '.')
    if (!SAVE_TYPES[kind].includes(ext)) throw new Error('The file name does not match its kind (' + kind + ').')
    const blob = new Blob([String(text ?? '')], { type: kind })
    if (blob.size > 5 * 1024 * 1024) throw new Error('The file is too large to save (5 MB maximum).')
    if (Date.now() - saved < 3000) throw new Error('A plugin can save at most one file every three seconds.')
    saved = Date.now()
    const url = URL.createObjectURL(blob), el = document.createElement('a')
    el.href = url; el.download = n; el.rel = 'noopener'
    document.body.appendChild(el); el.click(); el.remove()
    setTimeout(() => URL.revokeObjectURL(url), 10000)
    return true
  }

  async function answer(what: string, a: any): Promise<unknown> {
    const need = (n: string) => { if (!may(n)) throw new Error(`This plugin does not have permission to ${MAY[n]} (needs: ${n}).`) }
    switch (what) {
      case 'who': return { name: app.me.name, role: app.me.role }
      case 'theme': return { name: look.theme, vars: themeVars() }
      case 'say': say(String(a).slice(0, 200)); return true
      case 'options': return plugin?.values || {}
      case 'status': setChip(id, String(a?.[0] || 'main'), a?.[1]); return true
      case 'store.get': return (await api(`/api/plugins/${id}/store`))[String(a)]
      case 'store.set': await api(`/api/plugins/${id}/store/${encodeURIComponent(String(a?.[0]))}`, 'PUT', { value: a?.[1] ?? null }); return true
      case 'open':
        if (a?.place && isFinite(+a.place.lat) && isFinite(+a.place.lon)) { app.spot = { lat: +a.place.lat, lon: +a.place.lon, name: String(a.place.name || '').slice(0, 80), n: Date.now() }; app.tab = 'map' }
        else if (a?.node) app.nodeBox = { radio: String(a.node.radio), node: String(a.node.id) }
        else if (a?.map) { app.focus = { radio: String(a.map.radio), node: String(a.map.id), n: Date.now() }; app.tab = 'map' }
        else if (a?.chat && app.me.role !== 'viewer') { app.tab = 'inbox'; await openConv({ radio: String(a.chat.radio), channel: a.chat.peer ? null : Number(a.chat.channel || 0), peer: a.chat.peer ? String(a.chat.peer) : null }) }
        return true
      case 'listen': if (!KIND_NEED[a]) throw new Error('Unknown event type.'); need(KIND_NEED[a]); listening.add(a); return true
      case 'radios': need('nodes'); return app.radios.filter((r) => granted('nodes:read', r.id)).map((r) => ({ id: r.id, name: r.label, kind: r.protocol, connected: r.status?.state === 'connected', me: app.my[r.id]?.id || null }))
      case 'nodes': need('nodes'); return Object.values(app.nodes).flat().filter((n: any) => granted('nodes:read', n.radio_id)).map(nodeOut)
      // through the plugin's own data route: the server applies tracks:read, its radios, how far back and its precision
      case 'tracks': need('nodes'); return api(`/api/plugins/v2/${encodeURIComponent(id)}/data/tracks?radio=${encodeURIComponent(a.radio)}&hours=${Math.min(720, Number(a.hours) || 24)}${a.id ? '&node=' + encodeURIComponent(a.id) : ''}`)
      case 'here': need('location'); return hereOut()
      case 'places.near': need('places'); return api(`/api/places/near?lat=${+a.lat}&lon=${+a.lon}&limit=${Math.min(100, +a.limit || 10)}&km=${Math.min(2000, +a.km || 100)}`)
      case 'places.at': need('places'); return api(`/api/places/at?lat=${+a.lat}&lon=${+a.lon}`)
      case 'places.find': need('places'); return api(`/api/places/search?q=${encodeURIComponent(a.text)}${a.from ? `&lat=${+a.from.lat}&lon=${+a.from.lon}` : ''}&limit=30`)
      case 'map.show': {
        need('map')
        if (a == null) { delete app.overlays[id]; return true }
        if (JSON.stringify(a).length > 500000) throw new Error('Too much data to draw (500 KB maximum).')
        if (a.type !== 'FeatureCollection' && a.type !== 'Feature') throw new Error('Expected GeoJSON: a Feature or a FeatureCollection.')
        app.overlays[id] = a; return true
      }
      // through the plugin's own data route: the server applies the radio, channel or peer granted, and the lock
      case 'messages': need('messages'); return api(`/api/plugins/v2/${encodeURIComponent(id)}/data/messages?radio=${encodeURIComponent(a.radio)}&${a.peer ? 'peer=' + encodeURIComponent(a.peer) : 'channel=' + Number(a.channel || 0)}`)
      case 'packets':
        need('packets')
        if (a?.radio) { if (!granted('packets:read', String(a.radio))) throw new Error(`This plugin does not have permission to ${MAY.packets} of this radio.`); return api(`/api/radios/${encodeURIComponent(a.radio)}/packets?limit=${Math.min(500, Number(a.limit) || 200)}`) }
        return app.packets.filter((p: any) => granted('packets:read', p.radio_id ?? p.radio)).slice(0, 500)
      case 'download': return saveFile(a?.[0], a?.[1], a?.[2])
      case 'send': {
        need('send')
        if (app.me.role === 'viewer') throw new Error('This account is read-only.')
        const text = String(a?.text || '')
        if (!text) throw new Error('The message is empty.')
        if (Date.now() - sent < 5000) throw new Error('A plugin can send at most one message every five seconds.')
        const to = a.peer ? nodeName(a.radio, a.peer) : 'channel ' + Number(a.channel || 0)
        // the first message a plugin sends is shown and asked about; after that it sends on its own, at most one in five seconds
        if (!sendOk && !confirm(`The plugin "${plugin?.name}" wants to send on ${radioLabel(a.radio)} to ${to}:\n\n${text}\n\nAllow it to send messages while it stays open?`)) throw new Error('Not allowed.')
        sendOk = true; sent = Date.now()
        // through the plugin's own send route: the server applies the radio and channel granted and the scope's rates
        return api(`/api/plugins/v2/${encodeURIComponent(id)}/send`, 'POST', { radio: String(a.radio), text, ...(a.peer ? { peer: String(a.peer) } : { channel: Number(a.channel || 0) }) })
      }
    }
    throw new Error('Unknown request: ' + what)
  }

  function onMessage(e: MessageEvent) {
    if (!frame || e.source !== frame.contentWindow || !token) return
    const m = e.data
    if (!m || m.meshfu !== 1 || typeof m.id !== 'number' || m.t !== token) return
    answer(String(m.what), m.args).then(
      (value) => frame?.contentWindow?.postMessage({ reply: m.id, value: JSON.parse(JSON.stringify(value ?? null)) }, '*'),
      (err) => frame?.contentWindow?.postMessage({ reply: m.id, error: (err as Error).message }, '*'))
  }
  window.addEventListener('message', onMessage)
  // a frame that left the document MeshFu made (it navigated itself somewhere) is closed: a page from elsewhere never
  // gets the plugin's door
  function loaded(e: Event) {
    if (!(e.currentTarget as HTMLIFrameElement)?.getAttribute('srcdoc')) return      // the empty page a frame starts with
    if (++loads > 1) { token = ''; doc = ''; listening = new Set(); sendOk = false; failed = 'The plugin left its own page, so it was closed.' }
  }
  const tap = (e: { radio: string | null; kind: string; data: any }) => {
    if (!listening.has(e.kind)) return
    if (e.kind === 'node') { if (e.radio && granted('nodes:read', e.radio)) tell('node', nodeOut(e.data)) }
    else if (e.kind === 'location') tell('location', hereOut())
    else if (e.kind === 'message') { if (e.radio && granted('messages:read', msgTarget(e.radio, e.data || {}))) tell('message', e.data) }
    else if (e.kind === 'packet') { if (e.radio && granted('packets:read', e.radio)) tell('packet', e.data) }
    else tell(e.kind, e.data)
  }
  taps.add(tap)
  onDestroy(() => { window.removeEventListener('message', onMessage); taps.delete(tap) })
</script>

<div class="plug">
  {#if plugin?.source === 'built'}
    <div class="card" style="margin:1em;max-width:34em">
      <h3>{plugin.name}</h3>
      <p>This plugin has no screen in the page you have open. If MeshFu was just updated, reload the page. If reloading changes nothing, the plugin works from another screen (the map, or a chat) and has nothing to show here.</p>
      <p class="row"><button class="primary" onclick={() => location.reload()}>Reload</button><button onclick={() => (app.tab = 'map')}>Back to the map</button></p>
    </div>
  {:else if failed}<div style="padding:1em"><p class="bad">{failed}</p><p><button onclick={() => (app.tab = 'map')}>Back to the map</button></p></div>
  {:else if !plugin}<p class="soft" style="padding:1em">This plugin is disabled.</p>
  {:else if doc}
    <iframe bind:this={frame} title={plugin.name} sandbox="allow-scripts" srcdoc={doc} referrerpolicy="no-referrer" onload={loaded}></iframe>
    <div class="foot small soft row"><span class="grow"><span>{t('Plugin “{name}”', { name: plugin.name })}</span> · <span>{plugin.needs.length ? t('Permissions: {list}', { list: plugin.needs.map((n: string) => MAY[n]).join('; ') }) : 'No access to mesh data'}</span></span>{#if plugin.options?.some((o: any) => o.quick)}<OptionsForm {plugin} quick />{/if}</div>
  {:else}<p class="soft" style="padding:1em">Loading…</p>{/if}
</div>

<style>
  .plug { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  iframe { flex: 1; border: 0; width: 100%; background: var(--bg); }
  .foot { padding: 0.2em 0.8em; border-top: 1px solid var(--line); background: var(--panel); }
</style>
