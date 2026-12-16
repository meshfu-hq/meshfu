<script lang="ts">
  import { askForPlugin } from '../lib/needplugin.svelte'
  // The plugins in the Plugin manager: what each may do, its origin and warnings, update countdowns,
  // adding with required and optional permissions, an operator's own choices, installing from a file, break glass.
  import { onMount } from 'svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import OptionsForm from './OptionsForm.svelte'
  import CompanionBox from './CompanionBox.svelte'
  import SifuTakSetup from './SifuTakSetup.svelte'
  import { t } from '../lib/i18n.svelte'
  import { describe, describeWhy, TRUST, WARN_STANDARD, WARN_APPROVED, WARN_UNCHECKED, REMIND_UNCHECKED } from '../lib/scopes'

  import { pluginOrder, sortDir } from '../lib/pluginsort'
  let { filter = '', show = 'all', sort = 'name:asc', view = 'cards', onsort = () => {} }: { filter?: string; show?: string; sort?: string; view?: string; onsort?: (key: string) => void } = $props()
  const admin = $derived(app.me.role === 'admin')
  let sifutak = $state(false)                        // the SifuTAK setup (tick list, or the guided setup), open
  const operator = $derived(app.me.role === 'admin' || app.me.role === 'operator')
  let data = $state<any>({ plugins: [], problems: [], mode: 'standard', first_start: false, break_glass: null, old_files: [] })
  let adding = $state<any>(null), picks = $state<Record<string, boolean>>({}), understood = $state(false)
  let restart = $state(false), picker = $state<HTMLInputElement>(), busy = $state(false)
  let glass = $state({ open: false, confirm: '', reason: '' })

  const official = (p: any) => p.trust === 'official'
  const shows = (p: any) => show === 'all' || (show === 'missing' ? !!p.notInstalled : show === 'on' ? !!p.enabled : show === 'off' ? !p.enabled && !p.notInstalled : show === 'official' ? official(p) : !official(p))
  // every official plugin is listed: those not on this server (a Lite install has few) as "Not installed", fetched when installed
  const missing = $derived((avail?.plugins || []).map((a: any) => ({ ...a, notInstalled: true, trust: 'official', author: 'The MeshFu project', license: '', enabled: false,
    machine: 'any', project: '', status: null, reason: '', grants: [], options: [], granted: [], mine: [] })))
  const list = $derived([...data.plugins, ...missing].filter((p: any) => shows(p) && (!filter.trim() || (p.name + ' ' + p.about + ' ' + (p.bundle_name || '')).toLowerCase().includes(filter.trim().toLowerCase())))
    .sort(pluginOrder(sort)))
  const size = (n?: number) => (!n ? '' : n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : mb(n))
  const whence = (p: any) => p.source === 'index' ? (avail?.dark ? 'MeshFu is dark: install it when it is not' : 'Needs the internet or a plugin store on this machine to install') : p.source === 'here' ? 'From the plugin store on this machine' : 'Downloaded from the MeshFu project when installed'
  const reminders = $derived(admin ? data.plugins.filter((p: any) => p.enabled && p.status?.state === 'remind-unchecked') : [])

  let parts = $state<any[]>([])
  async function reload() {
    data = (await attempt(() => api('/api/plugins/v2'))) || data
    if (admin) parts = ((await api('/api/plugins/v2-components').catch(() => ({ components: [] }))).components || [])
    loadAvail()
  }
  // official plugins not here yet (a Lite install has only a few): fetched, signature-checked and enabled in one step
  let avail = $state<any>(null)
  let getting = $state<any>(null), getPicks = $state<Record<string, boolean>>({}), getBusy = $state(false)
  async function loadAvail() { if (admin) avail = await api('/api/plugins/v2-available').catch(() => null) }
  function openGet(p: any) { getting = p; getPicks = Object.fromEntries(p.optional.map((o: any) => [o.scope, false])) }
  async function getIt() {
    const p = getting, chosen = Object.keys(getPicks).filter((k) => getPicks[k])
    getBusy = true
    const out = await attempt(() => api('/api/plugins/v2-get', 'POST', { id: p.id }))
    if (out && chosen.length) await attempt(() => api(`/api/plugins/v2/${p.id}/permissions`, 'PUT', { optional: chosen }))
    getBusy = false
    if (out) { say(`${p.name} ${p.version} installed and enabled.`); getting = null; await reload() }
    else getting = null
  }
  // data packs: translation models and server images, for installs without internet or with a slow one
  let packs = $state<any>(null), packFile = $state<HTMLInputElement>(), packBusy = $state(false), packError = $state('')
  let packTimer: any = null
  async function loadPacks() {
    if (!admin) return
    packs = await api('/api/datapacks').catch(() => null)
    clearTimeout(packTimer)
    if (packs?.job && ['downloading', 'checking', 'installing'].includes(packs.job.state)) packTimer = setTimeout(loadPacks, 2000)
  }
  onMount(() => { loadPacks(); return () => clearTimeout(packTimer) })
  async function getPack(id: string) {
    packError = ''
    try { packs = await api('/api/datapacks/get', 'POST', { id }); loadPacks() } catch (e: any) { packError = e?.message || String(e) }
  }
  async function packFromFile() {
    const f = packFile?.files?.[0]
    if (!f) return
    packBusy = true; packError = ''
    // a raw upload (api() sends JSON): a dropped connection must still free the button and say so, and a lapsed sign-in is reported as api() does
    try {
      const r = await fetch('/api/datapacks/file', { method: 'PUT', credentials: 'same-origin', body: f })
      if (r.status === 401) window.dispatchEvent(new Event('meshfu-signed-out'))
      if (r.ok) { packs = await r.json(); if (packFile) packFile.value = '' }
      else packError = (await r.json().catch(() => ({}))).detail || r.statusText
    } catch (e: any) { packError = 'The file could not be sent: ' + (e?.message || String(e)) }
    finally { packBusy = false }
  }
  const packState: Record<string, string> = { downloading: 'Fetching…', checking: 'Checking…', installing: 'Installing…', done: 'Installed', failed: 'Failed' }
  const mb = (n?: number) => n ? (n / 1048576 >= 1024 ? (n / 1073741824).toFixed(1) + ' GB' : Math.round(n / 1048576) + ' MB') : ''

  // a part a plugin needs that MeshFu may not ship: the same Get it dialog as when something needs it
  async function getPart(c: any) {
    const ok = await askForPlugin({ plugin: c.plugin, name: c.name, why: c.why, installed: false, available: true, about: '', kind: [], requires: [], optional: [], trust: '', source: '', mode: '',
      component: { id: c.id, version: c.version, license: c.license, license_url: c.license_url || '', site: c.site, file_type: c.file_type || '', downloadable: c.downloadable, plugin_name: c.plugin_name } })
    if (ok) reload()
  }
  onMount(reload)

  // one dialog for switching a plugin on and for changing what a plugin that is on may do (editing)
  let editing = $state(false)
  function open(p: any) { adding = p; editing = false; understood = p.trust === 'official'; picks = Object.fromEntries(p.optional.map((o: any) => [o.scope, false])) }
  function openPerms(p: any) {
    const allowed = new Set((p.grants || []).filter((g: any) => g.allowed && !g.required).map((g: any) => g.scope))
    adding = p; editing = true; understood = true; picks = Object.fromEntries(p.optional.map((o: any) => [o.scope, allowed.has(o.scope)]))
  }
  async function enable() {
    const p = adding, chosen = Object.keys(picks).filter((k) => picks[k])
    if (editing) {
      if (await attempt(() => api(`/api/plugins/v2/${p.id}/permissions`, 'PUT', { optional: chosen }))) say(`${p.name}: permissions saved.`)
    } else {
      const out = await attempt(() => api('/api/plugins/v2/' + p.id, 'PUT', { enabled: true, optional: chosen }))
      if (out) { say(`${p.name} enabled.`); if (out.restart) restart = true }
    }
    adding = null
    await reload()
  }
  const allowedOpt = (p: any, scope: string) => (p.grants || []).some((g: any) => g.scope === scope && g.allowed && !g.required)
  // a plugin's page asked for its permissions (meshfu.open({ permissions: true })): open them here
  $effect(() => {
    const want = app.permsFor
    if (!want || !admin) return
    const p = data.plugins.find((x: any) => x.id === want)
    if (!p) return
    app.permsFor = ''
    if (p.enabled) openPerms(p); else open(p)
  })
  async function disable(p: any) {
    if (!confirm(`Disable "${p.name}"? Its permissions are withdrawn and its key stops working.`)) return
    if (await attempt(() => api('/api/plugins/v2/' + p.id, 'PUT', { enabled: false }))) say(`${p.name} disabled.`)
    await reload()
  }
  async function mine(p: any, scope: string, used: boolean) {
    if (await attempt(() => api(`/api/plugins/v2/${p.id}/mine`, 'PUT', { scope, used }))) say(used ? 'Allowed for you.' : 'Disabled for you.')
    await reload()
  }
  async function install() {
    const f = picker?.files?.[0]
    if (!f) { say('Choose a plugin file (.mfp) first.'); return }
    busy = true
    const buf = new Uint8Array(await f.arrayBuffer())
    let bin = ''
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000))
    const out = await attempt(() => api('/api/plugins/v2/file', 'POST', { name: f.name, data: btoa(bin) }))
    busy = false
    if (picker) picker.value = ''
    if (out) { say(`Installed ${out.name} ${out.version}. It is off until you enable it.`); await reload(); open(out) }
  }
  async function extend(p: any) {
    const reason = prompt(`Keep "${p.name}" ${p.version} running longer without updating? Say why (recorded in the audit log):`)
    if (!reason) return
    if (await attempt(() => api(`/api/plugins/v2/${p.id}/extend`, 'POST', { days: 30, reason }))) say('Extended by 30 days.')
    await reload()
  }
  async function remindDone(p: any) { await attempt(() => api(`/api/plugins/v2/${p.id}/reminded`, 'POST')); await reload() }
  async function setGlass(on: boolean) {
    const out = await attempt(() => api('/api/plugins/v2-glass', 'PUT', on ? { on, confirm: glass.confirm, reason: glass.reason } : { on: false }))
    if (out) { say(on ? 'Break glass is on.' : 'Break glass is off: superseded plugins have a fresh 30 days.'); glass = { open: false, confirm: '', reason: '' } }
    await reload()
  }
  async function doRestart() {
    if (!confirm('Restart MeshFu now so the plugins start? The page reconnects by itself; radios keep running.')) return
    await attempt(() => api('/api/plugins/v2-restart', 'POST'))
    restart = false
  }
  const countdown = (s: any) => s?.state === 'superseded' ? (s.break_glass ? `Version ${s.newer} is out. Break glass keeps this one running.` : `Version ${s.newer} is out. This version stops working in ${s.days_left} day${s.days_left === 1 ? '' : 's'}: update it.`)
    : s?.state === 'expired' ? `Disabled: version ${s.newer} is out and the grace period has ended. Update it.`
    : s?.state === 'withdrawn' ? 'Disabled: this version was withdrawn because it is unsafe. Update it.' : ''
