<script lang="ts">
  // Node manager, "Change several nodes": one section of settings read from the first chosen node, the fields changed
  // here written to each chosen node in turn over the air (the same remote settings as a node's details: each node must
  // list this radio's key as an administrator), with each node's result. Or ask them all to restart.
  // The radio (LoRa) and security sections are left out: a wrong value there can cut nodes off the mesh or lock this
  // radio out of them, so those are changed one node at a time, from its details.
  import { attempt, say, nodeName, radioLabel } from '../lib/state.svelte'
  import { api } from '../lib/api'

  let { targets, done }: { targets: { radio_id: string; node_id: string }[]; done: () => void } = $props()
  const NOT_IN_BULK = ['lora', 'security']
  const radio = $derived(targets[0]?.radio_id || '')
  const sameRadio = $derived(targets.every((x) => x.radio_id === radio))
  const call = (rid: string, method: string, args: object = {}) => api(`/api/radios/${rid}/call`, 'POST', { method, args })
  let sections = $state<[string, string][]>([]), section = $state(''), fields = $state<any[]>([]), values = $state<Record<string, any>>({})
  let from = $state(''), busy = $state(false), results = $state<{ node: string; ok: boolean; text: string }[]>([])
  $effect(() => { const r = radio; if (r && sameRadio) attempt(async () => { sections = ((await call(r, 'remote_sections')).result as [string, string][]).filter(([id]) => !NOT_IN_BULK.includes(id)) }) })
  async function load() {
    if (!section || !targets.length) return
    busy = true; fields = []; values = {}; results = []; from = ''
    // read from the first chosen node that answers (one that does not list this radio as an administrator does not)
    for (const x of targets) {
      try { const out = await call(radio, 'remote_settings', { node_id: x.node_id, section }); fields = (out?.result || []).filter((f: any) => !f.off); from = x.node_id; break }
      catch (e: any) { results = [...results, { node: x.node_id, ok: false, text: 'Did not answer: ' + String(e?.message || e).slice(0, 140) }] }
    }
    if (!from) say('None of the chosen nodes answered.')
    busy = false
  }
  const changed = $derived(fields.filter((f) => values[f.key] !== undefined && values[f.key] !== f.value && !(f.kept && values[f.key] === '')))
  async function apply() {
    const what = changed.map((f) => f.label).join(', ')
    if (!confirm(`Write ${changed.length} setting${changed.length > 1 ? 's' : ''} (${what}) to ${targets.length} node${targets.length > 1 ? 's' : ''} over the air, one at a time?\n\nOnly these settings change; each node keeps its others. A node that does not list this radio's key as an administrator is left as it is.`)) return
    busy = true; results = []
    const vals = Object.fromEntries(changed.map((f) => [f.key, values[f.key]]))
    for (const x of targets) {
      try { const out = await call(x.radio_id, 'remote_set', { node_id: x.node_id, section, values: vals }); results = [...results, { node: x.node_id, ok: true, text: out.result?.length ? 'Changed: ' + out.result.join(', ') : 'Already set' }] }
      catch (e: any) { results = [...results, { node: x.node_id, ok: false, text: String(e?.message || e).slice(0, 160) }] }
    }
    busy = false
    say(`${results.filter((r) => r.ok).length} of ${targets.length} nodes changed or already set.`)
  }
  async function restart() {
    if (!confirm(`Ask ${targets.length} node${targets.length > 1 ? 's' : ''} to restart, one at a time? They are off the mesh for a minute or so.`)) return
    busy = true; results = []
    for (const x of targets) {
      try { const out = await call(x.radio_id, 'remote_action', { node_id: x.node_id, name: 'reboot' }); results = [...results, { node: x.node_id, ok: true, text: String(out.result) }] }
      catch (e: any) { results = [...results, { node: x.node_id, ok: false, text: String(e?.message || e).slice(0, 160) }] }
    }
    busy = false
  }
</script>

<div class="card bulk">
  <div class="row wrap"><h3 class="grow">Change {targets.length} node{targets.length > 1 ? 's' : ''}</h3><button onclick={done}>Close</button></div>
  {#if !sameRadio}
    <p class="small bad">Choose nodes of one radio: the changes go out through it.</p>
  {:else}
    <p class="small soft">Over the air through {radioLabel(radio)}, one node at a time. Works only on nodes that list this radio's key as an administrator. The settings are read from the first chosen node that answers{from ? ` (${nodeName(radio, from)})` : ''}; only the ones you change are written to each node. The radio (LoRa) and security sections are changed one node at a time, from a node's details.</p>
    <div class="row wrap">
      <select bind:value={section} style="width:auto" aria-label="Section"><option value="">Section…</option>{#each sections as [id, title] (id)}<option value={id}>{title}</option>{/each}</select>
      <button onclick={load} disabled={!section || busy}>{busy && !results.length ? 'Reading…' : 'Read settings'}</button>
      <button onclick={restart} disabled={busy}>Restart all…</button>
    </div>
    {#each fields as f (f.key)}
      <div class="small f">
        {#if f.kind === 'bool'}<label class="row" style="color:var(--ink);margin:0"><input type="checkbox" checked={values[f.key] ?? f.value} onchange={(e) => (values[f.key] = e.currentTarget.checked)} style="width:auto" /> {f.label}</label>
        {:else}<label for={'b-' + f.key} style="margin:0.3em 0 0.1em">{f.label}</label>
          {#if f.kind === 'choice'}<select id={'b-' + f.key} value={values[f.key] ?? f.value} onchange={(e) => (values[f.key] = f.strings ? e.currentTarget.value : Number(e.currentTarget.value))}>{#each f.choices as [v, w]}<option value={v}>{w}</option>{/each}</select>
          {:else if f.kind === 'number'}<input id={'b-' + f.key} type="number" value={values[f.key] ?? f.value} min={f.min} max={f.max} step={f.step || 1} oninput={(e) => (values[f.key] = e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value))} />
          {:else}<input id={'b-' + f.key} type={f.secret ? 'password' : 'text'} value={values[f.key] ?? f.value} maxlength={f.max} placeholder={f.kept ? 'Set. Type to replace it.' : ''} autocomplete="off" oninput={(e) => (values[f.key] = e.currentTarget.value)} />{/if}
        {/if}
      </div>
    {/each}
    {#if fields.length}<div class="row" style="margin-top:0.5em"><span class="grow small soft">{changed.length ? changed.length + ' to change' : 'Change a setting to write it to the nodes.'}</span><button class="primary" onclick={apply} disabled={!changed.length || busy}>Write to {targets.length} node{targets.length > 1 ? 's' : ''}</button></div>{/if}
    {#if results.length}
      <div class="results small">{#each results as r (r.node)}<div class:bad={!r.ok}>{r.ok ? '✓' : '✖'} {nodeName(radio, r.node)}: {r.text}</div>{/each}{#if busy}<div class="soft">Working…</div>{/if}</div>
    {/if}
  {/if}
</div>

<style>
  .bulk { border-left: 4px solid var(--accent); } .bulk h3 { margin: 0; } .wrap { flex-wrap: wrap; gap: 0.5em; align-items: center; } .grow { flex: 1; }
  .f { border-bottom: 1px solid var(--line); padding: 0.25em 0; } .bad { color: var(--bad); }
  .results { margin-top: 0.6em; display: flex; flex-direction: column; gap: 0.2em; }
</style>
