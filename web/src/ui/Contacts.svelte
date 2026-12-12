<script lang="ts">
  // Contacts: a person's nodes on several radios linked together, plus their phones, email addresses, call signs,
  // Reticulum addresses and notes; the networks that puts them on; the way they prefer to be reached; and contacts in
  // and out as vCard or CSV (services/contacts.py on the server).
  import NodeLink from './NodeLink.svelte'
  import LinkNodes from './LinkNodes.svelte'
  import ImportContacts from './ImportContacts.svelte'
  import ContactCode from './ContactCode.svelte'
  import ShareContact from './ShareContact.svelte'
  import { app, attempt, radioLabel, radioColor, nodeName, findNode, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import { lock, needLock } from '../lib/lock.svelte'
  needLock()

  const can = $derived(app.me.role !== 'viewer')
  let person = $state(''), linking = $state<number | null>(null), importing = $state(false), coding = $state(false), selected = $state<Record<number, boolean>>({}), sharing = $state<number | null>(null)
  const LABELS: [string, string][] = [['mobile', 'Mobile'], ['home', 'Home'], ['work', 'Work'], ['satellite', 'Satellite'], ['other', 'Other']]
  const labelOf = (l: string) => LABELS.find(([k]) => k === l)?.[1] || 'Phone'
  const heard = (radio: string, id: string) => findNode(radio, id)?.last_heard || 0
  const present = (p: any) => p.nodes.some((n: any) => Date.now() / 1000 - heard(n.radio, n.node_id) < 900)
  const short = (a: string) => a.slice(0, 8) + '…'

  async function messageAll(p: any) {
    const text = prompt(p.nodes.length === 1 ? `Message to ${p.name} (sent to their one node):` : `Message to ${p.name} (sent to each of their ${p.nodes.length} nodes):`)
    if (!text?.trim()) return
    let ok = 0
    for (const n of p.nodes) if (await attempt(() => api(`/api/radios/${n.radio}/messages`, 'POST', { text: text.trim(), peer: n.node_id }))) ok++
    say(`Sent to ${ok} of ${p.nodes.length} nodes.`)
  }
  // the preferred way first; where MeshFu cannot send that way itself (email, a phone with no SMS modem here), the
  // device's own mail or messages app opens instead
  async function reach(p: any) {
    const w: any = await attempt(() => api(`/api/people/${p.id}/ways`))
    if (!w) return
    const sendable = w.ways.filter((x: any) => x.can_send), pr = w.prefer || {}
    if (pr.email) { location.href = 'mailto:' + pr.email; return }
    if (pr.phone && !sendable.some((x: any) => x.kind === 'phone' && x.node_id === pr.phone)) { location.href = 'sms:' + pr.phone; return }
    if (!sendable.length) {
      if (w.emails.length) { location.href = 'mailto:' + w.emails[0]; return }
      if (w.phones.length) { location.href = 'sms:' + w.phones[0].number; return }
      return say(`${p.name} cannot be reached from here now: none of their ways goes through a radio connected here.`)
    }
    const text = prompt(`Message to ${p.name} (sent the best way: the one they prefer, else the one heard last):`)
    if (!text?.trim()) return
    const r: any = await attempt(() => api(`/api/people/${p.id}/send`, 'POST', { text: text.trim() }))
    if (!r) return
    const sent = r.way.preferred ? `Sent to ${p.name} by ${r.way.radio_label} (${r.way.protocol}), as they prefer.` : `Sent to ${p.name} by ${r.way.radio_label} (${r.way.protocol}).`
    say(r.others.length ? `${sent} Other ways: ${r.others.map((x: any) => x.radio_label).join(', ')}.` : sent)
  }
  const reachable = (p: any) => p.nodes.length || p.phones.length || p.emails.length || p.calls.length || p.lxmf.length

  // contacts, and the nodes of each contact (one choice for all of them), sort by any of what they show
  const peopleSort = sorter<any>('contacts-people', {
    name: { label: 'Name', get: (p) => p.name },
    present: { label: 'Heard recently', get: (p) => present(p), kind: 'flag' },
    nodes: { label: 'Number of nodes', get: (p) => p.nodes.length, kind: 'number' },
    networks: { label: 'Number of networks', get: (p) => (p.networks || []).length, kind: 'number' },
    phone: { label: 'Phone', get: (p) => p.phones[0]?.number || '' },
    email: { label: 'Email', get: (p) => p.emails[0] || '' },
    call: { label: 'Call sign', get: (p) => p.calls[0] || '' },
  }, 'name')
  const nodeSort = sorter<any>('contacts-nodes', {
    radio: { label: 'Radio', get: (n) => radioLabel(n.radio) },
    name: { label: 'Name', get: (n) => nodeName(n.radio, n.node_id) },
  }, 'radio')

  async function addPerson(e: Event) {
    e.preventDefault()
    if (await attempt(() => api('/api/people', 'POST', { name: person }))) person = ''
  }
  const unlink = (p: any, n: any) => attempt(() => api('/api/people/' + p.id, 'PATCH', { remove: [{ radio: n.radio, node_id: n.node_id }] }))
  const forget = (p: any, ref: any) => attempt(() => api('/api/people/' + p.id, 'PATCH', { pending: p.pending.filter((r: any) => !(r.protocol === ref.protocol && r.node_id === ref.node_id)) }))

  // ---- editing one contact: its lists, notes and the preferred way
  let edit = $state<any>(null)
  const preferValue = (p: any) => {
    const pr = p.prefer || {}
    return pr.radio ? `node|${pr.radio}|${pr.node_id}` : pr.phone ? `phone|${pr.phone}` : pr.email ? `email|${pr.email}` : pr.call ? `call|${pr.call}` : pr.lxmf ? `lxmf|${pr.lxmf}` : ''
  }
  function startEdit(p: any) {
    edit = { id: p.id, name: p.name, notes: p.notes || '', phones: p.phones.map((x: any) => ({ ...x })), emails: [...p.emails], calls: [...p.calls], lxmf: [...p.lxmf], prefer: preferValue(p), nodes: p.nodes }
  }
  const preferChoices = (e: any): [string, string][] => [
    ...e.nodes.map((n: any) => [`node|${n.radio}|${n.node_id}`, `${radioLabel(n.radio)}: ${nodeName(n.radio, n.node_id)}`]),
    ...e.phones.filter((x: any) => x.number.trim()).map((x: any) => [`phone|${x.number.trim()}`, `${labelOf(x.label)}: ${x.number.trim()}`]),
    ...e.emails.filter((x: string) => x.trim()).map((x: string) => [`email|${x.trim()}`, `Email: ${x.trim()}`]),
    ...e.calls.filter((x: string) => x.trim()).map((x: string) => [`call|${x.trim().toUpperCase()}`, `Call sign: ${x.trim().toUpperCase()}`]),
    ...e.lxmf.filter((x: string) => x.trim()).map((x: string) => [`lxmf|${x.trim().toLowerCase()}`, `Reticulum: ${short(x.trim().toLowerCase())}`]),
  ]
  async function saveEdit(ev: Event) {
    ev.preventDefault()
    const [kind, a, b] = (edit.prefer || '').split('|')
    const prefer = !kind ? null : kind === 'node' ? { radio: a, node_id: b } : { [kind]: a }
    const body = { name: edit.name.trim(), notes: edit.notes.trim() || null, phones: edit.phones.filter((x: any) => x.number.trim()),
      emails: edit.emails.filter((x: string) => x.trim()), calls: edit.calls.filter((x: string) => x.trim()), lxmf: edit.lxmf.filter((x: string) => x.trim()), prefer }
    if (await attempt(() => api('/api/people/' + edit.id, 'PATCH', body))) { edit = null; say('Saved.') }
  }
  const LISTS: [string, string, string, string][] = [['emails', 'Email addresses', 'name@example.org', 'Add an email address'], ['calls', 'Call signs (amateur or GMRS)', 'W1AW', 'Add a call sign'],
    ['lxmf', 'Reticulum addresses', '32 hexadecimal characters', 'Add a Reticulum address']]

  // ---- out: all contacts, or the ones ticked
  const ticked = $derived(app.people.filter((p) => selected[p.id]).map((p) => p.id))
  const exportUrl = (fmt: string) => `/api/people/export?format=${fmt}` + (ticked.length ? '&ids=' + ticked.join(',') : '')
</script>

<div class="page">
  <div class="row" style="flex-wrap:wrap"><h2 class="grow" style="margin:0">Contacts</h2>{#if app.people.length > 1}<SortPick s={peopleSort} />{/if}{#if app.people.some((p) => p.nodes.length > 1)}<SortPick s={nodeSort} label="Sort nodes" />{/if}</div>
  <p class="small soft">A contact brings together a person's nodes on every radio, their phones, email addresses, call signs and Reticulum addresses. The dot shows whether any of their nodes was heard in the last 15 minutes. “Message” uses the way they prefer, else the best one available, and says which it used.</p>
  {#if lock.locked}<p class="small locknote">🔒 Contacts are locked. Their names and details show again once an administrator unlocks them under Settings, History.</p>{/if}
  {#if can}
    <div class="row tools" style="flex-wrap:wrap">
      <button onclick={() => { coding = !coding; importing = false }}>Add from a code…</button>
      <button onclick={() => { importing = !importing; coding = false }}>Import…</button>
      <a class="button" href={exportUrl('vcf')} download>{ticked.length ? `Export ${ticked.length} as vCard` : 'Export all as vCard'}</a>
      <a class="button" href={exportUrl('csv')} download>{ticked.length ? `Export ${ticked.length} as CSV` : 'Export all as CSV'}</a>
      {#if ticked.length}<button onclick={() => (selected = {})}>Clear the selection</button>{/if}
    </div>
    {#if coding}<ContactCode close={() => (coding = false)} />{/if}
    {#if importing}<ImportContacts close={() => (importing = false)} />{/if}
  {/if}
  {#each peopleSort.sort(app.people) as p (p.id)}
    <div class="card" class:picked={selected[p.id]}>
      <div class="row" style="flex-wrap:wrap">
        {#if can}<input type="checkbox" bind:checked={selected[p.id]} aria-label={'Select ' + p.name} title="Select for export" />{/if}
        <span class="dot" style="background:{present(p) ? 'var(--ok)' : '#8a94a0'}" title={present(p) ? 'Heard in the last 15 minutes' : 'Not heard recently'}></span>
        {#if p.locked}<strong class="grow soft">🔒 Locked contact</strong>{:else}<strong class="grow" translate="no">{p.name}</strong>{/if}
        {#if can && reachable(p)}<button class="primary" onclick={() => reach(p)}>Message…</button>{/if}
        {#if can && p.nodes.length > 1}<button onclick={() => messageAll(p)}>Message all…</button>{/if}
        {#if !p.locked}<button onclick={() => (sharing = sharing === p.id ? null : p.id)}>Share…</button>{/if}
        {#if can}{#if !p.locked}<button onclick={() => (edit?.id === p.id ? (edit = null) : startEdit(p))}>{edit?.id === p.id ? 'Close' : 'Edit'}</button>{/if}
          <button class="danger" onclick={() => confirm(`Remove ${p.name}? Their nodes are kept.`) && attempt(() => api('/api/people/' + p.id, 'DELETE'))}>Remove</button>{/if}
      </div>
      {#if p.networks?.length}<div class="nets">{#each p.networks as net}<span class="net">{net}</span>{/each}</div>{/if}
      {#if sharing === p.id}<ShareContact person={p} close={() => (sharing = null)} />{/if}
      {#if edit?.id === p.id}
        <form class="editor" onsubmit={saveEdit}>
          <label for={'pn' + p.id}>Name</label><input id={'pn' + p.id} bind:value={edit.name} required maxlength="60" />
          <span class="lbl">Phones</span>
          {#each edit.phones as ph, i}<div class="row"><select bind:value={ph.label} style="width:auto" aria-label="Kind of phone">{#each LABELS as [k, t]}<option value={k}>{t}</option>{/each}</select>
            <input bind:value={ph.number} placeholder="+1 555 0100" aria-label="Phone number" class="grow" /><button type="button" onclick={() => edit.phones.splice(i, 1)} aria-label="Remove this phone">×</button></div>{/each}
          <button type="button" class="add" onclick={() => edit.phones.push({ number: '', label: 'mobile' })}>Add a phone</button>
          {#each LISTS as [key, title, hint, more] (key)}
            <span class="lbl">{title}</span>
            {#each edit[key] as _, i}<div class="row"><input bind:value={edit[key][i]} placeholder={hint} aria-label={title} class="grow" /><button type="button" onclick={() => edit[key].splice(i, 1)} aria-label="Remove">×</button></div>{/each}
            <button type="button" class="add" onclick={() => edit[key].push('')}>{more}</button>
          {/each}
          <label for={'pp' + p.id}>Preferred way to reach them</label>
          <select id={'pp' + p.id} bind:value={edit.prefer}><option value="">The best one available</option>{#each preferChoices(edit) as [v, t]}<option value={v}>{t}</option>{/each}</select>
          <label for={'po' + p.id}>Notes</label><textarea id={'po' + p.id} bind:value={edit.notes} rows="3" maxlength="2000"></textarea>
          <div class="row" style="margin-top:0.6em"><span class="grow"></span><button type="button" onclick={() => (edit = null)}>Cancel</button><button class="primary">Save</button></div>
        </form>
      {:else}
        <div class="facts small">
          {#each p.phones as ph}<div><span class="soft">{labelOf(ph.label)}</span> <a href={'tel:' + ph.number} translate="no">{ph.number}</a>{#if p.prefer?.phone === ph.number}<span class="pref">★ preferred</span>{/if}</div>{/each}
          {#each p.emails as m}<div><span class="soft">Email</span> <a href={'mailto:' + m} translate="no">{m}</a>{#if p.prefer?.email === m}<span class="pref">★ preferred</span>{/if}</div>{/each}
          {#each p.calls as c}<div><span class="soft">Call sign</span> <span translate="no">{c}</span>{#if p.prefer?.call === c}<span class="pref">★ preferred</span>{/if}</div>{/each}
          {#each p.lxmf as a}<div><span class="soft">Reticulum</span> <span translate="no" title={a}>{short(a)}</span>{#if p.prefer?.lxmf === a}<span class="pref">★ preferred</span>{/if}</div>{/each}
          {#if p.notes}<div class="notes" translate="no">{p.notes}</div>{/if}
          {#each p.pending as ref}<div><span class="soft">Not heard here yet</span> <span translate="no">{ref.protocol}:{ref.node_id}</span>{#if can}<button class="mini" onclick={() => forget(p, ref)} aria-label="Forget this node">×</button>{/if}</div>{/each}
        </div>
        {#each nodeSort.sort(p.nodes) as n (n.radio + '|' + n.node_id)}
          <div class="row small"><span class="chip" style="background:{radioColor(n.radio)}">{radioLabel(n.radio)}</span><span class="grow ellipsis"><NodeLink radio={n.radio} node={n.node_id} /></span>
            {#if p.prefer?.radio === n.radio && p.prefer?.node_id === n.node_id}<span class="pref">★ preferred</span>{/if}
            {#if can}<button onclick={() => unlink(p, n)}>Unlink</button>{/if}</div>
        {:else}{#if !p.pending.length}<div class="small soft">No nodes linked yet.</div>{/if}{/each}
        {#if can}
          {#if linking === p.id}<LinkNodes person={p} close={() => (linking = null)} />
          {:else}<div class="row" style="margin-top:0.4em"><button onclick={() => (linking = p.id)}>Link nodes…</button></div>{/if}
        {/if}
      {/if}
    </div>
  {:else}<p class="soft">No contacts.</p>{/each}
  {#if can}
    <form class="card row" onsubmit={addPerson}><input class="grow" bind:value={person} placeholder="Contact name" required maxlength="60" /><button class="primary">Add</button></form>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; }
  .card.picked { border-color: var(--accent); }
  .nets { display: flex; gap: 0.3em; flex-wrap: wrap; margin: 0.3em 0; } .net { font-size: 0.75em; padding: 0.05em 0.5em; border-radius: 999px; border: 1px solid var(--line); color: var(--soft); }
  .facts { display: flex; flex-direction: column; gap: 0.15em; margin: 0.3em 0 0.4em; } .notes { white-space: pre-wrap; color: var(--ink); }
  .pref { margin-left: 0.5em; color: var(--accent); font-size: 0.85em; } .mini { padding: 0 0.4em; margin-left: 0.4em; }
  .editor { display: flex; flex-direction: column; gap: 0.25em; margin-top: 0.4em; } .editor .lbl { font-size: 0.9em; color: var(--soft); margin-top: 0.6em; }
  .editor .add { align-self: flex-start; padding: 0.15em 0.6em; font-size: 0.85em; }
  input[type='checkbox'] { width: auto; margin: 0; }
</style>
