<script lang="ts">
  // Help in plain words: short guides with a picture each (lib/guides.ts), to read here or print on paper, and where
  // to find the "?" beside each setting. Printing opens the guide alone in a new window, as it is shown here, in the
  // language chosen.
  import { GUIDES, type Guide } from '../lib/guides'
  import GuidePicture from './GuidePicture.svelte'
  import { t } from '../lib/i18n.svelte'
  import { say } from '../lib/state.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let open = $state<string | null>(null)
  const s = sorter<Guide>('help-guides', {
    order: { label: 'Usual order', get: (g) => GUIDES.indexOf(g), kind: 'order' },
    title: { label: 'Title', get: (g) => t(g.title) },
  }, 'order')
  const guide = $derived(GUIDES.find((g) => g.id === open) || null)
  let shown = $state<HTMLElement>(), all = $state<HTMLElement>()

  function print(el: HTMLElement | undefined, title: string) {
    if (!el) return
    const w = window.open('', '_blank')
    if (!w) { say(t('The browser blocked the print window. Allow pop-ups for MeshFu and try again.')); return }
    const css = 'body{font-family:system-ui,sans-serif;color:#1c2530;max-width:40em;margin:1.5em auto;line-height:1.45;font-size:13pt}' +
      'h2{margin:0.2em 0}h2.title{break-before:page}h2.title:first-child{break-before:auto}svg{width:100%;max-width:420px;height:auto}.summary{color:#5d6b7a}.noprint{display:none}'
    w.document.head.innerHTML = '<meta charset="utf-8"><style>' + css + '</style>'
    w.document.title = 'MeshFu: ' + title
    w.document.body.innerHTML = el.innerHTML
    w.document.querySelectorAll('.noprint').forEach((n) => n.remove())
    setTimeout(() => { w.focus(); w.print() }, 150)
  }
</script>

<div class="page">
  {#if guide}
    <div class="row wrap noprint"><button onclick={() => (open = null)}>← All guides</button><span class="grow"></span><button onclick={() => print(shown, t(guide.title))}>Print this guide</button></div>
    <article bind:this={shown} class="guide">
      <h2 class="title">{t(guide.title)}</h2>
      <p class="summary">{t(guide.summary)}</p>
      <GuidePicture id={guide.id} />
      {#each guide.paras as p}<p>{t(p)}</p>{/each}
    </article>
  {:else}
    <h2>Help</h2>
    <p class="small soft">Short guides in plain words. Read them here or print them to keep with your radio.</p>
    <div class="card">
      <div class="row wrap" style="margin-bottom:0.4em"><h3 class="grow" style="margin:0">Guides</h3><SortPick s={s} /><button onclick={() => print(all, t('Guides'))}>Print all guides</button></div>
      {#each s.sort(GUIDES) as g (g.id)}
        <button class="item" onclick={() => (open = g.id)}><strong>{t(g.title)}</strong><span class="small soft">{t(g.summary)}</span></button>
      {/each}
    </div>
    <div class="card">
      <h3>Settings explained</h3>
      <p class="small">Look for a small ? beside a setting. Press it to read what the setting does; press it again to hide it.</p>
      <p class="small soft">The ? is on Settings, on each radio's Settings tab and on the Safety page, and more are added as MeshFu grows.</p>
    </div>
    <!-- every guide at once, for "Print all guides" -->
    <div bind:this={all} hidden>
      {#each GUIDES as g (g.id)}
        <h2 class="title">{t(g.title)}</h2><p class="summary">{t(g.summary)}</p><GuidePicture id={g.id} />{#each g.paras as p}<p>{t(p)}</p>{/each}
      {/each}
    </div>
  {/if}
</div>

<style>
  .item { display: flex; flex-direction: column; align-items: flex-start; gap: 0.15em; width: 100%; text-align: left; padding: 0.6em 0.7em; margin: 0.3em 0; white-space: normal; }
  .guide { max-width: 42em; }
  .guide p { line-height: 1.5; }
  .summary { color: var(--soft); margin-top: 0; }
  .wrap { flex-wrap: wrap; gap: 0.4em; }
</style>
