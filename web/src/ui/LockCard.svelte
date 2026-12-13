<script lang="ts">
  // Settings > History > Lock: the optional lock on contacts and kept message history (meshfu/core/lock.py). Anyone
  // signed in sees whether it is on and locked; an administrator switches it on or off, unlocks and locks it, changes
  // the passphrase and makes a new recovery key. The recovery key is shown once, when it is made.
  import { onMount } from 'svelte'
  import { app, attempt, say, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { lock, loadLock, IDLE_CHOICES } from '../lib/lock.svelte'

  const admin = $derived(app.me.role === 'admin')
  let pass = $state(''), again = $state(''), idle = $state(60), understood = $state(false), working = $state(false)
  let useKey = $state(false), rkey = $state(''), shown = $state(''), open = $state('')
  let cur = $state(''), next = $state(''), next2 = $state('')
  onMount(loadLock)

  const long = (p: string) => p.length >= lock.min_passphrase
  const ready = $derived(long(pass) && pass === again && understood)
  const idleName = (m: number) => IDLE_CHOICES.find(([v]) => v === m)?.[1] || `${m} minutes`

  async function run<T>(job: () => Promise<T>): Promise<T | undefined> {
    working = true
    try { return await attempt(job) } finally { working = false; loadLock() }
  }
  async function setup() {
    const out = await run(() => api('/api/lock/setup', 'POST', { passphrase: pass, idle_min: idle, understood: true }))
    if (out) { shown = out.recovery_key; pass = again = ''; understood = false; open = '' }
  }
  async function unlock() {
    const out = await run(() => api('/api/lock/unlock', 'POST', useKey ? { recovery_key: rkey } : { passphrase: pass }))
    if (out) { pass = rkey = ''; useKey = false; say('Unlocked.') }
  }
  async function changePass() {
    const out = await run(() => api('/api/lock/passphrase', 'POST', useKey ? { recovery_key: cur, new: next } : { passphrase: cur, new: next }))
    if (out) { cur = next = next2 = ''; open = ''; say('The passphrase is changed.') }
  }
  async function newKey() {
    const out = await run(() => api('/api/lock/recovery', 'POST', { passphrase: cur }))
    if (out) { shown = out.recovery_key; cur = ''; open = '' }
  }
  async function off() {
    if (!confirm('Disable the lock? Contacts and history are then kept as plain text on this server.')) return
    const out = await run(() => api('/api/lock/off', 'POST', useKey ? { recovery_key: cur } : { passphrase: cur }))
    if (out) { cur = ''; open = ''; say('The lock is off.') }
  }
  async function keyFile(): Promise<string> {
    const r = await fetch('/api/lock/recovery-file', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ recovery_key: shown }), credentials: 'same-origin' })
    if (!r.ok) throw new Error('The recovery key file could not be made. Copy the key shown here instead.')      // never an error page saved as the key
    return r.text()
  }
  async function download() {
    let text: string
    try { text = await keyFile() } catch (e) { return say((e as Error).message) }
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    a.download = 'MeshFu recovery key.txt'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 5000)
  }
  async function print() {
    const w = window.open('', '_blank', 'width=640,height=480')
    if (!w) return say('The browser did not open the page to print. Use Download instead.')
    const pre = w.document.createElement('pre')
    try { pre.textContent = await keyFile() } catch (e) { w.close(); return say((e as Error).message) }
    pre.style.font = '14px monospace'
    w.document.body.appendChild(pre)
    w.print()
  }
</script>

