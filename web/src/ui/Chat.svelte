<script lang="ts">
  import { slots, annotate } from '../lib/pluginsdk.svelte'
  import NodeLink from './NodeLink.svelte'
  import { tick } from 'svelte'
  import { app, attempt, say, convTitle, nodeName, radioColor, radioLabel, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, timeText, dateText } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import PttButton from './PttButton.svelte'

  let text = $state(''), busy = $state(false), box: HTMLDivElement | undefined = $state()
  let replyTo = $state<any>(null), picking = $state<number | null>(null)
  // a draft is kept per conversation in this browser, so a half-typed line survives a look elsewhere
  const draftKey = (c: any) => 'meshfu-draft-' + c.radio + '|' + (c.peer ?? c.channel)
  let draftOf = ''
  $effect(() => { if (conv && draftKey(conv) !== draftOf) { draftOf = draftKey(conv); text = localStorage.getItem(draftOf) || ''; replyTo = null } })
  $effect(() => { if (draftOf) { if (text) localStorage.setItem(draftOf, text); else localStorage.removeItem(draftOf) } })
  let later = $state(false), when = $state(''), every = $state(0)
  const mine = $derived(app.scheduled.filter((r) => conv && r.radio_id === conv.radio && (conv.peer ? r.peer === conv.peer : r.peer == null && r.channel === conv.channel)))
  // the scheduled messages sort by any of what they show; first by when they go next, as the server lists them
  const schedSort = sorter<any>('chat-scheduled', {
    at: { label: 'Send time', get: (r) => r.at, kind: 'time' },
    every: { label: 'Repeat interval', get: (r) => r.every_s || null, kind: 'number' },
    off: { label: 'Off', get: (r) => !r.enabled, kind: 'flag' },
    text: { label: 'Message', get: (r) => r.text },
  }, 'at', 'asc')
  const schedWhen = (r: any) => (r.enabled ? (r.every_s ? `Every ${Math.round(r.every_s / 60)} min, next ${clock(r.at)}` : `At ${clock(r.at)}`) : r.last_result || 'Off')
  async function schedule() {
    if (!conv || !text.trim()) return
    const at = when ? new Date(when).getTime() / 1000 : 0
    if (!at && !every) return
    const out = await attempt(() => api('/api/scheduled', 'POST', { radio: conv.radio, text, at, every_s: every, ...(conv.peer ? { peer: conv.peer } : { channel: conv.channel }) }))
    if (out) { text = ''; later = false; when = ''; every = 0 }
  }
  async function saveMacro() { if (text.trim()) { const out = await attempt(() => api('/api/macros/mine', 'PUT', { macros: [...app.myMacros, text.trim()] })); if (out) { app.myMacros = out; say('Saved to your quick responses.') } } }
  const quick = $derived([...app.myMacros, ...app.macros.filter((m) => !app.myMacros.includes(m))])
  const QUICK = ['👍', '❤️', '😂', '👀', '✅', '❌', '🙏', '🚩']
  // a reaction is a message that answers another one with a single emoji: shown under its target, not as a line of its own
  const reactions = $derived.by(() => {
    const by: Record<string, Record<string, string[]>> = {}
    for (const m of app.messages) if (m.emoji && m.reply_to) ((by[m.reply_to] ||= {})[m.text] ||= []).push(m.direction === 'tx' ? 'You' : nodeName(m.radio_id, m.from_id, m.from_name))
    return by
  })
  const allLines = $derived(app.messages.filter((m) => !(m.emoji && m.reply_to)))
  const lines = $derived(prefs.msgLimit > 0 ? allLines.slice(-prefs.msgLimit) : allLines)      // the newest ones, when this device limits how many are shown
  const quoted = (m: any) => (m.reply_to ? app.messages.find((x) => x.packet_id === m.reply_to) : null)
  const conv = $derived(app.conv)
  // plugins' notes under received messages (a translation, for example) and their tools beside the message box
  $effect(() => { void slots.annotators.length; annotate(app.messages.slice(-40)) })
  async function useTool(t: any, choice: string) {
    if (!text.trim()) return
    try { const out = await t.run(text, choice); if (out && out !== text) { text = out; say('Changed by ' + t.label + '. Check it before sending.') } }
    catch (e: any) { say(e?.message || String(e)) }
  }
  // quick responses can hold fields in braces that are filled in when the response is inserted:
  //   {node} {hops} {snr} {rssi}  from the message being replied to (or the last one received here)
  //   {town} {coords} {time} {date} {me}  from this server: nearest place, position, the clock, this radio's name
  const FIELD = /[{<]\s*(node|name|hops|snr|rssi|town|coords|position|time|date|me)\s*[}>]/gi
  async function fillQuick(template: string) {
    if (!FIELD.test(template)) { FIELD.lastIndex = 0; text = template; return }
    FIELD.lastIndex = 0
    const m = replyTo || [...app.messages].reverse().find((x) => x.direction === 'rx')
    const fix = app.location?.fix
    let town = ''
    if (/[{<]\s*town\s*[}>]/i.test(template) && fix) town = ((await api(`/api/places/near?lat=${fix.lat}&lon=${fix.lon}&limit=1&km=50`).catch(() => []))[0]?.name) || ''
    const now = new Date()
    const value: Record<string, string> = {
      node: m ? nodeName(m.radio_id, m.from_id, m.from_name) : '', name: m ? nodeName(m.radio_id, m.from_id, m.from_name) : '',
      hops: m?.hops == null ? '' : m.hops === 0 ? 'direct' : m.hops + (m.hops === 1 ? ' hop' : ' hops'), snr: m?.snr == null ? '' : m.snr + ' dB', rssi: m?.rssi == null ? '' : m.rssi + ' dBm',
      town, coords: fix ? fix.lat.toFixed(5) + ', ' + fix.lon.toFixed(5) : '', position: fix ? fix.lat.toFixed(5) + ', ' + fix.lon.toFixed(5) : '',
      time: timeText(now), date: dateText(now), me: conv ? app.my[conv.radio]?.name || '' : '',
    }
    const missing: string[] = []
    text = template.replace(FIELD, (_all, k) => { const v = value[k.toLowerCase()]; if (!v) missing.push(k.toLowerCase()); return v || '?' })
    if (missing.length) say('Could not fill in: ' + [...new Set(missing)].join(', ') + '. Check the message before sending.')
  }
  function addCoords() {
    const fix = app.location?.fix
    if (!fix) { say('This server has no position.'); return }
    text = (text ? text.replace(/\s+$/, '') + ' ' : '') + fix.lat.toFixed(5) + ', ' + fix.lon.toFixed(5)
  }
  const radio = $derived(app.radios.find((r) => r.id === conv?.radio))
  const caps = $derived(new Set<string>(radio?.about?.capabilities || []))
  const limit = $derived(radio?.about?.max_text || 200)
  const used = $derived(new TextEncoder().encode(text).length)
  const canSend = $derived(app.me.role !== 'viewer' && radio?.status?.state === 'connected')

  $effect(() => { void app.messages.length; tick().then(() => box?.scrollTo(0, box.scrollHeight)) })

  async function send(e: Event) {
    e.preventDefault()
    if (!conv || !text.trim() || used > limit) return
    busy = true
    const body: any = conv.peer ? { text, peer: conv.peer } : { text, channel: conv.channel }
    if (replyTo?.packet_id) body.reply_to = replyTo.packet_id
    const ok = await attempt(() => api(`/api/radios/${conv.radio}/messages`, 'POST', body))
    if (ok) { text = ''; replyTo = null }
    busy = false
  }
  async function react(m: any, emoji: string) {
    picking = null
    if (!conv || !m.packet_id) return
    await attempt(() => api(`/api/radios/${conv.radio}/messages`, 'POST', { text: emoji, emoji: true, reply_to: m.packet_id, ...(conv.peer ? { peer: conv.peer } : { channel: conv.channel }) }))
  }
  const again = (m: any) => { text = m.text; replyTo = null }
  // why a message was not delivered, as the radios report it (Meshtastic's routing errors), in plain words
  const WHY: Record<string, string> = {
    PKI_SEND_FAIL_PUBLIC_KEY: "Not delivered: your radio doesn't have this node's public key yet, so it can't send it a private message. Ask for its key, then send again.",
    PKI_UNKNOWN_PUBKEY: "Not delivered: the other node doesn't have your radio's key yet, so it couldn't read the message.",
    PKI_FAILED: 'Not delivered: the private encryption failed.',
    MAX_RETRANSMIT: 'Not delivered: no acknowledgement came back after several tries.',
    NO_RESPONSE: 'Not delivered: the other node did not answer.',
    TIMEOUT: 'Not delivered: it timed out.',
    NO_ROUTE: 'Not delivered: no route to that node was found.',
    NO_CHANNEL: 'Not delivered: the radio has no channel for it.',
    TOO_LARGE: 'Not delivered: the message was too large.',
    DUTY_CYCLE_LIMIT: 'Not delivered: the radio has used all the airtime it is allowed for now. Try again later.',
    RATE_LIMIT_EXCEEDED: 'Not delivered: too many messages in a short time. Wait a little and send again.',
    NOT_AUTHORIZED: 'Not delivered: the other node refused it.',
    GOT_NAK: 'Not delivered: a node on the way refused it.',
  }
  // the radio type can ask a node for its details and key (Meshtastic's "Ask for its key" tool)
  const canAsk = (rid: string) => ((app.radios.find((r) => r.id === rid) as any)?.about?.node_tools || []).some((t: any) => t[0] === 'nodeinfo')
  async function askKey(rid: string, peer: string) {
    const out = await attempt(() => api(`/api/radios/${rid}/nodes/${encodeURIComponent(peer)}/tool`, 'POST', { name: 'nodeinfo' }))
    if (out) say(out.text)
  }
  async function clearAll() {
    if (!conv || !confirm('Delete all stored messages in this conversation? Nothing is sent and the radio is not changed.')) return
    await attempt(() => api(`/api/radios/${conv.radio}/messages?` + (conv.peer ? 'peer=' + encodeURIComponent(conv.peer) : 'channel=' + conv.channel), 'DELETE'))
  }

  function mark(ack: string | null): [string, string] {
    if (!ack || ack === 'pending') return ['…', 'Waiting for the radio']
    if (ack === 'sent') return ['✓', 'Sent by the radio']
    if (ack === 'delivered') return ['✓✓', 'Delivered to the recipient']
    return ['!', ack]
  }
