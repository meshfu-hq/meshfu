<script lang="ts">
  import NeedPlugin from './ui/NeedPlugin.svelte'
  import Lazy from './ui/Lazy.svelte'
  import { parts as panesOf, warm, fetchPart } from './lib/parts'
  import { onMount } from 'svelte'
  import { app, start, signOut, attempt, setAlerts, setChip, chime, say, simpleLevel } from './lib/state.svelte'
  import { api } from './lib/api'
  import { slots, startPagePlugins, emitToPlugins, refreshPagePlugins } from './lib/pluginsdk.svelte'
  import { taps } from './lib/state.svelte'
  import { ringing, acknowledge } from './lib/sounds.svelte'
  import CallBar from './ui/CallBar.svelte'
  import VoiceStrip from './ui/VoiceStrip.svelte'
  import Login from './ui/Login.svelte'
  import Inbox from './ui/Inbox.svelte'
  import RadioBar from './ui/RadioBar.svelte'
  import { prefs, look, arrange, dateText, timeText, paneOpt, parts, zone, zoneLabel } from './lib/prefs.svelte'
  import PaneMenu from './ui/PaneMenu.svelte'
  import { viewOf, chooseView, plainError } from './lib/view.svelte'
  import { t } from './lib/i18n.svelte'

  let ready = $state(false)
  // the top bar fits any language: when its words do not fit (French and German run longer than English), they give
  // way to their icons, then the account name goes; measured, not guessed from the window's width
  let head = $state<HTMLElement>(), squeeze = $state(0)
  $effect(() => {
    const h = head
    if (!h) return
    let busy = false
    const over = () => h.scrollWidth > h.clientWidth + 1
    const fit = () => {
      if (busy) return
      busy = true
      squeeze = 0
      requestAnimationFrame(() => {
        if (over()) squeeze = 1
        requestAnimationFrame(() => { if (squeeze && over()) squeeze = 2; busy = false })
      })
    }
    const ro = new ResizeObserver(fit)
    ro.observe(h)
    // words changed (another language, a chip, a badge); not the clock ticking
    const mo = new MutationObserver((recs) => { if (recs.some((r) => !(r.target instanceof Node && (r.target.parentElement?.closest('.now') || (r.target as Element).closest?.('.now'))))) fit() })
    mo.observe(h, { childList: true, subtree: true, characterData: true })
    fit()
    return () => { ro.disconnect(); mo.disconnect() }
  })
  fetchPart(panesOf.MapView).catch(() => {})      // the map is on most first screens: its file is asked for while the page starts
  onMount(async () => { await attempt(start); ready = true })
  // plugins' page parts: their map layers, node buttons, bars and settings (never for adult or kid accounts). Started for
  // the account signed in, also one that signs in later on this page; when that account goes (signed out, or another
  // signs in) the page reloads, as there is no way to stop them all and they must not run on for the next account
  let pluginsFor = ''
  $effect(() => {
    if (!ready) return
    const who = app.me && !simpleLevel() ? app.me.name + '\n' + app.me.role : ''
    if (pluginsFor && who !== pluginsFor) { location.reload(); return }
    if (!who || pluginsFor) return
    pluginsFor = who
    taps.add((e) => { emitToPlugins(e.kind, e.radio || '', e.data); if (e.kind === 'plugins') refreshPagePlugins() })
    startPagePlugins()
    // the other panes' files, fetched quietly once the page is up: each then opens at once, also without the server
    const later = Object.entries(panesOf).filter(([name]) => name !== 'SimpleView' && name !== 'KidsView' && (app.me?.role === 'admin' || !['Admin', 'FirstStart'].includes(name))).map(([, load]) => load)
    setTimeout(() => warm(later), 2500)
  })

  const openIncidents = $derived(app.incidents.filter((i) => i.state === 'open').length)
  const alarm = $derived(app.incidents.find((i) => i.state === 'open' && !i.seen && !i.drill && !i.mine && i.severity <= 1))
  const unread = $derived(app.threads.reduce((n, t) => n + (t.unread || 0), 0))
  $effect(() => { document.title = (unread ? `(${unread}) ` : '') + 'MeshFu' })
  // plugins whose pane is about MeshFu itself, not something to do with it: listed in the bar's last box ("System")
  const SYSTEM_PLUGINS = ['resources']
  // a bundle's plugins (SifuTAK) have a box of their own in the bar, named after the bundle; the other plugins are "Utilities"
  const bundleOf = (id?: string) => (id && id.startsWith('plugin:') && app.plugins.find((p) => p.id === id.slice(7))?.bundle) || ''
  const bundleName = (b: string) => app.plugins.find((p) => p.bundle === b)?.bundle_name || b
  const utility = (id?: string) => !!id && id.startsWith('plugin:') && !SYSTEM_PLUGINS.includes(id.slice(7)) && !bundleOf(id)
  // which box a pane is in: a bundle's, the other plugins', or MeshFu's own (the first box and the last, "System")
  const box = (id?: string) => (!id ? '' : bundleOf(id) ? 'bundle:' + bundleOf(id) : utility(id) ? 'utility' : 'own')
  // every pane there is: [name, title, icon]. Plugins that are switched on come after the built-in panes.
  const all = $derived([
    ['map', t('Map'), '🗺️'], ['inbox', t('Inbox'), '💬'], ['incident', t('Incidents'), '🚨'], ['links', t('Connections'), '🔗'], ['contacts', t('Contacts'), '👥'], ['monitor', t('Monitor'), '📡'], ['radios', t('Radios'), '📻'], ['layers', t('Map Sources'), '🗺️'],
    ...(app.radios.some((r) => (r.about?.extras || []).includes('files')) ? [['reticulum', t('Reticulum files and pages'), '📚']] : []),
    ...app.plugins.filter((p) => p.enabled && (p.source === 'built' || p.page) && p.bundle && !SYSTEM_PLUGINS.includes(p.id)).map((p) => ['plugin:' + p.id, t(p.name), p.icon || '🧩']),
    ...app.plugins.filter((p) => p.enabled && (p.source === 'built' || p.page) && !p.bundle && !SYSTEM_PLUGINS.includes(p.id)).map((p) => ['plugin:' + p.id, t(p.name), p.icon || '🧩']),
    ['mymesh', t('My mesh'), '📶'], ['help', t('Help'), '❓'],
    ...app.plugins.filter((p) => p.enabled && (p.source === 'built' || p.page) && SYSTEM_PLUGINS.includes(p.id)).map((p) => ['plugin:' + p.id, t(p.name), p.icon || '🧩']),
    ['plugins', t('Plugin manager'), '🧩'], ['look', t('Settings'), '⚙️'], ...(app.me?.role === 'admin' ? [['admin', t('Admin'), '🛡️']] : []),
  ] as [string, string, string][])
  // the left bar: the user's own order first, anything new after it; hidden items are left out (Appearance always stays)
  const ordered = $derived(arrange(all, prefs.order))
  const tabs = $derived(ordered.filter((x) => x[0] === 'look' || !prefs.hidden.includes(x[0])))
  const pinned = $derived(prefs.pinned.map((id) => all.find((x) => x[0] === id)).filter(Boolean) as [string, string, string][])
  const titleOf = (id: string) => all.find((x) => x[0] === id)?.[1] || id
  const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
  let now = $state(new Date())
  async function goDark() {
    const on = !app.dark.on
    if (on && !confirm(t('Go dark?') + '\n\n' + t('Every radio is disconnected, and told to stop transmitting where its firmware allows. Weather, online maps, web hooks and the TAK gateway stop. Scheduled and automatic messages are skipped, not saved up. MeshFu stays dark, even after a restart, until someone chooses Go live.'))) return
    const out = await attempt(() => api('/api/dark', 'POST', { on }))
    if (out) app.dark = out
  }
  // right-click on a panel (not on a text box, a link, the map itself or a plugin's frame) opens its customize menu
  let menu = $state<null | { pane: string; x: number; y: number }>(null)
  function paneMenu(e: MouseEvent, pane: string) {
    const el = e.target as HTMLElement
    if (el.closest('input, textarea, select, a, .maplibregl-map, iframe, [contenteditable], [data-own-menu]') || e.shiftKey) return
    e.preventDefault()
    menu = { pane, x: e.clientX, y: e.clientY }
  }
  const hasChips = $derived(Object.keys(app.chips).length > 0)
  // the clock ticks every second only while something on the top bar is counting
  $effect(() => { const tick = setInterval(() => (now = new Date()), hasChips ? 1000 : 5000); return () => clearInterval(tick) })
  const span = (ms: number) => { const s = Math.max(0, Math.floor(ms / 1000)), h = Math.floor(s / 3600); return (h ? h + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0') : Math.floor(s / 60)) + ':' + String(s % 60).padStart(2, '0') }
  $effect(() => {                              // a countdown that has run out sounds once, says so, and leaves the bar
    for (const [cid, c] of Object.entries(app.chips)) if (c.until && now.getTime() >= c.until) { const i = cid.indexOf(':'); setChip(cid.slice(0, i), cid.slice(i + 1), null);      // split at the first colon only: a plugin's key may hold one
      if (c.ring) chime(); say(c.label + ' finished') }
  })
  let drawer = $state(false)                 // on a narrow screen the left bar slides over the page
  // the same width as the CSS below: there the closed drawer is off screen, so it is also kept out of the Tab order
  const phone = window.matchMedia('(max-width: 800px)')
  let narrow = $state(phone.matches), sideNav = $state<HTMLElement>()
  onMount(() => { const f = () => (narrow = phone.matches); phone.addEventListener('change', f); return () => phone.removeEventListener('change', f) })
  $effect(() => { if (drawer && narrow) requestAnimationFrame(() => sideNav?.querySelector<HTMLElement>('.items button')?.focus()) })
  const lightNow = $derived(look.theme === 'light' || look.theme === 'contrast')
  function flipTheme() { prefs.theme = lightNow ? 'dark' : 'light'; prefs.themeChosen = true }
  // one pane at a time, or with "Side by side" up to four across; any pane opens alone in a new browser tab through its #name
  let side = $state(localStorage.getItem('meshfu-side') === '1'), panes = $state<string[]>(JSON.parse(localStorage.getItem('meshfu-panes') || '["map","inbox"]'))
  const shownPanes = $derived((side ? panes.filter((t) => all.some((x) => x[0] === t)) : [all.some((x) => x[0] === app.tab) ? app.tab : 'map']) as string[])
  function pick(id: string) {
    drawer = false
    if (!side) { app.tab = id; return }
    if (panes.includes(id)) { closePane(id); return }
    panes = [...panes, id].slice(-4)
    app.tab = id
  }
  // closing a pane: the one in front moves to a pane still open (else the rule below would bring the closed one back)
  function closePane(id: string) {
    if (panes.length < 2) return
    panes = panes.filter((t) => t !== id)
    if (app.tab === id) app.tab = panes[panes.length - 1]
  }
  // the columns' widths, as shares of the row, kept per pane on this device; the bar between two columns moves
  let widths = $state<Record<string, number>>(JSON.parse(localStorage.getItem('meshfu-pane-widths') || '{}'))
  $effect(() => { localStorage.setItem('meshfu-pane-widths', JSON.stringify(widths)) })
  const share = (t: string) => (widths[t] > 0 ? widths[t] : 1)
  function resize(e: PointerEvent, left: string, right: string) {
    const bar = e.currentTarget as HTMLElement, l = bar.previousElementSibling as HTMLElement, r = bar.nextElementSibling as HTMLElement
    if (!l || !r) return
    e.preventDefault()
    bar.setPointerCapture(e.pointerId)
    const x0 = e.clientX, lw = l.getBoundingClientRect().width, rw = r.getBoundingClientRect().width, sum = share(left) + share(right), min = 180
    const move = (ev: PointerEvent) => {
      const nl = Math.max(min, Math.min(lw + rw - min, lw + ev.clientX - x0))
      widths = { ...widths, [left]: (sum * nl) / (lw + rw), [right]: (sum * (lw + rw - nl)) / (lw + rw) }
    }
    const up = () => { bar.removeEventListener('pointermove', move); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up) }
    bar.addEventListener('pointermove', move); bar.addEventListener('pointerup', up); bar.addEventListener('pointercancel', up)
  }
  function evenWidths() { const w = { ...widths }; for (const t of shownPanes) delete w[t]; widths = w }
  // a page opened at #pane (for example "Open in new tab") shows that pane alone, but that is not saved as this device's
  // choice; choosing Side by side in that tab is
  let sideByHash = false
  $effect(() => { side; if (!sideByHash) localStorage.setItem('meshfu-side', side ? '1' : '0'); localStorage.setItem('meshfu-panes', JSON.stringify(panes)) })
  $effect(() => { if (side && !panes.includes(app.tab)) panes = [...panes, app.tab].slice(-4) })      // a jump made inside a pane (for example "Message" on the map) brings its pane in
  const fromHash = () => { const h = decodeURIComponent(location.hash.slice(1)); if (h && /^[a-z]+(:[A-Za-z0-9_-]{1,24})?$/.test(h)) { if (side) sideByHash = true; side = false; app.tab = h === 'plan' ? 'plugin:plan' : h } }
  onMount(() => { fromHash(); window.addEventListener('hashchange', fromHash) })
  // the address follows the open pane (one pane at a time), so a reload reopens it and the logo's #map link always works
  $effect(() => { const h = side ? '' : '#' + app.tab; if (location.hash !== h) history.replaceState(history.state, '', location.pathname + location.search + h) })
  const left = $derived(app.me?.expires ? Math.max(0, Math.round((app.me.expires - Date.now() / 1000) / 60)) : 0)
</script>

{#if !ready}
  <p class="soft" style="padding:2em">Loading…</p>
{:else if !app.config}
  <div class="away card">
    <h2>MeshFu</h2>
    <p>Can't reach the server. This device may be offline, or the server may be stopped.</p>
    <p><button class="primary" onclick={async () => { ready = false; await attempt(start); ready = true }}>Try again</button></p>
  </div>
{:else if !app.me}
  <Login />
{:else if viewOf().mode === 'simple'}
  <Lazy load={panesOf.SimpleView} />
{:else if viewOf().mode === 'kids'}
  <Lazy load={panesOf.KidsView} />
{:else}
  <div class="shell">
    <header bind:this={head} class:tight={squeeze >= 1} class:tighter={squeeze >= 2}>
      <button class="plain burger" onclick={() => { if (narrow) drawer = !drawer; else prefs.navOpen = !prefs.navOpen }}
        aria-label={narrow ? (drawer ? 'Close menu' : 'Open menu') : prefs.navOpen ? 'Collapse sidebar' : 'Expand sidebar'} aria-expanded={narrow ? drawer : prefs.navOpen} title="Expand or collapse the sidebar">☰</button>
      <a class="brand" href="#map" aria-label="MeshFu"><img src="/logo.svg" alt="" width="30" height="30" /><span class="wordmark" translate="no"><span class="w1">Mesh</span><span class="w2">Fu</span></span></a>
      <nav class="top" aria-label="Pinned">
        {#each pinned as [id, title, icon]}
          <button class:on={side ? panes.includes(id) : app.tab === id} onclick={() => pick(id)} title={title}>
            <span aria-hidden="true">{icon}</span><span class="word">{title}</span>{#if id === 'inbox' && unread}<span class="badge">{unread}</span>{/if}{#if id === 'incident' && openIncidents}<span class="badge" style="background:var(--bad)">{openIncidents}</span>{/if}
          </button>
        {/each}
      </nav>
      <span class="grow"></span>
      {#if !side}<button class="plain" onclick={(e) => { const r = e.currentTarget.getBoundingClientRect(); menu = { pane: shownPanes[0], x: r.right - 290, y: r.bottom + 4 } }} title={t('Customize this panel (or right-click the panel)')} aria-label={t('Customize this panel')}>⋯</button>{/if}
      {#if app.me.role !== 'viewer'}
        <button class="plain darkbtn" class:on={app.dark.on} onclick={goDark} disabled={app.dark.busy} title={app.dark.on ? t('MeshFu is dark. Reconnect radios and resume internet use.') : t('Disconnect every radio, silence them where possible, and stop all internet use.')}>
          {#if app.dark.busy}…{:else}<span aria-hidden="true">🌑</span> <span class="dword">{app.dark.on ? t('Go live') : t('Go dark')}</span>{/if}</button>
      {/if}
      {#each Object.entries(app.chips) as [cid, c] (cid)}
        <button class="plain chipbtn" onclick={() => pick('plugin:' + c.plugin)} title={t('Open {name}', { name: c.label })}>
          <span aria-hidden="true">{app.plugins.find((p) => p.id === c.plugin)?.icon || '🧩'}</span>
          <span class="word">{c.label}</span><span class="tab">{c.until ? span(c.until - now.getTime()) : c.since ? span(now.getTime() - c.since) : c.text || ''}</span>
        </button>
      {/each}
      {#if prefs.topClock}<span class="now" title={t('Day, date and time on this device')}>{t(DAYS[parts(now).wd])} {dateText(now)} {timeText(now)}{zone() ? ' ' + zoneLabel(now) : ''}</span>{/if}
      {#if !app.online}<span class="chip" style="background:var(--bad)">{t('Not connected to the server')}</span>{/if}
      <button class="plain" onclick={() => (app.showLocation = true)} title="Server location">
        📍 <span class="word">{app.location?.fix ? ({ gpsd: 'GPS', nmea: 'NMEA', modem: 'Modem', radio: 'Radio', browser: 'Device', fixed: 'Fixed' } as Record<string, string>)[app.location.fix.source] : 'No position'}</span>
      </button>
      <select class="alerts" value={app.alerts} onchange={(e) => setAlerts(e.currentTarget.value as any)} aria-label="Alerts" title="Sound and notifications for new messages">
        <option value="off">🔕 No alerts</option><option value="private">🔔 Direct and private</option><option value="all">🔔 All messages</option>
      </select>
      <!-- on a phone these are in the ☰ menu instead (its account part below), as in an app -->
      <button class="plain acct" onclick={flipTheme} title={t('Switch between light and dark')} aria-label={t('Switch between light and dark')}>{lightNow ? '🌙' : '☀️'}</button>
      <button class="plain acct" onclick={() => (app.showIdea = true)} title="Suggest a feature" aria-label="Suggest a feature">💡</button><button class="plain acct" onclick={() => (app.showBug = true)} title="Report a bug" aria-label="Report a bug">🐞</button>
      <span class="who small acct">{app.me.name} · {app.me.role}</span>
    </header>
    {#if prefs.radioBar}<RadioBar />{/if}
    <VoiceStrip />
    {#if app.dark.on}
      <div class="banner darkbanner">
        <strong>{t('DARK')}</strong>
        <span class="grow">{t('No radio is connected and nothing is fetched from the internet. Messages are not sent.')}
          {#if app.dark.report?.length}<details class="small"><summary>{t('What was done to each radio')}</summary>{#each app.dark.report as line}<div>{line}</div>{/each}</details>{/if}</span>
        {#if app.me.role !== 'viewer'}<button onclick={goDark} disabled={app.dark.busy}>{t('Go live')}</button>{/if}
      </div>
    {/if}
    {#if app.stale}
      <div class="banner"><span class="grow">{t('MeshFu was updated on the server. Reload to get the new version; some things will not work until you do.')}</span><button onclick={() => location.reload()}>{t('Reload')}</button></div>
    {/if}
    {#if app.me.kind === 'breakglass'}
      <div class="banner">Emergency access. This session ends in {left} min and its use is recorded in the audit log.</div>
    {/if}
    {#if app.me.glass_unreviewed}
      <div class="banner">
        <span>{app.me.glass_unreviewed === 1 ? t('Emergency access was used once since the last review.') : t('Emergency access was used {n} times since the last review.', { n: app.me.glass_unreviewed })}</span> <span>See the audit log under Admin.</span>
        <button onclick={async () => { await attempt(() => api('/api/audit/glass-reviewed', 'POST')); app.me.glass_unreviewed = 0 }}>Mark reviewed</button>
      </div>
    {/if}
    {#if alarm}
      <div class="banner alarm">🚨 {alarm.words}{alarm.text ? ' — “' + alarm.text + '”' : ''}
        <button onclick={() => (app.tab = 'incident')}>Open incidents</button></div>
    {/if}
    <div class="body">
      {#if drawer}<button class="shade" aria-label="Close menu" onclick={() => (drawer = false)}></button>{/if}
      <nav class="side" class:narrow={!prefs.navOpen} class:drawer aria-label="Main" bind:this={sideNav} inert={narrow && !drawer}>
        <div class="items">
          {#each tabs as [id, title, icon], i (id)}
            <!-- the bar's boxes: MeshFu's own panes, a box for each bundle (SifuTAK), the other plugins ("Utilities"), then
                 what runs MeshFu itself ("System": the last box, when nothing but its own panes follows). A box is named
                 where it first begins; the bundle's name is a name, so it is not translated -->
            {#if i && box(id) !== box(tabs[i - 1][0])}
              <div class="sep">{#if box(id) === 'utility'}{#if !tabs.slice(0, i).some((x) => utility(x[0]))}<span class="word boxname">{t('Utilities')}</span>{/if}
                {:else if box(id) === 'own'}{#if !tabs.slice(i).some((x) => box(x[0]) !== 'own')}<span class="word boxname">{t('System')}</span>{/if}
                {:else if !tabs.slice(0, i).some((x) => box(x[0]) === box(id))}<span class="word boxname" translate="no">{bundleName(bundleOf(id))}</span>{/if}</div>
            {/if}
            <button class:on={side ? panes.includes(id) : app.tab === id} onclick={() => pick(id)} title={title} aria-current={app.tab === id ? 'page' : undefined}>
              <span class="icon" aria-hidden="true">{icon}</span><span class="word grow ellipsis">{title}</span>
              {#if id === 'inbox' && unread}<span class="badge">{unread}</span>{/if}{#if id === 'incident' && openIncidents}<span class="badge" style="background:var(--bad)">{openIncidents}</span>{/if}
            </button>
          {/each}
        </div>
        <label class="sidebox small" title="Show up to four panes side by side"><input type="checkbox" bind:checked={side} onchange={() => (sideByHash = false)} style="width:auto" /> <span class="word">{t('Side by side')}</span></label>
        <!-- the account part of the menu, on a phone only: on a wider screen these are in the top bar -->
        <div class="account">
          <div class="small soft ellipsis">{app.me.name} · {app.me.role}</div>
          <button onclick={() => { flipTheme(); drawer = false }}><span class="icon" aria-hidden="true">{lightNow ? '🌙' : '☀️'}</span><span class="word">{lightNow ? t('Dark colors') : t('Light colors')}</span></button>
          <button onclick={() => { app.showIdea = true; drawer = false }}><span class="icon" aria-hidden="true">💡</span><span class="word">{t('Suggest a feature')}</span></button>
          <button onclick={() => { app.showBug = true; drawer = false }}><span class="icon" aria-hidden="true">🐞</span><span class="word">{t('Report a bug')}</span></button>
        </div>
        <!-- the simple view: four big buttons (lib/view.svelte.ts); back here with its "Full view" button -->
        <button class="simplebtn" onclick={async () => { drawer = false; plainError(await chooseView('simple')) }} title={t('Four big buttons: messages, where everyone is, I\'m OK, get directions')}><span class="icon" aria-hidden="true">🔲</span><span class="word">{t('Simple view')}</span></button>
        <!-- MeshFu is free; this opens the project's Ko-fi page in a new tab (nothing is fetched until it is clicked) -->
        <a class="support small" href="https://ko-fi.com/X3U521F6CP" target="_blank" rel="noopener noreferrer" title={t('Support MeshFu on Ko-fi')}><span class="icon" aria-hidden="true">☕</span><span class="word">{t('Support MeshFu')}</span></a>
        <!-- signing out, at the very bottom of the menu on every screen -->
        <button class="signout" onclick={() => { drawer = false; signOut() }} title={t('Sign out')} aria-label={t('Sign out')}><span class="icon" aria-hidden="true">⏻</span><span class="word">{t('Sign out')}</span></button>
      </nav>
      <div class="mainwrap">
      <!-- plugins' strips (a check-in due, a call for help): full width, above the panes -->
      {#each Object.values(slots.bars) as b (b.plugin + b.id)}
        <div class="plugbar {b.tone}" role="status"><span class="grow">{b.text}</span>{#each b.buttons as x}<button onclick={() => { try { b.press(x.id) } catch {} }}>{x.label}</button>{/each}</div>
      {/each}
      <main>
        {#each shownPanes as t, i (t)}
          {#if i > 0}<div class="divider" role="separator" aria-orientation="vertical" aria-label="Drag to change the columns' widths; double-click to make them even" title="Drag to change the widths; double-click to make them even"
            onpointerdown={(e) => resize(e, shownPanes[i - 1], t)} ondblclick={evenWidths}></div>{/if}
          <section class="pane" class:several={shownPanes.length > 1} class:dense={!!paneOpt(t, 'dense')} role="group" aria-label={titleOf(t)} oncontextmenu={(e) => paneMenu(e, t)}
            style="{shownPanes.length > 1 ? `flex:${share(t)} 1 0;` : ''}font-size:{paneOpt(t, 'size')}em;{paneOpt(t, 'tint') === 'panel' ? 'background:var(--panel);' : paneOpt(t, 'tint') === 'accent' ? 'background:color-mix(in srgb, var(--accent) 7%, var(--bg));' : ''}">
            {#if shownPanes.length > 1}
              <div class="panehead small"><strong>{titleOf(t)}</strong><span class="grow"></span>
                <button onclick={(e) => { const r = e.currentTarget.getBoundingClientRect(); menu = { pane: t, x: r.right - 290, y: r.bottom + 4 } }} title="Customize this panel" aria-label="Customize this panel">⋯</button>
                <a href={'#' + t} target="_blank" rel="noopener">Open in new tab</a><button onclick={() => closePane(t)} aria-label="Close pane" title="Close this pane">×</button></div>
            {/if}
            <div class="panebody">
              {#if t === 'map'}<Lazy load={panesOf.MapView} />{:else if t === 'inbox'}<Inbox />{:else if t === 'incident'}<Lazy load={panesOf.Incident} />{:else if t === 'links'}<Lazy load={panesOf.Links} />{:else if t === 'contacts'}<Lazy load={panesOf.Contacts} />{:else if t === 'monitor'}<Lazy load={panesOf.Monitor} />{:else if t === 'radios'}{#if app.manage}<Lazy load={panesOf.RadioDetail} />{:else}<Lazy load={panesOf.Radios} />{/if}{:else if t === 'look'}<Lazy load={panesOf.Settings} items={all} />{:else if t === 'plugins'}<Lazy load={panesOf.Plugins} />{:else if t === 'reticulum'}<Lazy load={panesOf.Reticulum} />{:else if t === 'layers'}<Lazy load={panesOf.Layers} />{:else if t === 'plugin:takserver'}<Lazy load={panesOf.TakServer} />{:else if t === 'plugin:takdevices'}<Lazy load={panesOf.TakDevices} />{:else if t === 'plugin:takadmin'}<Lazy load={panesOf.TakAdmin} base="/api/takadmin" title="TAK Server management" />{:else if t === 'plugin:otsadmin'}<Lazy load={panesOf.TakAdmin} base="/api/otsadmin" title="OpenTAKServer management" />{:else if t === 'plugin:ftsadmin'}<Lazy load={panesOf.TakAdmin} base="/api/ftsadmin" title="FreeTAKServer management" />{:else if t === 'plugin:voice'}<Lazy load={panesOf.TakAdmin} base="/api/voice" title="Voice (Mumble)" />{:else if t === 'plugin:video'}<Lazy load={panesOf.TakAdmin} base="/api/video" title="Video relay (MediaMTX)" />{:else if t === 'plugin:provision'}<Lazy load={panesOf.Provision} />{:else if t === 'plugin:groups'}<Lazy load={panesOf.NodeGroups} />{:else if t === 'plugin:takstress'}<Lazy load={panesOf.TakStress} />{:else if t.startsWith('plugin:') && app.plugins.some((p) => p.id === t.slice(7) && p.source !== 'built' && !p.frame)}<Lazy load={panesOf.PluginPane2} id={t.slice(7)} />{:else if t.startsWith('plugin:')}<Lazy load={panesOf.PluginPane} id={t.slice(7)} />{:else if t === 'admin'}<Lazy load={panesOf.Admin} />{:else if t === 'help'}<Lazy load={panesOf.Help} />{:else if t === 'mymesh'}<Lazy load={panesOf.MyMesh} />{/if}
            </div>
          </section>
        {/each}
      </main>
      </div>
      {#if app.me?.role === 'admin'}<Lazy load={panesOf.FirstStart} />{/if}
    </div>
    {#if menu}<PaneMenu pane={menu.pane} title={titleOf(menu.pane)} x={menu.x} y={menu.y} close={() => (menu = null)} />{/if}
    {#if app.nodeBox}<Lazy load={panesOf.NodeBox} />{/if}
    {#if app.showLocation}<Lazy load={panesOf.LocationBox} />{/if}
    {#if app.showBug}<Lazy load={panesOf.BugReport} />{/if}
    {#if app.showIdea}<Lazy load={panesOf.FeatureIdea} />{/if}
    {#if app.notice}<div class="toast" role="status">{app.notice}</div>{/if}
    <CallBar />
    {#if ringing.list.length}
      <div class="ringing" role="alert">
        {#each ringing.list as r (r.event)}<div class="row"><span class="grow">🔔 <b>{r.title}</b>{r.detail ? ': ' + r.detail : ''}</span><button class="primary" onclick={() => acknowledge(r.event)}>Acknowledge</button></div>{/each}
        {#if ringing.list.length > 1}<button onclick={() => acknowledge()}>Acknowledge all</button>{/if}
      </div>
    {/if}
  </div>
{/if}

<NeedPlugin />
<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && drawer) drawer = false }} />

<style>
  .shell { display: flex; flex-direction: column; height: 100%; }
  .away { max-width: 26em; margin: 4em auto; }
  header { display: flex; align-items: center; gap: 0.6em; background: var(--head); color: var(--head-ink); padding: 0.3em 0.6em; }
  .brand { display: flex; align-items: center; gap: 0.45em; text-decoration: none; }
  .wordmark { font: 300 1.45em Quicksand, Nunito, 'Varela Round', 'Segoe UI', system-ui, sans-serif; letter-spacing: 0.03em; }
  .w1 { color: #43b0ff; } .w2 { color: #7cc4ff; }
  :global(:root[data-theme="night"]) .w1, :global(:root[data-theme="night"]) .w2 { color: var(--head-ink); } :global(:root[data-theme="night"]) .brand img { filter: grayscale(1) brightness(0.6) sepia(1) hue-rotate(-50deg) saturate(4); }
  @media (max-width: 560px) { .wordmark { display: none; } }
  .burger { font-size: 1.2em; padding: 0.1em 0.5em; }
  nav.top { display: flex; gap: 0.2em; margin-left: 0.6em; min-width: 0; overflow: hidden; }
  nav.top button, .plain { background: transparent; border-color: transparent; color: var(--head-ink); display: flex; gap: 0.4em; align-items: center; white-space: nowrap; }
  nav.top button.on { background: rgba(255, 255, 255, 0.16); }
  .who { opacity: 0.8; white-space: nowrap; }
  .chipbtn { background: rgba(255, 255, 255, 0.14) !important; border-radius: 999px; padding: 0.15em 0.7em; } .tab { font-variant-numeric: tabular-nums; }
  .darkbtn.on { background: #000 !important; outline: 1px solid var(--head-ink); } .darkbanner { background: #000; align-items: flex-start; } .darkbanner summary { cursor: pointer; }
  .now { white-space: nowrap; font-variant-numeric: tabular-nums; }
  @media (max-width: 560px) { .now { display: none; } }
  .ico { display: none; }
  .alerts { width: auto; background: transparent; color: var(--head-ink); border-color: transparent; }
  .alerts option { color: var(--ink); background: var(--panel); }      /* the opened list follows the theme: it was dark text on a dark list in dark themes */
  .banner { background: #7a4b00; color: #fff; padding: 0.5em 0.9em; display: flex; gap: 0.5em 1em; align-items: center; flex-wrap: wrap; }
  .banner :global(.grow) { min-width: min(16em, 100%); } .banner button:not(.primary) { color: var(--ink); }      /* the banner's white text is not for a button with a light face */
  .alarm { background: #a11; font-weight: 600; }
  .body { flex: 1; min-height: 0; display: flex; position: relative; }
  nav.side { width: 13.5em; flex: none; display: flex; flex-direction: column; background: var(--panel); border-right: 1px solid var(--line); transition: width 0.12s; }
  nav.side .items { flex: 1; overflow-y: auto; padding: 0.4em; display: flex; flex-direction: column; gap: 0.15em; }
  nav.side button { display: flex; gap: 0.6em; align-items: center; text-align: left; border-color: transparent; background: transparent; padding: 0.5em 0.6em; width: 100%; }
  nav.side button:hover { background: var(--bg); }
  nav.side button.on { background: color-mix(in srgb, var(--accent) 16%, transparent); border-color: color-mix(in srgb, var(--accent) 40%, transparent); font-weight: 600; }
  .icon { width: 1.5em; text-align: center; flex: none; }
  .sep { border-top: 1px solid var(--line); margin: 0.4em 0.2em 0.1em; padding: 0.3em 0.4em 0; min-height: 0.3em; }
  .sep { flex-shrink: 0; }                       /* the bar scrolls: a box's name keeps its own line (it was squeezed onto the item below) */
  .sep .boxname { display: block; font-size: 0.72em; line-height: 1.3; text-transform: uppercase; letter-spacing: 0.08em; color: var(--soft); padding: 0.1em 0 0.15em; }
  nav.side.narrow { width: 3.4em; }
  nav.side.narrow .word { display: none; }
  nav.side.narrow button { justify-content: center; padding: 0.5em 0; position: relative; }
  nav.side.narrow .badge { position: absolute; top: 0; right: 0; font-size: 0.65em; }
  .sidebox { margin: 0; padding: 0.6em 0.9em; display: flex; gap: 0.4em; align-items: center; border-top: 1px solid var(--line); }
  .support { display: flex; gap: 0.5em; align-items: center; padding: 0.55em 0.9em; border-top: 1px solid var(--line); color: var(--soft); text-decoration: none; }
  .support:hover { color: var(--accent); background: color-mix(in srgb, var(--accent) 8%, transparent); }
  nav.side.narrow .support { justify-content: center; padding-left: 0; padding-right: 0; }
  .account { display: none; }
  nav.side .signout, nav.side .simplebtn { border-top: 1px solid var(--line); border-radius: 0; padding: 0.55em 0.9em; }
  nav.side.narrow .simplebtn { justify-content: center; padding-left: 0; padding-right: 0; }
  nav.side.narrow .signout { justify-content: center; padding-left: 0; padding-right: 0; }
  .shade { display: none; }
  .mainwrap { flex: 1; min-height: 0; min-width: 0; display: flex; flex-direction: column; }
  main { flex: 1; min-height: 0; min-width: 0; display: flex; }
  .pane { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
  .divider { flex: none; width: 6px; cursor: col-resize; background: var(--line); touch-action: none; }
  .divider:hover, .divider:active { background: color-mix(in srgb, var(--accent) 50%, var(--line)); }
  .pane.dense :global(button), .pane.dense :global(input), .pane.dense :global(select) { padding-top: 0.15em; padding-bottom: 0.15em; } .pane.dense :global(.card) { padding: 0.5em; } .pane.dense :global(td), .pane.dense :global(th) { padding-top: 0.05em; padding-bottom: 0.05em; }
  .panehead { display: flex; gap: 0.6em; align-items: center; padding: 0.2em 0.6em; background: var(--panel); border-bottom: 1px solid var(--line); } .panehead button { padding: 0 0.4em; }
  .panebody { flex: 1; min-height: 0; display: flex; }
  @media (max-width: 1100px) { nav.top .word { display: none; } }
  header.tight .word, header.tight .dword { display: none; } header.tight nav.top button, header.tight .plain { padding-left: 0.45em; padding-right: 0.45em; }
  header.tight .alerts { width: 2.8em; padding-left: 0.2em; padding-right: 0; } header.tight { gap: 0.25em; }
  header.tighter .who { display: none; }
  @media (max-width: 800px) {
    nav.side, nav.side.narrow { position: absolute; z-index: 40; top: 0; bottom: 0; left: 0; width: 14em; transform: translateX(-105%); transition: transform 0.15s; box-shadow: 2px 0 12px rgba(0, 0, 0, 0.3); }
    nav.side.drawer { transform: none; }
    nav.side.narrow .word { display: inline; } nav.side.narrow button { justify-content: flex-start; padding: 0.5em 0.6em; }
    .shade { display: block; position: absolute; inset: 0; z-index: 39; background: rgba(0, 0, 0, 0.35); border: 0; border-radius: 0; }
    .sidebox, .who, header .word { display: none; }
    .alerts { width: 2.8em; padding-left: 0.2em; padding-right: 0; } header { gap: 0.2em; } nav.top { margin-left: 0.2em; flex: 1; }
    nav.top button, .plain { padding: 0.4em 0.45em; }
    header .acct { display: none; }
    .account { display: flex; flex-direction: column; gap: 0.1em; padding: 0.4em; border-top: 1px solid var(--line); }
    .account > div { padding: 0.2em 0.6em; }
  }
  .ringing { position: fixed; top: 0.6em; left: 50%; transform: translateX(-50%); background: var(--panel); color: var(--ink); border: 2px solid #b45309; padding: 0.6em 1em; border-radius: 8px; width: min(36em, 94vw); z-index: 60; box-shadow: 0 4px 18px rgba(0,0,0,.25); display: flex; flex-direction: column; gap: 0.4em; }
  .toast { position: fixed; bottom: 1em; left: 50%; transform: translateX(-50%); background: var(--head); color: var(--head-ink); padding: 0.6em 1em; border-radius: 8px; max-width: 90vw; z-index: 50; }
  .plugbar { display: flex; flex-wrap: wrap; gap: 0.5em; align-items: center; padding: 0.35em 0.7em; border-bottom: 1px solid var(--line); background: var(--panel); flex: none; }
  .plugbar .grow { min-width: 12em; overflow-wrap: anywhere; }
  .plugbar.warn { border-left: 4px solid #c88a00; } .plugbar.bad { border-left: 4px solid var(--bad); } .plugbar.ok { border-left: 4px solid var(--ok); } .plugbar.info { border-left: 4px solid var(--accent); }
</style>
