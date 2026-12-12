<script lang="ts">
  // One plugin, in its locked frame, and the door it talks through. Every request is checked here against what the
  // plugin's header asks for (which an administrator saw when switching it on) and against the account's own level.
  import { onDestroy } from 'svelte'
  import { app, say, nodeName, nodeColor, radioLabel, taps, openConv, setChip } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { look, themeVars, prefs, zone, trackKey } from '../lib/prefs.svelte'
  import { frameDoc, MAY } from '../lib/plugins'
  import { lang } from '../lib/i18n.svelte'
  import OptionsForm from './OptionsForm.svelte'

  let { id }: { id: string } = $props()
  const plugin = $derived(app.plugins.find((p) => p.id === id))
  let doc = $state(''), failed = $state(''), frame = $state<HTMLIFrameElement>()
  let listening = new Set<string>(), sendOk = false, sent = 0

  $effect(() => {
    const pid = id
    void lang.n                                  // a change of language makes the frame again, in that language
    doc = ''; failed = ''; listening = new Set(); sendOk = false
    if (app.plugins.find((p) => p.id === pid)?.source === 'built') return      // a built-in plugin this page does not have yet: nothing to fetch
    const p2 = app.plugins.find((p) => p.id === pid && p.api === 2)
    const code = p2 ? fetch(`/plugins/${pid}/${p2.version}/index.html`, { credentials: 'same-origin', cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error('The plugin could not be loaded.'); return r.text() }).then((code) => ({ code }))
                    : api(`/api/plugins/${pid}/code`)
    code.then((r: any) => { if (pid === id) doc = frameDoc(r.code, themeVars(), look.theme, prefs.lang, prefs.units, prefs.hour12, zone() || '', lang.words) }, (e) => { failed = e.message })
  })
  $effect(() => { void look.n; tell('theme', { name: look.theme, vars: themeVars() }) })
  $effect(() => { tell('options', plugin?.values || {}) })

  const may = (need: string) => !!plugin?.needs.includes(need)
  function tell(event: string, data: unknown) { frame?.contentWindow?.postMessage({ event, data: JSON.parse(JSON.stringify(data ?? null)) }, '*') }

  const nodeOut = (n: any) => ({
    radio: n.radio_id, id: n.node_id, name: nodeName(n.radio_id, n.node_id), short: n.short_name || '', mine: !!n.owned || app.my[n.radio_id]?.id === n.node_id,
    lat: n.pin_lat ?? n.lat ?? null, lon: n.pin_lon ?? n.lon ?? null, alt: n.alt ?? null, exact: n.pin_lat != null || n.precision == null || n.precision >= 32,
    heard: n.last_heard || null, snr: n.snr ?? null, rssi: n.rssi ?? null, hops: n.hops ?? null, battery: n.battery ?? null, color: nodeColor(n),
    starred: prefs.tracked.includes(trackKey(n.radio_id, n.node_id)),        // the ★ of the map's node list (tracked)
  })
  const hereOut = () => { const f = app.location?.fix; return f ? { lat: f.lat, lon: f.lon, alt: f.alt ?? null, source: f.source, t: f.t ?? null, speed: f.speed ?? null, course: f.track ?? f.course ?? null } : null }
  const KIND_NEED: Record<string, string> = { node: 'nodes', location: 'location', message: 'messages', packet: 'packets' }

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
      case 'radios': need('nodes'); return app.radios.map((r) => ({ id: r.id, name: r.label, kind: r.protocol, connected: r.status?.state === 'connected', me: app.my[r.id]?.id || null }))
      case 'nodes': need('nodes'); return Object.values(app.nodes).flat().map(nodeOut)
      case 'tracks': need('nodes'); return api(`/api/radios/${encodeURIComponent(a.radio)}/tracks?hours=${Math.min(720, Number(a.hours) || 24)}${a.id ? '&node_id=' + encodeURIComponent(a.id) : ''}`)
      case 'here': need('location'); return hereOut()
      case 'places.near': need('places'); return api(`/api/places/near?lat=${+a.lat}&lon=${+a.lon}&limit=${Math.min(100, +a.limit || 10)}&km=${Math.min(2000, +a.km || 100)}`)
      case 'places.find': need('places'); return api(`/api/places/search?q=${encodeURIComponent(a.text)}${a.from ? `&lat=${+a.from.lat}&lon=${+a.from.lon}` : ''}&limit=30`)
      case 'map.show': {
        need('map')
        if (a == null) { delete app.overlays[id]; return true }
        if (JSON.stringify(a).length > 500000) throw new Error('Too much data to draw (500 KB maximum).')
        if (a.type !== 'FeatureCollection' && a.type !== 'Feature') throw new Error('Expected GeoJSON: a Feature or a FeatureCollection.')
        app.overlays[id] = a; return true
      }
      case 'messages': need('messages'); return api(`/api/radios/${encodeURIComponent(a.radio)}/messages?${a.peer ? 'peer=' + encodeURIComponent(a.peer) : 'channel=' + Number(a.channel || 0)}`)
      case 'packets': need('packets'); return a?.radio ? api(`/api/radios/${encodeURIComponent(a.radio)}/packets?limit=${Math.min(500, Number(a.limit) || 200)}`) : app.packets.slice(0, 500)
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
        return api(`/api/radios/${encodeURIComponent(a.radio)}/messages`, 'POST', { text, ...(a.peer ? { peer: String(a.peer) } : { channel: Number(a.channel || 0) }) })
      }
    }
    throw new Error('Unknown request: ' + what)
  }

  function onMessage(e: MessageEvent) {
    if (!frame || e.source !== frame.contentWindow) return
    const m = e.data
    if (!m || m.meshfu !== 1 || typeof m.id !== 'number') return
    answer(String(m.what), m.args).then(
      (value) => frame?.contentWindow?.postMessage({ reply: m.id, value: JSON.parse(JSON.stringify(value ?? null)) }, '*'),
      (err) => frame?.contentWindow?.postMessage({ reply: m.id, error: (err as Error).message }, '*'))
  }
  window.addEventListener('message', onMessage)
  const tap = (e: { radio: string | null; kind: string; data: any }) => {
    if (!listening.has(e.kind)) return
    if (e.kind === 'node') tell('node', nodeOut(e.data))
    else if (e.kind === 'location') tell('location', hereOut())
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
  {:else if !plugin}<p class="soft" style="padding:1em">This plugin is not enabled.</p>
  {:else if doc}
    <iframe bind:this={frame} title={plugin.name} sandbox="allow-scripts" srcdoc={doc} referrerpolicy="no-referrer"></iframe>
    <div class="foot small soft row"><span class="grow">Plugin “{plugin.name}” · {plugin.needs.length ? 'Permissions: ' + plugin.needs.map((n: string) => MAY[n]).join('; ') : 'No access to mesh data'}</span>{#if plugin.options?.some((o: any) => o.quick)}<OptionsForm {plugin} quick />{/if}</div>
  {:else}<p class="soft" style="padding:1em">Loading…</p>{/if}
</div>

<style>
  .plug { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  iframe { flex: 1; border: 0; width: 100%; background: var(--bg); }
  .foot { padding: 0.2em 0.8em; border-top: 1px solid var(--line); background: var(--panel); }
</style>
