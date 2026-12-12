<script lang="ts">
  // An arrow towards a place, and how far it is. With the phone's compass the arrow turns as the phone turns;
  // without one it points as on a map with north up. (Used by Back to the car; ready for Find each other.)
  import { dist } from '../lib/prefs.svelte'
  import { t } from '../lib/i18n.svelte'
  let { toward, heading = null, metres, name = '' }: { toward: number; heading?: number | null; metres: number; name?: string } = $props()
  const turn = $derived(heading === null ? toward : (toward - heading + 360) % 360)
  // whole sentences, so each one translates (the translator rule)
  const TO = ['To the north', 'To the northeast', 'To the east', 'To the southeast', 'To the south', 'To the southwest', 'To the west', 'To the northwest']
  const TO_UP = ['To the north (north is up)', 'To the northeast (north is up)', 'To the east (north is up)', 'To the southeast (north is up)',
    'To the south (north is up)', 'To the southwest (north is up)', 'To the west (north is up)', 'To the northwest (north is up)']
  const side = $derived(Math.round(toward / 45) % 8)
</script>

<div class="find" role="img" aria-label={`${name ? name + ': ' : ''}${dist(metres)}, ${t(TO[side])}`}>
  <svg viewBox="-50 -50 100 100" width="120" height="120" aria-hidden="true">
    <circle r="46" class="ring" />
    {#if heading === null}<text y="-35" class="n">N</text>{/if}
    <g transform="rotate({turn})"><path d="M0,-30 L14,12 L0,3 L-14,12 Z" class="arrow" /></g>
  </svg>
  <div class="far">{dist(metres)}</div>
  <div class="small soft">{heading === null ? TO_UP[side] : TO[side]}</div>
</div>

<style>
  .find { display: flex; flex-direction: column; align-items: center; gap: 0.1em; }
  .ring { fill: var(--bg); stroke: var(--line); stroke-width: 2; }
  .arrow { fill: var(--accent); stroke: #fff; stroke-width: 2; stroke-linejoin: round; }
  .n { font-size: 11px; text-anchor: middle; fill: var(--soft-ink, #666); }
  .far { font-size: 1.6em; font-weight: 600; }
</style>
