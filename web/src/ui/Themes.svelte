<script lang="ts">
  // The theme manager: every theme in one list (built in, this device's own, offered by the server), with use,
  // duplicate, edit (every color, seen live), rename, delete, export and import; an admin offers themes to everyone
  // and chooses the one devices start with.
  import { prefs, look } from '../lib/prefs.svelte'
  import { BUILTIN, COLOR_KEYS, offered, cleanTheme, problems, download, type ThemeDef, type ColorKey } from '../lib/themes.svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  const admin = $derived(app.me?.role === 'admin')
  let editing = $state(''), before = $state<ThemeDef | null>(null), picker = $state<HTMLInputElement>()
  const mine = $derived((prefs.themes || []) as ThemeDef[])
  const use = (key: string) => { prefs.theme = key; prefs.themeChosen = true }
  const own = (id: string) => mine.find((t) => t.id === id)

  function freeId(base: string) {
    const taken = new Set(mine.map((t) => t.id))
    let id = base.replace(/^dark:/, 'dark-').slice(0, 34) || 'theme', n = 2
    while (taken.has(id)) id = `${base.slice(0, 34)}-${n++}`
    return id
  }
  function duplicate(t: ThemeDef, name = t.name + ' (copy)') {
    const copy: ThemeDef = { id: freeId(t.id), name: name.slice(0, 40), base: t.base, colors: { ...t.colors } }
    prefs.themes = [...mine, copy]
    use('my:' + copy.id)
    startEdit(copy.id)
  }
  function startEdit(id: string) { const t = own(id); if (t) { before = JSON.parse(JSON.stringify(t)); editing = id; use('my:' + id) } }
  function change(id: string, patch: Partial<ThemeDef>) { prefs.themes = mine.map((t) => (t.id === id ? { ...t, ...patch } : t)) }
  function setColor(id: string, k: ColorKey, v: string) { const t = own(id); if (t) change(id, { colors: { ...t.colors, [k]: v } }) }
  function undo() { if (before) { const b = before; prefs.themes = mine.map((t) => (t.id === b.id ? b : t)) }; editing = ''; before = null }
  function remove(t: ThemeDef) {
    if (!confirm(`Delete the theme "${t.name}" from this device?`)) return
    prefs.themes = mine.filter((x) => x.id !== t.id)
    if (prefs.theme === 'my:' + t.id) use('system')
    if (editing === t.id) { editing = ''; before = null }
  }
  async function importFile() {
    const f = picker?.files?.[0]
    if (!f) return
    try {
      const data = JSON.parse(await f.text())
      const list = Array.isArray(data?.themes) ? data.themes : [data]
      let n = 0
      for (const x of list) {
        const t = cleanTheme(x)
        if (!t) continue
        prefs.themes = [...(prefs.themes || []), { ...t, id: freeId(t.id) }]
        n++
      }
      say(n ? `${n === 1 ? 'Theme' : n + ' themes'} added.` : 'That file holds no theme MeshFu can read.')
    } catch { say('That file holds no theme MeshFu can read.') }
    if (picker) picker.value = ''
  }
  // the server's list (admin)
  async function saveOffered(themes: ThemeDef[], dflt?: string) {
    const body: any = { themes }
    if (dflt !== undefined) body.default_theme = dflt
    const r = await attempt(() => api('/api/prefs', 'PUT', body))
    if (r) app.prefs = r
  }
  async function offer(t: ThemeDef) {
    const rest = offered.themes.filter((x) => x.id !== t.id)
    await saveOffered([...rest, { id: t.id, name: t.name, base: t.base, colors: t.colors }])
    say(`"${t.name}" is offered to everyone on this server.`)
  }
  async function withdraw(t: ThemeDef) {
    if (!confirm(`Stop offering "${t.name}"? Devices using it go back to their device theme.`)) return
    await saveOffered(offered.themes.filter((x) => x.id !== t.id), offered.dflt === 'srv:' + t.id ? '' : undefined)
  }
  const setDefault = (key: string) => saveOffered(offered.themes, key)

  // the three groups sort the same way, each within itself: by name, by what is in use, or as they come
  type Row = { t: ThemeDef; key: string; n: number }
  function rows<T extends ThemeDef>(list: T[], key: (t: T) => string): Row[] { return list.map((t, n) => ({ t, key: key(t), n })) }
  const themeSort = sorter<Row>('look-themes', {
    order: { label: 'Default order', get: (x) => x.n, kind: 'order' },
    name: { label: 'Name', get: (x) => (x.key === 'my:' + editing && before ? before.name : x.t.name) },     // a theme being renamed stays put until it is done
    use: { label: 'In use', get: (x) => prefs.theme === x.key, kind: 'flag' },
    dflt: { label: 'Server default', get: (x) => offered.dflt === x.key, kind: 'flag' },
  }, 'order')
  const editTheme = $derived(own(editing))
  const issues = $derived(editTheme ? problems(editTheme.colors) : [])
