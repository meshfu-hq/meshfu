<script lang="ts">
  // Link nodes to a contact: type to find them (name, short name, node id or radio), tick as many as wanted, link them
  // at once. A node that is already someone else's says whose, and is moved only after asking.
  import { app, attempt, radioLabel, nodeName, listed } from '../lib/state.svelte'
  import { dateText } from '../lib/prefs.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  let { person, close }: { person: any; close: () => void } = $props()
  let q = $state(''), picked = $state<Record<string, boolean>>({})
  const owner = (id: number | null) => (id ? app.people.find((p) => p.id === id)?.name || '' : '')
  const all = $derived(app.radios.flatMap((r) => (app.nodes[r.id] || []).filter(listed).map((n) => ({
    key: r.id + '|' + n.node_id, radio: r.id, node_id: n.node_id, name: nodeName(r.id, n.node_id), short: n.short_name || '',
    person_id: n.person_id || null, heard: n.last_heard || 0 }))).filter((n) => n.person_id !== person.id))
  const found = $derived.by(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return all.filter((n) => words.every((w) => (n.name + ' ' + n.short + ' ' + n.node_id + ' ' + radioLabel(n.radio)).toLowerCase().includes(w)))
  })
  const s = sorter<any>('contacts-link', {
    name: { label: 'Node', get: (n) => n.name },
    radio: { label: 'Radio', get: (n) => radioLabel(n.radio) },
    id: { label: 'ID', get: (n) => n.node_id },
    heard: { label: 'Last heard', get: (n) => n.heard, kind: 'time' },
    owner: { label: 'Linked to', get: (n) => owner(n.person_id) },
  }, 'heard')
  const chosen = $derived(all.filter((n) => picked[n.key]))
  async function link() {
    const taken = chosen.filter((n) => n.person_id)
    if (taken.length && !confirm(taken.length === 1 ? `${taken[0].name} is linked to ${owner(taken[0].person_id)}. Move it to ${person.name}?` : `${taken.length} of these nodes are linked to other contacts. Move them to ${person.name}?`)) return
    if (await attempt(() => api('/api/people/' + person.id, 'PATCH', { add: chosen.map((n) => ({ radio: n.radio, node_id: n.node_id })) }))) close()
  }
</script>

<div class="linker">
  <div class="row"><input bind:value={q} placeholder="Find a node: name, short name, ID or radio" aria-label="Find a node" class="grow" />
    <button class="primary" disabled={!chosen.length} onclick={link}>{chosen.length === 0 ? 'Link' : chosen.length === 1 ? 'Link 1 node' : `Link ${chosen.length} nodes`}</button>
    <button onclick={close}>Cancel</button></div>
  <div class="list">
    <table class="small">
      <thead><tr><th></th><SortTh {s} key="name" /><SortTh {s} key="radio" /><SortTh {s} key="id" /><SortTh {s} key="heard" /><SortTh {s} key="owner" /></tr></thead>
      <tbody>
        {#each s.sort(found).slice(0, 300) as n (n.key)}
          <tr class:taken={!!n.person_id}>
            <td><input type="checkbox" bind:checked={picked[n.key]} aria-label={'Link ' + n.name} /></td>
            <td translate="no">{n.name}{#if n.short}<span class="soft"> · {n.short}</span>{/if}</td>
            <td>{radioLabel(n.radio)}</td><td class="mono" translate="no">{n.node_id}</td>
            <td class="soft">{n.heard ? dateText(new Date(n.heard * 1000)) : ''}</td>
            <td translate="no">{owner(n.person_id)}</td>
          </tr>
        {:else}<tr><td colspan="6" class="soft">No node matches.</td></tr>{/each}
      </tbody>
    </table>
  </div>
  {#if found.length > 300}<p class="small soft">{`Showing 300 of ${found.length}. Type more to narrow it down.`}</p>{/if}
</div>

<style>
  .linker { display: flex; flex-direction: column; gap: 0.4em; margin-top: 0.5em; }
  .list { max-height: 18em; overflow: auto; border: 1px solid var(--line); border-radius: 6px; }
  table { width: 100%; border-collapse: collapse; } td, table :global(th) { text-align: left; padding: 0.2em 0.5em; border-bottom: 1px solid var(--line); }
  tr.taken td { color: var(--soft); } .mono { font-family: ui-monospace, monospace; } input[type='checkbox'] { width: auto; margin: 0; }
</style>
