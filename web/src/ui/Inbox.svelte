<script lang="ts">
  import NodeLink from './NodeLink.svelte'
  import { app, openConv, convTitle, radioColor, radioLabel, nodeName, ago, attempt, clock, type Conv } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, paneOpt } from '../lib/prefs.svelte'
  import Chat from './Chat.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  // the conversations, and the search results, sort by any of what they show
  const sender = (m: any) => (!m ? null : m.direction === 'tx' ? 'You' : nodeName(m.radio_id, m.from_id, m.from_name))
  const convSort = sorter<{ conv: Conv; last: any; unread: number }>('inbox-conversations', {
    recent: { label: 'Last message', get: (r) => r.last?.t, kind: 'time' },
    name: { label: 'Name', get: (r) => convTitle(r.conv) },
    radio: { label: 'Radio', get: (r) => radioLabel(r.conv.radio) },
    unread: { label: 'Unread', get: (r) => r.unread > 0, kind: 'flag' },
    sender: { label: 'Last sender', get: (r) => sender(r.last) },
  }, 'recent')
  const foundSort = sorter<any>('inbox-search', {
    t: { label: 'Time', get: (m) => m.t, kind: 'time' },
    conv: { label: 'Conversation', get: (m) => convTitle({ radio: m.radio_id, channel: m.channel, peer: m.peer }) },
    radio: { label: 'Radio', get: (m) => radioLabel(m.radio_id) },
    sender: { label: 'Sender', get: sender },
    text: { label: 'Text', get: (m) => m.text },
  }, 't')
  // every channel of every radio is a conversation, even before anything is said on it
  const rows = $derived.by(() => {
    const out: { conv: Conv; last: any; unread: number }[] = app.threads.map((t) => ({ conv: { radio: t.radio_id, channel: t.channel, peer: t.peer }, last: t.last, unread: t.unread }))
    for (const r of app.radios) for (const c of r.channels)
      if (!out.some((o) => o.conv.radio === r.id && !o.conv.peer && o.conv.channel === c.index)) out.push({ conv: { radio: r.id, channel: c.index, peer: null }, last: null, unread: 0 })
    return convSort.sort(out.filter((o) => !prefs.hiddenRadios.includes(o.conv.radio) && (o.last || paneOpt('inbox', 'empty'))))
  })
  let q = $state(''), found = $state<any[] | null>(null)
  // search through everything kept (meshfu/services/history.py): words, and a person, network, dates or route
  let more = $state(false), fPerson = $state(''), fNet = $state(''), fFrom = $state(''), fTo = $state(''), fRoute = $state('')
  const nets = $derived([...new Set(app.radios.map((r: any) => r.protocol as string))])
  const netName = (p: string) => (app.radios.find((r: any) => r.protocol === p) as any)?.about?.title || p
  const filtered = $derived(!!(fPerson || fNet || fFrom || fTo || fRoute))
  async function search(e?: Event) {
    e?.preventDefault()
    const p: string[] = []
    if (q.trim()) p.push('q=' + encodeURIComponent(q.trim()))
    if (fPerson) p.push('person=' + encodeURIComponent(fPerson))
    if (fNet) p.push('network=' + encodeURIComponent(fNet))
    if (fFrom) p.push('since=' + new Date(fFrom + 'T00:00').getTime() / 1000)
    if (fTo) p.push('until=' + (new Date(fTo + 'T00:00').getTime() / 1000 + 86400))
    if (fRoute) p.push('route=' + fRoute)
    found = p.length ? (await attempt(() => api('/api/search?' + p.join('&')))) || [] : null
  }
  function clearFilters() { fPerson = fNet = fFrom = fTo = fRoute = ''; if (!q.trim()) found = null; else search() }
  // radios whose nodes are addresses a person types (a phone number, a call sign): a conversation can be started with one not yet heard
  const typed = $derived(app.radios.filter((r: any) => (r.protocol === 'sms' || r.protocol === 'aprs') && (r.about?.capabilities || []).includes('direct')))
  let toRadio = $state(''), toWhom = $state('')
  function start(e: Event) {
    e.preventDefault()
    const r = typed.find((x: any) => x.id === toRadio) || typed[0], who = r?.protocol === 'sms' ? toWhom.replace(/[\s().-]/g, '') : toWhom.trim().toUpperCase()
    if (!r || !who) return
    openConv({ radio: r.id, channel: null, peer: who }); toWhom = ''
  }
  const open = (c: Conv) => app.conv && app.conv.radio === c.radio && app.conv.peer === c.peer && app.conv.channel === c.channel
</script>

