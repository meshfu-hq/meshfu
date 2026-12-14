<script lang="ts">
  // Settings, View manager: the saved views of Grid view (lib/views.svelte.ts), on this device. Each view is a grid of
  // up to 6 by 6 tiles; any item of the left bar can be put in a tile. Each tile keeps its own state in the view (the
  // map's position and zoom, the text zoom, the scroll position), given back when the view is shown again.
  import { views, MAX, addView, removeView, renameView, moveView, resizeView, setCell, useView, covered, place, setSpan, spanOf } from '../lib/views.svelte'
  import { app } from '../lib/state.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  let { items }: { items: [string, string, string][] } = $props()
  const SIZES = Array.from({ length: MAX }, (_, i) => i + 1)
  let name = $state(''), cols = $state(2), rows = $state(2), open = $state('')
  const sort = sorter<any>('saved-views', {
    order: { label: 'Order', get: (v) => views.list.indexOf(v), kind: 'order' },
    name: { label: 'Name', get: (v) => v.name },
    size: { label: 'Tiles', get: (v) => v.cols * v.rows, kind: 'number' },
    used: { label: 'Panes in it', get: (v) => v.cells.filter(Boolean).length, kind: 'number' },
  }, 'order')
  const titleOf = (id: string) => { const x = items.find((i) => i[0] === id); return x ? x[2] + ' ' + x[1] : id }
  function add() {
    const v = addView(name || t('View {n}', { n: views.list.length + 1 }), cols, rows)
    name = ''; open = v.id
  }
  function show(id: string) { const first = views.list.find((v) => v.id === id)?.cells.find(Boolean); if (first) app.tab = first; useView(id) }
</script>

