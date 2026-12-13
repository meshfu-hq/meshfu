<script lang="ts">
  // Connections: bridges between private channels on different radios (text and voice), and where TAK went
  import { app, attempt, radioLabel, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import VoiceBridges from './VoiceBridges.svelte'

  const admin = $derived(app.me.role === 'admin')
  const privates = $derived(app.radios.flatMap((r) => r.channels.filter((c) => c.private).map((c) => ({ key: r.id + '|' + c.index, radio: r.id, index: c.index, name: c.name || c.title }))))
  let a = $state(''), b = $state(''), perMinute = $state(6), oneWay = $state(false)

  async function addBridge(e: Event) {
    e.preventDefault()
    const end = (k: string, send = true) => { const [radio, index] = k.split('|'); return { radio, index: Number(index), send } }
    // an end's `send` says MeshFu may send into it: one way, first to second, means nothing is sent into the first
    if (await attempt(() => api('/api/bridges', 'POST', { a: end(a, !oneWay), b: end(b), per_minute: perMinute }))) { a = ''; b = '' }
  }
  const patch = (id: number, body: object) => attempt(() => api('/api/bridges/' + id, 'PATCH', body))
  // bridges sort by any of what they show; first in the order they were added
  const endName = (e: any) => radioLabel(e.radio) + ' ' + (e.name || 'Slot ' + e.index)
  const bridgeSort = sorter<any>('links-bridges', {
    added: { label: 'Added', get: (br) => br.id, kind: 'time' },
    a: { label: 'First channel', get: (br) => endName(br.ends[0]) },
    b: { label: 'Second channel', get: (br) => endName(br.ends[1]) },
    both: { label: 'Both ways', get: (br) => !!(br.ends[0].send && br.ends[1].send), kind: 'flag' },
    enabled: { label: 'Enabled', get: (br) => !!br.enabled, kind: 'flag' },
    problem: { label: 'Problems', get: (br) => br.ends.some((e: any) => e.problem), kind: 'flag' },
    rate: { label: 'Messages per minute', get: (br) => br.per_minute, kind: 'number' },
    carried: { label: 'Relayed', get: (br) => br.carried, kind: 'number' },
    dropped: { label: 'Dropped', get: (br) => br.dropped, kind: 'number' },
    note: { label: 'Note', get: (br) => br.note },
  }, 'added', 'asc')
  // TAK is no longer set here: it has panes of its own (SifuTAK in the left bar)
  const has = (id: string) => app.plugins.some((p) => p.id === id && p.enabled)
</script>

<div class="page">
  <div class="row"><h2 class="grow" style="margin:0">Bridges</h2>{#if app.bridges.length > 1}<SortPick s={bridgeSort} />{/if}</div>
  <p class="small soft">A bridge relays messages from a private channel on one radio to a private channel on another. Open channels are never bridged. A relayed message reads “»MT Alice: message text”.</p>
  {#each bridgeSort.sort(app.bridges) as br (br.id)}
    <div class="card">
      <div class="row">
        <strong class="grow">
          {#each br.ends as e, i}{#if i} {br.ends[0].send && br.ends[1].send ? '⇄' : br.ends[1].send ? '→' : '←'} {/if}<span class="chip" style="background:{radioColor(e.radio)}">{radioLabel(e.radio)}</span> {e.name || 'Slot ' + e.index}{/each}
        </strong>
        {#if admin}
          <button onclick={() => patch(br.id, { enabled: !br.enabled })}>{br.enabled ? 'Disable' : 'Enable'}</button>
          <button class="danger" onclick={() => confirm('Remove this bridge?') && attempt(() => api('/api/bridges/' + br.id, 'DELETE'))}>Remove</button>
        {/if}
      </div>
      {#each br.ends as e}{#if e.problem}<div class="bad small">{radioLabel(e.radio)}: {e.problem}</div>{/if}{/each}
      <div class="small soft">{br.enabled ? 'Enabled' : 'Disabled'} · max {br.per_minute} per minute each way · relayed {br.carried}, dropped {br.dropped}{br.note ? ' · ' + br.note : ''}</div>
    </div>
  {:else}<p class="soft">No bridges.</p>{/each}
  {#if admin}
    <form class="card" onsubmit={addBridge}>
      <h3>Add bridge</h3>
      {#if privates.length < 2}
        <p class="soft small">A bridge requires two private channels, usually on two radios. {privates.length} found on the connected radios.</p>
      {:else}
        <div class="row">
          <select bind:value={a} required aria-label="First channel"><option value="">First channel…</option>{#each privates as c}<option value={c.key}>{radioLabel(c.radio)}: {c.name}</option>{/each}</select>
          <select bind:value={b} required aria-label="Second channel"><option value="">Second channel…</option>{#each privates.filter((c) => c.key !== a) as c}<option value={c.key}>{radioLabel(c.radio)}: {c.name}</option>{/each}</select>
        </div>
        <div class="row" style="margin-top:0.6em">
          <label class="row" style="margin:0">Messages per minute <input type="number" min="1" max="30" bind:value={perMinute} style="width:5em" /></label>
          <label class="row" style="margin:0"><input type="checkbox" bind:checked={oneWay} style="width:auto" /> One-way only (first to second)</label>
          <span class="grow"></span><button class="primary">Add</button>
        </div>
      {/if}
    </form>
  {/if}

  <VoiceBridges />

  <h2>TAK</h2>
  <div class="card">
    <p style="margin-top:0">TAK has its own panes, under SifuTAK in the left bar.</p>
    <div class="row" style="flex-wrap:wrap">
      {#if has('takdevices')}<button onclick={() => (app.tab = 'plugin:takdevices')}>TAK devices</button>{/if}
      {#if has('takserver')}<button onclick={() => (app.tab = 'plugin:takserver')}>TAK Server</button>{/if}
      {#if admin && (!has('takdevices') || !has('takserver'))}<button onclick={() => (app.tab = 'plugins')}>Plugin manager</button>{/if}
    </div>
    <p class="small soft">TAK devices lets ATAK, iTAK and WinTAK connect straight to this server. TAK Server connects MeshFu to an external TAK server. An administrator enables each in the Plugin manager.</p>
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 50em; }
</style>
