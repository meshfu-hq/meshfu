<script lang="ts">
  import { slots } from '../lib/pluginsdk.svelte'
  import { EVENTS, TONES, LIBRARY, soundOf, play, importSound, resetSound } from '../lib/sounds.svelte'
  // Settings: everything personal in one place. Most of it is stored in this browser; quick responses are stored
  // with the account so they follow the person to any device.
  import { app, attempt, say, setAlerts, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, showRadio } from '../lib/prefs.svelte'
  import Look from './Look.svelte'
  import Sharing from './Sharing.svelte'
  import Server from './Server.svelte'
  import About from './About.svelte'
  import History from './History.svelte'
  import Gateway from './Gateway.svelte'
  import ViewManager from './ViewManager.svelte'
  import IconPicker from './IconPicker.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { VARIABLES_TOPIC } from '../lib/variables.svelte'
  import { sharePos, startSharing, stopSharing } from '../lib/sharepos.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'

  let { items }: { items: [string, string, string][] } = $props()
  const BASE: [string, string][] = [['general', 'Appearance and units'], ['views', 'View manager'], ['location', 'Location'], ['sharing', 'Position sharing'], ['quick', 'Quick responses'], ['radios', 'Radios'], ['alerts', 'Notifications'], ['history', 'History'], ['gateway', 'Gateway']]
  const PLUG: [string, string][] = $derived(Object.keys(slots.sections).length ? [['plugins', 'Plugins']] : [])
  const TABS = $derived<[string, string][]>(app.me.role === 'admin' ? [...BASE, ...PLUG, ['server', 'Server'], ['upkeep', 'Upkeep and alerts'], ['data', 'Data'], ['about', 'About']] : [...BASE, ...PLUG, ['about', 'About']])
  // a plugin's settings section mounts into its own element (lib/pluginsdk.svelte.ts)
  function section(el: HTMLElement, sec: any) { let done: any; try { done = sec.mount?.(el) } catch (e) { el.textContent = 'This section could not be shown.' } return { destroy() { try { done?.() } catch {} } } }
  let draft = $state(''), editing = $state(-1), editText = $state('')
  const can = $derived(app.me.role !== 'viewer')
  const saveMine = async (list: string[]) => { const out = await attempt(() => api('/api/macros/mine', 'PUT', { macros: list })); if (out) app.myMacros = out }
  const saveShared = async (list: string[]) => { const out = await attempt(() => api('/api/macros', 'PUT', { macros: list })); if (out) app.macros = out }
  function move(list: string[], i: number, by: number) { const out = [...list], j = i + by; if (j < 0 || j >= out.length) return out; [out[i], out[j]] = [out[j], out[i]]; return out }
  // every list here sorts by what it shows; a quick response list's own order is the order shown in chat, the only one the arrows change
  type Macro = { m: string; i: number }
  const macroCols = { order: { label: 'Order', get: (x: Macro) => x.i, kind: 'order' as const }, text: { label: 'Text', get: (x: Macro) => x.m } }
  const mineSort = sorter<Macro>('settings-quick-mine', macroCols, 'order')
  const sharedSort = sorter<Macro>('settings-quick-shared', macroCols, 'order')
  const indexed = (list: string[]): Macro[] => list.map((m, i) => ({ m, i }))
  // a color's place around the color wheel, so colors sort as a rainbow (grays first)
  const hue = (c: string) => { const x = /^#?([0-9a-f]{6})$/i.exec(c || ''); if (!x) return null; const n = parseInt(x[1], 16), r = (n >> 16) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255, hi = Math.max(r, g, b), d = hi - Math.min(r, g, b); return !d ? -1 : (((hi === r ? (g - b) / d : hi === g ? (b - r) / d + 2 : (r - g) / d + 4) * 60) + 360) % 360 }
  const radioSort = sorter<any>('settings-radios', {
    order: { label: 'Default order', get: (r) => app.radios.indexOf(r), kind: 'order' },
    shown: { label: 'Shown', get: (r) => !prefs.hiddenRadios.includes(r.id), kind: 'flag' },
    color: { label: 'Color', get: (r) => hue(radioColor(r.id)), kind: 'number' },
    name: { label: 'Name', get: (r) => r.label },
    state: { label: 'State', get: (r) => r.status?.state || 'disconnected' },
  }, 'order')
  const tone = (id: string) => { const s = soundOf(id); return s.tone === 'file' ? s.name || 'Your file' : [...TONES, ...LIBRARY.flatMap((g) => g[1])].find((x) => x[0] === s.tone)?.[1] || s.tone }
  // events sort in their usual order (messages, then emergency reports by urgency, ...), not by the letters of their names
  const soundSort = sorter<[string, string]>('settings-sounds', {
    event: { label: 'Event', get: (e) => EVENTS.indexOf(e), kind: 'order' },
    tone: { label: 'Tone', get: (e) => tone(e[0]) },
    repeat: { label: 'Repeats', get: (e) => !!soundOf(e[0]).repeat, kind: 'flag' },
    volume: { label: 'Volume', get: (e) => soundOf(e[0]).volume, kind: 'number' },
  }, 'event')
  // ---- location: where the home base (this server) is
  const admin = $derived(app.me.role === 'admin')
  const fix = $derived(app.location?.fix)
  const SRC: Record<string, string> = { gpsd: 'GPS receiver', nmea: 'NMEA device', modem: 'Cellular modem', radio: 'Radio GPS', browser: 'A signed-in device', fixed: 'Set manually' }
  let coords = $state(''), placeName = $state(''), locating = $state(false)
  function fromDevice(continuous: boolean) {
    if (!('geolocation' in navigator)) { say('This browser cannot provide a position.'); return }
    if (!window.isSecureContext) { say('Browsers only share a position over https.'); return }
    const offer = async (p: GeolocationPosition, once: boolean) => {
      locating = false
      if (once && admin) { const v = await attempt(() => api('/api/location', 'PUT', { lat: p.coords.latitude, lon: p.coords.longitude, alt: p.coords.altitude ?? undefined, name: 'Set from a device' })); if (v) { app.location = v; say('Home base set from this device\'s position.') } }
      else { const r = await attempt(() => api('/api/location/offer', 'POST', { lat: p.coords.latitude, lon: p.coords.longitude, alt: p.coords.altitude, accuracy: p.coords.accuracy })); if (r && once) say(r.in_use ? 'Position shared and in use.' : 'Position shared. Another source currently has priority.') }
    }
    const fail = (e: GeolocationPositionError) => { locating = false; say(e.code === 1 ? 'Permission to use this device\'s position was denied.' : 'This device could not determine its position.') }
    // sharing that goes on is the page's own watch (lib/sharepos.svelte.ts): it survives leaving Settings, and can be stopped here or in the Server location box
    if (continuous) startSharing()
    else { locating = true; navigator.geolocation.getCurrentPosition((p) => offer(p, true), fail, { enableHighAccuracy: true, timeout: 20000 }) }
  }
  async function setManual(e: Event) {
    e.preventDefault()
    const m = coords.split(/[,\s]+/).filter(Boolean).map(Number)
    if (m.length !== 2 || m.some(isNaN) || Math.abs(m[0]) > 90 || Math.abs(m[1]) > 180) return say('Enter the position as latitude, longitude. Example: 46.5, 7.9')
    const v = await attempt(() => api('/api/location', 'PUT', { lat: m[0], lon: m[1], name: placeName || 'Set manually' }))
    if (v) { app.location = v; coords = ''; say('Home base set.') }
  }
  // kept as state: the browser's permission is not reactive, so the answer to the request is written back here
  let notify = $state<string>('Notification' in window ? Notification.permission : 'unsupported')
</script>

<div class="settings">
  <div class="tabs" role="tablist">
    {#each TABS as [id, title]}<button role="tab" aria-selected={app.settingsTab === id} class:on={app.settingsTab === id} onclick={() => (app.settingsTab = id)}>{title}</button>{/each}
  </div>
  {#if app.settingsTab === 'quick'}
    <div class="page">
      <h2>Quick responses</h2>
      <p class="small soft">Ready-made messages shown above the message box in every chat. Yours are saved to your account and follow you to any device. Shared ones are shown to every user.</p>
      <div class="card">
        <div class="row" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">My quick responses ({app.myMacros.length} of 30)</h3><SortPick s={mineSort} /></div>
        {#if !mineSort.natural() && app.myMacros.length > 1}<p class="small soft">Sort by order to move items.</p>{/if}
        {#each mineSort.sort(indexed(app.myMacros)) as { m, i } (i + m)}
          <div class="row line">
            {#if editing === i}
              <input bind:value={editText} maxlength="200" aria-label="Quick response" onkeydown={(e) => { if (e.key === 'Enter') { saveMine(app.myMacros.map((x, k) => (k === i ? editText.trim() || x : x))); editing = -1 } }} />
              <button class="primary" onclick={() => { saveMine(app.myMacros.map((x, k) => (k === i ? editText.trim() || x : x))); editing = -1 }}>Save</button><button onclick={() => (editing = -1)}>Cancel</button>
            {:else}
              <span class="grow">{m}</span>
              {#if mineSort.natural()}<button onclick={() => saveMine(move(app.myMacros, i, -1))} disabled={i === 0} aria-label="Move up">↑</button><button onclick={() => saveMine(move(app.myMacros, i, 1))} disabled={i === app.myMacros.length - 1} aria-label="Move down">↓</button>{/if}
              <button onclick={() => { editing = i; editText = m }}>Edit</button>
              {#if can && !app.macros.includes(m)}<button onclick={() => saveShared([...app.macros, m])} title="Also show this to everyone">Share</button>{/if}
              <button class="danger" onclick={() => saveMine(app.myMacros.filter((_, k) => k !== i))}>Delete</button>
            {/if}
          </div>
        {:else}<p class="soft">None yet.</p>{/each}
        <form class="row" onsubmit={(e) => { e.preventDefault(); if (draft.trim()) { saveMine([...app.myMacros, draft.trim()]); draft = '' } }}>
          <input bind:value={draft} placeholder="New quick response" maxlength="200" aria-label="New quick response" /><button class="primary">Add</button></form>
        <p class="small soft">Keep them short: one mesh packet holds about 200 characters.</p>
        <p class="small soft"><span>{'Variables in braces are filled in when you insert the response. For example: {node} received, {hops}, in {municipality}.'}</span> <span>Angle brackets work too.</span> <button type="button" class="link" onclick={() => { app.helpTopic = VARIABLES_TOPIC; app.tab = 'help' }}>All variables</button></p>
      </div>
      <div class="card">
        <div class="row" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">Shared with every user ({app.macros.length} of 12)</h3><SortPick s={sharedSort} /></div>
        {#if can && !sharedSort.natural() && app.macros.length > 1}<p class="small soft">Sort by order to move items.</p>{/if}
        {#each sharedSort.sort(indexed(app.macros)) as { m, i } (i + m)}
          <div class="row line"><span class="grow">{m}</span>
            {#if can}{#if sharedSort.natural()}<button onclick={() => saveShared(move(app.macros, i, -1))} disabled={i === 0} aria-label="Move up">↑</button><button onclick={() => saveShared(move(app.macros, i, 1))} disabled={i === app.macros.length - 1} aria-label="Move down">↓</button>{/if}
              <button class="danger" onclick={() => saveShared(app.macros.filter((_, k) => k !== i))}>Delete</button>{/if}</div>
        {:else}<p class="soft">None yet.</p>{/each}
        {#if !can}<p class="small soft">Operators and administrators can change the shared list.</p>{/if}
      </div>
    </div>
  {:else if app.settingsTab === 'views'}
    <ViewManager {items} />
  {:else if app.settingsTab === 'location'}
    <div class="page">
      <h2>Location</h2>
      <p class="small soft">Where this server (the home base) is. Used for distances, the default map view, wardriving and directions.</p>
      <div class="card">
        <h3>Current position</h3>
        {#if fix}<p><strong>{fix.lat.toFixed(6)}, {fix.lon.toFixed(6)}</strong> <span class="small soft">· source: {SRC[fix.source] || fix.source}</span></p>
        {:else}<p class="soft">Unknown. Choose one of the options below.</p>{/if}
      </div>
      <div class="card">
        <h3>Automatically, from this device</h3>
        <p class="small soft">Uses the position of the phone, tablet or computer showing this page.</p>
        <div class="row wrap">
          {#if admin}<button class="primary" onclick={() => fromDevice(false)} disabled={locating}>{locating ? 'Locating…' : 'Set the home base here, once'}</button>{/if}
          {#if can}{#if sharePos.on}<button onclick={stopSharing}>Stop sharing</button>{:else}<button onclick={() => fromDevice(true)}>Keep sharing while this page is open</button>{/if}{/if}
        </div>
        <p class="small soft">"Once" saves this position as the home base. "Keep sharing" follows this device as it moves, for a server that travels with you; while recent, it takes priority over the saved position.</p>
      </div>
      {#if admin}
        <form class="card" onsubmit={setManual}>
          <h3>Manually</h3>
          <div class="row wrap"><input bind:value={coords} placeholder="Latitude, longitude (for example 46.5, 7.9)" aria-label="Latitude, longitude" required style="max-width:22em" />
            <input bind:value={placeName} placeholder="Name (optional)" maxlength="40" aria-label="Name" style="max-width:14em" /><button class="primary">Set</button></div>
        </form>
        <div class="card">
          <h3>On the map</h3>
          <p class="small soft">Opens the map: click or tap a spot to place the home base there.</p>
          <button class="primary" onclick={() => { app.placing = true; app.tab = 'map' }}>🚩 Set on the map</button>
        </div>
      {:else}<p class="small soft">An administrator can set the home base manually or on the map.</p>{/if}
      <div class="card">
        <h3>Home base icon</h3>
        <p class="small soft">How the home base is drawn on the map: a flag by default, any icon or emoji, or a picture.</p>
        <IconPicker icon={app.prefs?.home_icon || ''} picture={app.prefs?.home_picture || ''} canEdit={admin} uploadTo="/api/home/picture"
          onIcon={(i) => attempt(async () => { app.prefs = await api('/api/prefs', 'PUT', { home_icon: i }) })}
          onPicture={(name) => attempt(async () => { app.prefs = name === null ? await api('/api/prefs', 'PUT', { home_picture: null }) : await api('/api/prefs') })} />
        {#if !admin}<p class="small soft">An administrator can change it.</p>{/if}
      </div>
      <div class="card">
        <h3>Receivers and other sources</h3>
        <p class="small soft">GPS receivers, NMEA devices, cellular modems and a radio's own GPS are set up under Server location.</p>
        <button onclick={() => (app.showLocation = true)}>Open Server location…</button>
      </div>
    </div>
  {:else if app.settingsTab === 'sharing'}
    <Sharing />
  {:else if app.settingsTab === 'plugins'}
    {#each Object.values(slots.sections) as sec (sec.plugin + sec.id)}
      <div class="card"><h3>{sec.title}</h3><p class="small soft">From the {sec.plugin} plugin.</p><div use:section={sec}></div></div>
    {/each}
  {:else if app.settingsTab === 'about'}
    <About />
  {:else if app.settingsTab === 'history'}
    <div class="page"><History /></div>
  {:else if app.settingsTab === 'gateway'}
    <div class="page"><Gateway /></div>
  {:else if app.me.role === 'admin' && (app.settingsTab === 'server' || app.settingsTab === 'upkeep' || app.settingsTab === 'data')}
    <Server part={app.settingsTab} />
  {:else if app.settingsTab === 'radios'}
    <div class="page">
      <div class="row"><h2 class="grow" style="margin:0">Radios on this device</h2>{#if app.radios.length}<SortPick s={radioSort} />{/if}</div>
      <p class="small soft">Hide a radio to remove its nodes, chats and packets from this device's view. It stays connected and keeps receiving, and other users still see it.</p>
      <div class="card">
        {#each radioSort.sort(app.radios) as r (r.id)}
          <label class="row line pick"><input type="checkbox" checked={!prefs.hiddenRadios.includes(r.id)} onchange={(e) => showRadio(r.id, e.currentTarget.checked)} />
            <span class="dot" style="background:{radioColor(r.id)}"></span><span class="grow">{r.label}</span><span class="small soft">{r.status?.state || 'disconnected'}</span></label>
        {:else}<p class="soft">No radios yet.</p>{/each}
        <label class="row pick" style="margin-top:0.8em"><input type="checkbox" bind:checked={prefs.radioBar} /> Show the radio bar under the top bar</label>
      </div>
    </div>
  {:else if app.settingsTab === 'alerts'}
    <div class="page">
      <h2>Notifications</h2>
      <div class="card">
        <label for="sa">Sound and notification for new messages</label>
        <select id="sa" value={app.alerts} onchange={(e) => setAlerts(e.currentTarget.value as any)}><option value="off">No alerts</option><option value="private">Direct messages and private channels</option><option value="all">All messages</option></select>
        <label for="sn">Channel messages that alert</label>
        <select id="sn" bind:value={prefs.chatNotify}><option value="all">All messages</option><option value="mentions">Replies and mentions only (direct messages always alert)</option></select>
        <p class="small soft">A mention is a reply to something you sent, or @ followed by your name or the radio's name. Emergency reports (MAYDAY and URGENT) always sound, whatever is selected here.</p>
        <p class="small">Browser notifications: {notify === 'granted' ? 'allowed' : notify === 'denied' ? 'blocked in this browser (change it in the browser\'s site settings)' : notify === 'unsupported' ? 'not supported by this browser' : 'not yet allowed'}
          {#if notify === 'default'}<button onclick={async () => { notify = await Notification.requestPermission(); say('Updated.') }}>Allow notifications</button>{/if}</p>
      </div>
      <div class="card">
        <h3>Notification sounds</h3>
        <label class="row check"><input type="checkbox" bind:checked={prefs.soundOn} /> Sound notifications</label>
        <p class="small soft">Choose a tone for each event: a simple tone, one of the 50 notification sounds, ringtones and alarms that come with MeshFu, or an audio file of your own of up to 10 seconds and 2 MiB, kept in this browser. "Until acknowledged" repeats the sound until you press Acknowledge on the banner that appears. MAYDAY and URGENT ignore every mute and are never quieter than 10%. Preview plays even when sounds are off.</p>
        <table class="small tones"><thead><tr><SortTh s={soundSort} key="event" /><SortTh s={soundSort} key="tone" /><SortTh s={soundSort} key="repeat" /><SortTh s={soundSort} key="volume" /></tr></thead><tbody>
          {#each soundSort.sort(EVENTS) as [id, title] (id)}
            {@const s = soundOf(id)}
            <tr><td>{title}</td>
              <td><select value={s.tone === 'file' ? 'file' : s.tone} aria-label={'Tone for ' + title} onchange={(e) => (prefs.sounds = { ...prefs.sounds, [id]: { ...prefs.sounds[id], tone: e.currentTarget.value } })}>
                <optgroup label="Tones">{#each TONES as [t, name]}<option value={t}>{name}</option>{/each}</optgroup>
                {#each LIBRARY as [group, list]}<optgroup label={group}>{#each list as [t, name]}<option value={t}>{name}</option>{/each}</optgroup>{/each}
                {#if s.tone === 'file'}<option value="file">{s.name || 'Your file'}</option>{/if}</select></td>
              <td><label class="row check" title="The sound comes again and again until Acknowledge is pressed"><input type="checkbox" checked={!!s.repeat} onchange={(e) => (prefs.sounds = { ...prefs.sounds, [id]: { ...prefs.sounds[id], repeat: e.currentTarget.checked } })} /> Until acknowledged</label></td>
              <td class="row ctl" style="gap:0.3em"><input type="range" min="0" max="100" step="5" value={s.volume} aria-label={'Volume for ' + title} style="width:7em;padding:0"
                  onchange={(e) => (prefs.sounds = { ...prefs.sounds, [id]: { ...prefs.sounds[id], volume: Number(e.currentTarget.value) } })} /><span style="width:3em">{s.volume}%</span>
                <button class="mini" onclick={() => play(id, true)}>Preview</button>
                <label class="mini filebtn">Choose file…<input type="file" accept="audio/*" hidden onchange={async (e) => { const f = e.currentTarget.files?.[0]; if (f) { const why = await importSound(id, f); say(why || 'Sound saved for this browser.') } e.currentTarget.value = '' }} /></label>
                <button class="mini" onclick={() => resetSound(id)}>Reset</button></td></tr>
          {/each}
        </tbody></table>
        <label for="sb">Battery-low alert for personal, team and tracked nodes, at or below</label>
        <select id="sb" bind:value={prefs.batteryLow} style="width:auto"><option value={0}>Never</option>{#each [10, 15, 20, 25, 30, 40] as n}<option value={n}>{n}%</option>{/each}</select>
      </div>
    </div>
  {:else}
    <Look {items} />
  {/if}
</div>

<style>
  .link { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; font: inherit; }
  .settings { flex: 1; display: flex; flex-direction: column; min-width: 0; min-height: 0; }
  .tabs { display: flex; gap: 0.3em; padding: 0.5em 1em 0; border-bottom: 1px solid var(--line); background: var(--panel); overflow-x: auto; }
  .tabs button { border: 0; border-bottom: 3px solid transparent; border-radius: 0; background: none; padding: 0.5em 0.8em; white-space: nowrap; }
  .tabs button.on { border-color: var(--accent); font-weight: 600; }
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); } .line button { padding: 0.15em 0.6em; }
  .wrap { flex-wrap: wrap; }
  .pick { color: var(--ink); margin: 0; } .pick input { width: auto; }
  form { margin-top: 0.6em; }
  /* on a phone each event is a block of its own, its controls wrapping: the row was far wider than the screen */
  .tones td.ctl { flex-wrap: wrap; } .tones select { max-width: 100%; }
  @media (max-width: 620px) { .tones, .tones thead, .tones tbody { display: block; } .tones tr { display: flex; flex-wrap: wrap; gap: 0.2em 0.6em; align-items: center; } .tones tbody tr { border-bottom: 1px solid var(--line); padding: 0.3em 0; } .tones td { min-width: 0; } }
  .tones td, .tones :global(th) { padding: 0.2em 0.6em 0.2em 0; vertical-align: middle; } .tones :global(th) { text-align: left; } .tones select { width: auto; padding: 0.15em 0.3em; } .filebtn { border: 1px solid var(--line); border-radius: 6px; padding: 0.1em 0.5em; cursor: pointer; margin: 0; color: var(--ink); }
</style>