<div class="page">
  <h2>{t('View manager')}</h2>
  <p class="small soft">A view is a grid of panes, shown with Grid view (at the bottom of the left bar). Its button is at the
    right of the radio bar. Any item of the left bar can be put in a tile, and each tile keeps its own state in the view:
    the map's position and zoom, its text size and how far it was scrolled. Views are kept on this device.</p>

  <div class="card">
    <h3 style="margin:0 0 0.4em">{t('New view')}</h3>
    <div class="row wrap">
      <label class="grow">Name <input bind:value={name} maxlength="30" placeholder={t('View {n}', { n: views.list.length + 1 })} /></label>
      <label>Columns <select bind:value={cols}>{#each SIZES as n}<option value={n}>{n}</option>{/each}</select></label>
      <label>Rows <select bind:value={rows}>{#each SIZES as n}<option value={n}>{n}</option>{/each}</select></label>
      <button class="primary" onclick={add}>{t('Add view')}</button>
    </div>
  </div>

  <div class="card">
    <h3 style="margin:0 0 0.4em">{t('Saved views')}</h3>
    {#if views.list.length}
      <div class="scroll"><table>
        <thead><tr><SortTh s={sort} key="order" /><SortTh s={sort} key="name" /><SortTh s={sort} key="size" /><SortTh s={sort} key="used" /><th></th></tr></thead>
        <tbody>
          {#each sort.sort(views.list) as v, i (v.id)}
            <tr class:open={open === v.id}>
              <td class="nowrap">{#if sort.natural()}<button class="mini" onclick={() => moveView(v.id, -1)} disabled={i === 0} aria-label="Move up">↑</button><button class="mini" onclick={() => moveView(v.id, 1)} disabled={i === views.list.length - 1} aria-label="Move down">↓</button>{:else}{views.list.indexOf(v) + 1}{/if}</td>
              <td>{v.name}</td>
              <td class="nowrap">{v.cols} × {v.rows}</td>
              <td>{v.cells.filter(Boolean).length}</td>
              <td class="acts"><button class="mini" onclick={() => (open = open === v.id ? '' : v.id)} aria-expanded={open === v.id}>{open === v.id ? 'Close' : 'Edit'}</button><button class="mini" onclick={() => show(v.id)}>Show</button>
                <button class="mini" onclick={() => { if (confirm(t('Remove the view "{name}"?', { name: v.name }))) removeView(v.id) }}>Remove</button></td>
            </tr>
            {#if open === v.id}
              <tr><td colspan="5">
                <div class="edit">
                  <div class="row wrap">
                    <label class="grow">Name <input value={v.name} maxlength="30" onchange={(e) => renameView(v.id, e.currentTarget.value)} /></label>
                    <label>Columns <select value={v.cols} onchange={(e) => resizeView(v.id, +e.currentTarget.value, v.rows)}>{#each SIZES as n}<option value={n}>{n}</option>{/each}</select></label>
                    <label>Rows <select value={v.rows} onchange={(e) => resizeView(v.id, v.cols, +e.currentTarget.value)}>{#each SIZES as n}<option value={n}>{n}</option>{/each}</select></label>
                  </div>
                  <p class="small soft">Choose the pane of each tile, and how many columns and rows of the grid it covers (for example the map over the left half, with two panes on the right). A pane can be in a view once; choosing it for another tile moves it there. Tiles can also be arranged on the screen: drag a tile's head onto another to swap them, and use ⤢ in its head to change how much it covers.</p>
                  <div class="mini-grid" style="--cols:{v.cols};--rows:{v.rows}">
                    {#each v.cells as c, k (k)}
                      {#if !covered(v).has(k)}
                        <div class="cell" style={place(v, k)}>
                          <select value={c || ''} onchange={(e) => setCell(v.id, k, e.currentTarget.value || null)} aria-label={t('Tile {n}', { n: k + 1 })} title={c ? titleOf(c) : ''}>
                            <option value="">— {t('empty')} —</option>
                            {#each items as [id, title, icon] (id)}<option value={id}>{icon} {title}</option>{/each}
                          </select>
                          <div class="span small">
                            <select value={spanOf(v, k)[0]} onchange={(e) => setSpan(v.id, k, +e.currentTarget.value, spanOf(v, k)[1])} aria-label={t('Columns tile {n} covers', { n: k + 1 })}>{#each Array.from({ length: v.cols - (k % v.cols) }, (_, j) => j + 1) as n}<option value={n}>{n}</option>{/each}</select>
                            ×
                            <select value={spanOf(v, k)[1]} onchange={(e) => setSpan(v.id, k, spanOf(v, k)[0], +e.currentTarget.value)} aria-label={t('Rows tile {n} covers', { n: k + 1 })}>{#each Array.from({ length: v.rows - Math.floor(k / v.cols) }, (_, j) => j + 1) as n}<option value={n}>{n}</option>{/each}</select>
                          </div>
                        </div>
                      {/if}
                    {/each}
                  </div>
                </div>
              </td></tr>
            {/if}
          {/each}
        </tbody>
      </table></div>
    {:else}<p class="soft">No views yet.</p>{/if}
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 60em; min-width: 0; }
  .page h2, .page h3 { margin: 0; }
  .row label { display: flex; flex-direction: column; gap: 0.2em; } .wrap { flex-wrap: wrap; gap: 0.5em; align-items: flex-end; } .grow { flex: 1; min-width: 8em; }
  .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } td { padding: 0.3em 0.4em; border-bottom: 1px solid var(--line, #8883); vertical-align: middle; }
  .nowrap { white-space: nowrap; } .acts { display: flex; flex-wrap: wrap; gap: 0.25em; } .mini { margin: 0; }
  .edit { padding: 0.5em; background: var(--panel); border-radius: 8px; }
  .mini-grid { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); grid-template-rows: repeat(var(--rows), auto); gap: 0.3em; }
  .mini-grid .cell { display: flex; flex-direction: column; gap: 0.2em; padding: 0.3em; border: 1px dashed var(--line, #8886); border-radius: 6px; min-width: 0; justify-content: center; }
  .mini-grid select { width: 100%; min-width: 0; font-size: 0.85em; }
  .mini-grid .span { display: flex; gap: 0.2em; align-items: center; justify-content: center; } .mini-grid .span select { width: auto; }
  tr.open td { border-bottom: 0; }
</style>
