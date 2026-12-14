<script lang="ts">
  // Keys for private messages, on a radio that needs the other node's public key to send one (newer Meshtastic
  // firmware). MeshFu fetches a node's key when its conversation is opened. Here are the other ways to have a key
  // before the first message: this radio's own contact code for someone else to read (theirs is read under Contacts),
  // fetching keys ahead of time, and keys that came over MQTT. Both settings are off to begin with.
  import { api } from '../lib/api'
  import { app, attempt, say } from '../lib/state.svelte'
  let { radio }: { radio: string } = $props()
  let mode = $state('off'), mqtt = $state(false), sources = $state(0), applies = $state(false), hasCode = $state(false), busy = $state(false)
  let keep = $state(false), keepApplies = $state(false), keepNote = $state('')
  let code = $state<any>(null)
  const admin = $derived(app.me?.role === 'admin')
  $effect(() => {
    const rid = radio
    code = null
    api(`/api/radios/${rid}/keys`).then((k: any) => { if (rid === radio) { mode = k.mode; mqtt = !!k.mqtt; sources = k.mqtt_sources || 0; applies = k.applies; hasCode = !!k.code; keep = !!k.keep; keepApplies = !!k.keep_applies; keepNote = k.keep_note || '' } }).catch(() => { applies = false; hasCode = false; keepApplies = false })
  })
  async function save() {
    busy = true
    const out: any = await attempt(() => api(`/api/radios/${radio}/keys`, 'PUT', { mode }))
    busy = false
    if (out) say(out.mode === 'off' ? 'Keys are requested when a conversation is opened.' : 'Keys are also requested ahead of time.')
  }
  async function saveMqtt() {
    busy = true
    const out: any = await attempt(() => api(`/api/radios/${radio}/keys`, 'PUT', { mqtt }))
    busy = false
    if (out) say(out.mqtt ? 'Keys that came over MQTT are used on this radio.' : 'Keys that came over MQTT are not used on this radio.')
    else mqtt = !mqtt
  }
  async function saveKeep() {
    busy = true
    const out: any = await attempt(() => api(`/api/radios/${radio}/keys`, 'PUT', { keep }))
    busy = false
    if (out) { keepNote = out.keep_note || ''; say(out.keep ? "Contacts' nodes are marked as favorites in this radio, within a minute." : 'No more nodes are marked as favorites in this radio.') }
    else keep = !keep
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

{#if applies || hasCode || keepApplies}
  <div class="card">
    <h3 style="margin-top:0">Keys for private messages</h3>
    {#if applies}
      <p class="small soft">This radio sends a private message only with the other node's public key. A node's key arrives with its details, which nodes send every few hours.</p>
      <p class="small soft">MeshFu asks a node for its key as soon as you open a conversation with it, and gives the radio any key MeshFu already holds. A node answers such a request once in 12 hours at most, so the ways below are surer.</p>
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
      <h4>Request keys ahead of time</h4>
      <p class="small soft">Quietly: one node at most every 5 minutes, each node once a day.</p>
      <div class="row" style="flex-wrap:wrap">
        <select id="keys-ahead" aria-label="Request keys ahead of time" bind:value={mode} disabled={!admin || busy} style="width:auto;max-width:100%;min-width:0">
          <option value="off">No, only when a conversation is opened</option>
          <option value="contacts">For the radios of people in Contacts</option>
          <option value="direct">For every node heard directly</option>
        </select>
        {#if admin}<button onclick={save} disabled={busy}>Save</button>{/if}
      </div>
      <p class="small soft">Each key requested ahead of time costs two short transmissions. Leave it off on a busy channel.</p>
      <h4>Keys that came over MQTT</h4>
      <label class="tick"><input type="checkbox" bind:checked={mqtt} onchange={saveMqtt} disabled={!admin || busy} /> <span>Also use keys that came over MQTT</span></label>
      <p class="small soft">Nodes' details pass through MQTT servers too, with their keys. Using them costs no transmission. They are less sure: anyone who can send to the MQTT server can send a false key for a node, and a message sent with a false key cannot be read by the real node. A key heard over the air takes the place of one from MQTT.</p>
      {#if !sources}<p class="small soft">No Meshtastic over MQTT connection is set up here, so there are no such keys yet. One is added under Radios.</p>{/if}
    {/if}
    {#if keepApplies}
      <h4>Keep contacts in the radio's list</h4>
      <label class="tick"><input type="checkbox" bind:checked={keep} onchange={saveKeep} disabled={!admin || busy} /> <span>Mark the nodes of people in Contacts as favorites in this radio</span></label>
      <p class="small soft">The radio's own list of nodes is short. When it is full, the radio drops the node it has not heard for longest, and that node's key with it. It never drops a favorite. This writes to the radio and sends nothing on the air.</p>
      <p class="small soft">Disabling it sets no more marks and takes none away. Favorites show as such in the Meshtastic apps too.</p>
      {#if keepNote}<p class="small bad">{keepNote}</p>{/if}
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
