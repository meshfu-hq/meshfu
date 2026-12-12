<script lang="ts">
  import { app, start } from '../lib/state.svelte'
  import { api } from '../lib/api'

  let name = $state(''), password = $state(''), code = $state(''), error = $state(''), busy = $state(false), glass = $state(false)
  const setup = $derived(!!app.config?.setup)

  async function go(e: Event) {
    e.preventDefault()
    error = ''; busy = true
    try {
      if (setup) await api('/api/setup', 'POST', { name, password })
      await api('/api/login', 'POST', glass ? { code } : { name, password })
      await start()
    } catch (err) { error = (err as Error).message }
    busy = false
  }
</script>

<div class="wrap">
  <form class="card" onsubmit={go}>
    <h1>MeshFu</h1>
    {#if setup}
      <p class="soft">This server has no accounts yet. Create the first administrator account.</p>
    {/if}
    {#if !glass}
      <label for="n">Name</label><input id="n" bind:value={name} autocomplete="username" required />
      <label for="p">Password{setup ? ' (at least 8 characters)' : ''}</label>
      <input id="p" type="password" bind:value={password} autocomplete={setup ? 'new-password' : 'current-password'} required />
    {:else}
      <p class="soft">An emergency code is generated on the server itself with this command:</p>
      <p><code translate="no">meshfu break-glass</code></p>
      <p class="soft">It works once, within 15 minutes, and its use is recorded in the audit log.</p>
      <label for="c">Emergency code</label><input id="c" bind:value={code} placeholder="XXXX-XXXX-XXXX" autocapitalize="characters" required />
    {/if}
    {#if error}<p class="bad">{error}</p>{/if}
    <p><button class="primary" disabled={busy}>{setup ? 'Create account and sign in' : 'Sign in'}</button></p>
    {#if !setup}
      <button type="button" class="link" onclick={() => { glass = !glass; error = '' }}>{glass ? 'Sign in with name and password' : 'No administrator or operator available?'}</button>
    {/if}
  </form>
</div>

<style>
  .wrap { min-height: 100%; display: grid; place-items: center; padding: 1em; }
  form { width: min(26em, 100%); }
  .link { border: 0; background: none; color: var(--accent); padding: 0; }
</style>
