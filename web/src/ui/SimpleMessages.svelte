<script lang="ts">
  // Messages, for the simple view: the conversations by name, newest first, and one conversation with a box to answer.
  // No channel numbers, signal figures or settings. Sending needs an account that may send (operator or above).
  import { app, openConv, attempt, nodeName, simpleLevel, type Conv } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { age } from '../lib/friends.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let open = $state<Conv | null>(null), text = $state(''), busy = $state(false)
  const canSend = $derived(app.me?.role !== 'viewer')
  function title(c: { radio: string; channel: number | null; peer: string | null }) {
    if (c.peer) return nodeName(c.radio, c.peer)
    const ch = app.radios.find((r) => r.id === c.radio)?.channels?.find((x: any) => x.index === c.channel)
    return ch?.name || t('Group messages')
  }
  const convs = $derived(app.threads.map((th) => ({ radio: th.radio_id, channel: th.channel, peer: th.peer, unread: th.unread || 0, last: th.last })))
  // sortable like every list: as they come (newest first), by name, by last message, by unread
  const sort = sorter<Conv & { unread: number; last: any }>('simple-convs', {
    order: { label: 'Default order', get: (c) => convs.indexOf(c), kind: 'order' },
    name: { label: 'Name', get: (c) => title(c) },
    t: { label: 'Last message', get: (c) => c.last?.t, kind: 'time' },
    unread: { label: 'Unread', get: (c) => c.unread, kind: 'number' },
  }, 'order')
  const rows = $derived(sort.sort(convs))
  async function pick(c: Conv) { open = c; text = ''; await openConv(c) }
  async function send(e: Event) {
    e.preventDefault()
    const c = open, words = text.trim()
    if (!c || !words || busy) return
    busy = true
    const to = c.peer ? { peer: c.peer } : { channel: c.channel }
    const ok = await attempt(() => simpleLevel() ? api('/api/simple/messages', 'POST', { radio: c.radio, text: words, ...to })      // an adult account (api/simple_access.py)
      : api(`/api/radios/${c.radio}/messages`, 'POST', { text: words, ...to }))
    busy = false
    if (ok) text = ''
  }
  const who = (m: any) => (m.direction === 'tx' ? t('You') : nodeName(m.radio_id, m.from_id, m.from_name || t('Someone')))
</script>

{#if !open}
  {#if !convs.length}<p class="soft">No messages yet.</p>{/if}
  {#if convs.length > 1}<div class="row"><span class="grow"></span><SortPick s={sort} /></div>{/if}
  <ul class="convs">
    {#each rows as c (c.radio + '|' + c.channel + '|' + c.peer)}
      <li><button class="conv" class:unread={c.unread} onclick={() => pick(c)}>
        <span class="row"><strong class="grow">{title(c)}</strong>{#if c.unread}<span class="badge">{t('{n} new', { n: c.unread })}</span>{/if}</span>
        {#if c.last}<span class="soft ellipsis">{#if c.last.direction === 'tx'}<span>You:</span> {/if}{#if c.last.locked}<span>🔒 Locked</span>{:else}<span translate="no">{c.last.text}</span>{/if}</span><span class="small soft">{age(c.last.t)}</span>{/if}
      </button></li>
    {/each}
  </ul>
{:else}
  <div class="row"><button class="back" onclick={() => (open = null)}>◀ All messages</button><strong class="grow center">{title(open)}</strong></div>
  <ol class="msgs">
    {#each app.messages.slice(-60) as m (m.id)}
      <li class:mine={m.direction === 'tx'}><div class="small soft">{who(m)} · {age(m.t)}</div>{#if m.locked}<div class="words">🔒 Locked</div>{:else}<div class="words" translate="no">{m.text}</div>{/if}</li>
    {/each}
  </ol>
  {#if canSend}
    <form class="answer" onsubmit={send}><textarea bind:value={text} rows="2" maxlength="200" aria-label="Your message" placeholder="Write a message"></textarea>
      <button class="primary" disabled={busy || !text.trim()}>Send</button></form>
  {:else}<p class="small soft">This account can read messages but not send them.</p>{/if}
{/if}

<style>
  .convs, .msgs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0.45em; }
  .conv { width: 100%; min-height: 56px; display: flex; flex-direction: column; align-items: stretch; gap: 0.15em; text-align: left; padding: 0.6em 0.8em; font-size: 1.05em; }
  .conv.unread { border-color: var(--accent); }
  .badge { background: var(--accent); color: #fff; border-radius: 999px; padding: 0 0.6em; font-size: 0.85em; }
  .back { min-height: 48px; } .center { text-align: center; }
  .msgs { margin: 0.6em 0; }
  .msgs li { align-self: flex-start; max-width: 88%; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 0.4em 0.7em; }
  .msgs li.mine { align-self: flex-end; background: color-mix(in srgb, var(--accent) 14%, var(--panel)); }
  .words { font-size: 1.1em; overflow-wrap: anywhere; white-space: pre-wrap; }
  .answer { display: flex; gap: 0.5em; align-items: stretch; } .answer textarea { flex: 1; font-size: 1.05em; } .answer button { min-width: 5em; min-height: 48px; }
</style>
