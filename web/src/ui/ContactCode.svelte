<script lang="ts">
  // A contact from a code: a contact link pasted, or a QR code read with the camera or from a picture. Meshtastic's
  // phone apps show such a code for any node (Share contact). It carries the node's key, so the first private message
  // to it can go at once, with no radio traffic to fetch the key. What the code says is shown first; nothing is
  // added until Add is pressed.
  import { onDestroy, onMount } from 'svelte'
  import { api } from '../lib/api'
  import { attempt, say } from '../lib/state.svelte'
  import { t } from '../lib/i18n.svelte'
  import { cameraAvailable, readQr, readQrFile } from '../lib/qr'
  let { close, initial = '' }: { close: () => void; initial?: string } = $props()
  let text = $state(''), seen = $state<any>(null), error = $state(''), busy = $state(false), name = $state(''), pick = $state<Record<string, boolean>>({})
  let scanning = $state(false), video = $state<HTMLVideoElement | null>(null)
  let stream: MediaStream | null = null, timer: ReturnType<typeof setTimeout> | undefined
  const camera = cameraAvailable()
  const chosen = $derived(Object.keys(pick).filter((k) => pick[k]))
  const usable = $derived(seen ? seen.radios.filter((r: any) => !r.own) : [])

  async function read(code: string) {
    code = code.trim()
    error = ''
    seen = null
    if (!code) { error = "Paste a contact link, or scan a contact's QR code."; return }
    text = code
    busy = true
    try {
      const out = await api('/api/contact-code/read', 'POST', { text: code })
      name = out.person?.name || out.long_name || out.short_name || ''
      pick = Object.fromEntries(out.radios.filter((r: any) => !r.own).map((r: any) => [r.id, true]))
      seen = out
    } catch (e: any) { error = e?.message || String(e) }
    busy = false
  }
  onMount(() => { if (initial) read(initial) })

  async function scan() {
    error = ''
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false })
    } catch (e: any) {
      error = e?.name === 'NotAllowedError' ? 'The camera is not allowed for this page. Allow it in the browser, or choose a picture of the code.' : 'No camera could be opened. Choose a picture of the code.'
      return
    }
    seen = null
    scanning = true
  }
  $effect(() => {
    if (!scanning || !video || !stream) return
    video.srcObject = stream
    video.play().catch(() => {})
    look()
  })
  async function look() {
    if (!scanning || !video) return
    const found = video.readyState >= 2 ? await readQr(video).catch(() => null) : null
    if (!scanning) return
    if (found) { stopScan(); read(found); return }
    timer = setTimeout(look, 250)
  }
  function stopScan() {
    scanning = false
    clearTimeout(timer)
    stream?.getTracks().forEach((track) => track.stop())
    stream = null
  }
  onDestroy(stopScan)
  async function fromPicture(e: Event) {
    const input = e.currentTarget as HTMLInputElement, file = input.files?.[0]
    input.value = ''
    if (!file) return
    stopScan()
    error = ''
    seen = null
    const found = await readQrFile(file).catch(() => null)
    if (found) read(found)
    else error = 'No QR code was found in that picture. Try a closer, sharper picture, or paste the link.'
  }
  async function add() {
    busy = true
    const out: any = await attempt(() => api('/api/contact-code/add', 'POST', { text, radios: chosen, name }))
    busy = false
    if (!out) return
    say(out.radios.every((r: any) => r.in_radio)
      ? t('{name} is in Contacts, and the radio has its key. A private message to it can go at once.', { name: out.person.name })
      : t('{name} is in Contacts. A radio that is not connected gets the key once it is connected again.', { name: out.person.name }))
    close()
  }
</script>

<div class="card code">
  <div class="row"><h3 class="grow" style="margin:0">Add a contact from a code</h3><button onclick={close} aria-label="Close">×</button></div>
  <p class="small soft">A contact code is a link, usually shown as a QR code. The Meshtastic phone apps show one for any node, under Share contact. It carries the node's key, so your first private message to it can go at once.</p>
  <form class="row wrap" onsubmit={(e) => { e.preventDefault(); stopScan(); read(text) }}>
    <input class="grow link" bind:value={text} placeholder="https://meshtastic.org/v/#…" aria-label="Contact link" autocapitalize="off" autocomplete="off" spellcheck="false" />
    <button class="primary" disabled={busy}>Read the code</button>
  </form>
  <div class="row wrap ways">
    {#if camera}<button type="button" onclick={() => (scanning ? stopScan() : scan())}>{scanning ? 'Stop the camera' : 'Scan with the camera'}</button>{/if}
    <label class="button">Choose a picture of the code…<input type="file" accept="image/*" onchange={fromPicture} hidden /></label>
  </div>
  {#if !camera}<p class="small soft">The camera can be used when this page is opened over https. A picture of the code works everywhere.</p>{/if}
  {#if scanning}
    <!-- svelte-ignore a11y_media_has_caption -->
    <video bind:this={video} playsinline muted class="view"></video>
    <p class="small soft" role="status">Hold the QR code in front of the camera.</p>
  {/if}
  {#if error}<p class="small bad" role="alert">{error}</p>{/if}
  {#if seen}
    <div class="found">
      <div><strong translate="no">{seen.long_name || seen.short_name || seen.node_id}</strong> <span class="soft small" translate="no">{seen.node_id}</span> <span class="soft small">{seen.title}</span></div>
      <div class="small soft">Its key</div>
      <div class="small key" translate="no">{seen.public_key}</div>
      {#if seen.person}<p class="small">This node is already in Contacts.</p>{/if}
      {#if !seen.radios.length}<p class="small bad">No radio here can take this contact.</p>
      {:else if !usable.length}<p class="small bad">This is this radio's own code. It is for other people to read.</p>
      {:else}
        {#if usable.length > 1}<div class="small soft">Put the key into</div>{/if}
        {#each usable as r (r.id)}
          <div class="small radio">
            {#if usable.length > 1}<label class="tick"><input type="checkbox" bind:checked={pick[r.id]} /> <span translate="no">{r.label}</span></label>{/if}
            {#if r.has === 'same'}<span>This radio already has this key.</span>
            {:else if r.has === 'other'}<span class="bad">This radio has a different key for this node. Adding the code replaces it. Do that only if the code came from the person.</span>{/if}
            {#if !r.connected}<span>This radio is not connected. It gets the key once it is connected again.</span>{/if}
          </div>
        {/each}
        {#if !seen.person}
          <label for="code-name" class="small soft">Name in Contacts</label>
          <input id="code-name" bind:value={name} maxlength="60" />
        {/if}
        <div class="row" style="margin-top:0.6em"><span class="grow"></span><button onclick={close}>Cancel</button><button class="primary" onclick={add} disabled={busy || !chosen.length}>Add</button></div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .code { display: flex; flex-direction: column; gap: 0.5em; }
  .code p { margin: 0; }
  .wrap { flex-wrap: wrap; }
  .link { flex: 1 1 14em; min-width: min(14em, 100%); }
  .ways .button { cursor: pointer; }
  .view { width: 100%; max-width: 22em; max-height: 50vh; border-radius: 6px; background: #000; align-self: center; }
  .found { border-top: 1px solid var(--line); padding-top: 0.5em; display: flex; flex-direction: column; gap: 0.3em; }
  .key { overflow-wrap: anywhere; font-family: var(--mono, monospace); }
  .radio { display: flex; flex-wrap: wrap; gap: 0.2em 0.6em; align-items: baseline; }
  .tick { display: inline-flex; gap: 0.3em; align-items: center; margin: 0; }
  .bad { color: var(--bad, #b3261e); }
</style>