</script>

{#if data.break_glass}
  <div class="card glass"><strong>Break glass is on.</strong> Superseded plugins keep running with no end date{data.break_glass.reason ? ` (${data.break_glass.reason})` : ''}.
    {#if admin}<button onclick={() => setGlass(false)}>Disable it</button>{/if}</div>
{/if}
{#if admin && data.fenced === false && data.plugins.some((p: any) => p.enabled && !official(p))}
  <div class="card warn"><strong>Third-party plugins run with MeshFu's own rights here.</strong> MeshFu is not running as root in its container,
    so it cannot give each plugin a user of its own: an enabled third-party plugin can read MeshFu's database and keys. Run MeshFu as the
    standard compose.yaml does (user "0:0"), or use only official plugins.</div>
{/if}
{#if restart && admin}
  <div class="card note"><span class="grow">Restart MeshFu to start the plugins just enabled.</span><button class="primary" onclick={doRestart}>Restart now</button></div>
{/if}
{#each reminders as p (p.id)}
  <div class="card warn"><strong>{p.name}:</strong> {REMIND_UNCHECKED} {#if p.project}<a href={p.project} target="_blank" rel="noopener noreferrer">Project page</a>{/if}
    <button onclick={() => remindDone(p)}>I understand</button></div>
{/each}

{#if admin}
  {#if sifutak}<SifuTakSetup onclose={() => { sifutak = false; reload() }} />
  {:else}<div class="card row wrap"><span class="grow"><strong>SifuTAK</strong> <span class="small soft">A small TAK server inside MeshFu, made of several components. Install and enable the ones you want in one go, or follow the guided setup.</span></span>
    <button class="primary" onclick={() => (sifutak = true)}>Install SifuTAK</button></div>{/if}
{/if}

{#if admin && packs}
  <div class="card">
    <h3>Data packs</h3>
    <p class="small soft">Translation models and server images, signed by the MeshFu project. Useful when this server has no internet or a slow one.</p>
    {#each packs.available as p (p.id)}
      <div class="row small"><span class="grow"><strong>{p.name}</strong> {p.version} <span class="soft">{packs.kinds[p.kind] || p.kind}{p.bytes ? ', ' + mb(p.bytes) : ''}</span>{#if p.about}<br /><span class="soft">{p.about}</span>{/if}</span>
        {#if packs.job?.id === p.id && packState[packs.job.state] && packs.job.state !== 'done'}<span class={packs.job.state === 'failed' ? 'bad' : ''}>{packState[packs.job.state]}</span>{/if}
        {#if p.installed}<span class="ok">Installed</span>{:else}<button onclick={() => getPack(p.id)} disabled={!!packs.job && ['downloading', 'checking', 'installing'].includes(packs.job.state)}>Get</button>{/if}</div>
    {:else}
      <p class="small soft">{packs.dark ? 'MeshFu is dark, so the project’s list isn’t checked. ' : ''}No data packs are available here. You can install one from a file.</p>
    {/each}
    {#if packs.job?.state === 'failed'}<p class="bad small">{packs.job.error}</p>{/if}
    {#if packs.installed.length}<p class="small">Installed: {packs.installed.map((p: any) => `${p.name} ${p.version}`).join(', ')}</p>{/if}
    <div class="row" style="flex-wrap:wrap"><input type="file" accept=".mfdata" bind:this={packFile} aria-label="Data pack file (.mfdata)" style="width:auto;max-width:100%;min-width:0" /><button onclick={packFromFile} disabled={packBusy}>{packBusy ? 'Installing…' : 'Install from file'}</button></div>
    {#if packError}<p class="bad small">{packError}</p>{/if}
  </div>
{/if}

{#if admin && parts.length}
  <div class="card">
    <h3>Components to get</h3>
    <p class="small soft">Some plugins need components that MeshFu can't include because of their licenses. Get them from their own projects here.</p>
    {#each parts as c (c.plugin + c.id)}
      <div class="row small"><span class="grow"><span translate="no">{t('{name} {version} for {plugin}: to {why}.', { name: c.name, version: c.version, plugin: t(c.plugin_name), why: t(c.why) })}</span> <span class="soft">{c.license}</span></span>
        {#if c.installed}<span class="ok">Installed</span>{:else}<button onclick={() => getPart(c)}>Get</button>{/if}</div>
    {/each}
  </div>
{/if}

{#if getting}
  <div class="veil" role="presentation" onclick={() => (getting = null)}></div>
  <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="geth">
    <h3 id="geth">Install {getting.name}?</h3>
    <p class="small"><strong style="color:{TRUST.official?.color}"><span aria-hidden="true">{TRUST.official?.icon}</span> <span>{TRUST.official?.line}</span></strong></p>
    <p class="small">{getting.version}{getting.bytes ? ' · ' + (getting.bytes < 1048576 ? Math.max(1, Math.round(getting.bytes / 1024)) + ' KB' : mb(getting.bytes)) : ''} · {getting.source === 'here' ? 'from the plugin store on this machine' : 'downloaded from the MeshFu project'}</p>
    <p class="small">{getting.about}</p>
    <p><strong>It will have access to:</strong></p>
    <ul>{#each getting.requires as s}<li><span translate="no">{describe(s)}</span> <span class="soft">(required)</span></li>{/each}
      {#if !getting.requires.length}<li class="soft">nothing beyond its own screen</li>{/if}</ul>
    {#if getting.optional.length}
      <p><strong>Optional</strong> <span class="small soft">(off unless you tick them; it works without them, minus what each is for)</span></p>
      {#each getting.optional as o}<label class="opt"><input type="checkbox" bind:checked={getPicks[o.scope]} /> <span translate="no">{describeWhy(o.scope, o.why, true)}</span></label>{/each}
    {/if}
    <div class="row"><span class="grow"></span><button onclick={() => (getting = null)}>Cancel</button><button class="primary" disabled={getBusy} onclick={getIt}>{getBusy ? 'Installing…' : 'Install and enable'}</button></div>
  </div>
{/if}

{#if admin}
  <div class="card">
    <h3>Install a plugin file</h3>
    <div class="row" style="flex-wrap:wrap"><input type="file" accept=".mfp" bind:this={picker} aria-label="Plugin file (.mfp)" style="width:auto;max-width:100%;min-width:0" />
      <button class="primary" onclick={install} disabled={busy}>{busy ? 'Installing…' : 'Install'}</button></div>
    <div class="row small" style="flex-wrap:wrap"><span>Plugins run:</span>
      <select value={data.mode} onchange={async (e) => { if (await attempt(() => api('/api/plugins/v2/mode', 'PUT', { mode: e.currentTarget.value }))) { restart = true; await reload() } }} style="width:auto;max-width:100%;min-width:0" aria-label="Where plugins run">
        <option value="standard">Standard: official plugins inside MeshFu</option><option value="high">High security: every plugin in its own process</option></select></div>
    <p class="small soft">A plugin file (.mfp) holds a plugin written for interface version 2, for any machine or for this one. Only administrators add plugins; each starts disabled, and you see what it may do before enabling it. Plugins run {data.mode === 'high' ? 'each in its own process (high security)' : 'official ones inside MeshFu, others in their own process'}.</p>
  </div>
{/if}

{#if admin && data.old_files?.length}
  <div class="card">
    <h3>Old plugin files</h3>
    <p class="small">MeshFu no longer loads plugins that are a single HTML file (interface version 1). These are still in the plugins folder of this server's data folder:</p>
    <p class="small" translate="no"><code>{data.old_files.join(', ')}</code></p>
    <p class="small soft">Ask the author for a plugin file (.mfp), or delete the file from that folder.</p>
  </div>
{/if}

{#if list.length}
  <h3 class="group">Plugins <span class="small soft">({list.length}{missing.length && show === 'all' ? ', ' + missing.length + ' not installed' : ''})</span></h3>
  {#if admin && avail && !avail.reached && !avail.dark && missing.some((p: any) => p.source === 'index')}<p class="small soft">The MeshFu project could not be reached, so plugins that are not installed can't be downloaded now. They install once this server reaches the internet, or from a plugin file below.</p>{/if}
  {#if view === 'list'}
    <div class="scroll"><table class="plist">
      <thead><tr>
        <th aria-sort={sortDir(sort, 'name') || 'none'}><button class="sorth" onclick={() => onsort('name')}>Name</button></th>
        <th aria-sort={sortDir(sort, 'origin') || 'none'}><button class="sorth" onclick={() => onsort('origin')}>Origin</button></th>
        <th aria-sort={sortDir(sort, 'state') || 'none'}><button class="sorth" onclick={() => onsort('state')}>State</button></th>
        <th aria-sort={sortDir(sort, 'version') || 'none'}><button class="sorth" onclick={() => onsort('version')}>Version</button></th>
        <th aria-sort={sortDir(sort, 'author') || 'none'}><button class="sorth" onclick={() => onsort('author')}>Author</button></th>
        <th></th></tr></thead>
      <tbody>{#each list as p (p.id)}
        <tr class:off={!p.enabled} class:notin={p.notInstalled}>
          <td title={p.about}><span aria-hidden="true">{p.icon || '🧩'}</span> <strong>{p.name}</strong>{#if p.bundle_name} <span class="chip bundle" translate="no">{p.bundle_name}</span>{/if}{#if countdown(p.status) || p.reason}<div class="small bad">{countdown(p.status) || p.reason}</div>{/if}</td>
          <td style="color:{TRUST[p.trust]?.color}" title={TRUST[p.trust]?.line}><span aria-hidden="true">{TRUST[p.trust]?.icon}</span> <span>{TRUST[p.trust]?.label || 'Origin unknown'}</span></td>
          <td>{#if p.notInstalled}<span class="chip notin">Not installed</span>{:else}<span class="chip" style="background:{p.reason ? 'var(--bad)' : p.enabled ? 'var(--ok)' : 'var(--soft)'}">{p.reason ? 'Cannot run' : p.enabled ? 'Enabled' : 'Disabled'}</span>{/if}</td>
          <td>{p.version}</td><td>{p.author}</td>
          <td class="acts">{#if p.notInstalled}{#if admin}<button class="primary" onclick={() => openGet(p)} disabled={p.source === 'index'} title={whence(p)}>Install…</button>{/if}{:else}{#if p.enabled && p.kind.includes('page')}<button onclick={() => (app.tab = 'plugin:' + p.id)}>Open</button>{/if}
            {#if admin}{#if p.enabled}{#if p.optional.length}<button onclick={() => openPerms(p)}>Permissions…</button>{/if}<button onclick={() => disable(p)}>Disable</button>
              {:else}<button class="primary" onclick={() => open(p)} disabled={!!p.reason}>Enable…</button>{/if}{/if}{/if}</td>
        </tr>{/each}</tbody>
    </table></div>
  {:else}
  <div class="grid">
    {#each list as p (p.id)}
      <div class="card plug" class:off={!p.enabled} class:notin={p.notInstalled} class:third={!official(p)} style="--origin:{TRUST[p.trust]?.color}">
        <div class="row"><span class="icon" aria-hidden="true">{p.icon || '🧩'}</span><strong class="grow ellipsis">{p.name}</strong>
          {#if p.bundle_name}<span class="chip bundle" translate="no">{p.bundle_name}</span>{/if}
          {#if p.notInstalled}<span class="chip notin">Not installed</span>{:else}<span class="chip" style="background:{p.reason ? 'var(--bad)' : p.enabled ? 'var(--ok)' : 'var(--soft)'}">{p.reason ? 'Cannot run' : p.enabled ? 'Enabled' : 'Disabled'}</span>{/if}</div>
        <p class="small origin"><span aria-hidden="true">{TRUST[p.trust]?.icon}</span> <span>{TRUST[p.trust]?.line || 'Origin unknown'}</span></p>
        <p class="small about">{p.about || 'No description.'}</p>
        {#if countdown(p.status)}<p class="small bad">{countdown(p.status)}</p>{/if}
        {#if p.reason}<p class="small bad">{p.reason}</p>{/if}
        <details class="small"><summary>Permissions</summary>
          <p><strong>Requirements:</strong> {p.requires.length ? p.requires.map(describe).join('; ') : 'nothing'}.</p>
          {#if p.optional.length}<p><strong>Optional:</strong></p>
            <ul>{#each p.optional as o}<li><span translate="no">{describeWhy(o.scope, o.why)}</span>{#if p.enabled && admin}<span class="mark {allowedOpt(p, o.scope) ? 'ok' : 'soft'}">{allowedOpt(p, o.scope) ? 'allowed' : 'not allowed'}</span>{/if}
              {#if p.enabled && !admin && operator && p.granted.includes(o.scope)}
                <label class="mine"><input type="checkbox" checked={p.mine.includes(o.scope)} onchange={(e) => mine(p, o.scope, e.currentTarget.checked)} /> use it for me</label>
              {/if}</li>{/each}</ul>{/if}
        </details>
        {#if p.companion}<CompanionBox plugin={p} {admin} onchange={reload} />{/if}
        {#if p.options?.length}<details class="small"><summary>Options ({p.options.length})</summary><OptionsForm plugin={p} />{#if !admin}<p class="soft">Only administrators can change options.</p>{/if}</details>{/if}
        {#if p.notInstalled}<div class="row small soft"><span class="grow">{p.version}{p.bytes ? ' · ' + size(p.bytes) : ''} · {whence(p)}</span></div>
        <div class="row actions">{#if admin}<button class="primary" onclick={() => openGet(p)} disabled={p.source === 'index'}>Install…</button>{:else}<span class="small soft">An administrator can install it.</span>{/if}</div>
        {:else}
        <div class="row small soft"><span class="grow">{p.version} · {p.author} · {p.license}{p.machine !== 'any' ? ' · ' + p.machine : ''}</span>
          {#if p.project}<a href={p.project} target="_blank" rel="noopener noreferrer">Project page</a>{/if}</div>
        <div class="row actions">
          {#if p.enabled && p.kind.includes('page')}<button onclick={() => (app.tab = 'plugin:' + p.id)}>Open</button>{/if}
          {#if admin}
            {#if p.enabled}{#if p.optional.length}<button onclick={() => openPerms(p)}>Permissions…</button>{/if}<button onclick={() => disable(p)}>Disable</button>
            {:else}<button class="primary" onclick={() => open(p)} disabled={!!p.reason}>Enable…</button>{/if}
            {#if p.status?.state === 'superseded' && !p.status.break_glass}<button onclick={() => extend(p)}>Extend…</button>{/if}
          {/if}
        </div>
        {/if}
      </div>
    {/each}
  </div>
  {/if}
{/if}

{#if admin}
  <details class="card small"><summary>Break glass</summary>
    <p>For a widespread emergency, when plugins cannot be updated: every superseded plugin keeps running with no end date. Versions withdrawn because they are unsafe stay off. This is recorded in the audit log and shown to administrators while it is on.</p>
    {#if !data.break_glass}
      <div class="row" style="flex-wrap:wrap"><input bind:value={glass.reason} placeholder="Why (recorded)" style="min-width:0" /><input bind:value={glass.confirm} placeholder="Type BREAK GLASS" style="min-width:0" />
        <button class="danger" disabled={glass.confirm !== 'BREAK GLASS' || !glass.reason.trim()} onclick={() => setGlass(true)}>Break glass</button></div>
    {/if}
  </details>
{/if}

{#if adding}
  <div class="veil" role="presentation" onclick={() => (adding = null)}></div>
  <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="addh">
    <h3 id="addh">{editing ? `Permissions for ${adding.name}` : `Enable ${adding.name}?`}</h3>
    <p class="small"><strong style="color:{TRUST[adding.trust]?.color}"><span aria-hidden="true">{TRUST[adding.trust]?.icon}</span> <span>{TRUST[adding.trust]?.line}</span></strong></p>
    <p class="small">{adding.version} · {adding.author} · {adding.license}{#if adding.project} · <a href={adding.project} target="_blank" rel="noopener noreferrer">official project page</a>{/if}</p>
    {#if adding.trust === 'approved'}<p class="warnbox">{WARN_APPROVED} {WARN_STANDARD}</p>{/if}
    {#if adding.trust === 'unchecked'}<p class="warnbox strong"><strong>Unchecked third-party plugin.</strong> {WARN_UNCHECKED} {WARN_STANDARD}</p>{/if}
    <p><strong>{editing ? 'It always has:' : 'It will have access to:'}</strong></p>
    <ul>{#each adding.requires as s}<li><span translate="no">{describe(s)}</span> <span class="soft">(required)</span></li>{/each}
      {#if !adding.requires.length}<li class="soft">nothing beyond its own screen</li>{/if}</ul>
    {#if adding.optional.length}
      <p><strong>Optional</strong> <span class="small soft">{editing ? '(ticked ones are allowed; a change is in force at once)' : '(off unless you tick them; it works without them, minus what each is for)'}</span></p>
      {#each adding.optional as o}<label class="opt"><input type="checkbox" bind:checked={picks[o.scope]} /> <span translate="no">{describeWhy(o.scope, o.why, true)}</span></label>{/each}
    {/if}
    {#if adding.trust !== 'official' && !editing}<label class="opt"><input type="checkbox" bind:checked={understood} /> I understand this plugin comes from a third party.</label>{/if}
    <div class="row"><span class="grow"></span><button onclick={() => (adding = null)}>Cancel</button><button class="primary" disabled={!understood} onclick={enable}>{editing ? 'Save' : 'Enable'}</button></div>
  </div>
{/if}

<style>
  .group { margin: 0.6em 0 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(19em, 1fr)); gap: 0.8em; }
  .plug { display: flex; flex-direction: column; gap: 0.4em; } .plug.off { opacity: 0.8; } .plug p { margin: 0; }
  .about { flex: 1; } .icon { font-size: 1.4em; } .actions { margin-top: 0.3em; flex-wrap: wrap; }
  .scroll { overflow-x: auto; flex-shrink: 0; } .plist { width: 100%; border-collapse: collapse; } .plist td, .plist th { text-align: left; padding: 0.3em 0.5em; border-bottom: 1px solid var(--line); vertical-align: middle; }
  .plist tr.off td { opacity: 0.8; } .plist .acts { white-space: nowrap; text-align: right; } .plist .acts button { margin-left: 0.3em; }
  .origin { font-weight: 600; color: var(--origin); } .mark { margin-left: 0.3em; } .mark::before { content: '· '; } .plug.third { border-left: 5px solid var(--origin); }
  summary { cursor: pointer; } ul { margin: 0.3em 0; padding-left: 1.2em; }
  .mine { display: inline-flex; gap: 0.3em; margin-left: 0.5em; }
  .note, .glass, .warn { display: flex; gap: 0.6em; align-items: center; flex-wrap: wrap; }
  .glass { border-color: var(--bad); } .warn { border-color: var(--bad); }
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 50; }
  .dialog { position: fixed; z-index: 51; left: 50%; top: 50%; transform: translate(-50%, -50%); width: min(34em, 94vw); max-height: 90vh; overflow-y: auto; }
  .warnbox { border-left: 4px solid var(--accent); padding: 0.4em 0.6em; background: var(--panel); }
  .warnbox.strong { border-left-color: var(--bad); }
  .opt { display: flex; gap: 0.4em; align-items: flex-start; margin: 0.3em 0; }
  .chip.notin { background: transparent; color: var(--soft); border: 1px dashed var(--soft); }
  .plug.notin { border-style: dashed; } .plist tr.notin td { opacity: 0.85; }
</style>
