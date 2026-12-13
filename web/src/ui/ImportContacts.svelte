<script lang="ts">
  // Contacts in: a vCard (.vcf) or a CSV in MeshFu's columns, or contacts picked from this phone. What would happen
  // is shown first, row by row (new, added to an existing contact, or skipped and why); rows can be left out; only
  // then is anything saved. An import only adds: nothing already kept is removed or replaced.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  let { close, initial = null }: { close: () => void; initial?: { format: 'vcf' | 'csv'; text: string } | null } = $props()
  let fmt = $state<'vcf' | 'csv'>('vcf'), text = $state(''), rows = $state<any[] | null>(null), leave = $state<Record<number, boolean>>({}), busy = $state(false), error = $state('')
  const phonePicker = typeof navigator !== 'undefined' && 'contacts' in navigator && 'ContactsManager' in window

  async function preview(f: 'vcf' | 'csv', t: string) {
    fmt = f; text = t; error = ''; rows = null; leave = {}
    try { rows = (await api('/api/people/import', 'POST', { format: f, text: t })).rows } catch (e: any) { error = e?.message || String(e) }
  }
  // a contact card received in a conversation: shown here first, like a file
  $effect(() => { if (initial) preview(initial.format, initial.text) })
  async function fromFile(e: Event) {
    const box = e.currentTarget as HTMLInputElement, file = box.files?.[0]
    box.value = ''                              // so that choosing the same file again reads it again
    if (!file) return
    if (file.size > 4 * 1024 * 1024) { error = 'The file is too large (at most 4 MB).'; return }
    preview(/\.csv$/i.test(file.name) ? 'csv' : 'vcf', await file.text())
  }
  // the phone's own contact list (Chrome on Android): the chosen contacts become vCards, then the same preview
  async function fromPhone() {
    try {
      const picked = await (navigator as any).contacts.select(['name', 'tel', 'email'], { multiple: true })
      if (!picked?.length) return
      const esc = (v: string) => String(v).replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/,/g, '\\,').replace(/;/g, '\\;')
      const cards = picked.map((c: any) => ['BEGIN:VCARD', 'VERSION:3.0', 'FN:' + esc(c.name?.[0] || c.email?.[0] || c.tel?.[0] || ''),
        ...(c.tel || []).map((t: string) => 'TEL;TYPE=CELL:' + t), ...(c.email || []).map((m: string) => 'EMAIL:' + m), 'END:VCARD'].join('\r\n'))
      preview('vcf', cards.join('\r\n'))
    } catch (e: any) { error = e?.message || String(e) }
  }
  async function apply() {
    busy = true
    const skip = (rows || []).filter((r) => leave[r.row]).map((r) => r.row)
    const out = await attempt(() => api('/api/people/import', 'POST', { format: fmt, text, apply: true, skip }))
    busy = false
    if (out) {
      app.people = out.people
      say(`Imported: ${out.done.new} new, ${out.done.update} updated, ${out.done.skip} left out.`)
      close()
    }
  }
  const ACTION: Record<string, number> = { new: 0, update: 1, skip: 2 }
  const s = sorter<any>('contacts-import', {
    row: { label: 'Row', get: (r) => r.row, kind: 'number' },
    name: { label: 'Name', get: (r) => r.name },
    action: { label: 'What happens', get: (r) => ACTION[r.action] ?? 3, kind: 'number' },
    details: { label: 'Details', get: (r) => summary(r.adds).join(' · ') },
    problems: { label: 'Problems', get: (r) => (r.problems || []).length, kind: 'number' },
  }, 'row')
  const what = (r: any) => r.action === 'new' ? 'New contact' : r.action === 'update' ? `Adds to ${r.match}` : r.reason === 'No name' ? 'Skipped: no name' : r.reason === 'Nothing new' ? `Skipped: nothing new for ${r.match}` : 'Skipped'
  const summary = (a: any) => [a?.phones?.length ? (a.phones.length === 1 ? '1 phone' : `${a.phones.length} phones`) : '',
    a?.emails?.length ? (a.emails.length === 1 ? '1 email' : `${a.emails.length} emails`) : '',
    a?.calls?.length ? (a.calls.length === 1 ? '1 call sign' : `${a.calls.length} call signs`) : '',
    a?.lxmf?.length ? (a.lxmf.length === 1 ? '1 Reticulum address' : `${a.lxmf.length} Reticulum addresses`) : '',
    a?.nodes?.length ? (a.nodes.length === 1 ? '1 node' : `${a.nodes.length} nodes`) : '',
    a?.notes ? 'notes' : ''].filter(Boolean)
  const counts = $derived({ new: (rows || []).filter((r) => r.action === 'new' && !leave[r.row]).length, update: (rows || []).filter((r) => r.action === 'update' && !leave[r.row]).length })
