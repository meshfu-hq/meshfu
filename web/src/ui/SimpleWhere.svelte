<script lang="ts">
  // Where is everyone, for the simple view: a plain map of friends and family, and the same people as a list with how
  // far and in which direction, how old each position is, and whether they said they are OK. Tap one to find them.
  import { onMount } from 'svelte'
  import { startWatch } from '../lib/car.svelte'
  import { friends, loadBoard, away, towards, age, stateWords, type Target } from '../lib/friends.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { dist } from '../lib/prefs.svelte'
  import SortPick from './SortPick.svelte'
  import SimpleMap from './SimpleMap.svelte'

  let { onfind }: { onfind: (t: Target) => void } = $props()
  onMount(() => { startWatch(); loadBoard(); const tick = setInterval(loadBoard, 60000); return () => clearInterval(tick) })
  const COMPASS = ['north', 'northeast', 'east', 'southeast', 'south', 'southwest', 'west', 'northwest']
  const list = $derived(friends())
  const sort = sorter<Target>('where', {
    name: { label: 'Name', get: (x) => x.name },
    far: { label: 'Distance', get: (x) => away(x), kind: 'number' },
    t: { label: 'Position', get: (x) => x.t, kind: 'time' },
  }, 'far')
  const rows = $derived(sort.sort(list))
</script>

<SimpleMap people={list} onpick={onfind} />
{#if !list.length}
  <p class="soft">Nobody to show yet. People appear here when their radio sends a position, or when they press "I'm OK".</p>
{:else}
  <div class="row"><span class="grow"></span>{#if list.length > 1}<SortPick s={sort} />{/if}</div>
  <ul class="people">
    {#each rows as p (p.key)}
      {@const d = away(p)}{@const b = towards(p)}
      <li><button onclick={() => onfind(p)}>
        <span class="row"><strong class="grow">{p.name}</strong>{#if p.state}<span class="state {p.state}">{stateWords(p.state)}</span>{/if}</span>
        <span class="soft"><span>{d != null ? t('{distance} to the {side}', { distance: dist(d), side: t(COMPASS[Math.round((b || 0) / 45) % 8]) }) : t('Distance not known yet')}</span>{#if p.t} · <span>{t('There {when}', { when: age(p.t) })}</span>{/if}</span>
      </button></li>
    {/each}
  </ul>
{/if}

<style>
  .people { list-style: none; margin: 0.4em 0 0; padding: 0; display: flex; flex-direction: column; gap: 0.45em; }
  .people button { width: 100%; min-height: 56px; display: flex; flex-direction: column; align-items: stretch; gap: 0.15em; text-align: left; padding: 0.55em 0.8em; font-size: 1.05em; }
  .state { font-size: 0.8em; padding: 0.1em 0.5em; border-radius: 999px; background: #2e7d32; color: #fff; }
  .state.help { background: #c62828; } .state.pickup { background: #b45309; }
</style>
