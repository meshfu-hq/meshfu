<script lang="ts">
  // Help, all of it in the page so it is there with no internet: the guides for beginners (lib/guides.ts, with a
  // picture each), the help book (lib/helpbook.ts: what to do when something does not work, by subject) and a topic
  // for each plugin on this server (its own description, and what most often trips people up). One search box looks
  // through all of it, in the language chosen. Any topic prints alone in a new window, as it is shown here.
  import { GUIDES } from '../lib/guides'
  import { HELP, PLUGIN_HELP, type HelpItem } from '../lib/helpbook'
  import GuidePicture from './GuidePicture.svelte'
  import VariableTable from './VariableTable.svelte'
  import { variables, loadVariables } from '../lib/variables.svelte'
  import { t } from '../lib/i18n.svelte'
  import { app, say } from '../lib/state.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  type Topic = { id: string; title: string; summary?: string; paras: HelpItem[]; picture?: string; about?: string; plugin?: any }
  type Section = { id: string; icon: string; title: string; summary: string; topics: Topic[] }

  // the sections, in the order shown: getting started, the help book, then the plugins this server has
  const sections = $derived.by<Section[]>(() => {
    const seen = new Set<string>()
    const plugins: Topic[] = (app.plugins || []).filter((p: any) => p.name && !seen.has(p.id) && seen.add(p.id))
      .map((p: any) => ({ id: 'plugin-' + p.id, title: p.name, about: p.about || '', paras: PLUGIN_HELP[p.id] || [], plugin: p }))
      .sort((a: Topic, b: Topic) => t(a.title).localeCompare(t(b.title)))
    return [
      { id: 'start', icon: '🌱', title: 'Getting started', summary: 'Short guides in plain words. Read them here or print them to keep with your radio.',
        topics: GUIDES.map((g) => ({ id: 'guide-' + g.id, title: g.title, summary: g.summary, paras: g.paras, picture: g.id })) },
      ...HELP,
      ...(plugins.length ? [{ id: 'plugins', icon: '🧩', title: 'Plugins', summary: 'What each plugin on this server does, and what most often goes wrong with it.', topics: plugins }] : []),
    ]
  })
  const everyTopic = $derived(sections.flatMap((s) => s.topics.map((tp) => ({ s, tp }))))

  let open = $state<string | null>(null)                 // the topic being read
  // another screen can ask for one page (app.helpTopic), such as the list of variables from where a message is written
  $effect(() => { if (app.helpTopic) { open = app.helpTopic; app.helpTopic = '' } })
  loadVariables()                                        // the list of variables is the server's; the search looks through it too
  let unfolded = $state<Record<string, boolean>>({})     // the sections whose topics are listed
  const found = $derived(everyTopic.find((x) => x.tp.id === open) || null)
  let shown = $state<HTMLElement>(), all = $state<HTMLElement>()

  const order = sorter<Topic>('help-guides', {
    order: { label: 'Default order', get: () => 0, kind: 'order' },
    title: { label: 'Title', get: (g) => t(g.title) },
  }, 'order')

  // ---- search: every word typed must be somewhere in the topic; accents and capitals do not matter
  let q = $state('')
  const plain = (s: string) => s.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
  const words = $derived([...new Set(plain(q).split(/[^\p{L}\p{N}]+/u).filter((w) => w.length > 1 || /\p{N}/u.test(w)))])
  const said = (p: HelpItem) => (typeof p === 'string' ? t(p) : 'code' in p ? p.code
    : variables.list.map((v) => [`{${v.name}}`, ...v.also.map((a) => `{${a}}`), t(v.about), v.example].join(' ')).join('\n'))
  const textsOf = (tp: Topic) => [t(tp.title), tp.summary ? t(tp.summary) : '', tp.about ? t(tp.about) : '', ...tp.paras.map(said)].filter(Boolean)
  type Hit = { s: Section; tp: Topic; score: number; line: string; n: number }
  const hits = $derived.by<Hit[]>(() => {
    if (!words.length) return []
    const out: Hit[] = []
    everyTopic.forEach(({ s, tp }, n) => {
      const texts = textsOf(tp), whole = plain(texts.join('\n'))
      if (!words.every((w) => whole.includes(w))) return
      const title = plain(texts[0])
      // a word in the title counts most, then how often the words occur
      const score = words.reduce((sum, w) => sum + (title.includes(w) ? 20 : 0) + Math.min(5, whole.split(w).length - 1), 0)
      const line = texts.slice(1).find((x) => words.some((w) => plain(x).includes(w))) || texts[1] || ''
      out.push({ s, tp, score, line, n })
    })
    return out
  })
  const hitOrder = sorter<Hit>('help-hits', {
    best: { label: 'Best match', get: (h) => -h.score * 1000 + h.n, kind: 'order' },
    title: { label: 'Title', get: (h) => t(h.tp.title) },
    section: { label: 'Section', get: (h) => t(h.s.title) },
  }, 'best')

  // a line cut into pieces, the found words apart, so they can be shown marked (found without accents or capitals,
  // shown as written)
  function pieces(text: string, around = 0): [string, boolean][] {
    let flat = ''
    const at: number[] = []                              // for each character of flat, where it came from in text
    for (let i = 0; i < text.length; i++) { const c = plain(text[i]); for (const ch of c) { flat += ch; at.push(i) } }
    const on = new Array(text.length).fill(false)
    for (const w of words) for (let i = flat.indexOf(w); i >= 0; i = flat.indexOf(w, i + w.length)) for (let k = i; k < i + w.length; k++) on[at[k]] = true
    let from = 0, to = text.length
    if (around && text.length > around) {                // a long line: the part around the first found word
      const first = Math.max(0, on.indexOf(true))
      from = Math.max(0, first - Math.floor(around / 3)); to = Math.min(text.length, from + around)
      while (from > 0 && /\S/.test(text[from - 1])) from--
      while (to < text.length && /\S/.test(text[to])) to++
    }
    const out: [string, boolean][] = []
    if (from > 0) out.push(['… ', false])
    let run = ''
    for (let i = from; i <= to; i++) {
      if (i === to || (run && on[i] !== on[i - 1])) { if (run) out.push([run, on[i - 1]]); run = '' }
      if (i < to) run += text[i]
    }
    if (to < text.length) out.push([' …', false])
    return out
  }

  function print(el: HTMLElement | undefined, title: string) {
    if (!el) return
    const w = window.open('', '_blank')
    if (!w) { say(t('The browser blocked the print window. Allow pop-ups for MeshFu and try again.')); return }
    const css = 'body{font-family:system-ui,sans-serif;color:#1c2530;max-width:40em;margin:1.5em auto;line-height:1.45;font-size:13pt}' +
      'h2{margin:0.2em 0}h2.title{break-before:page}h2.title:first-child{break-before:auto}svg{width:100%;max-width:420px;height:auto}.summary,.where{color:#5d6b7a}' +
      'pre{background:#eef1f4;padding:0.5em 0.7em;border-radius:6px;white-space:pre-wrap;word-break:break-word}.noprint{display:none}' +
      'table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:0.25em 0.6em 0.25em 0;border-bottom:1px solid #c9d1d9;vertical-align:top}th button{all:unset;font-weight:600}.group th{padding-top:0.8em}.exlabel{display:none}.also{display:block;color:#5d6b7a}'
    w.document.head.innerHTML = '<meta charset="utf-8"><style>' + css + '</style>'
    w.document.title = 'MeshFu: ' + title
    w.document.body.innerHTML = el.innerHTML
    w.document.querySelectorAll('.noprint').forEach((n) => n.remove())
    setTimeout(() => { w.focus(); w.print() }, 150)
  }
