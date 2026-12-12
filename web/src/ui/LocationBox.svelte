<script lang="ts">
  import { onDestroy } from 'svelte'
  import { app, attempt, say, ago, radioLabel } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import IconPicker from './IconPicker.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import { t } from '../lib/i18n.svelte'

  const loc = $derived(app.location)
  const admin = $derived(app.me.role === 'admin'), can = $derived(app.me.role !== 'viewer')
  const NAMES: Record<string, [string, string]> = {
    gpsd: ['GPS receiver', 'A receiver connected to the server, read through gpsd.'],
    nmea: ['NMEA device', 'A vehicle or marine GPS, or a phone app that shares NMEA data: tcp:HOST:PORT or a serial device.'],
    modem: ['Cellular modem', 'The built-in modem\'s satellite fix, read through ModemManager.'],
    radio: ['Radio GPS', 'The position a connected radio reports for itself.'],
    browser: ['This device', 'A signed-in phone or tablet shares its position while this page is open.'],
    fixed: ['Fixed location', 'Set manually below, or by another program.'],
  }
  let place = $state(''), name = $state(''), sharing = $state(false), watch: number | null = null
  let addr = $state<Record<string, string>>({})
  const put = async (body: object) => { const v = await attempt(() => api('/api/location', 'PUT', body)); if (v) app.location = v }

  async function setFixed(e: Event) {
    e.preventDefault()
    const m = place.split(/[,\s]+/).filter(Boolean).map(Number)
    if (m.length !== 2 || m.some(isNaN)) return say('Enter the location as latitude, longitude. Example: 46.5, 7.9')
    await put({ lat: m[0], lon: m[1], name })
    place = ''
  }
  function move(kind: string, by: number) {
    const o = [...loc.order], i = o.indexOf(kind)
    if (i + by < 0 || i + by >= o.length) return
    ;[o[i], o[i + by]] = [o[i + by], o[i]]
    put({ order: o })
  }
  function share(on: boolean) {
    if (!on) { if (watch != null) navigator.geolocation.clearWatch(watch); watch = null; sharing = false; return }
    if (!('geolocation' in navigator)) return say('This browser does not support location sharing.')
    if (!window.isSecureContext) return say('Browsers share their location only with pages opened over HTTPS.')
    sharing = true
    watch = navigator.geolocation.watchPosition(
      (p) => api('/api/location/offer', 'POST', { lat: p.coords.latitude, lon: p.coords.longitude, alt: p.coords.altitude, accuracy: p.coords.accuracy }).catch(() => {}),
      (err) => { say('Could not get this device\'s position: ' + err.message); share(false) },
      { enableHighAccuracy: true, maximumAge: 10000 })
  }
  onDestroy(() => { /* sharing goes on while the page is open, also with this box closed */ })
  const fmt = (f: any) => `${f.lat.toFixed(5)}, ${f.lon.toFixed(5)}` + (f.alt != null ? `, ${Math.round(f.alt)} m` : '') + (f.accuracy ? ` (±${Math.round(f.accuracy)} m)` : '')
  // the sources sort by anything they show; their own order is the order they are tried, the only one the arrows change
  const sourceSort = sorter<any>('location-sources', {
    order: { label: 'Order tried', get: (s) => (loc?.sources || []).indexOf(s), kind: 'order' },
    name: { label: 'Name', get: (s) => NAMES[s.kind]?.[0] || s.kind },
    used: { label: 'In use', get: (s) => !!s.in_use, kind: 'flag' },
    on: { label: 'Enabled', get: (s) => s.kind === 'fixed' || !!s.on, kind: 'flag' },
    t: { label: 'Last position', get: (s) => s.fix?.t, kind: 'time' },
  }, 'order')
  const radioSort = sorter<any>('location-radios', {
    order: { label: 'Usual order', get: (r) => app.radios.indexOf(r), kind: 'order' },
    name: { label: 'Radio', get: (r) => r.label },
    follow: { label: 'Following the server', get: (r) => !!loc?.follow?.[r.id], kind: 'flag' },
  }, 'order')
  const radioPos = (rid: string, mode: string) => attempt(async () => { app.location = await api(`/api/radios/${rid}/position`, 'POST', { mode }); say(mode === 'off' ? 'Stopped following.' : 'Position saved to the radio.') })
</script>

