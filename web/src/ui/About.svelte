<script lang="ts">
  // About: what this copy of MeshFu is, under which terms, and what it is made of (meshfu/licenses.py). For everyone who signs in.
  import { api } from '../lib/api'
  import { app } from '../lib/state.svelte'

  let about: any = $state(null), lic: any = $state(null), showLic = $state('')
  api('/api/upkeep/about').then((v) => (about = v)).catch(() => {})
  api('/api/upkeep/licenses').then((v) => (lic = v)).catch(() => {})
  const upFor = (s: number) => (s >= 86400 ? `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`)
</script>

<div class="page">
  <h2>About</h2>
    <div class="card">
      <h3>About</h3>
      {#if about}
        <p><strong translate="no">MeshFu {about.version}</strong> <span class="small soft">· page build <span translate="no">{about.build || 'unknown'}</span> · interface level {about.api} · database step {about.database_step}</span></p>
        <p class="small">License: <span translate="no">{about.license}</span>. Python <span translate="no">{about.python}</span> on <span translate="no">{about.system}</span>. Running for {upFor(about.uptime_s)}.</p>
        <p class="small">MeshFu is free software: you may use it, study it, change it and pass it on under the <strong>GNU General Public License, version 3</strong>. It comes with no warranty, to the extent the law allows. The source code, and the offer to anyone who has a copy to get the source of that copy, are at <a href="https://github.com/meshfu-hq/meshfu" target="_blank" rel="noopener" translate="no">github.com/meshfu-hq/meshfu</a> and <a href="https://meshfu.com/" target="_blank" rel="noopener" translate="no">meshfu.com</a>.</p>
        <p class="small soft">MeshFu runs on a server and is used through a browser, so a system tray, keeping the screen awake, a window's memory and self-updating do not apply here: the browser and the server's own service manager do those jobs.</p>
        <p><button onclick={() => (app.showBug = true)}>🐞 Report a bug</button> <button onclick={() => (app.showIdea = true)}>💡 Suggest a feature</button></p>
        <p class="small soft">Writing a plugin or a program that talks to MeshFu: <a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/PLUGINS.md" target="_blank" rel="noopener noreferrer">plugin guide</a> · <a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/API.md" target="_blank" rel="noopener noreferrer">API guide</a> · <a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/API-REFERENCE.md" target="_blank" rel="noopener noreferrer">API reference</a></p>
      {:else}<p class="soft">Loading…</p>{/if}
    </div>
    <div class="card">
      <h3>Licenses and acknowledgements</h3>
      {#if lic}
        <p class="small">MeshFu is built with {lic.server.length} software packages in the server and {lic.page.length} in the page, each under its own license. The complete list with every license text is one file: <a class="button" href="/api/upkeep/licenses.txt" download>Download licenses and notices</a></p>
        {#each lic.conditions || [] as c (c.name)}
          <div class="cond"><strong>{c.name}: conditions of use{c.installed ? '' : ' (not installed in this copy)'}</strong>
            <p class="small">{c.applies} {c.text} <a href={c.home} target="_blank" rel="noopener noreferrer">The license</a></p></div>
        {/each}
        <div class="row wrap">
          <button class:on={showLic === 'server'} onclick={() => (showLic = showLic === 'server' ? '' : 'server')}>In the server ({lic.server.length})</button>
          <button class:on={showLic === 'page'} onclick={() => (showLic = showLic === 'page' ? '' : 'page')}>In the page ({lic.page.length})</button>
        </div>
        {#if showLic}
          <div class="lic" translate="no"><table class="small"><thead><tr><th>Package</th><th>Version</th><th>License</th></tr></thead><tbody>
            {#each lic[showLic] as p (p.name)}<tr><td>{#if p.home}<a href={p.home} target="_blank" rel="noopener noreferrer">{p.name}</a>{:else}{p.name}{/if}</td><td>{p.version}</td><td>{p.license}</td></tr>{/each}
          </tbody></table></div>
        {/if}
        <h3>Data and credits</h3>
        {#each lic.credits as c (c.name)}<p class="small"><strong translate="no">{c.name}</strong>: {c.what} <span class="soft">{c.terms}.{#if c.credit} Credit: <span translate="no">{c.credit}</span>.{/if}</span> <a href={c.home} target="_blank" rel="noopener noreferrer">Source</a></p>{/each}
        <h3>Software MeshFu fetches on request</h3>
        <p class="small soft">None of these is part of MeshFu or shipped with it. Each is downloaded from its makers when you ask for it, under its own terms.</p>
        {#each lic.fetched as c (c.name)}<p class="small"><strong translate="no">{c.name}</strong>: {c.what} <span class="soft">{c.terms}.</span> <a href={c.home} target="_blank" rel="noopener noreferrer">Source</a></p>{/each}
      {:else}<p class="soft">Loading…</p>{/if}
    </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 56em; }
  .wrap { flex-wrap: wrap; }
  .lic { max-height: 22em; overflow: auto; border: 1px solid var(--line); border-radius: 6px; margin-top: 0.5em; } .lic table { border-collapse: collapse; width: 100%; } .lic td, .lic th { text-align: left; padding: 0.2em 0.6em; border-bottom: 1px solid var(--line); }
  button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  h3 { margin-top: 0.6em; }
  .cond { border-left: 3px solid var(--warn, #d9822b); padding: 0.2em 0 0.2em 0.8em; margin: 0.6em 0; }
</style>
