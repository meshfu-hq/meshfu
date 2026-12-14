<script lang="ts">
  // Every variable in one table: its name as it is written, what it gives, and an example. The list is the server's
  // (lib/variables.svelte.ts). In its own order the table is in groups, each under a heading; it can be put in the
  // order of any column instead (the headings, or the Sort menu, which also puts the first order back). On a narrow
  // screen each variable is a small block.
  import { onMount } from 'svelte'
  import { t } from '../lib/i18n.svelte'
  import { variables, loadVariables, type Variable } from '../lib/variables.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'

  onMount(loadVariables)
  const s = sorter<Variable>('variables', {
    order: { label: 'Default order', get: () => 0, kind: 'order' },
    name: { label: 'Variable', get: (v) => v.name },
    about: { label: 'Description', get: (v) => t(v.about) },
    example: { label: 'Example', get: (v) => v.example },
  }, 'order')
  const rows = $derived(s.sort(variables.list))
  const grouped = $derived(s.natural())
</script>

{#if variables.state === 'failed'}<p class="bad">The list of variables could not be loaded. Reload the page.</p>
{:else if !variables.list.length}<p class="soft">Loading…</p>
{:else}
  <div class="pick noprint"><SortPick {s} /></div>
  <table class="vars">
    <thead><tr><SortTh {s} key="name" /><SortTh {s} key="about" /><SortTh {s} key="example" /></tr></thead>
    <tbody>
      {#each rows as v, i (v.name)}
        {#if grouped && (i === 0 || rows[i - 1].group !== v.group)}<tr class="group"><th colspan="3" scope="colgroup">{t(v.group_title)}</th></tr>{/if}
        <tr>
          <td class="name" translate="no"><code>{'{' + v.name + '}'}</code>{#each v.also as a}<span class="also small soft">{t('or')} <code>{'{' + a + '}'}</code></span>{/each}</td>
          <td>{t(v.about)}</td>
          <td class="ex" translate="no"><span class="exlabel small soft">{t('Example:')}</span> {v.example}</td>
        </tr>
      {/each}
    </tbody>
  </table>
{/if}

<style>
  .vars { width: 100%; border-collapse: collapse; margin: 0.4em 0; }
  .vars td, .vars :global(th) { text-align: left; padding: 0.35em 0.6em 0.35em 0; border-bottom: 1px solid var(--line); vertical-align: top; }
  .vars .group th { padding-top: 0.9em; border-bottom: 2px solid var(--line); font-weight: 600; }
  .name { white-space: nowrap; } .name code { font-weight: 600; } .also { display: block; }
  .ex { color: var(--soft); overflow-wrap: anywhere; }
  .exlabel { display: none; } .pick { margin: 0.4em 0; }
  @media (max-width: 620px) {
    .vars thead { display: none; }
    .vars, .vars tbody, .vars tr, .vars td, .vars .group th { display: block; }
    .vars td { border-bottom: 0; padding: 0.1em 0; }
    .vars tr { padding: 0.45em 0; border-bottom: 1px solid var(--line); }
    .vars tr.group { padding-bottom: 0.1em; border-bottom: 2px solid var(--line); }
    .vars .group th { border-bottom: 0; }
    .name { white-space: normal; } .also { display: inline; margin-left: 0.5em; }
    .exlabel { display: inline; }
  }
</style>
