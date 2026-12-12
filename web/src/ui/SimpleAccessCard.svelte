<script lang="ts">
  // Admin: for each adult (simple) account, the people and group channels it may see and talk in besides its Safety
  // circles' (api/simple_access.py). The server answers an adult account with nothing else.
  import { api } from '../lib/api'
  import { app, attempt, say } from '../lib/state.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { t } from '../lib/i18n.svelte'
  import SortPick from './SortPick.svelte'

  let { accounts = [] }: { accounts?: any[] } = $props()
  type Row = { name: string; people: number[]; channels: [string, number][] }
  let rows = $state<Row[]>([]), open = $state(''), people = $state<number[]>([]), chans = $state<string[]>([])
  const adults = $derived(accounts.filter((a) => a.role === 'adult').map((a) => a.name).join('|'))
  $effect(() => { adults; load() })
  async function load() { rows = (await attempt(() => api('/api/simple/access')))?.accounts || [] }
  const sort = sorter<Row>('simple-access', {
    name: { label: 'Account', get: (r) => r.name },
    people: { label: 'People', get: (r) => r.people.length, kind: 'number' },
    channels: { label: 'Channels', get: (r) => r.channels.length, kind: 'number' },
  }, 'name')
  const contacts = $derived([...(app.people || [])].sort((a: any, b: any) => (a.name || '').localeCompare(b.name || '')))
  const channels = $derived(app.radios.flatMap((r: any) => (r.channels || []).filter((c: any) => c.index != null)
    .map((c: any) => ({ key: r.id + '|' + c.index, radio: r.id, index: c.index, title: (r.label || r.id) + ': ' + (c.name || t('Channel {n}', { n: c.index })) }))))
  function edit(r: Row) {
    if (open === r.name) { open = ''; return }
    open = r.name; people = [...r.people]; chans = r.channels.map(([rid, i]) => rid + '|' + i)
  }
  function flip<T>(list: T[], v: T): T[] { return list.includes(v) ? list.filter((x) => x !== v) : [...list, v] }
  async function save(r: Row) {
    const out = await attempt(() => api('/api/simple/access/' + encodeURIComponent(r.name), 'PUT',
      { people, channels: chans.map((k) => { const i = k.lastIndexOf('|'); return [k.slice(0, i), Number(k.slice(i + 1))] }) }))
    if (out) { open = ''; await load(); say(t('Saved for {account}.', { account: r.name })) }
  }
</script>

{#if rows.length}
  <div class="row"><h2 class="grow" style="margin:0">Adult (simple) accounts</h2>{#if rows.length > 1}<SortPick s={sort} />{/if}</div>
  <div class="card">
    <p class="small soft">An adult (simple) account sees the people of its Safety circles and their circle's channel. Add more people and channels here. It sees and talks in nothing else.</p>
    {#each sort.sort(rows) as r (r.name)}
      <div class="acct">
        <div class="row"><strong class="grow">{r.name}</strong>
          <span class="small soft">{t('{people} people, {channels} channels', { people: r.people.length, channels: r.channels.length })}</span>
          <button onclick={() => edit(r)}>{open === r.name ? 'Close' : 'Change…'}</button></div>
        {#if open === r.name}
          <div class="pick">
            <h4>People</h4>
            {#if !contacts.length}<p class="small soft">No contacts yet. Add them under Contacts.</p>{/if}
            {#each contacts as p (p.id)}
              <label class="tick"><input type="checkbox" checked={people.includes(p.id)} onchange={() => (people = flip(people, p.id))} /> <span>{p.name || t('Locked contact')}</span></label>
            {/each}
            <h4>Group channels</h4>
            {#if !channels.length}<p class="small soft">No channels to choose from.</p>{/if}
            {#each channels as c (c.key)}
              <label class="tick"><input type="checkbox" checked={chans.includes(c.key)} onchange={() => (chans = flip(chans, c.key))} /> <span>{c.title}</span></label>
            {/each}
            <p><button class="primary" onclick={() => save(r)}>Save</button></p>
          </div>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .acct { padding: 0.5em 0; border-bottom: 1px solid var(--line); }
  .acct:last-child { border-bottom: 0; }
  .pick { padding: 0.3em 0 0 0.5em; }
  h4 { margin: 0.6em 0 0.3em; }
  .tick { display: flex; gap: 0.5em; align-items: center; margin: 0.2em 0; min-height: 2.2em; }
  .tick input { width: auto; }
</style>
