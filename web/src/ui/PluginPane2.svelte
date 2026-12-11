<script lang="ts">
  // The screen of an interface version 2 plugin. Official plugins in standard mode are loaded into the page as an
  // ES module (page/index.js exporting mount(element, meshfu) and unmount()). Third-party plugins, and every plugin
  // in high-security mode, run in a locked frame (page/index.html) and reach MeshFu only by messages, which this
  // pane answers by calling the plugin's own routes on the server, where its grants are checked.
  import { onDestroy, onMount } from 'svelte'
  import { app, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { look, themeVars } from '../lib/prefs.svelte'
  import { makeMeshfu, pluginRunning } from '../lib/pluginsdk.svelte'

  let { id }: { id: string } = $props()
  let host = $state<HTMLDivElement>(), frame = $state<HTMLIFrameElement>(), error = $state(''), mode = $state<'module' | 'frame' | ''>('')
  let mod: any = null, info: any = null

  // a plugin may call only its own routes
  const mine = (path: string) => !!info && (path.startsWith('/api/p/' + id + '/') || path === '/api/p/' + id || (info.routes || []).some((r: string) => path === r || path.startsWith(r + '/') || path.startsWith(r + '?')))
  const bridge = () => ({
    api: (path: string, method = 'GET', body?: any) => { if (!mine(path)) throw new Error('A plugin may call only its own routes.'); return api(path, method, body) },
    me: () => ({ name: app.me.name, role: app.me.role }),
    theme: () => ({ mode: look.theme, vars: themeVars() }),
    say: (text: string) => say(String(text).slice(0, 200)),
    granted: () => (pluginRunning(id)?.info || info)?.mine || [],          // what it may do now: kept current by refreshPagePlugins
  })

  function onMessage(e: MessageEvent) {
    if (!frame || e.source !== frame.contentWindow) return
    const { id: rid, call, args } = e.data || {}
    const b: any = bridge()
    Promise.resolve().then(() => { if (!(call in b)) throw new Error('Unknown call ' + call); return b[call](...(args || [])) })
      .then((result) => frame?.contentWindow?.postMessage({ re: rid, ok: true, result }, '*'))
      .catch((err) => frame?.contentWindow?.postMessage({ re: rid, ok: false, error: String(err?.message || err) }, '*'))
  }

  onMount(async () => {
    try {
      const all = await api('/api/plugins/v2')
      info = all.plugins.find((p: any) => p.id === id)
      if (!info || !info.enabled) { error = 'This plugin is switched off.'; return }
      const routes = await api('/api/plugins/v2-routes/' + id).catch(() => ({ routes: [] }))
      info.routes = routes.routes
      if (info.trust === 'official' && all.mode === 'standard') {
        mode = 'module'
        const run = pluginRunning(id)                // started with the page: the same module and the same `meshfu`
        mod = run?.mod || await import(/* @vite-ignore */ `/plugins/${id}/${info.version}/index.js`)
        mod.mount(host, run?.meshfu || makeMeshfu(info))
      } else {
        mode = 'frame'
        window.addEventListener('message', onMessage)
      }
    } catch (e: any) { error = 'The plugin could not start: ' + (e?.message || e) }
  })
  onDestroy(() => { try { mod?.unmount?.() } catch {} window.removeEventListener('message', onMessage) })
</script>

{#if error}<div class="page"><p class="bad">{error}</p></div>
{:else if mode === 'frame' && info}
  <iframe bind:this={frame} title={info.name} src={`/plugins/${id}/${info.version}/index.html`} sandbox="allow-scripts allow-forms" class="frame"></iframe>
{:else}<div class="mod" bind:this={host}></div>{/if}

<style>
  .page { padding: 1em; } .mod { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: auto; }
  /* a plugin's page brings its own .page element (Svelte's scoped .page above never reaches it): laid out like MeshFu's
     own pages */
  .mod :global(.page) { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 56em; min-width: 0; }
  .frame { flex: 1; border: 0; width: 100%; height: 100%; }
</style>