</script>

<div class="card imp">
  {#if initial}
  <div class="row"><h3 class="grow" style="margin:0">A contact card</h3><button onclick={close}>Close</button></div>
  <p class="small soft">What it would add is shown below. Nothing is saved until you choose to.</p>
  {:else}
  <div class="row"><h3 class="grow" style="margin:0">Import contacts</h3><button onclick={close}>Close</button></div>
  <p class="small soft">A vCard file (.vcf, as phones and email programs export contacts) or a CSV in MeshFu's columns. You see what would happen before anything is saved; an import only adds, it never removes or replaces what is already kept.</p>
  <div class="row" style="flex-wrap:wrap">
    <label class="button pick">Choose a file…<input type="file" accept=".vcf,.vcard,.csv,text/vcard,text/csv" hidden onchange={fromFile} /></label>
    {#if phonePicker}<button onclick={fromPhone}>From this phone's contacts…</button>{/if}
    <a class="button" href="/api/people/template" download>Download the CSV template</a>
  </div>
  {#if !phonePicker}<p class="small soft">To bring in a phone's contacts, share or export them from the phone as a .vcf file and choose that file here.</p>{/if}
  {/if}
  {#if error}<p class="small bad">{error}</p>{/if}
  {#if rows}
    {#if rows.length}
      <div class="list">
        <table class="small">
          <thead><tr><th>Import</th><SortTh {s} key="row" /><SortTh {s} key="name" /><SortTh {s} key="action" /><SortTh {s} key="details" /><SortTh {s} key="problems" /></tr></thead>
          <tbody>
            {#each s.sort(rows) as r (r.row)}
              <tr class:off={r.action === 'skip' || leave[r.row]}>
                <td>{#if r.action !== 'skip'}<input type="checkbox" checked={!leave[r.row]} onchange={(e) => (leave[r.row] = !e.currentTarget.checked)} aria-label={'Import ' + r.name} />{/if}</td>
                <td>{r.rows?.length > 1 ? r.rows.join(', ') : r.row}</td>
                <td translate="no">{r.name}</td>
                <td>{what(r)}</td>
                <td>{summary(r.adds).join(' · ')}</td>
                <td class="bad">{#each r.problems || [] as p}<div>{p}</div>{/each}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
      <div class="row"><span class="grow small">{`${counts.new} new, ${counts.update} updated.`}</span>
        <button class="primary" disabled={busy || !(counts.new + counts.update)} onclick={apply}>{busy ? 'Importing…' : 'Import'}</button></div>
    {:else}<p class="small soft">The file has no contacts.</p>{/if}
  {/if}
</div>

<style>
  .imp { display: flex; flex-direction: column; gap: 0.5em; } .pick { margin: 0; font-size: inherit; color: inherit; }
  .list { max-height: 22em; overflow: auto; border: 1px solid var(--line); border-radius: 6px; }
  table { width: 100%; border-collapse: collapse; } td, table :global(th), th { text-align: left; padding: 0.25em 0.5em; border-bottom: 1px solid var(--line); vertical-align: top; }
  tr.off td { color: var(--soft); } input[type='checkbox'] { width: auto; margin: 0; }
</style>
