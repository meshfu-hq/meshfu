<script lang="ts">
  import { attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'

  let { radio, node }: { radio: string; node: string } = $props()
  let sections = $state<[string, string][]>([]), section = $state(''), fields = $state<any[]>([]), values = $state<Record<string, any>>({}), busy = $state(false)
  const call = (method: string, args: object = {}) => api(`/api/radios/${radio}/call`, 'POST', { method, args })
  $effect(() => { if (!sections.length) attempt(async () => { sections = (await call('remote_sections')).result }) })
  // what is happening, kept in place (a notice at the bottom of the screen is easy to miss when the answer takes a minute)
  let status = $state(''), failed = $state('')
  async function load() {
    if (!section) return
    busy = true; fields = []; values = {}; failed = ''; status = 'Asking the node for its settings. Over the air this can take a minute…'
    try { fields = (await call('remote_settings', { node_id: node, section })).result; status = fields.length ? '' : 'The node sent no settings for this section.' }
    catch (e: any) { failed = String(e?.message || e); status = '' }
    busy = false
  }
  const changed = $derived(fields.filter((f) => values[f.key] !== undefined && values[f.key] !== f.value && !(f.kept && values[f.key] === '')))
  async function write() {
    if (!confirm(`Save ${changed.length} setting${changed.length > 1 ? 's' : ''} to that node over the air? A wrong setting can cut it off from the mesh, and it may then be out of reach to fix.`)) return
    busy = true; failed = ''; status = 'Writing to the node over the air…'
    try {
      const out = await call('remote_set', { node_id: node, section, values: Object.fromEntries(changed.map((f) => [f.key, values[f.key]])) })
      status = ''; say('Saved: ' + (out.result.join(', ') || 'nothing')); busy = false; await load(); status = 'Saved: ' + (out.result.join(', ') || 'nothing') + '.'
    } catch (e: any) { failed = String(e?.message || e); status = '' }
    busy = false
  }
  async function act(name: string) {
    if (!confirm(`Ask that node to ${name === 'reboot' ? 'restart' : 'shut down'}?`)) return
    failed = ''; status = 'Asking the node…'
    try { status = String((await call('remote_action', { node_id: node, name })).result) } catch (e: any) { failed = String(e?.message || e); status = '' }
  }
</script>

<h3>Remote settings (over the air)</h3>
<p class="small soft">Works only if that node lists this radio's key as an administrator. Each section is requested separately; the response can take a minute.</p>
<div class="row" style="flex-wrap:wrap">
  <select bind:value={section} style="width:auto" aria-label="Section"><option value="">Section…</option>{#each sections as [id, title]}<option value={id}>{title}</option>{/each}</select>
  <button onclick={load} disabled={!section || busy}>{busy ? 'Loading…' : 'Load'}</button>
  <button onclick={() => act('reboot')}>Restart…</button><button class="danger" onclick={() => act('shutdown')}>Shut down…</button>
</div>
{#if status}<p class="small soft" role="status">{status}</p>{/if}
{#if failed}<p class="small bad" role="alert">✖ {failed}</p>{/if}
{#each fields as f (f.key)}
  <div class="small f">
    {#if f.kind === 'bool'}<label class="row" style="color:var(--ink);margin:0"><input type="checkbox" checked={values[f.key] ?? f.value} onchange={(e) => (values[f.key] = e.currentTarget.checked)} style="width:auto" /> {f.label}</label>
    {:else}<label for={'r-' + f.key} style="margin:0.3em 0 0.1em">{f.label}</label>
      {#if f.kind === 'choice'}<select id={'r-' + f.key} value={values[f.key] ?? f.value} onchange={(e) => (values[f.key] = f.strings ? e.currentTarget.value : Number(e.currentTarget.value))}>{#each f.choices as [v, w]}<option value={v}>{w}</option>{/each}</select>
      {:else if f.kind === 'number'}<input id={'r-' + f.key} type="number" value={values[f.key] ?? f.value} min={f.min} max={f.max} step={f.step || 1} oninput={(e) => (values[f.key] = e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value))} />
      {:else}<input id={'r-' + f.key} type={f.secret ? 'password' : 'text'} value={values[f.key] ?? f.value} maxlength={f.max} placeholder={f.kept ? 'Set. Type to replace it.' : ''} autocomplete="off" oninput={(e) => (values[f.key] = e.currentTarget.value)} />{/if}
    {/if}
  </div>
{/each}
{#if fields.length}<div class="row" style="margin-top:0.5em"><span class="grow small soft">{changed.length ? changed.length + ' changed' : 'No changes.'}</span><button class="primary" onclick={write} disabled={!changed.length || busy}>Save to node</button></div>{/if}

<style>
  .f { border-bottom: 1px solid var(--line); padding: 0.25em 0; } .bad { color: var(--bad); }
</style>
