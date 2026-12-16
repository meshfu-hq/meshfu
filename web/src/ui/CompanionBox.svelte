<script lang="ts">
  // A companion plugin's container (manifest kind companion): a program beside MeshFu that the plugin talks to, for
  // devices MeshFu cannot reach from its own container (raw USB radios). Shows what to add to compose, where it is
  // and whether it answers; an administrator sets the address and token.
  import { attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  let { plugin, admin = false, onchange = () => {} }: { plugin: any; admin?: boolean; onchange?: () => void } = $props()
  const c = $derived(plugin.companion || {})
  let url = $state(''), token = $state(''), check = $state<any>(null), busy = $state(false)
  $effect(() => { url = c.url || '' })
  async function test() {
    busy = true
    check = await api(`/api/plugins/v2/${plugin.id}/companion`).catch((e: any) => ({ ok: false, detail: e?.message || String(e) }))
    busy = false
  }
  async function save() {
    const body: any = { url }
    if (token) body.token = token
    if (await attempt(() => api(`/api/plugins/v2/${plugin.id}/companion`, 'PUT', body))) {
      say(`${plugin.name}: companion container saved.`); token = ''; onchange(); test()
    }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(c.compose || ''); say('Copied.') } catch { say('Select the text and copy it.') }
  }
</script>

<details class="small comp">
  <summary>Companion container <span class="soft" translate="no">{c.name}</span></summary>
  <p>{c.about || 'This plugin works with a container of its own, which runs beside MeshFu.'}</p>
  {#if c.compose}
    <p>Add this to MeshFu's <code>compose.yaml</code>, beside the <code>meshfu</code> service, then run <code>docker compose up -d</code>{c.token ? ', with a token of your own in the env file it names' : ''}:</p>
    <pre translate="no">{c.compose}</pre>
    <button onclick={copy}>Copy</button>
  {/if}
  {#if admin}
    <div class="row wrap">
      <label class="grow">Address <input bind:value={url} placeholder="http://name:port" translate="no" /></label>
      {#if c.token}<label class="grow">Token {c.has_token ? '(set; enter a new one to replace it)' : ''} <input type="password" bind:value={token} autocomplete="off" /></label>{/if}
    </div>
    <div class="row wrap">
      <button class="primary" onclick={save}>Save</button>
      <button onclick={test} disabled={busy}>{busy ? 'Checking…' : 'Check'}</button>
      {#if check}<span class:ok={check.ok} class:bad={!check.ok}>{check.ok ? `Answers${check.version ? ` (version ${check.version})` : ''}.` : check.detail}</span>{/if}
    </div>
  {/if}
</details>

<style>
  .comp pre { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--panel, rgba(0, 0, 0, 0.05)); padding: 0.5em; border-radius: 4px; max-height: 22em; overflow: auto; }
  .comp .row { gap: 0.6em; align-items: end; margin: 0.4em 0; }
  .comp label { display: flex; flex-direction: column; gap: 0.2em; min-width: 12em; }
  .ok { color: var(--good, #2e7d32); } .bad { color: var(--bad, #c62828); }
</style>
