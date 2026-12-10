<script lang="ts">
  // A plugin's options, drawn from what the plugin declares. The Plugin manager shows all of them; the plugin's own
  // pane shows the ones marked "quick". Options are stored on the server and changed by administrators.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'

  let { plugin, quick = false }: { plugin: any; quick?: boolean } = $props()
  const admin = $derived(app.me.role === 'admin')
  const shown = $derived((plugin.options || []).filter((o: any) => !quick || o.quick))
  async function save(key: string, value: unknown) {
    if (await attempt(() => api(plugin.api === 2 ? `/api/plugins/v2/${plugin.id}/options` : `/api/plugins/${plugin.id}/options`, 'PUT', { [key]: value }))) { if (!quick) say('Saved.'); app.plugins = (await attempt(() => api('/api/plugins'))) || app.plugins }
  }
</script>

<div class="opts" class:quick>
  {#each shown as o (o.key)}
    <label class="opt"><span>{o.label}</span>
      {#if o.type === 'select'}
        <select value={plugin.values[o.key]} disabled={!admin} onchange={(e) => save(o.key, e.currentTarget.value)}>{#each o.choices as [v, title]}<option value={v}>{title}</option>{/each}</select>
      {:else if o.type === 'bool'}
        <input type="checkbox" checked={!!plugin.values[o.key]} disabled={!admin} onchange={(e) => save(o.key, e.currentTarget.checked)} />
      {:else if o.type === 'number'}
        <input type="number" value={plugin.values[o.key]} disabled={!admin} onchange={(e) => save(o.key, Number(e.currentTarget.value))} />
      {:else}
        <input value={o.type === 'list' ? (plugin.values[o.key] || []).join(' ') : plugin.values[o.key]} disabled={!admin} onchange={(e) => save(o.key, e.currentTarget.value)} />
      {/if}
    </label>
  {/each}
</div>

<style>
  .opts { display: flex; flex-direction: column; gap: 0.5em; }
  .opt { margin: 0; display: flex; flex-direction: column; gap: 0.2em; color: var(--soft); }
  .opt input[type='checkbox'] { width: auto; align-self: flex-start; }
  .opts.quick { flex-direction: row; gap: 0.8em; align-items: center; } .opts.quick .opt { flex-direction: row; align-items: center; gap: 0.4em; }
  .opts.quick select, .opts.quick input { width: auto; padding: 0.1em 0.4em; }
</style>
