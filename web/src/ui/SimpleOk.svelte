<script lang="ts">
  // I'm OK or I need help, with one press (the Safety plugin's POST /api/safety/status): OK, need help or pick me up,
  // told to the account's circle with this phone's position. Also answers an "Are you OK?" question and checks in.
  // "Need help" and "Pick me up" ask once more, so a pocket press does not send them. Used by the simple view and the
  // kids' screen (kids: OK and come and get me only).
  import { onMount } from 'svelte'
  import { app } from '../lib/state.svelte'
  import { t } from '../lib/i18n.svelte'
  import { api } from '../lib/api'
  import { car, startWatch } from '../lib/car.svelte'
  import { dateText, timeText } from '../lib/prefs.svelte'

  let { kids = false }: { kids?: boolean } = $props()
  const safetyOn = $derived(app.plugins.some((p: any) => p.id === 'safety' && p.enabled))
  let bar = $state<any>(null), sure = $state<'' | 'help' | 'pickup'>(''), sent = $state(''), err = $state(''), busy = $state(false), code = $state('')

  async function loadBar() { if (safetyOn && app.me?.role !== 'kid') bar = await api('/api/safety/bar').catch(() => null) }
  onMount(() => { startWatch(); loadBar(); const tick = setInterval(loadBar, 30000); return () => clearInterval(tick) })

  const WORDS = $derived({ ok: "I'm OK", help: 'I need help', pickup: kids ? 'Come and get me' : 'Pick me up' })
  async function tell(state: 'ok' | 'help' | 'pickup') {
    if (state !== 'ok' && sure !== state) { sure = state; sent = ''; err = ''; return }
    sure = ''; busy = true; err = ''; sent = ''
    try {
      const at = car.here
      const out = app.me?.role === 'kid'                       // a kid account: its own route, OK or come and get me only (api/simple_access.py)
        ? await api('/api/simple/status', 'POST', { state, ...(at ? { lat: at.lat, lon: at.lon } : {}) })
        : await api('/api/safety/status', 'POST', { state, ...(at ? { lat: at.lat, lon: at.lon } : {}), ...(bar?.ask_code && code ? { code } : {}) })
      const fill = { what: t(WORDS[state]), circle: out.circle || '' }
      sent = out.circle ? (at ? t('Sent "{what}" to {circle}, with where you are.', fill) : t('Sent "{what}" to {circle}.', fill)) : t('Sent "{what}".', fill)
      code = ''
      loadBar()
      try { navigator.vibrate?.(120) } catch {}
    } catch (e: any) { err = e?.message || t('It was not sent.') }
    busy = false
  }
  const due = $derived(bar?.timer ? new Date(bar.timer.due * 1000) : null)
</script>

{#if !safetyOn}
  <p>This needs the Safety plugin. Ask the person who runs MeshFu to enable it and to put you in a circle of people to tell.</p>
{:else}
  {#if bar?.asks?.length}<div class="ask">{bar.asks[0].question || 'Are you OK?'} <span class="small">Answer with a button below.</span></div>{/if}
  {#if bar?.timer}
    <div class="ask" class:late={bar.timer.state === 'missed'}><span>{bar.timer.state === 'missed' ? t('Your check-in is late.') : t('Check in by {time}.', { time: due ? (dateText(due) === dateText(new Date()) ? '' : dateText(due) + ' ') + timeText(due) : '' })}</span>
      {#if bar.timer.what}<span>{bar.timer.what}</span>{/if} <span class="small">"I'm OK" checks you in.</span></div>
  {/if}
  {#if bar?.ask_code}<label class="code">Your check-in code <input bind:value={code} inputmode="numeric" autocomplete="off" type="password" maxlength="12" /></label>{/if}
  <div class="three">
    <button class="ok" disabled={busy} onclick={() => tell('ok')}>{t(WORDS.ok)}</button>
    {#if !kids}<button class="help" class:sure={sure === 'help'} disabled={busy} onclick={() => tell('help')}>{sure === 'help' ? t('Press again to send "I need help"') : t(WORDS.help)}</button>{/if}
    <button class="pickup" class:sure={sure === 'pickup'} disabled={busy} onclick={() => tell('pickup')}>{sure === 'pickup' ? t('Press again to send "{what}"', { what: t(WORDS.pickup) }) : t(WORDS.pickup)}</button>
  </div>
  {#if sure}<button class="cancel" onclick={() => (sure = '')}>Don't send</button>{/if}
  {#if sent}<p class="done" role="status">{sent}</p>{/if}
  {#if err}<p class="err" role="alert">{err}</p>{/if}
  {#if !car.here}<p class="small soft">{car.error || 'Finding where you are… It is sent with your message when known.'}</p>{/if}
{/if}

<style>
  .three { display: flex; flex-direction: column; gap: 0.7em; }
  .three button { min-height: 72px; font-size: 1.35em; font-weight: 600; color: #fff; border: 0; border-radius: 14px; }
  .ok { background: #2e7d32; } .help { background: #c62828; } .pickup { background: #b45309; }
  .sure { outline: 4px solid var(--ink); outline-offset: 2px; }
  .cancel { min-height: 48px; margin-top: 0.4em; width: 100%; }
  .ask { background: color-mix(in srgb, var(--accent) 14%, var(--panel)); border: 1px solid var(--line); border-radius: 10px; padding: 0.6em 0.8em; margin-bottom: 0.7em; font-size: 1.1em; }
  .ask.late { background: #7a4b00; color: #fff; }
  .code { display: flex; flex-direction: column; gap: 0.2em; margin-bottom: 0.6em; } .code input { font-size: 1.2em; min-height: 44px; }
  .done { font-size: 1.15em; font-weight: 600; } .err { color: var(--bad); font-weight: 600; }
</style>
