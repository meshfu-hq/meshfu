<script lang="ts">
  // Settings, for oneself: switch to the simple view, or hand the phone to a child with the kids' screen (a PIN of your
  // choosing leaves it). Back from the simple view with its "Full view" button (lib/view.svelte.ts).
  import { chooseView, viewOf } from '../lib/view.svelte'

  let pin = $state(''), err = $state('')
  const v = $derived(viewOf())
  async function go(mode: 'simple' | 'kids') { err = await chooseView(mode, '', mode === 'kids' && !v.pin ? pin : ''); if (!err) pin = '' }
</script>

<div class="card">
  <h3>Simple view and kids' screen</h3>
  <p class="small soft">The simple view has four big buttons: Messages, Where is everyone, I'm OK or I need help, and Get directions. No channel numbers, signal figures or settings. Its "Full view" button brings you back here.</p>
  <p><button onclick={() => go('simple')}>Use the simple view</button></p>
  <p class="small soft"><span>The kids' screen has three buttons: I'm OK, come and get me, and where am I. Leaving it takes a PIN.</span>{#if v.pin} <span>A PIN is already set for this account.</span>{/if}</p>
  <div class="row wrap">
    {#if !v.pin}<input bind:value={pin} inputmode="numeric" autocomplete="new-password" type="password" maxlength="8" placeholder="Choose a PIN, 4 to 8 digits" aria-label="PIN to leave the kids' screen" style="width:14em" />{/if}
    <button disabled={!v.pin && !/^\d{4,8}$/.test(pin)} onclick={() => go('kids')}>Use the kids' screen</button>
  </div>
  {#if err}<p class="small" style="color:var(--bad)" role="alert">{err}</p>{/if}
</div>

<style>
  .wrap { flex-wrap: wrap; gap: 0.5em; }
</style>
