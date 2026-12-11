<script lang="ts">
  // A table heading that sorts its table by this column; again, the other way (lib/sorting.svelte.ts).
  import type { Sorter } from '../lib/sorting.svelte'
  let { s, key, label = '', title = '' }: { s: Sorter<any>; key: string; label?: string; title?: string } = $props()
</script>

<th aria-sort={s.aria(key) || 'none'}><button type="button" class="sorth" onclick={() => s.by(key)} title={title || undefined}>{label || s.cols[key]?.label || key}</button></th>
