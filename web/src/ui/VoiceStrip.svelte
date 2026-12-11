<script lang="ts">
  // Push-to-talk voice heard on Meshtastic radios: who is talking or just talked, on which channel, with Play; and
  // whether this browser plays voice as it arrives (off unless chosen). Shown while there is something to show.
  import { ptt, play, setAutoplay } from '../lib/mtvoice.svelte'
  import { nodeName, radioLabel, app } from '../lib/state.svelte'
  let open = $state(true)
  const recent = $derived(ptt.heard.slice(0, open ? 5 : 1))
  const chan = (radio: string, i: number) => { const c = app.radios.find((r) => r.id === radio)?.channels?.find((x: any) => x.index === i); return c?.name || c?.title || String(i) }
  const secs = (ms: number) => (ms / 1000).toFixed(1).replace(/\.0$/, '') + ' s'
</script>

{#if ptt.heard.length || ptt.held}
  <div class="vstrip small" role="region" aria-label="Voice">
    {#if ptt.held}<span class="live">🎙 <span>Sending voice…</span> {secs(ptt.seconds * 1000)}<span class="meter" style="--l:{Math.min(1, ptt.level * 3)}"></span></span>{/if}
    {#each recent as h (h.key)}
      <span class="heard" class:playing={h.playing}>
        <span aria-hidden="true">{h.playing ? '🔊' : '🎙'}</span>
        <strong translate="no">{nodeName(h.radio, h.from)}</strong>
        <span class="soft" translate="no">{radioLabel(h.radio)} · {chan(h.radio, h.channel)}</span>
        {#if h.error}<span class="bad">{h.error}</span>{:else}<span>{secs(h.ms)}</span><button class="mini" onclick={() => play(h)} disabled={!h.pcm.length}>Play</button>{/if}
      </span>
    {/each}
    <span class="grow"></span>
    <label class="auto"><input type="checkbox" checked={ptt.autoplay} onchange={(e) => setAutoplay(e.currentTarget.checked)} /> <span>Play voice as it arrives</span></label>
    {#if ptt.heard.length > 1}<button class="mini" onclick={() => (open = !open)}>{open ? 'Fewer' : 'More'}</button>{/if}
    <button class="mini" onclick={() => (ptt.heard = [])} title="Clear the list" aria-label="Clear the list">×</button>
  </div>
{/if}

<style>
  .vstrip { display: flex; gap: 0.4em 0.9em; align-items: center; flex-wrap: wrap; padding: 0.3em 0.7em; border-bottom: 1px solid var(--line); background: var(--panel); }
  .heard, .live { display: inline-flex; gap: 0.35em; align-items: center; } .heard.playing strong { color: var(--accent); }
  .live { color: var(--bad); font-weight: 600; } .meter { display: inline-block; width: 3em; height: 0.5em; border-radius: 3px; background: linear-gradient(90deg, var(--ok) calc(var(--l) * 100%), var(--line) 0); }
  .auto { display: inline-flex; gap: 0.3em; align-items: center; margin: 0; color: var(--ink); } .auto input { width: auto; margin: 0; }
  .mini { padding: 0.1em 0.5em; }
</style>