</script>

{#snippet preview(t: ThemeDef)}
  <span class="pv" style="background:{t.colors.bg};border-color:{t.colors.line}" aria-hidden="true">
    <span class="pvh" style="background:{t.colors.head}"><span style="background:{t.colors['head-ink']}"></span></span>
    <span class="pvc" style="background:{t.colors.panel};border-color:{t.colors.line}"><span style="background:{t.colors.ink}"></span><span style="background:{t.colors.soft}"></span><span class="pvb" style="background:{t.colors.accent}"></span></span>
  </span>
{/snippet}

{#snippet row(t: ThemeDef, key: string, kind: 'builtin' | 'mine' | 'server')}
  <div class="theme" class:on={prefs.theme === key}>
    {@render preview(t)}
    <span class="grow"><strong>{t.name}</strong>{#if prefs.theme === key} <span class="small soft">· in use</span>{/if}{#if offered.dflt === key} <span class="small soft">· server default</span>{/if}</span>
    <span class="acts">
      {#if prefs.theme !== key}<button class="mini" onclick={() => use(key)}>Use</button>{/if}
      <button class="mini" onclick={() => duplicate(t)} title="A copy of your own, to change">Duplicate</button>
      {#if kind === 'mine'}
        <button class="mini" onclick={() => { if (editing === t.id) { editing = ''; before = null } else startEdit(t.id) }} title={editing === t.id ? 'Close the editor and keep the changes' : undefined}>{editing === t.id ? 'Close' : 'Edit'}</button>
        <button class="mini" onclick={() => download(t)}>Export</button>
        {#if admin}<button class="mini" onclick={() => offer(t)} title="Everyone on this server can then choose it">Offer to everyone</button>{/if}
        <button class="mini danger" onclick={() => remove(t)}>Delete</button>
      {:else}
        <button class="mini" onclick={() => download(t)}>Export</button>
      {/if}
      {#if admin && kind === 'server'}<button class="mini" onclick={() => withdraw(t)}>Stop offering</button>{/if}
      {#if admin && kind !== 'mine' && offered.dflt !== key}<button class="mini" onclick={() => setDefault(key)} title="The theme a device starts with until its user picks one">Set as default</button>{/if}
    </span>
  </div>
  {#if kind === 'mine' && editing === t.id && editTheme}
    <div class="editor">
      <div class="row wrap">
        <label class="row" style="margin:0">Name <input value={editTheme.name} maxlength="40" oninput={(e) => change(t.id, { name: e.currentTarget.value })} style="max-width:14em" /></label>
        <label class="row" style="margin:0">Base <select value={editTheme.base} onchange={(e) => change(t.id, { base: e.currentTarget.value === 'dark' ? 'dark' : 'light' })} style="width:auto">
          <option value="light">Light (dark text on light)</option><option value="dark">Dark (light text on dark)</option></select></label>
      </div>
      <div class="colors">
        {#each COLOR_KEYS as [k, label] (k)}
          <label class="color"><input type="color" value={editTheme.colors[k]} oninput={(e) => setColor(t.id, k, e.currentTarget.value)} /> {label}</label>
        {/each}
      </div>
      {#if issues.length}<div class="small bad">Hard to read: {issues.join('; ')}.</div>{:else}<div class="small soft">Every pair of text and background is readable.</div>{/if}
      <div class="row"><span class="small soft grow">Changes show at once and are kept on this device.</span>
        <button onclick={undo}>Undo changes</button><button class="primary" onclick={() => { editing = ''; before = null }}>Done</button></div>
    </div>
  {/if}
{/snippet}

<div class="card">
  <div class="row" style="margin-bottom:0.5em"><h3 class="grow" style="margin:0">Themes</h3><SortPick s={themeSort} /></div>
  <p class="small soft">Pick a theme, or duplicate one and change its colors. Your own themes are kept on this device; export one to keep it or use it elsewhere.</p>
  <label class="theme" class:on={prefs.theme === 'system'}>
    <span class="pv split" aria-hidden="true"></span>
    <span class="grow"><strong>Device theme</strong> <span class="small soft">· Light or Dark, as this device is set{prefs.theme === 'system' ? ' · in use' : ''}{offered.dflt === 'system' ? ' · server default' : ''}</span></span>
    <span class="acts">{#if prefs.theme !== 'system'}<button class="mini" onclick={() => use('system')}>Use</button>{/if}</span>
  </label>
  <div class="head small">Built in</div>
  {#each themeSort.sort(rows(BUILTIN, (t) => t.key)) as x (x.key)}{@render row(x.t, x.key, 'builtin')}{/each}
  {#if offered.themes.length}
    <div class="head small">Provided by this server</div>
    {#each themeSort.sort(rows(offered.themes, (t) => 'srv:' + t.id)) as x (x.key)}{@render row(x.t, x.key, 'server')}{/each}
  {/if}
  <div class="head small">Yours, on this device</div>
  {#each themeSort.sort(rows(mine, (t) => 'my:' + t.id)) as x (x.key)}{@render row(x.t, x.key, 'mine')}{:else}<p class="small soft">None yet: press Duplicate beside any theme to make one.</p>{/each}
  <div class="row small" style="margin-top:0.6em"><span>Import a theme file:</span><input type="file" accept=".json,application/json" bind:this={picker} onchange={importFile} style="width:auto" /></div>
  {#if look.theme === 'night' && !prefs.theme.startsWith('my:')}<p class="small soft">The night theme always uses red. The accent color below applies to the other built-in themes.</p>{/if}
</div>

<style>
  .theme { display: flex; align-items: center; gap: 0.7em; padding: 0.4em 0.3em; border-radius: 6px; flex-wrap: wrap; }
  .theme.on { background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .acts { display: flex; gap: 0.3em; flex-wrap: wrap; }
  .head { margin: 0.8em 0 0.2em; color: var(--soft); font-weight: 600; }
  .pv { width: 3.2em; height: 2.2em; border: 1px solid; border-radius: 5px; overflow: hidden; display: flex; flex-direction: column; flex: none; }
  .pv.split { background: linear-gradient(135deg, #f4f5f7 50%, #12171d 50%); border-color: var(--line); }
  .pvh { height: 0.5em; display: flex; align-items: center; padding: 0 0.2em; } .pvh span { width: 1em; height: 0.15em; border-radius: 1px; }
  .pvc { margin: 0.2em; flex: 1; border: 1px solid; border-radius: 3px; padding: 0.12em; display: flex; flex-direction: column; gap: 0.1em; }
  .pvc span { height: 0.14em; width: 70%; border-radius: 1px; } .pvc .pvb { width: 40%; height: 0.24em; }
  .editor { margin: 0.2em 0 0.8em 3.9em; padding: 0.7em; border: 1px solid var(--line); border-radius: 8px; display: flex; flex-direction: column; gap: 0.6em; }
  .colors { display: grid; grid-template-columns: repeat(auto-fill, minmax(13em, 1fr)); gap: 0.3em 1em; }
  .color { display: flex; align-items: center; gap: 0.5em; margin: 0; font-size: 0.92em; }
  .color input { width: 2.4em; height: 1.7em; padding: 0; flex: none; }
  .wrap { flex-wrap: wrap; }
</style>
