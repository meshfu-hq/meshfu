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
  async function search(e: Event) {
    e.preventDefault()
    found = q.trim() ? (await attempt(() => api('/api/search?q=' + encodeURIComponent(q.trim())))) || [] : null
  }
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
      <input bind:value={q} placeholder="Search all messages" aria-label="Search all messages" oninput={() => { if (!q) found = null }} />
      <a class="small" href="/api/export?format=csv" download title="Export all messages as a CSV file">Export</a>
    </form>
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
          <span class="row"><span class="dot" style="background:{radioColor(m.radio_id)}"></span><strong class="grow ellipsis">{convTitle({ radio: m.radio_id, channel: m.channel, peer: m.peer })}</strong><span class="small soft">{clock(m.t)}</span></span>
          <span class="small soft ellipsis">{#if m.direction === 'tx'}You{:else}<NodeLink radio={m.radio_id} node={m.from_id} name={m.from_name} />{/if}: <span translate="no">{m.text}</span></span>
        </button>
      {:else}<p class="soft" style="padding:1em">No results.</p>{/each}
    {:else}
    {#each rows as r}
      <button class="thread" class:on={open(r.conv)} onclick={() => openConv(r.conv)}>
        <span class="row">
          <span class="dot" style="background:{radioColor(r.conv.radio)}" title={radioLabel(r.conv.radio)}></span>
          <strong class="grow ellipsis">{convTitle(r.conv)}</strong>
          {#if r.unread}<span class="badge">{r.unread}</span>{/if}
        </span>
        {#if paneOpt('inbox', 'preview')}
        <span class="small soft ellipsis">
          {#if r.last}{#if r.last.direction === 'tx'}You{:else}<NodeLink radio={r.last.radio_id} node={r.last.from_id} name={r.last.from_name} />{/if}: <span translate="no">{r.last.text}</span> · {ago(r.last.t)}{:else}{radioLabel(r.conv.radio)} · no messages yet{/if}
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
