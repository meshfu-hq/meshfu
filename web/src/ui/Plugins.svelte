<script lang="ts">
  // The plugin manager: every plugin on this server and what it may do (PluginsV2), and below them the built-in
  // features, which are part of MeshFu's own source and are enabled and disabled the same way.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { MAY } from '../lib/plugins'
  import { t } from '../lib/i18n.svelte'
  import PluginsV2 from './PluginsV2.svelte'
  import { SORTS, readSort, pluginOrder, nextSort, sortDir } from '../lib/pluginsort'

  const admin = $derived(app.me.role === 'admin')
  let filter = $state(''), show = $state<'all' | 'on' | 'off' | 'missing' | 'official' | 'third'>('all')
  // the order (any column, either way) and the view (cards or a list), both kept for next time
  let sort = $state(readSort(localStorage.getItem('meshfu-plugin-sort')))
  let view = $state<'cards' | 'list'>(localStorage.getItem('meshfu-plugin-view') === 'list' ? 'list' : 'cards')
  $effect(() => { localStorage.setItem('meshfu-plugin-sort', sort); localStorage.setItem('meshfu-plugin-view', view) })
  // the built-in features are all MeshFu's own, so "Third party" shows none of them
  const shows = (p: any) => show === 'all' || show === 'official' || (show === 'on' ? !!p.enabled : show === 'off' ? !p.enabled : false)
  const head = (key: string) => (sort = nextSort(sort, key))
  const built = $derived([...app.plugins.filter((p) => p.source === 'built' && shows(p) && (!filter.trim() || (p.name + ' ' + p.about + ' ' + (p.bundle_name || '')).toLowerCase().includes(filter.trim().toLowerCase())))].sort(pluginOrder(sort)))
  const reload = async () => { app.plugins = (await attempt(() => api('/api/plugins'))) || app.plugins }
  async function toggle(p: any) {
    const on = !p.enabled
    if (await attempt(() => api('/api/plugins/' + p.id, 'PUT', { enabled: on }))) say(`${p.name} ${on ? 'enabled' : 'disabled'}.`)
    await reload()
  }
</script>

