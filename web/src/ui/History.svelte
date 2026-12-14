<script lang="ts">
  // Settings > History: how much is kept of each contact, conversation and channel (meshfu/services/history.py), how
  // long every message is kept in full, and the export of history and contacts. An administrator changes levels.
  import { onMount, onDestroy } from 'svelte'
  import { app, attempt, taps, nodeName, channelTitle, radioLabel, radioColor, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { LEVELS, levelName, levelMeans, setLevel } from '../lib/history.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import LockCard from './LockCard.svelte'
  import { lock } from '../lib/lock.svelte'
  import { t } from '../lib/i18n.svelte'

  let ov = $state<any>(null), hours = $state(24), find = $state('')
  const admin = $derived(app.me.role === 'admin')
  async function load() { const out = await attempt(() => api('/api/history')); if (out) { ov = out; hours = out.keep_hours } }
  let untap: (() => void) | null = null

  // import: a history file made here ("History as JSON") read back, to restore a channel's or a contact's history
  let file = $state<File | null>(null), pre = $state<any>(null), take = $state<Record<number, boolean>>({}), into = $state<Record<number, string>>({}), busyImport = $state(false), restoredSay = $state('')
  const sendFile = async (path: string) => {
    const r = await fetch(path, { method: 'POST', body: file, credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } })
    const out = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(out.detail || r.statusText)
    return out
  }
  async function readFile(f: File | null) {
    file = f; pre = null; take = {}; into = {}; restoredSay = ''
    if (!f) return
    busyImport = true
    const out = await attempt(() => sendFile('/api/history/import/preview'))
    busyImport = false
    if (!out) { file = null; return }
    pre = out
    for (const c of out.conversations) { into[c.key] = c.to || ''; take[c.key] = false }
  }
  const importSort = sorter<any>('history-import', {
    title: { label: 'Conversation', get: (c) => c.title },
    network: { label: 'Network', get: (c) => c.network },
    messages: { label: 'Messages', get: (c) => c.messages, kind: 'number' },
    here: { label: 'Already here', get: (c) => c.here, kind: 'number' },
    last: { label: 'Newest', get: (c) => c.last, kind: 'time' },
  }, 'title')
  const chosen = $derived((pre?.conversations || []).filter((c: any) => take[c.key] && into[c.key]))
  async function restore() {
    if (!chosen.length || !confirm(chosen.length === 1 ? t('Restore this conversation from the file? Messages already here are left as they are.')
      : t('Restore these {n} conversations from the file? Messages already here are left as they are.', { n: chosen.length }))) return
    busyImport = true
    const out = await attempt(() => sendFile('/api/history/import?picks=' + encodeURIComponent(chosen.map((c: any) => c.key + ':' + into[c.key]).join(','))))
    busyImport = false
    if (!out) return
    const said = out.restored === 1 ? t('1 message was restored.') : t('{n} messages were restored.', { n: out.restored })
    await readFile(file); restoredSay = said
    load()
  }
  onMount(() => {
    load()
    const tap = (e: any) => { if (e.kind === 'history' || e.kind === 'people' || (e.kind === 'cleared' && e.data?.history)) load() }
    taps.add(tap); untap = () => taps.delete(tap)
  })
  onDestroy(() => untap?.())

  type Row = { key: string; kind: 'person' | 'peer' | 'channel'; name: string; radio: string | null; level: string; source: string; own: string | null;
    person: string; messages: number; days: number; oldest: number | null; body: Record<string, unknown> }
  const KIND: Record<string, string> = { person: 'Contact', peer: 'Direct', channel: 'Channel' }
  const SOURCE: Record<string, string> = { person: 'From the contact', own: 'Set here', default: 'Default' }
  const rows = $derived.by(() => {
    if (!ov) return [] as Row[]
    const out: Row[] = []
    const people = new Map<number, Row>()
    for (const p of ov.people) {
      const r: Row = { key: 'person:' + p.id, kind: 'person', name: p.name, radio: null, level: p.level || ov.defaults.contacts, source: p.level ? 'own' : 'default',
        own: p.level, person: '', messages: 0, days: 0, oldest: null, body: { scope: 'person', person: p.id } }
      people.set(p.id, r); out.push(r)
    }
    const seen = new Set<string>()
    for (const c of ov.conversations) {
      const k = c.radio_id + '|' + (c.peer ?? 'c' + c.channel)
      seen.add(k)
      const who = c.person_id != null ? people.get(c.person_id) : undefined
      if (who) { who.messages += c.messages; who.days += c.days; if (c.oldest && (!who.oldest || c.oldest < who.oldest)) who.oldest = c.oldest }
      out.push({ key: k, kind: c.peer != null ? 'peer' : 'channel', name: c.peer != null ? nodeName(c.radio_id, c.peer) : channelTitle(c.radio_id, c.channel), radio: c.radio_id,
        level: c.level, source: c.source, own: c.own, person: who?.name || '', messages: c.messages, days: c.days, oldest: c.oldest,
        body: c.peer != null ? { scope: 'peer', radio: c.radio_id, peer: c.peer } : { scope: 'channel', radio: c.radio_id, channel: c.channel } })
    }
    // every channel of every radio, even with nothing kept yet
    for (const r of app.radios) for (const ch of r.channels || []) {
      const k = r.id + '|c' + ch.index
      if (seen.has(k)) continue
      out.push({ key: k, kind: 'channel', name: channelTitle(r.id, ch.index), radio: r.id, level: ov.defaults.channels, source: 'default', own: null, person: '',
        messages: 0, days: 0, oldest: null, body: { scope: 'channel', radio: r.id, channel: ch.index } })
    }
    return out
  })
  const s = sorter<Row>('history-levels', {
    name: { label: 'Name', get: (r) => r.name },
    kind: { label: 'Kind', get: (r) => KIND[r.kind] },
    radio: { label: 'Radio', get: (r) => (r.radio ? radioLabel(r.radio) : '') },
    level: { label: 'History', get: (r) => LEVELS.findIndex(([k]) => k === r.level), kind: 'number' },
    source: { label: 'Set by', get: (r) => SOURCE[r.source] },
    messages: { label: 'Messages stored', get: (r) => r.messages, kind: 'number' },
    days: { label: 'Contact dates', get: (r) => r.days, kind: 'number' },
    oldest: { label: 'Oldest', get: (r) => r.oldest, kind: 'time' },
  }, 'name')
  const shown = $derived(s.sort(rows.filter((r) => !find.trim() || (r.name + ' ' + r.person + ' ' + (r.radio ? radioLabel(r.radio) : '')).toLowerCase().includes(find.trim().toLowerCase()))))

  // after a change, or a change not made, the menus show what the server holds
  async function change(r: Row, level: string) { await setLevel({ ...r.body, level: level || null }, r.name); load() }
  async function changeDefault(which: 'contacts' | 'channels', level: string) {
    await setLevel({ scope: 'default', key: which, level }, which === 'contacts' ? t('contacts that use the default') : t('channels that use the default')); load()
  }
  async function saveHours() { const out = await attempt(() => api('/api/history/settings', 'PUT', { keep_hours: hours })); if (out) ov = out }

  // export: everything kept, or a stretch of time and one radio
  let from = $state(''), to = $state(''), exRadio = $state('')
  const exportQuery = $derived.by(() => {
    const q: string[] = []
    if (exRadio) q.push('radio=' + encodeURIComponent(exRadio))
    if (from) q.push('since=' + new Date(from + 'T00:00').getTime() / 1000)
    if (to) q.push('until=' + (new Date(to + 'T00:00').getTime() / 1000 + 86400))
    return q.length ? '&' + q.join('&') : ''
  })
