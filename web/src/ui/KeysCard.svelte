<script lang="ts">
  // Keys for private messages, on a radio that needs the other node's public key to send one (newer Meshtastic
  // firmware). MeshFu fetches a node's key when its conversation is opened. Here are the other ways to have a key
  // before the first message: this radio's own contact code for someone else to read (theirs is read under Contacts),
  // fetching keys ahead of time, and keys that came over MQTT. Both settings are off to begin with.
  import { api } from '../lib/api'
  import { app, attempt, say } from '../lib/state.svelte'
  let { radio }: { radio: string } = $props()
  let mode = $state('off'), mqtt = $state(false), sources = $state(0), applies = $state(false), hasCode = $state(false), busy = $state(false)
  let code = $state<any>(null)
  const admin = $derived(app.me?.role === 'admin')
  $effect(() => {
    const rid = radio
    code = null
    api(`/api/radios/${rid}/keys`).then((k: any) => { if (rid === radio) { mode = k.mode; mqtt = !!k.mqtt; sources = k.mqtt_sources || 0; applies = k.applies; hasCode = !!k.code } }).catch(() => { applies = false; hasCode = false })
  })
  async function save() {
    busy = true
    const out: any = await attempt(() => api(`/api/radios/${radio}/keys`, 'PUT', { mode }))
    busy = false
    if (out) say(out.mode === 'off' ? 'Keys are fetched when a conversation is opened.' : 'Keys are also fetched ahead of time.')
  }
  async function saveMqtt() {
    busy = true
    const out: any = await attempt(() => api(`/api/radios/${radio}/keys`, 'PUT', { mqtt }))
    busy = false
    if (out) say(out.mqtt ? 'Keys that came over MQTT are used on this radio.' : 'Keys that came over MQTT are not used on this radio.')
    else mqtt = !mqtt
  }
  async function showCode() {
    if (code) { code = null; return }
    busy = true
    code = (await attempt(() => api(`/api/radios/${radio}/contact-code`))) || null
    busy = false
  }
  async function copy() {
    try { await navigator.clipboard.writeText(code.link); say('Copied.') } catch { say('Copying is not allowed here. Select the link and copy it.') }
  }
</script>

{#if applies || hasCode}
  <div class="card">
    <h3 style="margin-top:0">Keys for private messages</h3>
    {#if applies}
      <p class="small soft">This radio sends a private message only with the other node's public key. A node's key arrives with its details, which nodes send every few hours.</p>
      <p class="small soft">MeshFu asks a node for its key as soon as you open a conversation with it, and gives the radio any key MeshFu already holds. A node answers such a request only now and then, so the ways below are surer.</p>
    {/if}
    {#if hasCode}
      <h4>This radio's contact code</h4>
      <p class="small soft">Someone who scans this code with the Meshtastic app, or reads it in MeshFu under Contacts, has this radio's key at once. Their radio needs it to read your first message. To add their code, open Contacts and press “Add from a code”.</p>
      <div class="row" style="flex-wrap:wrap"><button onclick={showCode} disabled={busy}>{code ? 'Hide the code' : "Show this radio's contact code"}</button></div>
      {#if code}
        <div class="qr" role="img" aria-label="This radio's contact code as a QR code">{@html code.qr || ''}</div>
        <div class="small link" translate="no">{code.link}</div>
        <div class="row" style="flex-wrap:wrap"><button onclick={copy}>Copy the link</button></div>
        <p class="small soft">The code holds this radio's name and public key, nothing secret. Anyone who has it can send this radio a private message.</p>
      {/if}
    {/if}
    {#if applies}
      <h4>Fetch keys ahead of time</h4>
      <p class="small soft">Quietly: one node at most every 5 minutes, each node once a day.</p>
      <div class="row" style="flex-wrap:wrap">
        <select id="keys-ahead" aria-label="Fetch keys ahead of time" bind:value={mode} disabled={!admin || busy} style="width:auto">
          <option value="off">No, only when a conversation is opened</option>
          <option value="contacts">For the radios of people in Contacts</option>
          <option value="direct">For every node heard directly</option>
        </select>
        {#if admin}<button onclick={save} disabled={busy}>Save</button>{/if}
      </div>
      <p class="small soft">Each key fetched ahead of time costs two short transmissions. Leave it off on a busy channel.</p>
      <h4>Keys that came over MQTT</h4>
      <label class="tick"><input type="checkbox" bind:checked={mqtt} onchange={saveMqtt} disabled={!admin || busy} /> <span>Also use keys that came over MQTT</span></label>
      <p class="small soft">Nodes' details pass through MQTT servers too, with their keys. Using them costs no transmission. They are less sure: anyone who can send to the MQTT server can send a false key for a node, and a message sent with a false key cannot be read by the real node. A key heard over the air takes the place of one from MQTT.</p>
      {#if !sources}<p class="small soft">No Meshtastic over MQTT connection is set up here, so there are no such keys yet. One is added under Radios.</p>{/if}
    {/if}
  </div>
{/if}

<style>
  h4 { margin: 0.9em 0 0.3em; }
  .qr { max-width: 16em; background: #fff; border-radius: 6px; padding: 0.3em; margin: 0.5em 0; }
  .qr :global(svg) { display: block; width: 100%; height: auto; }
  .link { overflow-wrap: anywhere; font-family: var(--mono, monospace); margin-bottom: 0.4em; }
  .tick { display: flex; gap: 0.4em; align-items: center; margin: 0; }
</style>
