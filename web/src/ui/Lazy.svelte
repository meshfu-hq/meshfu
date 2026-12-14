<script lang="ts">
  // A part of the page that is fetched when first shown (lib/parts.ts). Until it is here nothing is drawn in its place;
  // when it cannot be fetched (the server was updated or restarted under an open page, or the connection dropped),
  // that is said, with the way out.
  import { fetched, fetchPart } from '../lib/parts'
  type Loader = () => Promise<{ default: any }>
  let { load, ...rest }: { load: Loader; [key: string]: any } = $props()
  let got = $state(0), failed = $state(false)
  const Part = $derived.by(() => { void got; return fetched.get(load) ?? null })
  $effect(() => {
    const mine = load
    if (fetched.has(mine)) return
    let live = true
    failed = false
    fetchPart(mine).then(() => { if (live) got++ }, () => { if (live) failed = true })
    return () => { live = false }
  })
</script>

{#if Part}<Part {...rest} />
{:else if failed}
  <div class="card missing" role="alert">
    <p>This part of the page could not be loaded.</p>
    <p class="small soft">MeshFu may have been updated or restarted since this page was opened, or the connection dropped.</p>
    <p><button class="primary" onclick={() => location.reload()}>Reload the page</button></p>
  </div>
{/if}

<style>
  .missing { margin: 1em; max-width: 34em; }
</style>