</script>

<div class="page">
  {#if found}
    {@const tp = found.tp}
    <div class="row wrap noprint"><button onclick={() => (open = null)}>← All help</button><span class="grow"></span><button onclick={() => print(shown, t(tp.title))}>Print this page</button></div>
    <article bind:this={shown} class="guide">
      <p class="where small"><span aria-hidden="true">{found.s.icon}</span> {t(found.s.title)}</p>
      <h2 class="title">{t(tp.title)}</h2>
      {#if tp.summary}<p class="summary">{t(tp.summary)}</p>{/if}
      {#if tp.picture}<GuidePicture id={tp.picture} />{/if}
      {#if tp.about}<p>{t(tp.about)}</p>{/if}
      {#if tp.plugin}
        {#if !tp.plugin.enabled}<p class="small soft"><span>This plugin is disabled.</span> <span>An administrator can enable it in the Plugin manager.</span></p>
        {:else if String(tp.plugin.id).startsWith('radio-')}<p class="small soft">It adds a kind of radio: look under Radios, Add radio.</p>
        {:else if tp.plugin.source === 'built' || tp.plugin.page}<p class="small soft">Its page is in the left bar, under its name.</p>{/if}
      {/if}
      {#each tp.paras as p}{#if typeof p === 'string'}<p>{t(p)}</p>{:else if 'code' in p}<pre><code translate="no">{p.code}</code></pre>{:else}<VariableTable />{/if}{/each}
    </article>
  {:else}
    <h2>Help</h2>
    <p class="small soft"><span>What to do when something does not work, by subject.</span> <span>All of it is kept in MeshFu, so it is here with no internet.</span></p>
    <div class="row find">
      <input type="search" bind:value={q} placeholder={t('Search the help')} aria-label={t('Search the help')} class="grow" />
      {#if q}<button onclick={() => (q = '')} aria-label={t('Clear the search')}>×</button>{/if}
    </div>

    {#if words.length}
      <div class="card" role="region" aria-label={t('Search results')}>
        <div class="row wrap" style="margin-bottom:0.4em">
          <h3 class="grow" style="margin:0" role="status">{hits.length === 1 ? t('1 page found') : t('{n} pages found', { n: hits.length })}</h3>
          {#if hits.length > 1}<SortPick s={hitOrder} />{/if}
        </div>
        {#each hitOrder.sort(hits) as h (h.tp.id)}
          <button class="item" onclick={() => (open = h.tp.id)}>
            <strong>{#each pieces(t(h.tp.title)) as [text, on]}{#if on}<mark>{text}</mark>{:else}{text}{/if}{/each}</strong>
            <span class="small soft"><span aria-hidden="true">{h.s.icon}</span> {t(h.s.title)}</span>
            {#if h.line}<span class="small">{#each pieces(h.line, 200) as [text, on]}{#if on}<mark>{text}</mark>{:else}{text}{/if}{/each}</span>{/if}
          </button>
        {:else}
          <p class="small soft"><span>Nothing in the help has all of those words.</span> <span>Try fewer words, or another word for the same thing.</span></p>
        {/each}
      </div>
    {:else}
      <div class="row wrap"><span class="grow small soft">{t('{n} pages in {m} sections', { n: everyTopic.length, m: sections.length })}</span><SortPick s={order} /></div>
      {#each sections as s (s.id)}
        <details class="card section" open={!!unfolded[s.id]} ontoggle={(e) => (unfolded[s.id] = e.currentTarget.open)}>
          <summary><span class="icon" aria-hidden="true">{s.icon}</span><span class="grow"><strong>{t(s.title)}</strong><span class="small soft">{t(s.summary)}</span></span><span class="small soft count">{s.topics.length}</span></summary>
          {#if unfolded[s.id]}
            {#if s.id === 'start'}<div class="row" style="margin-top:0.5em"><span class="grow"></span><button onclick={() => print(all, t('Guides'))}>Print all guides</button></div>{/if}
            {#each order.sort(s.topics) as tp (tp.id)}
              <button class="item" onclick={() => (open = tp.id)}>
                <strong>{#if tp.plugin}<span aria-hidden="true">{tp.plugin.icon || '🧩'}</span> {/if}{t(tp.title)}</strong>
                {#if tp.summary}<span class="small soft">{t(tp.summary)}</span>{:else if tp.about}<span class="small soft clip">{t(tp.about)}</span>{/if}
              </button>
            {/each}
          {/if}
        </details>
      {/each}
    {/if}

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
  /* the pane's own frame, as the other panes have it: room around the edges, and it scrolls */
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; }
  .item { display: flex; flex-direction: column; align-items: flex-start; gap: 0.15em; width: 100%; text-align: left; padding: 0.6em 0.7em; margin: 0.3em 0; white-space: normal; }
  .item span { overflow-wrap: anywhere; }
  .clip { display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .find input { min-width: 0; font-size: 1.05em; padding: 0.55em 0.7em; }
  .section > summary { display: flex; align-items: center; gap: 0.7em; cursor: pointer; list-style: none; }
  .section > summary::-webkit-details-marker { display: none; }
  .section > summary .grow { display: flex; flex-direction: column; gap: 0.1em; min-width: 0; }
  .section > summary .icon { font-size: 1.4em; }
  .section > summary .count { border: 1px solid var(--line); border-radius: 999px; padding: 0 0.55em; }
  .section > summary::after { content: '▸'; color: var(--soft); }
  .section[open] > summary::after { content: '▾'; }
  .guide { max-width: 42em; }
  .guide p { line-height: 1.5; }
  .guide pre { background: color-mix(in srgb, var(--ink) 8%, transparent); padding: 0.5em 0.7em; border-radius: 6px; white-space: pre-wrap; word-break: break-word; margin: 0.3em 0 0.8em; }
  .where { color: var(--soft); margin: 0; }
  .summary { color: var(--soft); margin-top: 0; }
  .wrap { flex-wrap: wrap; gap: 0.4em; }
  mark { background: color-mix(in srgb, var(--accent) 32%, transparent); color: inherit; border-radius: 3px; padding: 0 0.1em; }
</style>
