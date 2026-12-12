<script lang="ts">
  // Asked once, of an administrator, on a new MeshFu: where plugins run.
  import { onMount } from 'svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { pluginList } from '../lib/pluginsdk.svelte'

  let ask = $state(false), choice = $state<'standard' | 'high'>('standard')
  onMount(async () => {
    if (app.me.role !== 'admin') return
    const d = await pluginList().catch(() => null)
    ask = !!d?.first_start
  })
  async function save() {
    const out = await attempt(() => api('/api/plugins/v2/mode', 'PUT', { mode: choice }))
    if (!out) return
    ask = false
    say(choice === 'high' ? 'High security: every plugin will run in its own process after the next restart.' : 'Standard: official plugins run inside MeshFu.')
    if (choice === 'high' && confirm('Restart MeshFu now so this takes effect? Radios keep running.')) await attempt(() => api('/api/plugins/v2-restart', 'POST'))
  }
</script>

{#if ask}
  <div class="veil" role="presentation"></div>
  <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="fsh">
    <h3 id="fsh">How should plugins run on this server?</h3>
    <label class="opt"><input type="radio" bind:group={choice} value="standard" />
      <span><strong>Standard</strong> <span>(recommended for most)</span><br /><span>Official MeshFu plugins run inside MeshFu, using little memory. Plugins from other developers always run in their own locked-down process.</span></span></label>
    <label class="opt"><input type="radio" bind:group={choice} value="high" />
      <span><strong>High security</strong><br /><span>Every plugin, official or not, runs in its own locked-down process, with only the permissions it was granted. Uses more memory; best where a fault in one part must never reach the rest.</span></span></label>
    <p class="small soft">You can change this later in the Plugin manager. It takes effect after a restart.</p>
    <div class="row"><span class="grow"></span><button class="primary" onclick={save}>Continue</button></div>
  </div>
{/if}

<style>
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); z-index: 60; }
  .dialog { position: fixed; z-index: 61; left: 50%; top: 50%; transform: translate(-50%, -50%); width: min(34em, 94vw); }
  .opt { display: flex; gap: 0.5em; align-items: flex-start; margin: 0.6em 0; }
</style>