<div class="inbox" class:has={!!app.conv}>
  <aside>
    <form class="row search" onsubmit={search}>
      <input bind:value={q} placeholder="Search all messages" aria-label="Search all messages" oninput={() => { if (!q && !filtered) found = null }} />
      <button type="button" class="small" class:on={filtered} aria-expanded={more} onclick={() => (more = !more)} title="Search by person, network, date or route">Filters</button>
      <button type="button" class="small" onclick={() => { app.settingsTab = 'history'; app.tab = 'look' }} title="History levels, and export of history and contacts">Export</button>
    </form>
    {#if more}
      <form class="filters small" onsubmit={search}>
        <label>Person <select bind:value={fPerson}><option value="">Anyone</option>{#each app.people as p (p.id)}<option value={String(p.id)} translate="no">{p.name}</option>{/each}</select></label>
        <label>Network <select bind:value={fNet}><option value="">Any network</option>{#each nets as n}<option value={n}>{netName(n)}</option>{/each}</select></label>
        <label>From <input type="date" bind:value={fFrom} /></label>
        <label>To <input type="date" bind:value={fTo} /></label>
        <label>Route <select bind:value={fRoute}><option value="">Any route</option><option value="direct">Direct, no hops</option><option value="relayed">Through other nodes</option><option value="mqtt">Over the internet (MQTT)</option><option value="bridged">Bridged from another radio</option></select></label>
        <div class="row"><button class="primary">Search</button><button type="button" onclick={clearFilters}>Clear filters</button></div>
      </form>
    {/if}
    {#if typed.length}
      <form class="row search" onsubmit={start}>
        {#if typed.length > 1}<select bind:value={toRadio} aria-label="Radio" style="width:auto"><option value="">{typed[0].label || typed[0].id}</option>{#each typed.slice(1) as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select>{/if}
        <input bind:value={toWhom} placeholder="Phone number or call sign" aria-label="Phone number or call sign" translate="no" /><button disabled={!toWhom.trim()}>Write</button>
      </form>
    {/if}
    {#if found ? found.length > 1 : rows.length > 1}<div class="row sorts">{#if found}<SortPick s={foundSort} />{:else}<SortPick s={convSort} />{/if}</div>{/if}
    {#if found}
      {#each foundSort.sort(found) as m (m.id)}
        <button class="thread" onclick={() => openConv({ radio: m.radio_id, channel: m.peer ? null : m.channel, peer: m.peer })}>
          <span class="row"><span class="dot" style="background:{radioColor(m.radio_id)}"></span><strong class="grow ellipsis">{#if m.peer}<NodeLink radio={m.radio_id} node={m.peer} />{:else}{convTitle({ radio: m.radio_id, channel: m.channel, peer: m.peer })}{/if}</strong><span class="small soft">{clock(m.t)}</span></span>
          <span class="small soft ellipsis">{#if m.direction === 'tx'}You{:else}<NodeLink radio={m.radio_id} node={m.from_id} name={m.from_name} />{/if}: <span translate="no">{m.text}</span></span>
        </button>
      {:else}<p class="soft" style="padding:1em">No results.</p>{/each}
    {:else}
    {#each rows as r}
      <button class="thread" class:on={open(r.conv)} onclick={() => openConv(r.conv)}>
        <span class="row">
          <span class="dot" style="background:{radioColor(r.conv.radio)}" title={radioLabel(r.conv.radio)}></span>
          <strong class="grow ellipsis">{#if r.conv.peer}<NodeLink radio={r.conv.radio} node={r.conv.peer} />{:else}{convTitle(r.conv)}{/if}</strong>
          {#if r.unread}<span class="badge">{r.unread}</span>{/if}
        </span>
        {#if paneOpt('inbox', 'preview')}
        <span class="small soft ellipsis">
          {#if r.last}{#if r.last.direction === 'tx'}You{:else}<NodeLink radio={r.last.radio_id} node={r.last.from_id} name={r.last.from_name} />{/if}: {#if r.last.locked}<span>🔒 Locked</span>{:else}<span translate="no">{r.last.text}</span>{/if} · {ago(r.last.t)}{:else}{radioLabel(r.conv.radio)} · no messages yet{/if}
        </span>
        {/if}
      </button>
    {:else}
      <p class="soft" style="padding:1em">No conversations yet. Add a radio under Radios.</p>
    {/each}
    {/if}
  </aside>
  <div class="pane">
    {#if app.conv}<button class="back" onclick={() => (app.conv = null)}>← Conversations</button>{/if}
    <Chat />
  </div>
</div>

<style>
  .inbox { flex: 1; display: flex; min-width: 0; min-height: 0; }
  aside { width: 20em; max-width: 40%; overflow-y: auto; border-right: 1px solid var(--line); background: var(--panel); }
  .search { padding: 0.5em; border-bottom: 1px solid var(--line); }
  .search button.on { border-color: var(--accent); }
  .filters { display: grid; grid-template-columns: max-content 1fr; gap: 0.3em 0.5em; padding: 0.5em; border-bottom: 1px solid var(--line); align-items: center; }
  .filters label { display: contents; } .filters .row { grid-column: 1 / -1; justify-content: flex-end; }
  .sorts { padding: 0.3em 0.8em; border-bottom: 1px solid var(--line); justify-content: flex-end; }
  :global(:root[data-side="right"]) .inbox { flex-direction: row-reverse; } :global(:root[data-side="right"]) aside { border-right: 0; border-left: 1px solid var(--line); }
  .thread { display: flex; flex-direction: column; gap: 0.15em; width: 100%; text-align: left; border: 0; border-bottom: 1px solid var(--line); border-radius: 0; padding: 0.6em 0.8em; background: none; }
  .thread.on { background: color-mix(in srgb, var(--accent) 14%, var(--panel)); }
  .pane { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }     /* min-height 0: the message list scrolls, not the page */
  .back { display: none; margin: 0.4em; align-self: flex-start; }
  @media (max-width: 700px) {
    aside { width: 100%; max-width: none; border: 0; }
    .inbox.has aside { display: none; }
    .inbox:not(.has) .pane { display: none; }
    .back { display: block; }
  }
</style>
