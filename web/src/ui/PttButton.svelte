<script lang="ts">
  // Hold to talk on a Meshtastic channel, heard by stock Meshtastic radios with the Audio module (lib/mtvoice.svelte.ts).
  // Held with the mouse, a finger, or the space bar while it has focus. Greyed, with the reason, where Meshtastic would
  // not carry voice (the EU 868 band, or a channel slower than 2 kbit/s).
  import { onMount } from 'svelte'
  import { ptt, press, release, pttCheck } from '../lib/mtvoice.svelte'
  let { radio, channel = 0 }: { radio: string; channel?: number } = $props()
  let check = $state<{ ok: boolean; why: string } | null>(null)
  onMount(async () => { check = await pttCheck(radio) })
  const mine = $derived(ptt.held && ptt.radio === radio && ptt.channel === channel)
  const down = (e: Event) => { e.preventDefault(); if (check?.ok) press(radio, channel) }
  const up = () => { if (mine || (ptt.pressing && ptt.radio === radio && ptt.channel === channel)) release() }
</script>

<button type="button" class="ptt" class:on={mine} disabled={!check?.ok || ((ptt.held || ptt.pressing) && ptt.radio + '|' + ptt.channel !== radio + '|' + channel)}
  title={check && !check.ok ? check.why : 'Hold to talk: everyone on this channel hears it, stock Meshtastic radios with the Audio module too'}
  aria-label="Hold to talk" aria-pressed={mine}
  onpointerdown={down} onpointerup={up} onpointerleave={up} onpointercancel={up}
  onkeydown={(e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) down(e) }} onkeyup={(e) => { if (e.key === ' ' || e.key === 'Enter') up() }}>
  🎙{#if mine} {ptt.seconds.toFixed(0)} s{/if}</button>
{#if ptt.error && ptt.radio === radio}<span class="small bad">{ptt.error}</span>{/if}

<style>
  .ptt { touch-action: none; user-select: none; } .ptt.on { background: var(--bad); border-color: var(--bad); color: #fff; }
</style>
