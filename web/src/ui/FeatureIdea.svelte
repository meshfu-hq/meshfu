<script lang="ts">
  // Suggest a feature: a short form handed to GitHub's "Suggest a feature" issue form, filled in. MeshFu sends
  // nothing itself; the browser opens GitHub, where the person reviews it and submits with their own account.
  import { app } from '../lib/state.svelte'

  const NEW_ISSUE = 'https://github.com/meshfu-hq/meshfu/issues/new'
  const PARTS = ['MeshFu', 'A MeshFu plugin', 'Handheld radios (CHIRP)', 'MeshFu Pocket', 'MeshFu RadioHead', 'The website', 'Something else']
  let part = $state('MeshFu'), title = $state(''), problem = $state(''), idea = $state('')
  const version = $derived(`MeshFu ${app.config?.version || '?'} (page ${app.config?.build || '?'})`)
  const url = $derived(NEW_ISSUE + '?' + new URLSearchParams({
    template: 'feature_request.yml', title: 'Idea: ' + title.trim(), project: part,
    problem: problem.trim().slice(0, 2500), idea: idea.trim().slice(0, 2500), version,
  }).toString())
  const close = () => (app.showIdea = false)
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape') close() }} />
<div class="veil" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) close() }}>
  <div class="card box" role="dialog" aria-modal="true" aria-label="Suggest a feature">
    <div class="row"><h3 class="grow">Suggest a feature</h3><button class="plain" onclick={close} aria-label="Close">✕</button></div>
    <p class="small soft">Ideas are collected on GitHub, where anyone can read them, add to them and follow them. This opens GitHub's form with what you write here filled in; you check it there and submit it with your own GitHub account.</p>
    <div class="form">
      <label for="ip">Which part is it about?</label>
      <select id="ip" bind:value={part}>{#each PARTS as p}<option value={p}>{p}</option>{/each}</select>
      <label for="it">A short title</label>
      <input id="it" bind:value={title} maxlength="120" placeholder="Show the battery of every node on the map" />
      <label for="ib">What would you like to do that you can't today?</label>
      <textarea id="ib" bind:value={problem} rows="4" maxlength="2500"></textarea>
      <label for="ii">Your idea (optional)</label>
      <textarea id="ii" bind:value={idea} rows="3" maxlength="2500"></textarea>
    </div>
    <p class="small soft">Sent along: {version}. Nothing else.</p>
    <div class="row">
      {#if title.trim().length >= 4 && problem.trim().length >= 10}
        <a class="button primary" href={url} target="_blank" rel="noopener noreferrer" onclick={() => setTimeout(close, 300)}>Open on GitHub</a>
      {:else}<button class="primary" disabled>Open on GitHub</button>{/if}
      <button onclick={close}>Cancel</button>
    </div>
    <p class="small soft">Needs the internet and a GitHub account. For a fault, use 🐞 Report a bug instead.</p>
  </div>
</div>

<style>
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); display: grid; place-items: center; z-index: 70; padding: 0.6em; }
  .box { width: min(34em, 100%); max-height: 92vh; overflow-y: auto; }
  .form { display: flex; flex-direction: column; gap: 0.25em; } .form label { margin-top: 0.4em; }
  a.button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
</style>
