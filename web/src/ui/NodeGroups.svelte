<script lang="ts">
  // The Node groups plugin: personal and team (each optional, named and colored) and tags given a color, and which nodes
  // are in each. Stored on the server, the same for everyone; administrators change them.
  import { app, attempt, groups, tagsOf, STANDARD_TAGS, nodeName, radioLabel, type NodeGroups } from '../lib/state.svelte'
  import { api } from '../lib/api'

  const admin = $derived(app.me?.role === 'admin')
  const all = $derived(Object.values(app.nodes).flat() as any[])
  const save = (patch: Partial<NodeGroups>) => attempt(async () => { app.prefs = await api('/api/prefs', 'PUT', { node_groups: { ...groups(), ...patch } }) })
  const paintPersonal = (color: string | null) => attempt(async () => { app.prefs = await api('/api/prefs', 'PUT', { mine_color: color }) })
  let newTag = $state(''), newColor = $state('#b7791f'), open = $state('')
  const tagsInUse = $derived([...new Set(all.flatMap((n) => tagsOf(n)).concat(STANDARD_TAGS))].sort())
  const members = (key: string) => all.filter((n) => (key === 'personal' ? !!n.owned : key === 'team' ? !!n.team : tagsOf(n).some((t) => t.toLowerCase() === key.toLowerCase())))
  const unmark = (n: any, key: string) => attempt(async () => {
    const body = key === 'personal' ? { owned: 0 } : key === 'team' ? { team: 0 } : { tags: tagsOf(n).filter((t) => t.toLowerCase() !== key.toLowerCase()) }
    await api(`/api/radios/${encodeURIComponent(n.radio_id)}/nodes/${encodeURIComponent(n.node_id)}`, 'PATCH', body)
  })
</script>

{#snippet list(key: string)}
  {@const m = members(key)}
  <button class="mini" onclick={() => (open = open === key ? '' : key)} disabled={!m.length}>{m.length} node{m.length === 1 ? '' : 's'}{m.length ? (open === key ? ' ▴' : ' ▾') : ''}</button>
  {#if open === key}
    <div class="members">
      {#each m as n (n.radio_id + '|' + n.node_id)}
        <div class="row small"><span class="grow ellipsis">{nodeName(n.radio_id, n.node_id)} <span class="soft">· {radioLabel(n.radio_id)}</span></span>
          {#if admin || app.me?.role === 'operator'}<button class="mini" onclick={() => unmark(n, key)}>Take out</button>{/if}</div>
      {/each}
    </div>
  {/if}
{/snippet}

<div class="page">
  <h2>Node groups</h2>
  <p class="small soft">Put nodes in groups from their details (on the map, or anywhere a node's name is shown). A node takes the color of its first group: personal, then team, then a tag with a color, unless it was given a color of its own. A group that is off is not offered in node details and gives no color; its nodes keep their mark for when it is turned on again. The same for everyone on this server.</p>

  <div class="card">
    <h3>Personal and team</h3>
    {#each ['personal', 'team'] as const as k (k)}
      {@const g = groups()[k]}
      <div class="grp" class:off={!g.on}>
        <span class="dot" style="background:{g.color || 'transparent'};{g.color ? '' : 'border:1px dashed var(--soft)'}"></span>
        {#if admin}
          <label class="row" style="margin:0" title={g.on ? 'Turn this group off' : 'Turn this group on'}><input type="checkbox" checked={g.on} onchange={(e) => save({ [k]: { ...g, on: e.currentTarget.checked } })} style="width:auto" aria-label={'Use the group ' + g.name} /> On</label>
          <input value={g.name} maxlength="24" onchange={(e) => save({ [k]: { ...g, name: e.currentTarget.value } })} style="max-width:10em" aria-label="Name of the group" />
        {:else}<strong>{g.name}</strong>{/if}
        <span class="grow small soft">{k === 'personal' ? 'Nodes you carry or run' : 'Nodes of your team'}{g.on ? '' : ' · off'}</span>
        {@render list(k)}
        {#if admin}
          <input type="color" value={g.color || '#0b8a6f'} onchange={(e) => (k === 'personal' ? paintPersonal(e.currentTarget.value) : save({ team: { ...g, color: e.currentTarget.value } }))} aria-label={'Color of ' + g.name} />
          {#if k === 'personal' && app.prefs?.mine_color !== app.prefs?.mine_color_default}<button class="mini" onclick={() => paintPersonal(null)}>Default color</button>{/if}
          {#if k === 'team' && g.color}<button class="mini" onclick={() => save({ team: { ...g, color: '' } })} title="Team nodes keep their radio's color">No color</button>{/if}
        {/if}
      </div>
    {/each}
  </div>

  <div class="card">
    <h3>Tags with a color</h3>
    <p class="small soft">Any tag can be a group: a node with the tag takes its color (after personal and team). Tags are set in a node's details.</p>
    {#each groups().labels as l, i (l.tag)}
      <div class="grp">
        <span class="dot" style="background:{l.color}"></span><strong>{l.tag}</strong><span class="grow"></span>
        {@render list(l.tag)}
        {#if admin}
          <input type="color" value={l.color} onchange={(e) => save({ labels: groups().labels.map((x, j) => (j === i ? { ...x, color: e.currentTarget.value } : x)) })} aria-label={'Color of ' + l.tag} />
          <button class="mini" onclick={() => save({ labels: groups().labels.filter((_, j) => j !== i) })}>Remove</button>
        {/if}
      </div>
    {:else}<p class="small soft">None yet.</p>{/each}
    {#if admin}
      <div class="row" style="margin-top:0.5em">
        <input list="ng-tags" bind:value={newTag} placeholder="Tag, for example Repeater" maxlength="24" style="max-width:14em" aria-label="Tag" />
        <datalist id="ng-tags">{#each tagsInUse as x}<option value={x}></option>{/each}</datalist>
        <input type="color" bind:value={newColor} aria-label="Color for the tag" />
        <button class="primary" onclick={() => { if (newTag.trim()) { save({ labels: [...groups().labels, { tag: newTag.trim(), color: newColor }] }); newTag = '' } }} disabled={!newTag.trim()}>Add</button>
      </div>
    {:else}<p class="small soft">Only administrators can change groups.</p>{/if}
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; min-width: 0; }
  .grp { display: flex; align-items: center; gap: 0.6em; flex-wrap: wrap; padding: 0.45em 0; border-bottom: 1px solid var(--line); }
  .grp:last-of-type { border: 0; } .grp.off { opacity: 0.65; }
  .dot { width: 0.9em; height: 0.9em; border-radius: 50%; flex: none; }
  .members { width: 100%; padding: 0.3em 0 0.3em 1.5em; }
  input[type='color'] { width: 2.4em; height: 1.8em; padding: 0; }
</style>