<div class="veil" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) app.showLocation = false }}>
  <div class="card box" role="dialog" aria-label="Server location">
    <div class="row"><h2 class="grow" style="margin:0">Server location</h2><button onclick={() => (app.showLocation = false)} aria-label="Close">×</button></div>
    <p>{#if loc?.fix}<strong>{fmt(loc.fix)}</strong> <span class="soft">· source: {NAMES[loc.fix.source][0]}{loc.fix.who ? ' (' + (loc.fix.source === 'radio' ? radioLabel(loc.fix.who) : loc.fix.who) + ')' : ''}</span>{:else}<span class="soft">Unknown. Enable a source or set a fixed location.</span>{/if}</p>
    <div class="row"><p class="small soft grow">Sources are tried from the top down. The first one with a current position is used.</p>{#if loc?.sources?.length}<SortPick s={sourceSort} />{/if}</div>
    {#if admin && !sourceSort.natural() && loc?.sources?.length}<p class="small soft">Sort by order tried to move items.</p>{/if}
    {#each sourceSort.sort(loc?.sources || []) as s, i (s.kind)}
      <div class="src" class:used={s.in_use}>
        <div class="row">
          {#if admin && s.kind !== 'fixed'}<input type="checkbox" checked={s.on} onchange={(e) => put({ [s.kind]: { on: e.currentTarget.checked } })} style="width:auto" aria-label={'Use ' + NAMES[s.kind][0]} />{/if}
          <strong class="grow">{NAMES[s.kind][0]}{s.in_use ? ' · in use' : ''}</strong>
          {#if admin && sourceSort.natural()}<button onclick={() => move(s.kind, -1)} disabled={i === 0} aria-label="Move up">↑</button><button onclick={() => move(s.kind, 1)} disabled={i === loc.sources.length - 1} aria-label="Move down">↓</button>{/if}
        </div>
        <div class="small soft">{NAMES[s.kind][1]}</div>
        <div class="small">{#if s.fix}{fmt(s.fix)} · {s.kind === 'fixed' ? (s.fix.who || 'set manually') : ago(s.fix.t)}{:else if !s.on}<span class="soft">Disabled</span>{:else}<span class="soft">{s.note || 'No position yet'}</span>{/if}</div>
        {#if s.on && s.fix && s.via}<div class="small soft">{t("Read at the computer's own address, {addr}.", { addr: s.via })}</div>{/if}
        {#if admin && (s.kind === 'gpsd' || s.kind === 'nmea')}
          <form class="row small" onsubmit={(e) => { e.preventDefault(); put({ [s.kind]: { addr: addr[s.kind] ?? s.addr, on: true } }) }}>
            <input value={addr[s.kind] ?? s.addr ?? ''} oninput={(e) => (addr[s.kind] = e.currentTarget.value)} placeholder={s.kind === 'gpsd' ? '127.0.0.1:2947' : 'tcp:HOST:PORT or /dev/ttyUSB1'} aria-label="Address" /><button>Set</button>
          </form>
        {/if}
        {#if s.kind === 'browser' && can && s.on}
          <label class="row small" style="color:var(--ink)"><input type="checkbox" checked={sharing} onchange={(e) => share(e.currentTarget.checked)} style="width:auto" /> Share this device's position with the server while this page is open</label>
        {/if}
        {#if s.kind === 'fixed' && admin}
          <form class="row small" onsubmit={setFixed}>
            <input bind:value={place} placeholder="Latitude, longitude" required aria-label="Latitude, longitude" /><input bind:value={name} placeholder="Name (optional)" aria-label="Location name" /><button>Set</button>
            {#if loc.fixed}<button type="button" onclick={() => put({ fixed: null })}>Clear</button>{/if}
          </form>
        {/if}
      </div>
    {/each}
    {#if admin && app.radios.length}
      <h3 style="margin-top:1em">Home base on the map</h3>
      <IconPicker icon={app.prefs?.home_icon || ''} picture={app.prefs?.home_picture || ''} canEdit={app.me.role === 'admin'} uploadTo="/api/home/picture"
        onIcon={(i) => attempt(async () => { app.prefs = await api('/api/prefs', 'PUT', { home_icon: i }) })}
        onPicture={(name) => attempt(async () => { app.prefs = name === null ? await api('/api/prefs', 'PUT', { home_picture: null }) : await api('/api/prefs') })} />
      <div class="row" style="margin:1em 0 0.5em"><h3 class="grow" style="margin:0">Radios</h3><SortPick s={radioSort} /></div>
      <p class="small soft">A radio shares its position with the mesh only if you set it here.</p>
      {#each radioSort.sort(app.radios) as r (r.id)}
        <div class="row small" style="margin:0.3em 0">
          <span class="grow">{r.label}{loc?.follow?.[r.id] ? ' · following the server' : ''}</span>
          <button onclick={() => radioPos(r.id, 'once')} disabled={!loc?.fix || r.status?.state !== 'connected'}>Set once</button>
          {#if loc?.follow?.[r.id]}<button onclick={() => radioPos(r.id, 'off')}>Stop following</button>
          {:else}<button onclick={() => radioPos(r.id, 'follow')} disabled={!loc?.fix || r.status?.state !== 'connected'}>Keep updated</button>{/if}
        </div>
      {/each}
    {/if}
  </div>
</div>

<style>
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); display: grid; place-items: center; z-index: 40; padding: 0.6em; }
  .box { width: min(36em, 100%); max-height: 92vh; overflow-y: auto; }
  .src { border: 1px solid var(--line); border-radius: 8px; padding: 0.5em 0.7em; margin: 0.4em 0; }
  .src.used { border-color: var(--ok); }
  form.row { margin-top: 0.3em; }
</style>
