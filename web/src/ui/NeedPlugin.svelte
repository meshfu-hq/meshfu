<script lang="ts">
  // The dialog of lib/needplugin.svelte.ts: which plugin is needed, what it may do, what that means for security,
  // and one button to install it (or turn it on).
  import { app } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { describe } from '../lib/scopes'
  import { need } from '../lib/needplugin.svelte'
  import { t } from '../lib/i18n.svelte'
  const admin = $derived(app.me?.role === 'admin')
  const a = $derived(need.ask)

  // what each kind of permission means for the people and the machine
  function risk(scope: string): string {
    const [key, rest = ''] = scope.split('@'), target = rest.split('?')[0]
    if (key === 'containers:manage') return 'It can start and stop containers, which means full control of this machine.'
    if (key === 'internet:fetch') return 'It can send requests to ' + (target && target !== 'all' ? target.split(',').join(', ') : 'any website') + '.'
    if (key === 'network:connect') return target === 'local' ? 'It can connect to devices on this machine and your local network.' : 'It can connect to any address on the internet.'
    if (key === 'network:listen') return 'It opens a network port that other devices can connect to.'
    if (key === 'web:public') return 'Some of its pages can be viewed without signing in.'
    if (key === 'signin:check') return 'It can check MeshFu names and passwords.'
    if (key === 'messages:send') return 'It can send messages over your radios.'
    if (key === 'positions:read' || key === 'location:read') return 'It can see where nodes or this server are.'
    if (key === 'devices:serial') return 'It can use the serial ports of this machine.'
    if (key.startsWith('files:')) return "It can " + (key === 'files:write' ? 'change' : 'read') + " MeshFu's " + target + ' folder.'
    return ''
  }
  const notes = $derived.by(() => {
    if (!a) return []
    const out: string[] = []
    if (a.trust === 'official') out.push('Made and signed by the MeshFu project.')
    if (a.kind.includes('server') || a.kind.includes('driver'))
      out.push(a.mode === 'high' ? 'It runs in a separate, locked-down process with no network access of its own.'
        : "Its code runs inside MeshFu with MeshFu's own access to this machine. MeshFu checks what it asks for, but cannot stop a flaw in its code.")
    for (const s of a.requires) { const r = risk(s); if (r && !out.includes(r)) out.push(r) }
    return out
  })
  // ---- a part we may not ship (Get it)
  let accepted = $state(false), manual = $state<any>(null), file = $state<HTMLInputElement>()
  $effect(() => { if (!a) { accepted = false; manual = null } })
  async function getPart() {
    if (!a?.component) return
    a.busy = true; a.error = ''
    // a dropped link makes fetch() reject: show it and free the buttons, or the dialog cannot even be cancelled
    try {
      const r = await fetch(`/api/plugins/v2-components/${a.plugin}/${a.component.id}/get`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accept_license: true }) })
      if (r.ok) { a.busy = false; return a.resolve(true) }
      const d = await r.json().catch(() => ({}))
      if (d.code === 'get_failed') manual = d; else a.error = d.detail || r.statusText
    } catch (e: any) { a.error = e?.message || String(e) }
    finally { if (a) a.busy = false }
  }
  async function installFile() {
    const f = file?.files?.[0]
    if (!a?.component || !f) return
    a.busy = true; a.error = ''
    try {
      const data = btoa(Array.from(new Uint8Array(await f.arrayBuffer()), (b) => String.fromCharCode(b)).join(''))
      await api(`/api/plugins/v2-components/${a.plugin}/${a.component.id}/file`, 'POST', { data, accept_license: true }); a.resolve(true) }
    catch (e: any) { a.busy = false; a.error = e?.message || String(e) }
  }
  async function get() {
    if (!a) return
    a.busy = true; a.error = ''
    try {
      await api('/api/plugins/v2-get', 'POST', { id: a.plugin })
      app.plugins = await api('/api/plugins').catch(() => app.plugins)
      a.resolve(true)
    } catch (e: any) { a.busy = false; a.error = e?.message || String(e) }
  }
</script>