</script>

{#if !conv}
  <div class="empty soft">Select a conversation.</div>
{:else}
  <section class="chat">
    <div class="top row">
      <span class="via" style="background:{radioColor(conv.radio)}" title="The radio this conversation uses">{radioLabel(conv.radio)}</span>
      <strong class="grow ellipsis">{convTitle(conv)}</strong>
      <span class="soft small">{conv.peer ? 'Direct' : 'Channel'}</span>
      {#if app.me.role !== 'viewer'}<button class="small" onclick={clearAll} title="Delete stored messages">🗑</button>{/if}
    </div>
    <div class="list" bind:this={box}>
      {#each lines as m (m.id)}
        <div class="msg" class:tx={m.direction === 'tx'}>
          <div class="meta small soft">
            {#if m.direction === 'rx'}<NodeLink radio={m.radio_id} node={m.from_id} name={m.from_name} /> · {/if}{clock(m.t)}
            {#if m.direction === 'rx' && m.hops != null} · <span>{m.hops === 0 ? 'direct' : m.hops === 1 ? '1 hop' : `${m.hops} hops`}</span>{/if}
            {#if m.via === 'mqtt'} · MQTT{/if}{#if m.relay} · <span>bridged</span>{/if}
          </div>
          <div class="bubble" class:failed={m.ack?.startsWith('failed')}>
            {#if m.reply_to}<div class="quote small">{#if quoted(m)}{#if quoted(m).direction === 'tx'}You{:else}<NodeLink radio={m.radio_id} node={quoted(m).from_id} name={quoted(m).from_name} />{/if}: <span translate="no">{quoted(m).text}</span>{:else}Earlier message{/if}</div>{/if}
            <span translate="no">{m.text}</span>
            {#each slots.notes[m.id] || [] as n (n.plugin)}<div class="tr" title={n.title || 'From the ' + n.plugin + ' plugin'}>{n.icon} <span translate="no">{n.text}</span></div>{/each}
            {#if m.direction === 'tx'}<span class="ack" title={mark(m.ack)[1]}>{mark(m.ack)[0]}</span>{/if}
          </div>
          {#if reactions[m.packet_id]}<div class="reacts small">{#each Object.entries(reactions[m.packet_id]) as [e, who]}<span title={who.join(', ')}>{e}{who.length > 1 ? ' ' + who.length : ''}</span>{/each}</div>{/if}
          {#if m.ack?.startsWith('failed')}
            {@const code = m.ack.slice(8).trim()}
            <div class="small bad">{WHY[code] || `Not delivered: ${code}`}
              {#if code === 'PKI_SEND_FAIL_PUBLIC_KEY' && conv?.peer && canAsk(m.radio_id)}<button class="small" onclick={() => askKey(m.radio_id, conv?.peer || '')}>Ask for its key</button>{/if}
              <button class="small" onclick={() => again(m)}>Resend</button></div>
          {/if}
          {#if canSend && m.packet_id}
            <div class="acts small">
              {#if caps.has('replies')}<button onclick={() => (replyTo = m)}>Reply</button>{/if}
              {#if caps.has('reactions')}<button onclick={() => (picking = picking === m.id ? null : m.id)}>React</button>{/if}
              {#if picking === m.id}<span class="pick">{#each QUICK as e}<button onclick={() => react(m, e)}>{e}</button>{/each}</span>{/if}
            </div>
          {/if}
        </div>
      {:else}
        <p class="soft" style="text-align:center">No messages yet.</p>
      {/each}
    </div>
    {#if replyTo}<div class="replying small row"><span class="grow ellipsis">Replying to: <span translate="no">{replyTo.text}</span></span><button onclick={() => (replyTo = null)}>×</button></div>{/if}
    {#if mine.length}
      <div class="sched small">{#if mine.length > 1}<div class="row"><span class="grow"></span><SortPick s={schedSort} /></div>{/if}
        {#each schedSort.sort(mine) as r (r.id)}<div class="row"><span class="grow ellipsis"><span>{schedWhen(r)}</span>: <span translate="no">{r.text}</span></span>
        {#if canSend}<button class="small" onclick={() => attempt(() => api('/api/scheduled/' + r.id, 'DELETE'))}>×</button>{/if}</div>{/each}</div>
    {/if}
    {#if canSend && quick.length}
      <div class="macros small">{#each quick as m}<span class="macro"><button onclick={() => fillQuick(m)} title="Insert this message (fields in braces are filled in)">{m}</button></span>{/each}
        <button class="edit" onclick={() => { app.settingsTab = 'quick'; app.tab = 'look' }} title="Manage quick responses" aria-label="Manage quick responses">✎</button></div>
    {/if}
    {#if later}
      <div class="row small sched" style="flex-wrap:wrap">Send at <input type="datetime-local" bind:value={when} style="width:auto" aria-label="Send time" />
        or every <select bind:value={every} style="width:auto" aria-label="Repeat"><option value={0}>(once)</option><option value={900}>15 min</option><option value={1800}>30 min</option><option value={3600}>1 hour</option><option value={21600}>6 hours</option><option value={86400}>1 day</option></select>
        <button class="primary" onclick={schedule} disabled={!text.trim() || used > limit || (!when && !every)}>Schedule</button><button onclick={saveMacro} disabled={!text.trim()}>Save as quick message</button></div>
    {/if}
    <form class="row send" onsubmit={send}>
      <input class="grow" bind:value={text} placeholder={canSend ? 'Message' : radio?.status?.state !== 'connected' ? 'Radio not connected' : 'Read-only'} disabled={!canSend} maxlength="600" />
      {#if canSend}{#each slots.chatTools as t (t.plugin + t.id)}
        <select class="trsel" value="" onchange={(e) => { const c = e.currentTarget.value; e.currentTarget.value = ''; if (c) useTool(t, c) }} aria-label={t.label} title={t.label}>
          <option value="">{t.icon || '🧩'}</option>{#each t.choices as [v, l]}<option value={v}>{l}</option>{/each}</select>
      {/each}{/if}
      <span class="small" class:bad={used > limit} class:soft={used <= limit}>{used}/{limit}</span>
      <button type="button" onclick={addCoords} disabled={!canSend} title="Add this server's coordinates to the message" aria-label="Add coordinates">📍</button>
      {#if conv && !conv.peer && canSend && app.radios.find((r) => r.id === conv.radio)?.about?.extras?.includes('ptt_begin')}{#key conv.radio + '|' + conv.channel}<PttButton radio={conv.radio} channel={conv.channel ?? 0} />{/key}{/if}
      {#if conv && !conv.peer && app.upkeep?.mecp?.buttons !== false}<button type="button" onclick={() => { app.mecpFor = conv.radio + '|' + conv.channel; app.tab = 'incident' }} disabled={!canSend} title="Send an emergency report (MECP) on this channel" aria-label="Emergency report">🚨</button>{/if}
      <button type="button" onclick={() => (later = !later)} disabled={!canSend} title="Schedule, repeat, or save as a quick message">⏱</button>
      <button class="primary" disabled={!canSend || busy || !text.trim() || used > limit}>Send</button>
    </form>
  </section>
{/if}

<style>
  .empty { flex: 1; display: grid; place-items: center; }
  .chat { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; background: var(--panel); }
  .top { padding: 0.6em 0.8em; border-bottom: 1px solid var(--line); }
  .list { flex: 1; min-height: 0; overflow-y: scroll; padding: 0.8em; display: flex; flex-direction: column; gap: 0.5em; }
  .list > :first-child { margin-top: auto; }
  .msg { max-width: 80%; align-self: flex-start; }
  .msg.tx { align-self: flex-end; text-align: right; }
  .bubble { display: inline-block; text-align: left; background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 0.4em 0.7em; white-space: pre-wrap; overflow-wrap: anywhere; }
  .tx .bubble { background: color-mix(in srgb, var(--accent) 18%, var(--panel)); }
  .bubble.failed { border-color: var(--bad); }
  .ack { margin-left: 0.5em; font-size: 0.8em; color: var(--soft); }
  .send { padding: 0.6em; border-top: 1px solid var(--line); }
  .quote { border-left: 3px solid var(--accent); padding-left: 0.5em; margin-bottom: 0.3em; color: var(--soft); }
  .reacts span { border: 1px solid var(--line); border-radius: 999px; padding: 0 0.4em; margin-right: 0.3em; background: var(--panel); }
  .acts { visibility: hidden; height: 1.6em; } .msg:hover .acts, .msg:focus-within .acts, :global(:root[data-actions="1"]) .acts { visibility: visible; }
  :global(:root[data-compact="1"]) .msg { margin: 0.1em 0; } :global(:root[data-compact="1"]) .bubble { padding: 0.15em 0.5em; } :global(:root[data-compact="1"]) .acts { height: 1.1em; } :global(:root[data-compact="1"]) .meta { font-size: 0.75em; }
  .acts button, button.small { padding: 0 0.4em; font-size: 0.85em; } .pick button { border: 0; background: none; font-size: 1.2em; padding: 0 0.15em; }
  .trsel { width: 3.4em; padding: 0.3em 0.2em; }
  .tr { margin-top: 0.3em; padding-top: 0.3em; border-top: 1px dashed var(--line); font-style: italic; }
  .via { color: #fff; border-radius: 999px; padding: 0.1em 0.7em; font-size: 0.85em; font-weight: 600; white-space: nowrap; text-shadow: 0 0 2px rgba(0, 0, 0, 0.6); }
  .sched { padding: 0.3em 0.8em; border-top: 1px solid var(--line); background: var(--bg); } .macros { padding: 0.3em 0.6em; display: flex; flex-wrap: wrap; gap: 0.3em; border-top: 1px solid var(--line); }
  .macro { border: 1px solid var(--line); border-radius: 999px; overflow: hidden; display: inline-flex; } .macro button { border: 0; border-radius: 0; padding: 0.1em 0.5em; } .edit { border: 0; background: none; padding: 0 0.4em; }
  .replying { padding: 0.3em 0.8em; background: var(--bg); border-top: 1px solid var(--line); }
</style>