<div class="card lockcard">
  <h3>Lock</h3>
  {#if !lock.on}
    <p class="small soft">A passphrase can lock contacts and the history kept here. The words of messages and contacts' details are then stored so that they can only be read after an administrator unlocks them. Who sent a message, when, and on which radio and channel stay readable, so MeshFu keeps working while it is locked.</p>
    <p class="small soft">Messages that arrive while it is locked are kept, sealed, and can be read once it is unlocked. When MeshFu restarts, it starts locked.</p>
    {#if !admin}<p class="small">The lock is off.</p>
    {:else if open !== 'setup'}<button onclick={() => (open = 'setup')} disabled={!!shown}>Enable the lock…</button>
    {:else}
      <div class="form">
        <label>Passphrase<input type="password" autocomplete="new-password" bind:value={pass} /></label>
        <span class="small soft">{`At least ${lock.min_passphrase} characters. A few unrelated words are easier to remember than a jumble.`}</span>
        <label>The passphrase again<input type="password" autocomplete="new-password" bind:value={again} /></label>
        {#if again && pass !== again}<span class="small warn">The two passphrases are not the same.</span>{/if}
        <label>Lock again after<select bind:value={idle}>{#each IDLE_CHOICES as [v, n] (v)}<option value={v}>{n}</option>{/each}</select></label>
        <span class="small soft">Without anyone reading or changing anything on MeshFu's page.</span>
        <label class="check"><input type="checkbox" bind:checked={understood} /><span>I understand: if both the passphrase and the recovery key are lost, the locked contacts and history are gone for good. Nobody can open them.</span></label>
        <div class="row" style="flex-wrap:wrap">
          <button class="primary" disabled={!ready || working} onclick={setup}>Enable the lock</button>
          <button onclick={() => (open = '')}>Cancel</button>
        </div>
        {#if working}<p class="small soft">Locking everything kept. This can take a while.</p>{/if}
      </div>
    {/if}
  {:else if lock.locked}
    <p><strong>🔒 Locked.</strong></p>
    {#if lock.waiting}<p class="small">{lock.waiting === 1 ? '1 message arrived while it was locked and is kept sealed.' : `${lock.waiting} messages arrived while it was locked and are kept sealed.`}</p>{/if}
    <p class="small soft">The words of messages and contacts' details cannot be read, searched or exported until it is unlocked.</p>
    {#if !admin}<p class="small soft">An administrator can unlock it here.</p>
    {:else}
      <form class="form" onsubmit={(e) => { e.preventDefault(); unlock() }}>
        {#if useKey}<label>Recovery key<input autocomplete="off" spellcheck="false" bind:value={rkey} placeholder="ABCD-EFGH-…" /></label>
        {:else}<label>Passphrase<input type="password" autocomplete="current-password" bind:value={pass} /></label>{/if}
        <div class="row" style="flex-wrap:wrap">
          <button class="primary" type="submit" disabled={working || !(useKey ? rkey : pass)}>Unlock</button>
          <button type="button" onclick={() => (useKey = !useKey)}>{useKey ? 'Use the passphrase' : 'Use the recovery key'}</button>
        </div>
        {#if working}<p class="small soft">Unlocking. Messages that arrived sealed are opened.</p>{/if}
      </form>
    {/if}
  {:else}
    <p><strong>🔓 Unlocked.</strong></p>
    <p class="small soft">{lock.idle_min ? `It locks again after ${idleName(lock.idle_min).toLowerCase()} without anyone using MeshFu's page, and whenever MeshFu restarts.` : 'It locks again only by hand, and whenever MeshFu restarts.'}</p>
    {#if lock.unlocked_at}<p class="small soft">{`Unlocked ${ago(lock.unlocked_at)}.`}</p>{/if}
    {#if admin}
      <div class="row" style="flex-wrap:wrap">
        <button class="primary" disabled={working} onclick={() => run(() => api('/api/lock/lock', 'POST'))}>Lock now</button>
        <label class="inline">Lock again after<select value={lock.idle_min} onchange={(e) => run(() => api('/api/lock', 'PUT', { idle_min: +(e.target as HTMLSelectElement).value }))}>
          {#each IDLE_CHOICES as [v, n] (v)}<option value={v}>{n}</option>{/each}</select></label>
      </div>
      <div class="row" style="flex-wrap:wrap; margin-top:0.5em">
        <button onclick={() => (open = open === 'pass' ? '' : 'pass')} aria-expanded={open === 'pass'}>Change the passphrase…</button>
        <button onclick={() => (open = open === 'key' ? '' : 'key')} aria-expanded={open === 'key'} disabled={!!shown}>New recovery key…</button>
        <button class="danger" onclick={() => (open = open === 'off' ? '' : 'off')} aria-expanded={open === 'off'}>Disable the lock…</button>
      </div>
      {#if open === 'pass'}
        <div class="form">
          {#if useKey}<label>Recovery key<input autocomplete="off" spellcheck="false" bind:value={cur} /></label>
          {:else}<label>Current passphrase<input type="password" autocomplete="current-password" bind:value={cur} /></label>{/if}
          <button class="link small" onclick={() => (useKey = !useKey)}>{useKey ? 'Use the current passphrase' : 'I have lost it: use the recovery key'}</button>
          <label>New passphrase<input type="password" autocomplete="new-password" bind:value={next} /></label>
          <label>The new passphrase again<input type="password" autocomplete="new-password" bind:value={next2} /></label>
          {#if next2 && next !== next2}<span class="small warn">The two passphrases are not the same.</span>{/if}
          <button class="primary" disabled={working || !cur || !long(next) || next !== next2} onclick={changePass}>Change it</button>
        </div>
      {:else if open === 'key'}
        <div class="form">
          <p class="small soft">A new recovery key is made, and the one kept before stops working.</p>
          <label>Passphrase<input type="password" autocomplete="current-password" bind:value={cur} /></label>
          <button class="primary" disabled={working || !cur} onclick={newKey}>Generate new recovery key</button>
        </div>
      {:else if open === 'off'}
        <div class="form">
          <p class="small soft">Contacts and history are written back as plain text, readable by anyone who can read this server's files.</p>
          {#if useKey}<label>Recovery key<input autocomplete="off" spellcheck="false" bind:value={cur} /></label>
          {:else}<label>Passphrase<input type="password" autocomplete="current-password" bind:value={cur} /></label>{/if}
          <button class="link small" onclick={() => (useKey = !useKey)}>{useKey ? 'Use the passphrase' : 'Use the recovery key'}</button>
          <button class="danger" disabled={working || !cur} onclick={off}>Disable the lock</button>
        </div>
      {/if}
    {/if}
    {#if lock.algorithms}
      <details class="small soft"><summary>Encryption</summary>
        <ul>{#each Object.values(lock.algorithms) as a (a)}<li translate="no">{a}</li>{/each}</ul>
        <p>The keys that open it are held only in this server's memory while it is unlocked.</p>
      </details>
    {/if}
  {/if}
  {#if shown}
    <div class="recovery">
      <h4>Your recovery key</h4>
      <p class="key" translate="no">{shown}</p>
      <p class="small">This is shown once. Keep it apart from this server, on paper or in a password manager. With it, the lock can be opened if the passphrase is lost. Anyone who has it can unlock contacts and history.</p>
      <div class="row" style="flex-wrap:wrap">
        <button onclick={download}>Download as a file</button>
        <button onclick={print}>Print</button>
        <button class="primary" onclick={() => (shown = '')}>I've saved it</button>
      </div>
    </div>
  {/if}
</div>

<style>
  .form { display: flex; flex-direction: column; gap: 0.4em; max-width: 28em; margin-top: 0.5em; }
  .form label { display: flex; flex-direction: column; gap: 0.2em; }
  .form label.check { flex-direction: row; align-items: flex-start; gap: 0.5em; }
  .form label.check input { width: auto; margin-top: 0.2em; }
  label.inline { display: inline-flex; align-items: center; gap: 0.4em; }
  label.inline select { width: auto; }
  .warn { color: var(--bad, #b42318); }
  .recovery { border: 2px solid var(--accent); border-radius: 8px; padding: 0.6em 0.8em; margin-top: 0.8em; }
  .recovery h4 { margin: 0 0 0.3em; }
  .key { font-family: monospace; font-size: 1.05em; word-break: break-all; user-select: all; margin: 0.3em 0; }
  button.link { background: none; border: 0; padding: 0; color: var(--accent); text-align: left; align-self: flex-start; }
  details ul { margin: 0.3em 0; padding-left: 1.2em; }
</style>