{#if a?.component}
  {@const c = a.component}
  <div class="veil" role="presentation">
    <div class="card box" role="dialog" aria-modal="true" aria-labelledby="np-title">
      <h3 id="np-title">{a.name} needed</h3>
      <p>To {a.why}, MeshFu needs {a.name} {c.version}.</p>
      <p class="small soft">{t("Its license doesn't allow MeshFu to include it, so this server fetches it from its own project ({site}) and checks it against the expected version.", { site: c.site })}</p>
      <p class="small"><strong>License:</strong> {#if c.license_url}<a href={c.license_url} target="_blank" rel="noopener noreferrer">{c.license}</a>{:else}{c.license}{/if}</p>
      {#if admin}
        <label class="row small" style="margin:0"><input type="checkbox" bind:checked={accepted} style="width:auto" /> I accept this license</label>
        {#if manual}
          <p class="small bad">{manual.detail}</p>
          <p class="small">{`Download ${c.file_type || 'the file'} of ${a.name} ${c.version} from its site, then choose it here:`}</p>
          <p class="small"><a href={c.site} target="_blank" rel="noopener noreferrer" translate="no">{c.site}</a></p>
          <div class="row"><input type="file" bind:this={file} /><button class="primary" onclick={installFile} disabled={a.busy || !accepted}>Install from file</button></div>
        {/if}
        {#if a.error}<p class="bad small">{a.error}</p>{/if}
        <div class="row">{#if !manual}<button class="primary" onclick={getPart} disabled={a.busy || !accepted || !c.downloadable}>{a.busy ? 'Getting it…' : 'Get'}</button>{/if}<button onclick={() => a?.resolve(false)} disabled={a.busy}>Cancel</button></div>
        {#if !c.downloadable && !manual}<p class="small soft">{`Its site needs you to sign in: download ${c.file_type || 'the file'} from it, then install it from the file.`}</p>
          <p class="small"><a href={c.site} target="_blank" rel="noopener noreferrer" translate="no">{c.site}</a> <button class="mini" onclick={() => (manual = { detail: '' })}>Install from file</button></p>{/if}
      {:else}
        <p class="small soft">Only an administrator can install it. Ask one to get {a.name} for {c.plugin_name}.</p>
        <div class="row"><button onclick={() => a?.resolve(false)}>OK</button></div>
      {/if}
    </div>
  </div>
{:else if a}
  <div class="veil" role="presentation">
    <div class="card box" role="dialog" aria-modal="true" aria-labelledby="np-title">
      <h3 id="np-title">{a.name} plugin needed</h3>
      <p>To {a.why}, MeshFu needs the {a.name} plugin.</p>
      {#if a.requires.length}
        <div><strong class="small">It will be allowed to</strong>
          <ul class="small">{#each a.requires as s}<li translate="no">{describe(s)}</li>{/each}</ul></div>
      {/if}
      {#if a.optional.length}
        <div><strong class="small">It can also ask to</strong> <span class="small soft">(disabled unless you enable them later)</span>
          <ul class="small">{#each a.optional as s}<li translate="no">{describe(s)}</li>{/each}</ul></div>
      {/if}
      {#if notes.length}
        <div><strong class="small">Security</strong><ul class="small">{#each notes as n}<li>{n}</li>{/each}</ul></div>
      {/if}
      {#if admin}
        {#if !a.available}<p class="small bad">It isn't on this machine and can't be fetched right now. Add its file in the Plugin manager, under Install from file.</p>
        {:else if !a.installed}<p class="small soft">{a.bytes ? t("Fetched from {source} ({n} MB) and checked against the project's signature.", { source: a.source, n: (a.bytes / 1e6).toFixed(1) }) : t("Fetched from {source} and checked against the project's signature.", { source: a.source })} No restart needed.</p>{/if}
        {#if a.error}<p class="bad small">{a.error}</p>{/if}
        <div class="row"><button class="primary" onclick={get} disabled={a.busy || !a.available}>{a.busy ? 'Installing…' : a.installed ? 'Enable' : 'Install'}</button><button onclick={() => a?.resolve(false)} disabled={a.busy}>Cancel</button></div>
      {:else}
        <p class="small soft">Only an administrator can install plugins. Ask one to install {a.name}.</p>
        <div class="row"><button onclick={() => a?.resolve(false)}>OK</button></div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .veil { position: fixed; inset: 0; z-index: 100; background: rgba(0, 0, 0, 0.35); display: flex; align-items: center; justify-content: center; }
  .box { max-width: 32em; width: calc(100% - 2em); max-height: 90vh; overflow-y: auto; display: flex; flex-direction: column; gap: 0.5em; }
  .box h3, .box p { margin: 0; } ul { margin: 0.2em 0 0; padding-left: 1.2em; }
</style>