</script>

<h2>History</h2>
<p class="small soft">How much of each conversation this server keeps. Every message is kept in full for a while after it arrives, so it can be read. After that, a conversation with no history keeps nothing; with contact dates only, it keeps the days you were in touch and on which network, but not what was said; with full history, it keeps every message.</p>
{#if !ov}<p class="soft">Loading…</p>
{:else}
  <div class="card">
    <h3>For new contacts and channels</h3>
    <div class="grid">
      <label for="hist-contacts">Contacts and direct messages</label>
      {#if admin}<select id="hist-contacts" value={ov.defaults.contacts} onchange={(e) => changeDefault('contacts', e.currentTarget.value)}>{#each LEVELS as [k, l]}<option value={k}>{l}</option>{/each}</select>
      {:else}<span id="hist-contacts">{levelName(ov.defaults.contacts)}</span>{/if}
      <label for="hist-channels">Channels and rooms</label>
      {#if admin}<select id="hist-channels" value={ov.defaults.channels} onchange={(e) => changeDefault('channels', e.currentTarget.value)}>{#each LEVELS as [k, l]}<option value={k}>{l}</option>{/each}</select>
      {:else}<span id="hist-channels">{levelName(ov.defaults.channels)}</span>{/if}
    </div>
    <p class="small soft">{levelMeans(ov.defaults.contacts, ov.keep_hours)}</p>
    <div class="row" style="flex-wrap:wrap">
      <label for="hist-hours">Every message is kept in full for this many hours after it arrives</label>
      {#if admin}<input id="hist-hours" type="number" min="1" max="168" bind:value={hours} style="width:6em" /><button onclick={saveHours} disabled={hours === ov.keep_hours || !(hours >= 1 && hours <= 168)}>Save</button>
      {:else}<strong>{ov.keep_hours}</strong>{/if}
    </div>
    {#if admin}<p class="small soft">A lower level removes at once what it no longer keeps. You are told how much first.</p>{/if}
  </div>

  <div class="card">
    <div class="row" style="flex-wrap:wrap"><h3 class="grow" style="margin:0">Each contact, conversation and channel</h3>
      <input bind:value={find} placeholder="Find" aria-label="Find a contact, conversation or channel" style="width:12em" /></div>
    <p class="small soft">A contact's level covers all of their nodes. A direct conversation with a node that belongs to a contact follows the contact.</p>
    <div class="scroll">
      <table class="list">
        <thead><tr><SortTh {s} key="name" /><SortTh {s} key="kind" /><SortTh {s} key="radio" /><SortTh {s} key="level" /><SortTh {s} key="source" /><SortTh {s} key="messages" /><SortTh {s} key="days" /><SortTh {s} key="oldest" /></tr></thead>
        <tbody>
          {#each shown as r (r.key)}
            <tr>
              <td><span translate="no">{r.name}</span>{#if r.person}<div class="small soft">{`Contact: ${r.person}`}</div>{/if}</td>
              <td>{KIND[r.kind]}</td>
              <td class="radio">{#if r.radio}<span class="dot" style="background:{radioColor(r.radio)}"></span> {radioLabel(r.radio)}{:else}<span class="soft">All radios</span>{/if}</td>
              <td class="lv">{#if admin && r.source !== 'person'}
                  <select value={r.own || ''} onchange={(e) => change(r, e.currentTarget.value)} aria-label={`History for ${r.name}`}>
                    <option value="">{`Default (${levelName(r.kind === 'channel' ? ov.defaults.channels : ov.defaults.contacts)})`}</option>
                    {#each LEVELS as [k, l]}<option value={k}>{l}</option>{/each}
                  </select>
                {:else}{levelName(r.level)}{/if}</td>
              <td><span class="lbl">Set by</span> {SOURCE[r.source]}</td>
              <td class="num"><span class="lbl">Messages stored</span> {r.messages}</td>
              <td class="num"><span class="lbl">Contact dates</span> {r.days}</td>
              <td>{#if r.oldest}<span class="lbl">Oldest</span> {ago(r.oldest)}{/if}</td>
            </tr>
          {:else}<tr><td colspan="8" class="soft">Nothing yet.</td></tr>{/each}
        </tbody>
      </table>
    </div>
  </div>

  <LockCard />

  <div class="card">
    <h3>Export</h3>
    <p class="small soft">History as one spreadsheet file (CSV) per conversation, channel or room in a zip, with how each message traveled, and the contact dates. JSON holds the same for other programs. Exported files are not protected: keep them somewhere safe.</p>
    <div class="row" style="flex-wrap:wrap">
      <label>From <input type="date" bind:value={from} style="width:auto" /></label>
      <label>To <input type="date" bind:value={to} style="width:auto" /></label>
      <label>Radio <select bind:value={exRadio} style="width:auto"><option value="">All radios</option>{#each app.radios as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select></label>
    </div>
    {#if lock.on}<p class="small">{lock.locked ? 'Unlock first: while it is locked, history and contacts cannot be exported.' : 'The lock is on, but exported files are plain text: anyone who has one can read it.'}</p>{/if}
    <div class="row" style="flex-wrap:wrap; margin-top:0.5em">
      <a class="button" href={'/api/history/export?format=zip' + exportQuery} download>History as CSV files (zip)</a>
      <a class="button" href={'/api/history/export?format=json' + exportQuery} download>History as JSON</a>
      {#if app.me.role !== 'viewer'}
        <a class="button" href="/api/people/export?format=csv" download>Contacts as CSV</a>
        <a class="button" href="/api/people/export?format=vcf" download>Contacts as vCard</a>
      {/if}
    </div>
  </div>
  {#if admin}
    <div class="card">
      <h3>Import</h3>
      <p class="small soft">Restore a channel's or a contact's history from a file made here with “History as JSON”. Choose the conversations to bring back. Messages keep their own times, and any that are already here are left as they are.</p>
      {#if lock.on && lock.locked}<p class="small">Unlock first: while it is locked, history cannot be restored.</p>{/if}
      <div class="row" style="flex-wrap:wrap">
        <label class="button" style="margin:0"><span>Choose a history file…</span><input type="file" accept=".json,application/json" style="display:none" onchange={(e) => readFile(e.currentTarget.files?.[0] || null)} disabled={busyImport} /></label>
        {#if file}<span class="small soft" translate="no">{file.name}</span>{/if}
        {#if busyImport}<span class="small soft" role="status">Reading the file…</span>{/if}
      </div>
      {#if restoredSay}<p class="small" role="status">{restoredSay}</p>{/if}
      {#if pre}
        {#if !pre.conversations.length}<p class="small soft">No conversations found in the file.</p>
        {:else}
          <div class="scroll">
            <table class="list">
              <thead><tr><th></th><SortTh s={importSort} key="title" /><SortTh s={importSort} key="network" /><SortTh s={importSort} key="messages" /><SortTh s={importSort} key="here" /><SortTh s={importSort} key="last" /><th>Restore into</th></tr></thead>
              <tbody>
                {#each importSort.sort(pre.conversations) as c (c.key)}
                  <tr>
                    <td><input type="checkbox" style="width:auto" bind:checked={take[c.key]} disabled={!c.targets.length || c.here >= c.messages} aria-label={`Restore ${c.title}`} /></td>
                    <td><span translate="no">{c.title}</span><div class="small soft" translate="no">{c.radio}</div>
                      {#if c.level === 'none' || c.level === 'dates'}<div class="small bad">This conversation removes each message a few hours after it arrives, so restored messages would be removed again. First set its history to Full history in the list above.</div>{/if}</td>
                    <td class="small">{c.network}</td><td class="num">{c.messages}</td><td class="num">{c.here}</td><td class="small">{c.last ? ago(c.last) : ''}</td>
                    <td>{#if !c.targets.length}<span class="small soft">No radio of this network is here.</span>
                      {:else if c.here >= c.messages}<span class="small soft">Everything is already here.</span>
                      {:else}<select bind:value={into[c.key]} aria-label={`Radio to restore ${c.title} into`}>{#if c.targets.length > 1}<option value="">Choose a radio</option>{/if}{#each c.targets as r (r.id)}<option value={r.id}>{r.label}</option>{/each}</select>{/if}</td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
          <div class="row" style="margin-top:0.5em"><button class="primary" onclick={restore} disabled={!chosen.length || busyImport}>Restore the chosen conversations</button></div>
        {/if}
      {/if}
    </div>
  {/if}
{/if}

<style>
  .grid { display: grid; grid-template-columns: max-content minmax(10em, 16em); gap: 0.4em 0.8em; align-items: center; margin-bottom: 0.5em; }
  .scroll { overflow-x: auto; }
  table.list { border-collapse: collapse; width: 100%; font-size: 0.95em; }
  table.list :global(th), table.list td { text-align: left; padding: 0.3em 0.5em; border-bottom: 1px solid var(--line); vertical-align: top; }
  td.num { text-align: right; }
  table.list select { width: auto; min-width: 10.5em; } td.radio { white-space: nowrap; }
  .lbl { display: none; }
  .dot { display: inline-block; width: 0.7em; height: 0.7em; border-radius: 50%; }
  a.button { display: inline-block; border: 1px solid var(--line); border-radius: 6px; padding: 0.3em 0.8em; text-decoration: none; color: inherit; background: var(--panel); }
  @media (max-width: 560px) {
    .grid { grid-template-columns: 1fr; }
    table.list, table.list tbody, table.list tr { display: block; }
    table.list thead { display: flex; flex-wrap: wrap; gap: 0.2em; }
    table.list thead tr { display: contents; }
    table.list td { display: inline-block; border: 0; padding: 0.15em 0.4em; }
    table.list td.lv { display: block; } td.num { text-align: left; }
    .lbl { display: inline; color: var(--soft); }
    table.list tbody tr { border-bottom: 1px solid var(--line); padding: 0.3em 0; }
  }
</style>