<div class="page">
  <div class="row top">
    <h2 style="margin:0">Plugin manager</h2><span class="grow"></span>
    <input bind:value={filter} placeholder="Search plugins" aria-label="Search plugins" style="max-width:16em" />
    <select bind:value={show} style="width:auto" aria-label="Show"><option value="all">All</option><option value="on">Enabled</option><option value="off">Disabled</option><option value="missing">Not installed</option><option value="official">Official</option><option value="third">Third party</option></select>
    <label class="small">Sort <select bind:value={sort} style="width:auto">{#each SORTS as [v, label]}<option value={v}>{label}</option>{/each}</select></label>
    <div class="views" role="group" aria-label="View"><button class:on={view === 'cards'} aria-pressed={view === 'cards'} onclick={() => (view = 'cards')} title="Cards">▦ Cards</button><button class:on={view === 'list'} aria-pressed={view === 'list'} onclick={() => (view = 'list')} title="List">☰ List</button></div>
  </div>
  <p class="small soft">{app.plugins.filter((p) => p.enabled).length} of {app.plugins.length} enabled.{admin ? '' : ' Only administrators can change plugins; you are viewing the enabled ones.'}</p>

  <PluginsV2 {filter} {show} {sort} {view} onsort={head} />

    {#if built.length}
      <h3 class="group">Built-in plugins <span class="small soft">({built.length})</span></h3>
      <p class="small soft note">Part of MeshFu itself. They are becoming separate plugins, one by one.</p>
      {#if view === 'list'}
        <div class="scroll"><table class="plist">
          <thead><tr>
            <th aria-sort={sortDir(sort, 'name') || 'none'}><button class="sorth" onclick={() => head('name')}>Name</button></th>
            <th aria-sort={sortDir(sort, 'origin') || 'none'}><button class="sorth" onclick={() => head('origin')}>Origin</button></th>
            <th aria-sort={sortDir(sort, 'state') || 'none'}><button class="sorth" onclick={() => head('state')}>State</button></th>
            <th aria-sort={sortDir(sort, 'permissions') || 'none'}><button class="sorth" onclick={() => head('permissions')}>Permissions</button></th>
            <th aria-sort={sortDir(sort, 'bundle') || 'none'}><button class="sorth" onclick={() => head('bundle')}>Bundle</button></th><th></th></tr></thead>
          <tbody>{#each built as p (p.id)}
            <tr class:off={!p.enabled}>
              <td title={p.about}><span aria-hidden="true">{p.icon || '🧩'}</span> <strong>{p.name}</strong></td>
              <td class="origin">Official</td>
              <td><span class="chip" style="background:{p.enabled ? 'var(--ok)' : 'var(--soft)'}">{p.enabled ? 'Enabled' : 'Disabled'}</span></td>
              <td class="small">{p.needs.length ? p.needs.map((n: string) => MAY[n]).join('; ') : 'none'}</td>
              <td>{#if p.bundle_name}<span class="chip bundle" translate="no">{p.bundle_name}</span>{/if}</td>
              <td class="acts">{#if p.enabled}<button onclick={() => (app.tab = 'plugin:' + p.id)}>Open</button>{/if}
                {#if admin}<button class:primary={!p.enabled} onclick={() => toggle(p)}>{p.enabled ? 'Disable' : 'Enable'}</button>{/if}</td>
            </tr>{/each}</tbody>
        </table></div>
      {:else}
      <div class="grid">
        {#each built as p (p.id)}
          <div class="card plug" class:off={!p.enabled}>
            <div class="row"><span class="icon" aria-hidden="true">{p.icon || '🧩'}</span><strong class="grow ellipsis">{p.name}</strong>
              {#if p.bundle_name}<span class="chip bundle" translate="no" title={t('Part of {name}', { name: p.bundle_name })}>{p.bundle_name}</span>{/if}
              <span class="chip" style="background:{p.enabled ? 'var(--ok)' : 'var(--soft)'}">{p.enabled ? 'Enabled' : 'Disabled'}</span></div>
            <p class="small about">{p.about || 'No description.'}</p>
            <p class="small soft"><strong>Permissions:</strong> {p.needs.length ? p.needs.map((n: string) => MAY[n]).join('; ') : 'none'}</p>
            <p class="small origin"><span aria-hidden="true">🛡️</span> <span>Official: comes with MeshFu</span></p>
            <div class="row small soft"><span class="grow">Built in · ID <code>{p.id}</code></span></div>
            <div class="row actions">
              {#if p.enabled}<button onclick={() => (app.tab = 'plugin:' + p.id)}>Open</button>{/if}
              {#if admin}<button class:primary={!p.enabled} onclick={() => toggle(p)}>{p.enabled ? 'Disable' : 'Enable'}</button>{/if}
            </div>
          </div>
        {/each}
      </div>
      {/if}
    {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.6em; min-width: 0; }
  .group { margin: 0.6em 0 0; } .note { margin: 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(19em, 1fr)); gap: 0.8em; }
  .plug { display: flex; flex-direction: column; gap: 0.4em; } .plug.off { opacity: 0.75; } .plug p { margin: 0; }
  .about { flex: 1; } .icon { font-size: 1.4em; } .actions { margin-top: 0.3em; flex-wrap: wrap; }
  .top { flex-wrap: wrap; }
  .origin { font-weight: 600; color: var(--accent); }
  .scroll { overflow-x: auto; flex-shrink: 0; } .views { display: inline-flex; } .views button { border-radius: 0; padding: 0.25em 0.6em; } .views button:first-child { border-radius: 6px 0 0 6px; } .views button:last-child { border-radius: 0 6px 6px 0; margin-left: -1px; }
  .views button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  .plist { width: 100%; border-collapse: collapse; } .plist td, .plist th { text-align: left; padding: 0.3em 0.5em; border-bottom: 1px solid var(--line); vertical-align: middle; }
  .plist tr.off td { opacity: 0.8; } .plist .acts { white-space: nowrap; text-align: right; } .plist .acts button { margin-left: 0.3em; }
</style>
