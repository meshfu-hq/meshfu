<script lang="ts">
  // Setting SifuTAK up in one go (services/sifutak.py, /api/sifutak): a tick list of its components with one button to
  // install and enable them, or a guided setup that also sets how TAK devices connect to this server. Each component's
  // own settings stay off, as they start; its optional permissions are allowed only when asked for.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'

  let { onclose = () => {} }: { onclose?: () => void } = $props()
  let v = $state<any>(null), mode = $state<'pick' | 'guide'>('pick'), step = $state(0), busy = $state(false), done = $state<any[] | null>(null)
  let picked = $state<string[]>([]), perms = $state<'required' | 'all'>('required'), order = $state<'list' | 'name' | 'state'>('list')
  let callsign = $state(''), serveOn = $state(false), tls = $state(true), port = $state(8089), enroll = $state(false)
  const load = async () => {
    v = (await attempt(() => api('/api/sifutak'))) || v
    if (v && !callsign) { callsign = v.tak.callsign; tls = v.tak.serve.tls !== false; port = v.tak.serve.port || (tls ? 8089 : 8087); serveOn = !!v.tak.serve.on; enroll = !!v.tak.enroll.on }
  }
  load()

  const GROUP: Record<string, string> = { server: 'The SifuTAK server', plugins: 'Plugins', more: 'Also useful with SifuTAK', helpers: 'Plugins they work with', outside: 'Connecting to other TAK servers', media: 'Voice and video', testing: 'Testing' }
  const stage = (p: any) => (p.enabled ? 3 : p.installed ? 2 : p.available ? 1 : 0)
  const STATE = ['Not on this machine: fetched from the MeshFu project', 'On this machine', 'Installed, not enabled', 'Enabled']
  const groups = $derived(v ? Object.keys(GROUP).map((g) => ({ id: g, rows: sorted(v.parts.filter((p: any) => p.group === g)) })).filter((g) => g.rows.length) : [])
  function sorted(rows: any[]) {
    if (order === 'name') return [...rows].sort((a, b) => a.name.localeCompare(b.name))
    if (order === 'state') return [...rows].sort((a, b) => stage(a) - stage(b) || a.name.localeCompare(b.name))
    return rows
  }
  const on = (id: string) => picked.includes(id)
  function tick(p: any, yes: boolean) {
    if (yes) {                                      // what a component works with is ticked with it (it can be unticked)
      const more = (p.works_with || []).filter((w: string) => !v.parts.find((x: any) => x.id === w)?.enabled)
      picked = [...new Set([...picked, p.id, ...more])]
    } else picked = picked.filter((x) => x !== p.id)
  }
  const preset = (ids: string[]) => { picked = []; for (const id of ids) { const p = v.parts.find((x: any) => x.id === id); if (p && !p.enabled) tick(p, true) } }
  const todo = $derived((v?.parts || []).filter((p: any) => on(p.id) && !p.enabled))
  const named = (id: string) => t(v?.parts.find((p: any) => p.id === id)?.name || id)      // a name put into a sentence: translated first

  async function install() {
    if (!todo.length && mode === 'pick') { say('Tick at least one component.'); return }
    busy = true
    const body: any = { parts: todo.map((p: any) => p.id), permissions: perms }
    if (mode === 'guide') body.setup = { callsign: callsign.trim(), serve: { on: serveOn, tls, port: Number(port) }, enroll: { on: tls && enroll } }
    if (mode === 'guide' && !body.parts.length) body.parts = ['takdevices']
    const out = await attempt(() => api('/api/sifutak/install', 'POST', body))
    busy = false
    if (out) { v = out; done = out.results; picked = []; app.tak = (await api('/api/tak').catch(() => null)) || app.tak }
  }
  const STEPS = ['SifuTAK', 'This server', 'Components', 'Permissions', 'Review']
</script>

