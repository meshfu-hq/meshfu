<script lang="ts">
  import { slots, annotate } from '../lib/pluginsdk.svelte'
  import NodeLink from './NodeLink.svelte'
  import { tick, onMount } from 'svelte'
  import { app, attempt, say, convTitle, nodeName, radioColor, radioLabel, clock, taps } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, timeText, dateText, locale } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { t } from '../lib/i18n.svelte'           // the default quick responses read in the chosen language
  import SortPick from './SortPick.svelte'
  import PttButton from './PttButton.svelte'
  import Travel from './Travel.svelte'
  import VoiceNote from './VoiceNote.svelte'
  import ImportContacts from './ImportContacts.svelte'
  import ContactCode from './ContactCode.svelte'
  import { LEVELS, levelName, levelMeans, setLevel } from '../lib/history.svelte'
  import { lock, needLock } from '../lib/lock.svelte'
  needLock()

  let text = $state(''), busy = $state(false), box: HTMLDivElement | undefined = $state()
  let replyTo = $state<any>(null), picking = $state<number | null>(null)
  let line = $state<HTMLInputElement>()            // the message line, for its x (clear) to put the cursor back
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
  // the repeat in the words of the menu (1 hour, 6 hours, 1 day), each a whole sentence
  const every_ = (s: number, time: string) => (s === 86400 ? t('Every day, next {time}', { time }) : s % 86400 === 0 ? t('Every {n} days, next {time}', { n: s / 86400, time })
    : s === 3600 ? t('Every hour, next {time}', { time }) : s % 3600 === 0 ? t('Every {n} hours, next {time}', { n: s / 3600, time }) : t('Every {n} min, next {time}', { n: Math.round(s / 60), time }))
  const schedWhen = (r: any) => (r.enabled ? (r.every_s ? every_(r.every_s, clock(r.at)) : t('At {time}', { time: clock(r.at) })) : r.last_result || 'Off')
  // after an await the person may be in another conversation: empty the box only if it still holds the sent draft
  function clearSent(key: string) { if (draftOf === key) { text = ''; replyTo = null } else localStorage.removeItem(key) }
  let scheduling = $state(false)              // a second press while the first is on its way would schedule it twice
  async function schedule() {
    if (!conv || !text.trim() || scheduling) return
    const at = when ? new Date(when).getTime() / 1000 : 0
    if (!at && !every) return
    const key = draftKey(conv)
    scheduling = true
    try {
      const out = await attempt(() => api('/api/scheduled', 'POST', { radio: conv.radio, text, at, every_s: every, ...(conv.peer ? { peer: conv.peer } : { channel: conv.channel }) }))
      if (out) { clearSent(key); later = false; when = ''; every = 0 }
    } finally { scheduling = false }
  }
  async function saveMacro() { if (text.trim()) { const out = await attempt(() => api('/api/macros/mine', 'PUT', { macros: [...app.myMacros, text.trim()] })); if (out) { app.myMacros = out; say('Saved to your quick responses.') } } }
  const quick = $derived([...app.myMacros, ...app.macros.filter((m) => !app.myMacros.includes(m))])
  const QUICK = ['👍', '❤️', '😂', '👀', '✅', '❌', '🙏', '🚩']
  // a reaction is a message that answers another one with a single emoji: shown under its target, not as a line of its own
  const reactions = $derived.by(() => {
    // each reaction: who gave it (this radio's own as "You"), so the list under a reaction can open each node's details
    const by: Record<string, Record<string, { you: boolean; radio: string; node: string | null; name: string }[]>> = {}
    for (const m of app.messages) if (m.emoji && m.reply_to) ((by[m.reply_to] ||= {})[m.text] ||= []).push({ you: m.direction === 'tx', radio: m.radio_id, node: m.from_id, name: m.from_name || '' })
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
  // a quick response can hold variables, {node} or <node>, that are filled in when it is inserted. The list and the
  // values are the server's (services/variables.py; Help, Variables in messages), the same as Automation's rules use:
  // about the message being replied to (or the last one received here), this server and radio, and the time, which
  // is written as this device writes it
  const HAS_FIELD = /[{<]\s*[A-Za-z_]{1,24}\s*[}>]/
  async function fillQuick(template: string) {
    if (!HAS_FIELD.test(template)) { text = template; return }
    const m = replyTo || [...app.messages].reverse().find((x) => x.direction === 'rx')
    const now = new Date()
    let day = ''
    try { day = new Intl.DateTimeFormat(locale(), { weekday: 'long' }).format(now) } catch { /* the server's word for it */ }
    const out = await api('/api/variables/fill', 'POST', { text: template, radio_id: conv?.radio || m?.radio_id || null, message_id: m?.id ?? null,
      units: prefs.units, given: { time: timeText(now), date: dateText(now), day } }).catch(() => null)
    if (!out) { text = template; say('The variables could not be filled in. Check the message before sending.'); return }
    text = out.text
    const missing: string[] = out.missing || []
    if (!missing.length) return
    // say why, not only which
    const own = m?.direction === 'tx', fix = app.location?.fix
    const PLACE = ['municipality', 'admin', 'country'], SIGNAL = ['snr', 'rssi'], HERE = [...PLACE, 'coords', 'grid', 'altitude', 'distance', 'bearing']
    if (!fix && missing.some((k) => HERE.includes(k))) { say("This server's position is not known, so the place could not be filled in. An administrator sets it under Settings, Location."); return }
    if (missing.some((k) => PLACE.includes(k))) {
      // most often the server has no list of place names yet (it is fetched once, by an administrator)
      const have = await api('/api/places').catch(() => null)
      say(!have ? 'The place could not be looked up. Check the message before sending.'
        : !have.places ? 'This server has no list of place names yet, so the place could not be filled in. An administrator fetches it once under Admin, Place names.'
        : "No place within 50 km of this server's position is in its list of place names. An administrator can fetch another list under Admin, Place names.")
      return
    }
    if (own && missing.some((k) => SIGNAL.includes(k))) { say('The message you are replying to is your own, so it has no signal readings. Check the message before sending.'); return }
    say('Could not fill in: ' + missing.join(', ') + '. Check the message before sending.')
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
    const key = draftKey(conv)
    const ok = await attempt(() => api(`/api/radios/${conv.radio}/messages`, 'POST', body))
    if (ok) clearSent(key)
    busy = false
  }
  async function react(m: any, emoji: string) {
    picking = null
    if (!conv || !m.packet_id) return
    await attempt(() => api(`/api/radios/${conv.radio}/messages`, 'POST', { text: emoji, emoji: true, reply_to: m.packet_id, ...(conv.peer ? { peer: conv.peer } : { channel: conv.channel }) }))
  }
  let openReact = $state('')                 // the reaction whose list of who gave it is open
  const again = (m: any) => { text = m.text; replyTo = null }
  // voice notes received over Reticulum: the message lists its files ("📎 name (size)") in the order Loom keeps them
  const isRet = (rid: string) => app.radios.find((r) => r.id === rid)?.protocol === 'reticulum'
  function voiceNotes(m: any): number[] {
    if (m.direction !== 'rx' || !m.packet_id || !m.text?.includes('\u{1f4ce}') || !isRet(m.radio_id)) return []
    const files = m.text.split('\n').filter((l: string) => l.startsWith('\u{1f4ce} '))
    return files.flatMap((l: string, i: number) => (/^\u{1f4ce} voice-note(-[0-9a-z]+)?\.(c2|ogg) \(/u.test(l) ? [i] : []))
  }
  // why a message was not delivered, as the radios report it (Meshtastic's routing errors), in plain words
  const WHY: Record<string, string> = {
    PKI_SEND_FAIL_PUBLIC_KEY: "Not delivered: your radio doesn't have this node's public key yet, so it can't send it a private message. Ask for its key, then send again.",
    KEY_NOT_RECEIVED: 'Not delivered: its key did not arrive within 15 minutes. The node may be out of range or switched off.',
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
    NO_WORD: 'Not confirmed: the radio never said what became of this message. It may not have gone out.',
  }
  // the same word from the radio means something else in a private conversation (seen on real radios: sent with a key that
  // was not the node's own, the node answered NO_CHANNEL: it could not read the message)
  const WHY_PRIVATE: Record<string, string> = {
    NO_CHANNEL: 'Not delivered: the other node could not read it. The key your radio has for that node may not be the one it uses now.',
  }
  // the radio type can ask a node for its details and key (Meshtastic's "Request its key" tool)
  const canAsk = (rid: string) => ((app.radios.find((r) => r.id === rid) as any)?.about?.node_tools || []).some((t: any) => t[0] === 'nodeinfo')
  // and keeps a direct message back until that key arrives: "Request again" asks once more, and the message goes by itself
  const keeps = (rid: string) => ((app.radios.find((r) => r.id === rid) as any)?.about?.extras || []).includes('has_key')
  // the key before the first message: when a conversation with one node is opened, MeshFu sees that the radio has
  // that node's key (it puts in one it already holds, or asks the node), so the first message need not wait for it
  let keyState = $state<{ ready: boolean; asked: boolean; was: boolean; from?: string; askedAt?: number; againAt?: number; changed?: boolean } | null>(null)
  $effect(() => {
    const rid = conv?.radio, peer = conv?.peer
    keyState = null
    if (!rid || !peer || !keeps(rid) || app.me.role === 'viewer') return
    let stop = false, tries = 0, timer: ReturnType<typeof setTimeout> | undefined
    const look = async () => {
      const out = await api(`/api/radios/${rid}/keys/ready`, 'POST', { peer }).catch(() => null)
      if (stop || !out || !out.needed) return
      keyState = { ready: out.ready, asked: out.asked, was: (keyState?.was ?? false) || !out.ready, from: out.from, askedAt: out.asked_at, againAt: out.ask_again_at, changed: !!out.changed }
      if (!out.ready && ++tries < 150) timer = setTimeout(look, 6000)       // looks again until it is there (15 minutes at most)
    }
    look()
    relook = look
    return () => { stop = true; clearTimeout(timer); relook = null }
  })
  let relook: (() => void) | null = null
  // the node announces another key than the one the radio uses for it: a person decides which one counts
  async function decideKey(use: 'new' | 'old') {
    if (!conv?.peer) return
    if (use === 'new' && !confirm(t('Use the new key for this node? Do this when you know its owner reset it or changed its keys. If you are not sure, ask the person another way first.'))) return
    const out = await attempt(() => api(`/api/radios/${conv!.radio}/nodes/${encodeURIComponent(conv!.peer!)}/key`, 'POST', { use }))
    if (!out) return
    say(use === 'new' ? 'The new key is in the radio. Messages to this node use it now.' : 'The old key is kept.')
    relook?.()
  }
  async function askKey(rid: string, peer: string) {
    const out = await attempt(() => api(`/api/radios/${rid}/nodes/${encodeURIComponent(peer)}/tool`, 'POST', { name: 'nodeinfo' }))
    if (out) say(out.text)
  }
  async function askAgain(m: any) {
    const out = await attempt(() => api(`/api/radios/${m.radio_id}/messages/${m.id}/ask-again`, 'POST'))
    if (out) say(out.ack?.startsWith('waiting') ? 'Asked again. It is sent as soon as its key arrives.' : 'Sent.')
  }
  async function clearAll() {
    if (!conv || !confirm('Delete all stored messages in this conversation? Nothing is sent and the radio is not changed.')) return
    await attempt(() => api(`/api/radios/${conv.radio}/messages?` + (conv.peer ? 'peer=' + encodeURIComponent(conv.peer) : 'channel=' + conv.channel), 'DELETE'))
  }

  // how much of this conversation is kept (lib/history.svelte.ts), with the days in touch; searching it; how a message traveled
  let hist = $state<any>(null), histOpen = $state(false), travelOf = $state<number | null>(null)
  // a contact card received (services/contact_card.py): looked at through the contacts import, never added by itself
  let cardImport = $state<{ format: 'vcf'; text: string } | null>(null)
  const isCard = (m: any) => m.direction === 'rx' && typeof m.text === 'string' && m.text.startsWith('MFC1 ')
  async function readCard(m: any) {
    const out: any = await attempt(() => api('/api/people/card/read', 'POST', { text: m.text }))
    if (out) cardImport = { format: 'vcf', text: out.vcard }
  }
  // a contact code received (a Meshtastic contact link, which carries a node's key): looked at first, added only by a press
  let codeText = $state<string | null>(null)
  const isCode = (m: any) => m.direction === 'rx' && typeof m.text === 'string' && /meshtastic\.org\/v\/?(\?[^#\s]*)?#[\w+\/=-]{20,}/i.test(m.text)
  // SMS and email conversations leave the mesh
  const offMesh = $derived(conv ? app.radios.find((r) => r.id === conv.radio)?.protocol : '')
  let findOpen = $state(false), findQ = $state(''), found = $state<any[] | null>(null)
  const convKey = (c: any) => (c ? c.radio + '|' + (c.peer ?? 'c' + c.channel) : '')
  async function loadHist() {
    const c = conv
    if (!c) { hist = null; return }
    const out = await api('/api/history/of?radio=' + encodeURIComponent(c.radio) + (c.peer ? '&peer=' + encodeURIComponent(c.peer) : '&channel=' + c.channel)).catch(() => null)
    if (convKey(conv) === convKey(c)) hist = out
  }
  $effect(() => { void convKey(conv); histOpen = false; findOpen = false; found = null; findQ = ''; loadHist() })
  onMount(() => {
    const tap = (e: any) => { if (e.kind === 'history' || e.kind === 'people' || (e.kind === 'cleared' && e.data?.history)) loadHist() }
    taps.add(tap)
    return () => { taps.delete(tap) }
  })
  async function chooseLevel(level: string) {
    if (!conv || !hist) return
    const lv = level || null
    const body: any = hist.person ? { scope: 'person', person: hist.person.id, level: lv }
      : conv.peer ? { scope: 'peer', radio: conv.radio, peer: conv.peer, level: lv } : { scope: 'channel', radio: conv.radio, channel: conv.channel, level: lv }
    await setLevel(body, hist.person?.name || convTitle(conv))
    loadHist()
  }
  async function findIn(e: Event) {
    e.preventDefault()
    if (!conv || !findQ.trim()) { found = null; return }
    found = (await attempt(() => api('/api/search?q=' + encodeURIComponent(findQ.trim()) + '&radio=' + encodeURIComponent(conv!.radio) + (conv!.peer ? '&peer=' + encodeURIComponent(conv!.peer) : '&channel=' + conv!.channel)))) || []
  }

  function mark(ack: string | null): [string, string] {
    if (!ack || ack === 'pending') return ['…', 'Waiting for the radio']
    if (ack === 'sent') return ['✓', 'Sent by the radio']
    if (ack === 'delivered') return ['✓✓', 'Delivered to the recipient']
    if (ack.startsWith('waiting')) return ['⏳', 'Waiting for its key']
    return ['!', ack]
  }
</script>

{#if !conv}
  <div class="empty soft">Select a conversation.</div>
{:else}
  <section class="chat">
    <div class="top row">
      <span class="via" style="background:{radioColor(conv.radio)}" title="The radio this conversation uses">{radioLabel(conv.radio)}</span>
      <strong class="grow ellipsis">{#if conv.peer}<NodeLink radio={conv.radio} node={conv.peer} />{:else}{convTitle(conv)}{/if}</strong>
      <span class="soft small kind">{conv.peer ? 'Direct' : 'Channel'}</span>
      {#if hist}<button class="small hist" class:kept={hist.level === 'full'} aria-expanded={histOpen} onclick={() => (histOpen = !histOpen)} title="How much of this conversation is kept">{levelName(hist.level)}</button>{/if}
      <button class="small" aria-expanded={findOpen} onclick={() => { findOpen = !findOpen; if (!findOpen) found = null }} title="Search this conversation" aria-label="Search this conversation">🔍</button>
      {#if app.me.role !== 'viewer'}<button class="small" onclick={clearAll} title="Delete stored messages">🗑</button>{/if}
    </div>
    {#if histOpen && hist}
      <div class="histbox small">
        <p>{levelMeans(hist.level, hist.keep_hours)}</p>
        <p class="soft">{hist.source === 'person' ? `Set for the contact ${hist.person?.name || ''}.` : hist.source === 'own' ? 'Set for this conversation.' : conv.peer ? 'The default for contacts.' : 'The default for channels and rooms.'}</p>
        {#if app.me.role === 'admin'}
          <label class="row" style="flex-wrap:wrap"><span>{hist.person ? `History for ${hist.person.name}, on all of their nodes` : 'History for this conversation'}</span>
            <select value={hist.source === 'default' ? '' : hist.level} onchange={(e) => chooseLevel(e.currentTarget.value)} style="width:auto">
              <option value="">{`Default (${levelName(conv.peer ? hist.defaults?.contacts : hist.defaults?.channels)})`}</option>
              {#each LEVELS as [k, l]}<option value={k}>{l}</option>{/each}
            </select></label>
        {/if}
        {#if hist.days.length}<p class="soft">Days in touch</p><div class="days" translate="no">{#each hist.days.slice(0, 60) as d (d.day + d.radio_id)}<span>{d.day}</span>{/each}</div>{/if}
        <button class="small" onclick={() => { app.settingsTab = 'history'; app.tab = 'look' }}>All history settings</button>
      </div>
    {/if}
    {#if keyState?.changed}
      <div class="small keynote changed" role="status">
        <span>This node now announces a different key than the one your radio has for it. Its owner may have reset it; someone posing as this node would look the same. Until the new key is used, this node may not be able to read your messages.</span>
        <span class="row"><button class="small" onclick={() => decideKey('new')}>Use the new key</button><button class="small" onclick={() => decideKey('old')}>Keep the old key</button></span>
      </div>
    {/if}
    {#if keyState && !keyState.ready}
      <p class="small soft keynote" role="status">{#if keyState.asked && keyState.askedAt && keyState.againAt}{t('Asked this node for its key at {when}. It can take a minute. A node answers such a request once in 12 hours, and asking again starts that time over, so MeshFu asks again only after {time}. A message you send meanwhile waits for the key. A contact code from the person is the sure way.', { when: clock(keyState.askedAt), time: clock(keyState.againAt) })}{:else if keyState.asked}Asked this node for its key. It can take a minute, and some nodes answer only now and then. A message you send meanwhile waits for the key. A contact code from the person is the sure way.{:else}Your radio doesn't have this node's key yet. A message to it waits until the key arrives.{/if}</p>
    {:else if keyState?.from === 'mqtt'}
      <p class="small soft keynote" role="status">This node's key came over MQTT, not over the air. It is less sure: compare keys with the person if it matters.</p>
    {:else if keyState?.was}
      <p class="small soft keynote" role="status">This node's key is here: messages to it go at once.</p>
    {/if}
    {#if findOpen}
      <form class="row find" onsubmit={findIn}>
        <input class="grow" bind:value={findQ} placeholder="Search this conversation" aria-label="Search this conversation" oninput={() => { if (!findQ) found = null }} />
        <button>Search</button>
      </form>
    {/if}
    <div class="list" bind:this={box}>
      {#if found}
        <div class="row small found"><span class="grow">{found.length === 1 ? '1 message found' : `${found.length} messages found`}</span><button class="small" onclick={() => { found = null; findQ = '' }}>Back to the conversation</button></div>
        {#each found as m (m.id)}
          <div class="msg" class:tx={m.direction === 'tx'}>
            <div class="meta small soft">{#if m.direction === 'rx'}<NodeLink radio={m.radio_id} node={m.from_id} name={m.from_name} /> · {/if}{clock(m.t)}</div>
            <div class="bubble">{#if m.locked}<span class="soft">🔒 Locked</span>{:else}<span translate="no">{m.text}</span>{/if}</div>
            <div class="acts small"><button onclick={() => (travelOf = m.id)} title="Message path">Info</button></div>
          </div>
        {/each}
      {:else}
      {#if lock.locked}<p class="histnote small soft">🔒 The words of messages are locked. An administrator can unlock them under Settings, History.</p>{/if}
      {#if hist && hist.level !== 'full'}<button class="histnote small soft" onclick={() => (histOpen = true)}>{levelMeans(hist.level, hist.keep_hours)}</button>{/if}
      {#if offMesh === 'sms'}<p class="offmesh small">These messages go as SMS. They leave the mesh, cross the phone network and are not end-to-end encrypted.</p>
      {:else if offMesh === 'email'}<p class="offmesh small">These messages go as email. They leave the mesh, cross the internet and are not end-to-end encrypted.</p>{/if}
      {#if cardImport}<ImportContacts initial={cardImport} close={() => (cardImport = null)} />{/if}
      {#if codeText}{#key codeText}<ContactCode initial={codeText} close={() => (codeText = null)} />{/key}{/if}
      {#each lines as m (m.id)}
        <div class="msg" class:tx={m.direction === 'tx'}>
          <div class="meta small soft">
            {#if m.direction === 'rx'}<NodeLink radio={m.radio_id} node={m.from_id} name={m.from_name} /> · {/if}{clock(m.t)}
            {#if m.direction === 'rx' && m.hops != null} · <span>{m.hops === 0 ? 'direct' : m.hops === 1 ? '1 hop' : `${m.hops} hops`}</span>{/if}
            {#if m.via === 'mqtt'} · MQTT{/if}{#if m.relay?.startsWith('gateway')} · <span>through the gateway</span>{:else if m.relay} · <span>bridged</span>{/if}
          </div>
          <div class="bubble" class:failed={m.ack?.startsWith('failed')}>
            {#if m.reply_to}<div class="quote small">{#if quoted(m)}{#if quoted(m).direction === 'tx'}You{:else}<NodeLink radio={m.radio_id} node={quoted(m).from_id} name={quoted(m).from_name} />{/if}: <span translate="no">{quoted(m).text}</span>{:else}Earlier message{/if}</div>{/if}
            {#if m.locked}<span class="soft" title="The words of this message are locked. An administrator can unlock them under Settings, History.">🔒 Locked</span>{:else}<span translate="no">{m.text}</span>{/if}
            {#if !m.locked}{#each voiceNotes(m) as i (i)}<div><VoiceNote radio={m.radio_id} packet={m.packet_id} index={i} /></div>{/each}{/if}
            {#if !m.locked && isCard(m) && app.me.role !== 'viewer'}<div class="cardnote small"><span>A contact card.</span> <button class="small" onclick={() => readCard(m)}>Preview and add…</button></div>{/if}
            {#if !m.locked && isCode(m) && app.me.role !== 'viewer'}<div class="cardnote small"><span>A contact code.</span> <button class="small" onclick={() => (codeText = m.text)}>Preview and add…</button></div>{/if}
            {#each slots.notes[m.id] || [] as n (n.plugin)}<div class="tr" title={n.title || 'From the ' + n.plugin + ' plugin'}>{n.icon} <span translate="no">{n.text}</span></div>{/each}
            {#if m.direction === 'tx'}<span class="ack" title={mark(m.ack)[1]}>{mark(m.ack)[0]}</span>{/if}
          </div>
          {#if reactions[m.packet_id]}
            <div class="reacts small">{#each Object.entries(reactions[m.packet_id]) as [e, who]}
              <button class="react" aria-expanded={openReact === m.packet_id + e} title={who.map((w) => (w.you ? 'You' : nodeName(w.radio, w.node, w.name))).join(', ')}
                onclick={() => (openReact = openReact === m.packet_id + e ? '' : m.packet_id + e)}>{e}{who.length > 1 ? ' ' + who.length : ''}</button>
            {/each}</div>
            {#each Object.entries(reactions[m.packet_id]) as [e, who]}{#if openReact === m.packet_id + e}
              <div class="reacted small">{e} {#each who as w, i}{i ? ', ' : ''}{#if w.you}You{:else}<NodeLink radio={w.radio} node={w.node} name={w.name} />{/if}{/each}</div>
            {/if}{/each}
          {/if}
          {#if m.ack?.startsWith('failed')}
            {@const code = m.ack.slice(8).trim()}
            <div class="small bad">{(conv?.peer && WHY_PRIVATE[code]) || WHY[code] || `Not delivered: ${code}`}
              {#if (code === 'PKI_SEND_FAIL_PUBLIC_KEY' || code === 'KEY_NOT_RECEIVED') && conv?.peer && keeps(m.radio_id)}<button class="small" onclick={() => askAgain(m)}>Request again</button>
              {:else if code === 'PKI_SEND_FAIL_PUBLIC_KEY' && conv?.peer && canAsk(m.radio_id)}<button class="small" onclick={() => askKey(m.radio_id, conv?.peer || '')}>Request its key</button>{/if}
              <button class="small" onclick={() => again(m)}>Resend</button></div>
          {:else if m.ack?.startsWith('waiting')}
            <div class="small soft">Waiting for its key: your radio doesn't have this node's public key yet. MeshFu asked the node for it and sends this message as soon as it arrives, for up to 15 minutes.</div>
          {/if}
          <div class="acts small">
            {#if canSend && m.packet_id && caps.has('replies')}<button onclick={() => (replyTo = m)}>Reply</button>{/if}
            {#if canSend && m.packet_id && caps.has('reactions')}<button onclick={() => (picking = picking === m.id ? null : m.id)}>React</button>{/if}
            {#if picking === m.id}<span class="pick">{#each QUICK as e}<button onclick={() => react(m, e)}>{e}</button>{/each}</span>{/if}
            <button onclick={() => (travelOf = m.id)} title="Message path">Info</button>
          </div>
        </div>
      {:else}
        <p class="soft" style="text-align:center">No messages yet.</p>
      {/each}
      {/if}
    </div>
    {#if replyTo}<div class="replying small row"><span class="grow ellipsis">{#if replyTo.direction === 'tx'}<span>Replying to your message:</span>{:else}<span>Replying to</span> <NodeLink radio={replyTo.radio_id} node={replyTo.from_id} name={replyTo.from_name} />:{/if} <span translate="no">{replyTo.text}</span></span><button onclick={() => (replyTo = null)}>×</button></div>{/if}
    {#if mine.length}
      <div class="sched small">{#if mine.length > 1}<div class="row"><span class="grow"></span><SortPick s={schedSort} /></div>{/if}
        {#each schedSort.sort(mine) as r (r.id)}<div class="row"><span class="grow ellipsis"><span>{schedWhen(r)}</span>: <span translate="no">{r.text}</span></span>
        {#if canSend}<button class="small" onclick={() => attempt(() => api('/api/scheduled/' + r.id, 'DELETE'))}>×</button>{/if}</div>{/each}</div>
    {/if}
    {#if canSend && quick.length}
      <div class="macros small">{#each quick as m}<span class="macro"><button onclick={() => fillQuick(t(m))} title="Insert this message (fields in braces are filled in)">{t(m)}</button></span>{/each}
        <button class="edit" onclick={() => { app.settingsTab = 'quick'; app.tab = 'look' }} title="Manage quick responses" aria-label="Manage quick responses">✎</button></div>
    {/if}
    {#if later}
      <div class="row small sched" style="flex-wrap:wrap">Send at <input type="datetime-local" bind:value={when} style="width:auto" aria-label="Send time" />
        or every <select bind:value={every} style="width:auto" aria-label="Repeat"><option value={0}>(once)</option><option value={900}>15 min</option><option value={1800}>30 min</option><option value={3600}>1 hour</option><option value={21600}>6 hours</option><option value={86400}>1 day</option></select>
        <button class="primary" onclick={schedule} disabled={!text.trim() || used > limit || (!when && !every) || scheduling}>Schedule</button><button onclick={saveMacro} disabled={!text.trim()}>Save as quick response</button></div>
    {/if}
    <form class="row send" onsubmit={send}>
      <span class="msgbox">
        <input class="grow" bind:this={line} bind:value={text} placeholder={canSend ? 'Message' : radio?.status?.state !== 'connected' ? 'Radio not connected' : 'Read-only'} disabled={!canSend} maxlength="600" />
        {#if text && canSend}<button type="button" class="clear" onclick={() => { text = ''; line?.focus() }} aria-label="Clear the message" title="Clear the message">×</button>{/if}
      </span>
      {#if canSend}{#each slots.chatTools as t (t.plugin + t.id)}
        <select class="trsel" value="" onchange={(e) => { const c = e.currentTarget.value; e.currentTarget.value = ''; if (c) useTool(t, c) }} aria-label={t.label} title={t.label}>
          <option value="">{t.icon || '🧩'}</option>{#each t.choices as [v, l]}<option value={v}>{l}</option>{/each}</select>
      {/each}{/if}
      <span class="small" class:bad={used > limit} class:soft={used <= limit}>{used}/{limit}</span>
      <button type="button" onclick={addCoords} disabled={!canSend} title="Add this server's coordinates to the message" aria-label="Add coordinates">📍</button>
      {#if conv && !conv.peer && canSend && app.radios.find((r) => r.id === conv.radio)?.about?.extras?.includes('ptt_begin')}{#key conv.radio + '|' + conv.channel}<PttButton radio={conv.radio} channel={conv.channel ?? 0} />{/key}{/if}
      {#if conv && !conv.peer && app.upkeep?.mecp?.buttons !== false}<button type="button" onclick={() => { app.mecpFor = conv.radio + '|' + conv.channel; app.tab = 'incident' }} disabled={!canSend} title="Send an emergency report (MECP) on this channel" aria-label="Emergency report">🚨</button>{/if}
      <button type="button" onclick={() => (later = !later)} disabled={!canSend} title="Schedule, repeat, or save as a quick response">⏱</button>
      <button class="primary" disabled={!canSend || busy || !text.trim() || used > limit}>Send</button>
    </form>
    {#if travelOf != null}<Travel id={travelOf} onclose={() => (travelOf = null)} />{/if}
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
  /* the message box never gives way to the buttons beside it: when they do not all fit (a phone, a narrow pane, a
     channel with push-to-talk, the emergency button and plugin tools), the buttons go to a second row */
  .send { padding: 0.6em; border-top: 1px solid var(--line); flex-wrap: wrap; }
  .send > .msgbox { flex: 1 1 12em; min-width: min(12em, 100%); position: relative; display: flex; }
  .msgbox > input { flex: 1; min-width: 0; padding-right: 2.2em; }
  /* the x at the end of the message line: clears what is written */
  .msgbox > .clear { position: absolute; right: 1px; top: 1px; bottom: 1px; width: 2.1em; padding: 0; border: 0; background: none; color: var(--soft); font-size: 1.15em; line-height: 1; cursor: pointer; }
  .msgbox > .clear:hover, .msgbox > .clear:focus-visible { color: var(--ink); }
  @media (max-width: 600px) {
    .send > .msgbox { flex-basis: 100%; }                /* on a phone the message box has a row of its own */
    .send > button.primary { margin-left: auto; }
  }
  .quote { border-left: 3px solid var(--accent); padding-left: 0.5em; margin-bottom: 0.3em; color: var(--soft); }
  .reacts .react { border: 1px solid var(--line); border-radius: 999px; padding: 0 0.4em; margin-right: 0.3em; background: var(--panel); font: inherit; cursor: pointer; }
  .reacts .react[aria-expanded='true'] { border-color: var(--accent); } .reacted { margin: 0.2em 0 0.3em; }
  .acts { visibility: hidden; height: 1.6em; } .msg:hover .acts, .msg:focus-within .acts, :global(:root[data-actions="1"]) .acts { visibility: visible; }
  :global(:root[data-compact="1"]) .msg { margin: 0.1em 0; } :global(:root[data-compact="1"]) .bubble { padding: 0.15em 0.5em; } :global(:root[data-compact="1"]) .acts { height: 1.1em; } :global(:root[data-compact="1"]) .meta { font-size: 0.75em; }
  .acts button, button.small { padding: 0 0.4em; font-size: 0.85em; } .pick button { border: 0; background: none; font-size: 1.2em; padding: 0 0.15em; }
  .trsel { width: 3.4em; padding: 0.3em 0.2em; }
  .tr { margin-top: 0.3em; padding-top: 0.3em; border-top: 1px dashed var(--line); font-style: italic; }
  .via { color: #fff; border-radius: 999px; padding: 0.1em 0.7em; font-size: 0.85em; font-weight: 600; white-space: nowrap; text-shadow: 0 0 2px rgba(0, 0, 0, 0.6); }
  .sched { padding: 0.3em 0.8em; border-top: 1px solid var(--line); background: var(--bg); } .macros { padding: 0.3em 0.6em; display: flex; flex-wrap: wrap; gap: 0.3em; border-top: 1px solid var(--line); }
  .macro { border: 1px solid var(--line); border-radius: 999px; overflow: hidden; display: inline-flex; } .macro button { border: 0; border-radius: 0; padding: 0.1em 0.5em; } .edit { border: 0; background: none; padding: 0 0.4em; }
  .replying { padding: 0.3em 0.8em; background: var(--bg); border-top: 1px solid var(--line); }
  .hist { white-space: nowrap; border-radius: 999px; } .hist.kept { border-color: var(--accent); }
  .histbox { padding: 0.4em 0.8em; border-bottom: 1px solid var(--line); background: var(--bg); } .histbox p { margin: 0.2em 0; }
  .days { display: flex; flex-wrap: wrap; gap: 0.2em 0.6em; margin-bottom: 0.4em; }
  .find { padding: 0.4em 0.6em; border-bottom: 1px solid var(--line); }
  .found { position: sticky; top: 0; background: var(--panel); padding: 0.2em 0; }
  .histnote { align-self: center; border: 0; background: none; text-align: center; max-width: 30em; }
  @media (max-width: 480px) { .top .kind { display: none; } .top { gap: 0.3em; } }
  .cardnote { margin-top: 0.3em; padding-top: 0.3em; border-top: 1px dashed var(--line); }
  .offmesh { border-left: 3px solid var(--accent); padding: 0.2em 0.6em; margin: 0.3em 0.5em; }
  .keynote { margin: 0; padding: 0.25em 0.75em; }
  .keynote.changed { display: flex; flex-wrap: wrap; gap: 0.4em 0.8em; align-items: center; border-left: 3px solid var(--bad, #c0392b); background: color-mix(in srgb, var(--bad, #c0392b) 8%, transparent); padding: 0.4em 0.75em; }
  .keynote.changed .row { gap: 0.4em; }
  @media (max-width: 600px) {          /* on a phone the quick responses are one row to swipe, not seven rows (after the rule above, to win) */
    .macros { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: thin; }
    .macros .macro { flex: none; } .macros .macro button { white-space: nowrap; }
    .macros .edit { flex: none; }
  }
</style>
