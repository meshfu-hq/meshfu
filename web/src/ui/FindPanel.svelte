<script lang="ts">
  // Find each other: pick a person or a place, then an arrow and the distance to it, from this phone's own position and
  // compass. No internet needed once the page is open. The phone vibrates as you get close (200, 100, 50 and 25 m).
  // Used in the simple view, the kids' screen's family and the map's Friends panel (lib/friends.svelte.ts).
  import { onDestroy, untrack } from 'svelte'
  import { car, startWatch, startCompass, stopCompass } from '../lib/car.svelte'
  import { targets, loadBoard, away, towards, age, stateWords, type Target } from '../lib/friends.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { dist } from '../lib/prefs.svelte'
  import SortPick from './SortPick.svelte'
  import FindArrow from './FindArrow.svelte'

  let { pick = '', big = false, onclose = null, onpicked = null }: { pick?: string; big?: boolean; onclose?: null | (() => void); onpicked?: null | ((t: Target | null) => void) } = $props()
  let chosen = $state(untrack(() => pick))
  $effect(() => { chosen = pick })

  $effect(() => { untrack(() => { startWatch(); startCompass(); loadBoard() }) })
  onDestroy(() => stopCompass())
  const every = setInterval(loadBoard, 60000)                 // Safety's board: who said where they are
  onDestroy(() => clearInterval(every))

  const KINDS: Record<string, string> = { friend: 'Person', home: 'Home', car: 'Car', place: 'Place', meet: 'Meeting point' }
  const kind = (x: Target) => t(KINDS[x.kind])
  const sort = sorter<Target>('find', {
    name: { label: 'Name', get: (x) => x.name },
    far: { label: 'Distance', get: (x) => away(x), kind: 'number' },
    kind: { label: 'What', get: (x) => kind(x) },
    t: { label: 'Position shared', get: (x) => x.t, kind: 'time' },
  }, 'far')
  const all = $derived(targets())
  const list = $derived(sort.sort(all))
  const target = $derived(all.find((x) => x.key === chosen) || null)
  const metres = $derived(target ? away(target) : null)
  const toward = $derived(target ? towards(target) : null)

  // vibrate once at each step closer; a step is armed again when you move well away from it
  const STEPS = [200, 100, 50, 25]
  let passed = new Set<number>(), lastKey = ''
  $effect(() => {
    const d = metres, key = target?.key || ''
    if (key !== lastKey) { lastKey = key; passed = new Set(STEPS.filter((s) => d != null && d < s)) }
    if (d == null) return
    for (const s of STEPS) {
      if (d < s && !passed.has(s)) { passed.add(s); try { navigator.vibrate?.(s <= 25 ? [250, 100, 250, 100, 250] : s <= 50 ? [200, 100, 200] : [150]) } catch {} }
      if (d > s * 1.6) passed.delete(s)
    }
  })
  function choose(x: Target | null) { chosen = x?.key || ''; onpicked?.(x) }
</script>

<div class="findp" class:big>
  {#if onclose}<div class="row head"><span class="grow">Get directions</span><button class="mini" onclick={onclose} aria-label="Close">✕</button></div>{/if}
  {#if car.error}<p class="small">{car.error}</p>{/if}
  {#if target}
    <div class="who"><strong>{target.name}</strong>{#if target.state}<span class="state {target.state}">{stateWords(target.state)}</span>{/if}</div>
    {#if metres != null && toward != null}
      <FindArrow toward={toward} heading={car.heading} metres={metres} name={target.name} />
      {#if metres < 15}<p class="center soft">You are there.</p>{:else if target.kind === 'friend' && target.t}<p class="center soft">{t('Where they were {when}.', { when: age(target.t) })}</p>{/if}
    {:else}<p class="soft">Finding your position…</p>{/if}
    {#if car.compass === 'no'}<p class="small soft">This phone gives no compass reading here: the arrow points as on a map, north up.</p>{/if}
    {#if car.compass === 'ask'}<button class="big-btn" onclick={startCompass}>Use the compass</button>{/if}
    <button class="big-btn" onclick={() => choose(null)}>Find someone else</button>
  {:else}
    {#if !all.length}
      <p class="soft">Nobody to find yet. People appear here when their radio is heard with a position, when they say where they are with "I'm OK", or when a place is marked.</p>
    {:else}
      <p class="soft hint">{car.here ? 'Choose who or what to find.' : 'Finding your position…'}</p>
      {#if all.length > 1}<div class="sortrow"><SortPick s={sort} /></div>{/if}
      <ul class="pick">
        {#each list as x (x.key)}
          {@const d = away(x)}
          <li><button class="target" onclick={() => choose(x)}>
            <span class="nm">{x.name}</span>
            <span class="small soft"><span>{kind(x)}</span>{#if d != null} · <span>{dist(d)}</span>{/if}{#if x.kind === 'friend' && x.t} · <span>{t('Position {when}', { when: age(x.t) })}</span>{/if}</span>
            {#if x.state}<span class="state {x.state}">{stateWords(x.state)}</span>{/if}
          </button></li>
        {/each}
      </ul>
    {/if}
  {/if}
</div>

<style>
  .findp { display: flex; flex-direction: column; gap: 0.5em; }
  .head { font-weight: 600; }
  .hint { margin: 0; } .sortrow { display: flex; justify-content: flex-end; }
  .who { display: flex; flex-wrap: wrap; gap: 0.5em; align-items: center; justify-content: center; font-size: 1.2em; }
  .center { text-align: center; margin: 0; }
  .pick { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0.35em; }
  .target { width: 100%; min-height: 48px; display: flex; flex-direction: column; align-items: flex-start; gap: 0.1em; text-align: left; padding: 0.5em 0.8em; }
  .nm { font-weight: 600; }
  .big .target { font-size: 1.1em; }
  .big-btn { min-height: 48px; }
  .state { font-size: 0.8em; padding: 0.1em 0.5em; border-radius: 999px; background: var(--ok, #2e7d32); color: #fff; }
  .state.help { background: var(--bad, #c62828); } .state.pickup { background: #b45309; }
</style>
