<script lang="ts">
  // "Sort" with every column of a list, both ways: for lists shown as cards or rows without headings (lib/sorting.svelte.ts).
  import type { Sorter } from '../lib/sorting.svelte'
  let { s, label = 'Sort' }: { s: Sorter<any>; label?: string } = $props()
</script>

<label class="sortpick small">{label} <select value={s.key + ':' + s.dir} onchange={(e) => { const [k, d] = e.currentTarget.value.split(':'); s.set(k, d as 'asc' | 'desc') }}>
  {#each s.options() as [v, text] (v)}<option value={v}>{text}</option>{/each}</select></label>
