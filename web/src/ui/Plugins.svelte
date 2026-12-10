<script lang="ts">
  // The plugin manager: every plugin on this server, what it may do, and (for administrators) installing, enabling,
  // disabling and removing them.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { MAY } from '../lib/plugins'
  import OptionsForm from './OptionsForm.svelte'
  import PluginsV2 from './PluginsV2.svelte'

  const admin = $derived(app.me.role === 'admin')
  let filter = $state(''), show = $state<'all' | 'on' | 'off'>('all'), picker = $state<HTMLInputElement>()
  const SOURCE: Record<string, string> = { built: 'Built in', shipped: 'Included', added: 'Installed here' }
  const groups = $derived((['built', 'shipped', 'added'] as const).map((src) => ({
    src, title: { built: 'Built-in plugins', shipped: 'Included plugins', added: 'Installed plugins' }[src],
    note: { built: 'Part of MeshFu for now. They are moving to interface version 2 plugins, one by one.',
            shipped: 'Single-file plugins that come with MeshFu, written for interface version 1. They run sandboxed in the browser. Version 1 is deprecated and ends in MeshFu 1.0; these are moving to version 2.',
            added: 'Single-file plugins installed on this server, written for interface version 1. Version 1 is deprecated and ends in MeshFu 1.0: ask their authors for a version 2 plugin file (.mfp).' }[src],
    list: app.plugins.filter((p) => p.source === src && p.api !== 2 && (show === 'all' || (show === 'on') === !!p.enabled) && (!filter.trim() || (p.name + ' ' + p.about).toLowerCase().includes(filter.trim().toLowerCase()))),
  })))
  const reload = async () => { app.plugins = (await attempt(() => api('/api/plugins'))) || app.plugins }
  async function toggle(p: any) {
    const on = !p.enabled
    if (on && p.source === 'added' && !confirm(`Enable "${p.name}"?\n\nPermissions: ${p.needs.length ? p.needs.map((n: string) => MAY[n]).join('; ') : 'none (it only draws its own screen)'}.\n\nPlugins have no network access and cannot read keys, passwords or settings.`)) return
    if (!on && p.id === 'plan' && !confirm('Disable "Plan and print"? Route planning, printing and map exports will be unavailable to everyone until it is enabled again.')) return
    if (await attempt(() => api('/api/plugins/' + p.id, 'PUT', { enabled: on }))) say(`${p.name} ${on ? 'enabled' : 'disabled'}.`)
    await reload()
  }
  async function install() {
    const f = picker?.files?.[0]
    if (!f) { say('Choose a plugin file first.'); return }
    const out = await attempt(async () => api('/api/plugins', 'POST', { id: f.name.replace(/\.html?$/i, ''), code: await f.text() }))
    if (out) say(`Installed "${out.name}". It is disabled until you enable it.`)
    if (picker) picker.value = ''
    await reload()
  }
  async function remove(p: any) {
    if (!confirm(`Remove "${p.name}" and its saved data?${p.stands_in ? ' The included version will be restored.' : ''}`)) return
    if (await attempt(() => api('/api/plugins/' + p.id, 'DELETE'))) say(`Removed "${p.name}".`)
    await reload()
  }
  async function download(p: any) {
    const r = await attempt(() => api(`/api/plugins/${p.id}/code`))
    if (!r) return
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([r.code], { type: 'text/html' })); a.download = p.id + '.html'; a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 5000)
  }
</script>

<div class="page">
  <div class="row top">
    <h2 style="margin:0">Plugin manager</h2><span class="grow"></span>
    <input bind:value={filter} placeholder="Search plugins" aria-label="Search plugins" style="max-width:16em" />
    <select bind:value={show} style="width:auto" aria-label="Show"><option value="all">All</option><option value="on">Enabled</option><option value="off">Disabled</option></select>
  </div>
  <p class="small soft">{app.plugins.filter((p) => p.enabled).length} of {app.plugins.length} switched on.{admin ? '' : ' Only administrators can change plugins; you are viewing the enabled ones.'}</p>

  <PluginsV2 {filter} {show} />

  {#if admin}
    <div class="card">
      <h3>Install a version 1 plugin (deprecated)</h3>
      <div class="row"><input type="file" accept=".html,.htm,text/html" bind:this={picker} aria-label="Plugin file" style="width:auto" /><button class="primary" onclick={install}>Install</button></div>
      <p class="small soft">A plugin is a single HTML file (up to 256 KB). The file name becomes its ID: up to 24 letters, digits, hyphens or underscores. Installing a file with the same ID as an included plugin replaces it until you remove it. Developer guide: docs/PLUGINS.md. How to write one: the <a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/PLUGINS.md" target="_blank" rel="noopener noreferrer">plugin guide</a>.</p>
    </div>
  {/if}

  {#each groups as g (g.src)}
    {#if g.list.length}
      <h3 class="group">{g.title} <span class="small soft">({g.list.length})</span></h3>
      <p class="small soft note">{g.note}</p>
      <div class="grid">
        {#each g.list as p (p.id)}
          <div class="card plug" class:off={!p.enabled}>
            <div class="row"><span class="icon" aria-hidden="true">{p.icon || '🧩'}</span><strong class="grow ellipsis">{p.name}</strong>
              <span class="chip" style="background:{p.problem ? 'var(--bad)' : p.enabled ? 'var(--ok)' : 'var(--soft)'}">{p.problem ? 'Incompatible' : p.enabled ? 'Enabled' : 'Disabled'}</span></div>
            <p class="small about">{p.about || 'No description.'}</p>
            <p class="small soft"><strong>Permissions:</strong> {p.needs.length ? p.needs.map((n: string) => MAY[n]).join('; ') : 'none'}</p>
            {#if p.problem}<p class="small bad">{p.problem}</p>{/if}
            <div class="row small soft"><span class="grow">{SOURCE[p.source]}{p.stands_in ? ' (replaces the included version)' : ''} · ID <code>{p.id}</code></span></div>
            {#if p.options?.length}
              <details class="small"><summary>Options ({p.options.length})</summary><div class="optbox"><OptionsForm plugin={p} /></div>{#if !admin}<p class="soft">Only administrators can change options.</p>{/if}</details>
            {/if}
            <div class="row actions">
              {#if p.enabled}<button onclick={() => (app.tab = 'plugin:' + p.id)}>Open</button>{/if}
              {#if admin}
                <button class:primary={!p.enabled} onclick={() => toggle(p)} disabled={!!p.problem}>{p.enabled ? 'Disable' : 'Enable'}</button>
                {#if p.source !== 'built'}<button onclick={() => download(p)} title="Download the plugin file">Download</button>{/if}
                {#if p.source === 'added'}<button class="danger" onclick={() => remove(p)}>Remove</button>{/if}
              {/if}
            </div>
          </div>
        {/each}
      </div>
    {/if}
  {/each}
  {#if !groups.some((g) => g.list.length)}<p class="soft">No plugins match.</p>{/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.6em; min-width: 0; }
  .group { margin: 0.6em 0 0; } .note { margin: 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(19em, 1fr)); gap: 0.8em; }
  .plug { display: flex; flex-direction: column; gap: 0.4em; } .plug.off { opacity: 0.75; } .plug p { margin: 0; }
  .about { flex: 1; } .icon { font-size: 1.4em; } .actions { margin-top: 0.3em; flex-wrap: wrap; }
  .top { flex-wrap: wrap; }
  .optbox { padding: 0.5em 0; } summary { cursor: pointer; }
</style>
