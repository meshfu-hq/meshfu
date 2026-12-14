<script lang="ts">
  // The simple view: four big buttons, Messages, Where is everyone, I'm OK or I need help, and Find. No channel
  // numbers, signal figures, presets or settings. Made for a phone first. The full view is one press away for accounts
  // allowed to use it (lib/view.svelte.ts).
  import { onMount } from 'svelte'
  import { app, signOut } from '../lib/state.svelte'
  import { t } from '../lib/i18n.svelte'
  import { api } from '../lib/api'
  import { viewOf, chooseView } from '../lib/view.svelte'
  import type { Target } from '../lib/friends.svelte'
  import SimpleMessages from './SimpleMessages.svelte'
  import SimpleWhere from './SimpleWhere.svelte'
  import SimpleOk from './SimpleOk.svelte'
  import FindPanel from './FindPanel.svelte'

  type Screen = 'home' | 'messages' | 'where' | 'ok' | 'find'
  let screen = $state<Screen>('home'), findKey = $state(''), err = $state('')
  const v = $derived(viewOf())
  const unread = $derived(app.threads.reduce((n, th) => n + (th.unread || 0), 0))
  const safetyOn = $derived(app.plugins.some((p: any) => p.id === 'safety' && p.enabled))
  let urgent = $state<any[]>([])
  async function loadUrgent() { if (safetyOn) urgent = ((await api('/api/safety/bar').catch(() => null))?.notices || []) }
  onMount(() => { loadUrgent(); const tick = setInterval(loadUrgent, 30000); return () => clearInterval(tick) })
  async function seen(n: any) { await api('/api/safety/notices/seen', 'POST', { ids: [n.id] }).catch(() => {}); urgent = urgent.filter((x) => x.id !== n.id) }

  const TITLES: Record<Screen, string> = { home: 'MeshFu', messages: 'Messages', where: 'Where is everyone', ok: "I'm OK or I need help", find: 'Get directions' }
  function find(t: Target) { findKey = t.key; screen = 'find' }
  async function full() { err = await chooseView('full') }
</script>

<div class="simple">
  <header>
    {#if screen === 'home'}<img src="/logo.svg" alt="" width="30" height="30" />{:else}<button class="back" onclick={() => { screen = 'home'; findKey = '' }} aria-label="Back">◀</button>{/if}
    <h1>{t(TITLES[screen])}</h1>
    <span class="grow"></span>
    {#if screen === 'home'}
      {#if v.may_leave}<button class="hbtn" onclick={full}>Full view</button>{/if}
      <button class="hbtn" onclick={() => signOut()} aria-label="Sign out">⏻</button>
    {/if}
  </header>
  {#if !app.online}<div class="banner bad">Not connected to MeshFu. Trying again…</div>{/if}
  {#if app.dark.on}<div class="banner dark">MeshFu is dark: no radio is connected, so messages are not sent.</div>{/if}
  {#each urgent as n (n.id)}
    <div class="banner bad" role="alert"><span class="grow">{n.text}</span><button onclick={() => seen(n)}>Seen</button></div>
  {/each}
  {#if err}<p class="err" role="alert">{err}</p>{/if}
  <main>
    {#if screen === 'home'}
      <div class="four">
        <button class="tile" onclick={() => (screen = 'messages')}><span class="ico" aria-hidden="true">💬</span>Messages{#if unread}<span class="badge">{t('{n} new', { n: unread })}</span>{/if}</button>
        <button class="tile" onclick={() => (screen = 'where')}><span class="ico" aria-hidden="true">🗺️</span>Where is everyone</button>
        <button class="tile ok" onclick={() => (screen = 'ok')}><span class="ico" aria-hidden="true">👋</span>I'm OK or I need help</button>
        <button class="tile" onclick={() => { findKey = ''; screen = 'find' }}><span class="ico" aria-hidden="true">🧭</span>Get directions</button>
      </div>
      <p class="small soft who">{app.me.name}</p>
    {:else if screen === 'messages'}<SimpleMessages />
    {:else if screen === 'where'}<SimpleWhere onfind={find} />
    {:else if screen === 'ok'}<SimpleOk />
    {:else if screen === 'find'}<FindPanel big pick={findKey} onpicked={(x) => (findKey = x?.key || '')} />
    {/if}
  </main>
  {#if app.notice}<div class="toast" role="status">{app.notice}</div>{/if}
</div>

<style>
  .simple { display: flex; flex-direction: column; height: 100%; overflow-y: auto; background: var(--bg); font-size: 1.05rem; }
  header { display: flex; align-items: center; gap: 0.5em; background: var(--head); color: var(--head-ink); padding: 0.4em 0.7em; position: sticky; top: 0; z-index: 5; }
  h1 { font-size: 1.2em; margin: 0; font-weight: 600; }
  .back, .hbtn { min-height: 44px; min-width: 44px; background: transparent; color: var(--head-ink); border-color: color-mix(in srgb, var(--head-ink) 40%, transparent); }
  .back { font-size: 1.2em; }
  main { padding: 0.8em; max-width: 40em; width: 100%; margin: 0 auto; box-sizing: border-box; display: flex; flex-direction: column; gap: 0.6em; }
  .four { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7em; }
  .tile { min-height: 9.5em; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.4em; font-size: 1.2em; font-weight: 600; border-radius: 16px; position: relative; padding: 0.6em; text-align: center; }
  .tile.ok { background: #2e7d32; color: #fff; border: 0; }
  .ico { font-size: 2.2em; line-height: 1; }
  .badge { background: var(--accent); color: #fff; border-radius: 999px; padding: 0 0.6em; font-size: 0.75em; }
  .who { text-align: center; }
  .banner { display: flex; gap: 0.6em; align-items: center; padding: 0.6em 0.9em; color: #fff; font-weight: 600; }
  .banner.bad { background: #a11; } .banner.dark { background: #000; } .banner button { min-height: 44px; }
  .err { color: var(--bad); font-weight: 600; padding: 0 0.8em; }
  .toast { position: fixed; bottom: 1em; left: 50%; transform: translateX(-50%); background: var(--head); color: var(--head-ink); padding: 0.6em 1em; border-radius: 8px; max-width: 90vw; z-index: 50; }
  @media (min-width: 700px) { .tile { min-height: 11em; } }
</style>
