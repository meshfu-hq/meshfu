<script lang="ts">
  // A voice note received over Reticulum, played here: Codec2 notes are turned into sound on the server
  // (/api/radios/<id>/voice-note), Opus notes come as the Ogg file they arrived in. Fetched only when asked for.
  import { onDestroy } from 'svelte'
  let { radio, file = '', packet = '', index = 0 }: { radio: string; file?: string; packet?: string; index?: number } = $props()
  let src = $state(''), busy = $state(false), why = $state(''), guessed = $state(false)
  async function load() {
    busy = true; why = ''
    const q = file ? 'file=' + encodeURIComponent(file) : 'packet=' + encodeURIComponent(packet) + '&i=' + index
    try {
      const r = await fetch(`/api/radios/${encodeURIComponent(radio)}/voice-note?${q}`)
      if (!r.ok) { why = ((await r.json().catch(() => null)) as any)?.detail || 'This voice note could not be played.'; return }
      guessed = r.headers.get('X-Voice-Note-Guessed') === '1'
      src = URL.createObjectURL(await r.blob())
    } catch { why = 'This voice note could not be played.' } finally { busy = false }
  }
  onDestroy(() => { if (src) URL.revokeObjectURL(src) })
</script>

{#if src}
  <span class="vn">
    <audio controls autoplay {src}></audio>
    {#if guessed}<span class="small soft">Played as Codec2 at 2400 bit/s, the setting Sideband uses. This note was kept without its setting.</span>{/if}
  </span>
{:else}
  <button class="small vnplay" onclick={load} disabled={busy} title="Play this voice note">{busy ? 'Loading…' : '▶ Play'}</button>
  {#if why}<span class="small soft">{why}</span>{/if}
{/if}

<style>
  .vn { display: flex; flex-direction: column; gap: 0.2em; max-width: 100%; }
  audio { max-width: 100%; height: 2.2em; }
  .vnplay { margin: 0.2em 0.4em 0 0; }
</style>