<div class="card setup">
  <div class="row"><h3 class="grow" style="margin:0">Install SifuTAK</h3><button onclick={onclose}>Close</button></div>
  {#if !v}<p class="soft">Loading…</p>
  {:else if done}
    <h4>Done</h4>
    <ul class="results">{#each done as r (r.id)}<li class:bad={!r.ok}>
      <strong translate="no">{r.id === 'settings' ? t('Settings for this server') : named(r.id)}</strong>:
      {#if !r.ok}<span>{r.error}</span>
      {:else if r.did.includes('installed')}<span>Installed and enabled.</span>
      {:else if r.did.includes('enabled')}<span>Enabled.</span>
      {:else}<span>Already enabled.</span>{/if}</li>{/each}</ul>
    <p class="small soft">Each component starts with its own settings off. Set them up on its page, in the SifuTAK part of the menu.</p>
    <p class="row wrap"><a href="#plugin:takdevices" class="button">Open TAK devices</a><button onclick={() => { done = null; step = 0 }}>Back</button></p>
  {:else}
    <div class="row wrap tabs" role="tablist">
      <button role="tab" class:on={mode === 'pick'} aria-selected={mode === 'pick'} onclick={() => (mode = 'pick')}>Choose components</button>
      <button role="tab" class:on={mode === 'guide'} aria-selected={mode === 'guide'} onclick={() => { mode = 'guide'; step = 0 }}>Guided setup</button>
    </div>
    {#if v.dark}<p class="small note">MeshFu is dark: only components already on this machine can be installed.</p>{/if}

    {#snippet picker()}
      <div class="row wrap small tools">
        <button onclick={() => preset(v.recommended)}>Recommended</button><button onclick={() => preset(v.parts.map((p: any) => p.id))}>All</button><button onclick={() => (picked = [])}>None</button>
      </div>
      <label class="row small sortby">Sort <select bind:value={order}><option value="list">As listed</option><option value="name">Name, A to Z</option><option value="state">Not yet enabled first</option></select></label>
      {#each groups as g (g.id)}
        <h4>{GROUP[g.id]}</h4>
        {#each g.rows as p (p.id)}
          <label class="part" class:off={p.enabled || !p.available && v.dark}>
            <input type="checkbox" checked={p.enabled || on(p.id)} disabled={p.enabled || (!p.available && v.dark) || busy} onchange={(e) => tick(p, e.currentTarget.checked)} />
            <span class="grow"><strong>{p.name}</strong>{#if p.recommended}<span class="chip">Recommended</span>{/if}<span class="small soft block">{p.about}</span>
              {#if p.works_with?.length}<span class="small soft block">{t('Works with: {names}.', { names: p.works_with.map(named).join(', ') })}</span>{/if}
              {#if p.problem}<span class="small bad block">{p.problem}</span>{/if}</span>
            <span class="small state">{STATE[stage(p)]}</span>
          </label>
        {/each}
      {/each}
    {/snippet}
    {#snippet permissions()}
      <label class="row check"><input type="radio" name="perm" value="required" bind:group={perms} /> <span>Only what each component needs to run. Allow more later in the Plugin manager.</span></label>
      <label class="row check"><input type="radio" name="perm" value="all" bind:group={perms} /> <span>Also every optional permission each component asks for (reading positions, sending on radios, fetching from the internet). Each component's own settings still start off.</span></label>
    {/snippet}

    {#if mode === 'pick'}
      <p class="small soft">Tick the components you want, then install and enable them in one go. Components already enabled are left as they are.</p>
      {@render picker()}
      <h4>Permissions</h4>
      {@render permissions()}
      <p class="row wrap end"><span class="small soft grow">{todo.length === 1 ? t('1 component ticked.') : t('{n} components ticked.', { n: todo.length })}</span>
        <button class="primary" onclick={install} disabled={busy || !todo.length}>{busy ? 'Installing…' : 'Install and enable the ticked components'}</button></p>
    {:else}
      <div class="steps small">{#each STEPS as s, i (i)}<span class:now={i === step} class:past={i < step}>{t('{n}. {step}', { n: i + 1, step: t(s) })}</span>{/each}</div>
      {#if step === 0}
        <p>SifuTAK is a small TAK server inside MeshFu. ATAK, iTAK and WinTAK connect to it straight, see each other and the mesh, chat, share files and missions, and work in groups.</p>
        <p class="small soft">This guide sets how TAK devices connect to this server and which components to install and enable. You can change everything later, and you can skip the guide: use Choose components instead.</p>
      {:else if step === 1}
        <label class="block">Name of this server, as TAK devices see it<input bind:value={callsign} maxlength="30" style="width:100%" /></label>
        <label class="row check"><input type="checkbox" bind:checked={serveOn} /> <span>Let TAK devices connect to this server</span></label>
        <fieldset disabled={!serveOn} class="plain">
          <label class="row check"><input type="radio" name="how" checked={tls} onchange={() => { tls = true; if (port === 8087) port = 8089 }} /> <span>With certificates made here (TLS). Each device gets its own certificate.</span></label>
          <label class="row check"><input type="radio" name="how" checked={!tls} onchange={() => { tls = false; if (port === 8089) port = 8087 }} /> <span>Without certificates, on a trusted network only. Anyone who can reach the port can connect.</span></label>
          <label class="row">Port <input type="number" min="1024" max="65535" bind:value={port} style="width:7em" /></label>
          {#if tls}<label class="row check"><input type="checkbox" bind:checked={enroll} /> <span>Devices can ask for their own certificate with a name and a one-time password (enrollment)</span></label>{/if}
        </fieldset>
        <p class="small soft">TAK apps use port 8089 with TLS and 8087 without it.</p>
      {:else if step === 2}
        {@render picker()}
      {:else if step === 3}
        {@render permissions()}
      {:else}
        <ul class="review">
          <li>{t('Server name: {name}', { name: callsign.trim() || v.tak.callsign })}</li>
          <li>{serveOn ? (tls ? t('TAK devices connect with certificates, on port {port}.', { port }) : t('TAK devices connect without certificates, on port {port}.', { port })) : t('TAK devices are not let in yet.')}</li>
          {#if serveOn && tls}<li>{enroll ? t('Enrollment is enabled.') : t('Enrollment stays disabled.')}</li>{/if}
          <li>{todo.length ? t('Components to install and enable: {names}.', { names: todo.map((p: any) => t(p.name)).join(', ') }) : t('No other component is installed.')}</li>
          <li>{perms === 'all' ? t('Every optional permission they ask for is allowed.') : t('Only what each component needs to run is allowed.')}</li>
        </ul>
      {/if}
      <p class="row wrap end">
        {#if step > 0}<button onclick={() => step--} disabled={busy}>Back</button>{/if}
        {#if step < STEPS.length - 1}<button class="primary" onclick={() => step++}>Next</button>
        {:else}<button class="primary" onclick={install} disabled={busy}>{busy ? 'Installing…' : 'Install and enable'}</button>{/if}
      </p>
    {/if}
  {/if}
</div>

<style>
  .setup { min-width: 0; } h4 { margin: 0.8em 0 0.3em; } .tabs { gap: 0.3em; margin: 0.4em 0; } .tabs button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
  .part { display: flex; gap: 0.6em; align-items: flex-start; padding: 0.35em 0; border-bottom: 1px solid var(--line); color: var(--ink); min-width: 0; }
  .part input { width: auto; margin-top: 0.25em; } .part.off { opacity: 0.7; } .part .state { white-space: nowrap; color: var(--soft); max-width: 11em; text-align: right; white-space: normal; }
  .block { display: block; } .chip { margin-left: 0.4em; font-size: 0.75em; padding: 0.05em 0.45em; border-radius: 8px; background: color-mix(in srgb, var(--accent) 18%, transparent); }
  .grow { flex: 1; min-width: 0; } .end { justify-content: flex-end; align-items: center; } .tools { gap: 0.4em; align-items: center; } .tools select { width: auto; }
  .check { color: var(--ink); margin: 0.3em 0; align-items: flex-start; } .check input { width: auto; margin-top: 0.25em; } .note { border-left: 3px solid var(--accent); padding: 0.3em 0.6em; }
  .steps { display: flex; flex-wrap: wrap; gap: 0.3em 1.2em; margin: 0.4em 0 0.8em; } .steps span { color: var(--soft); } .steps span.now { color: var(--ink); font-weight: 600; } .steps span.past { color: var(--ok); }
  .sortby { gap: 0.4em; align-items: center; margin: 0.2em 0; } .sortby select { width: auto; max-width: 100%; }
  .plain { border: 0; padding: 0; margin: 0.4em 0 0 1.4em; min-width: 0; } .results li.bad, .bad { color: var(--bad); } .review li { margin: 0.2em 0; }
  a.button { display: inline-block; padding: 0.35em 0.8em; border: 1px solid var(--line); border-radius: 6px; text-decoration: none; }
</style>
