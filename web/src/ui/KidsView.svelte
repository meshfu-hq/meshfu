<script lang="ts">
  // The kids' screen (also for grandparents): three big buttons, I'm OK, come and get me, and where am I. Family members
  // see where they are on the map (the Safety plugin's board). For an ordinary account leaving it takes the PIN a grown-up
  // set (lib/view.svelte.ts); a kid account (the kid level, api/simple_access.py) has only this screen, and the server
  // answers it nothing else: leaving is signing out, so that someone else can sign in.
  import { onMount } from 'svelte'
  import { app, signOut } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { car, startWatch } from '../lib/car.svelte'
  import { chooseView, viewOf } from '../lib/view.svelte'
  import { t } from '../lib/i18n.svelte'
  import { dist } from '../lib/prefs.svelte'
  import SimpleOk from './SimpleOk.svelte'
  import SimpleMap from './SimpleMap.svelte'

  let screen = $state<'home' | 'where' | 'leave'>('home'), pin = $state(''), err = $state(''), place = $state<any>(null), sent = $state(''), busy = $state(false)
  const safetyOn = $derived(app.plugins.some((p: any) => p.id === 'safety' && p.enabled))
  onMount(() => startWatch())
  const v = $derived(viewOf())

  let asked = ''
  $effect(() => {
    const at = car.here
    if (screen !== 'where' || !at) return
    const key = at.lat.toFixed(3) + ',' + at.lon.toFixed(3)
    if (key === asked) return
    asked = key
    // inside a municipality's boundary: "In X"; without boundaries here, the nearest place and how far its center is
    api(`/api/places/at?lat=${at.lat}&lon=${at.lon}`).then((r) => (place = r?.name ? (r.by === 'boundary' ? { ...r, km: 0 } : r) : null)).catch(() => (place = null))
  })
  async function sendWhere() {
    const at = car.here
    if (!at || busy) return
    busy = true; sent = ''
    try {
      const out = app.me?.role === 'kid'
        ? await api('/api/simple/status', 'POST', { state: 'ok', where: true, lat: at.lat, lon: at.lon })
        : await api('/api/safety/status', 'POST', { state: 'ok', note: 'Sending where I am.', lat: at.lat, lon: at.lon })
      sent = out.circle ? t('Sent to {circle}.', { circle: out.circle }) : t('Sent to your family.')
    } catch (e: any) { sent = e?.message || t('It was not sent.') }
    busy = false
  }
  async function leave(mode: 'simple' | 'full') { err = await chooseView(mode, pin); if (!err) pin = '' }
  const near = $derived(place ? (place.km < 1 ? t('In {place}', { place: place.name }) : t('About {distance} from {place}', { distance: dist(place.km * 1000), place: place.name })) : '')
</script>

<div class="kids">
  <header>
    {#if screen !== 'home'}<button class="back" onclick={() => { screen = 'home'; err = ''; sent = '' }} aria-label="Back">◀</button>{/if}
    <h1>{screen === 'where' ? t('Where am I') : screen === 'leave' ? t('For grown-ups') : t('Hello, {name}', { name: app.me.name })}</h1>
  </header>
  <main>
    {#if screen === 'home'}
      <SimpleOk kids />
      <button class="where" onclick={() => (screen = 'where')}>Where am I</button>
      <button class="grown" onclick={() => (screen = 'leave')}>For grown-ups</button>
    {:else if screen === 'where'}
      {#if car.here}
        <p class="big">{near || t('Here:')}</p>
        <p class="coords" translate="no">{car.here.lat.toFixed(5)}, {car.here.lon.toFixed(5)}</p>
        <SimpleMap people={[]} />
        {#if safetyOn}<button class="send" disabled={busy} onclick={sendWhere}>Send where I am to my family</button>{/if}
        {#if sent}<p class="big" role="status">{sent}</p>{/if}
      {:else}<p class="big">{car.error || t('Finding where you are…')}</p>{/if}
    {:else if app.me.role === 'kid'}
      <p>This screen is all this account has. To use MeshFu as someone else, sign out, and that person signs in.</p>
      <button class="leave" onclick={signOut}>Sign out</button>
    {:else}
      <p>Enter the PIN to leave this screen.</p>
      <input class="pin" bind:value={pin} inputmode="numeric" autocomplete="off" type="password" maxlength="8" aria-label="PIN" />
      <div class="row">
        <button class="leave" disabled={pin.length < 4} onclick={() => leave('simple')}>Simple view</button>
        <button class="leave" disabled={pin.length < 4} onclick={() => leave('full')}>Full view</button>
      </div>
      {#if err}<p class="err" role="alert">{err}</p>{/if}
      {#if !v.pin}<p class="small soft">No PIN is set for this account. An administrator can set one under Admin, Views.</p>{/if}
    {/if}
  </main>
  {#if app.notice}<div class="toast" role="status">{app.notice}</div>{/if}
</div>

<style>
  .kids { display: flex; flex-direction: column; height: 100%; overflow-y: auto; background: var(--bg); font-size: 1.1rem; }
  header { display: flex; align-items: center; gap: 0.5em; background: var(--head); color: var(--head-ink); padding: 0.5em 0.8em; }
  h1 { font-size: 1.25em; margin: 0; font-weight: 600; }
  .back { min-height: 48px; min-width: 48px; font-size: 1.2em; background: transparent; color: var(--head-ink); }
  main { padding: 0.9em; max-width: 34em; width: 100%; margin: 0 auto; box-sizing: border-box; display: flex; flex-direction: column; gap: 0.8em; }
  .where, .send { min-height: 72px; font-size: 1.35em; font-weight: 600; color: #fff; background: #1565c0; border: 0; border-radius: 14px; }
  .grown { min-height: 48px; margin-top: 1.5em; background: transparent; }
  .big { font-size: 1.4em; font-weight: 600; margin: 0; text-align: center; }
  .coords { text-align: center; font-size: 1.1em; margin: 0; font-variant-numeric: tabular-nums; }
  .pin { font-size: 1.6em; letter-spacing: 0.3em; text-align: center; min-height: 56px; }
  .leave { flex: 1; min-height: 56px; font-size: 1.1em; }
  .err { color: var(--bad); font-weight: 600; }
  .toast { position: fixed; bottom: 1em; left: 50%; transform: translateX(-50%); background: var(--head); color: var(--head-ink); padding: 0.6em 1em; border-radius: 8px; max-width: 90vw; z-index: 50; }
</style>
