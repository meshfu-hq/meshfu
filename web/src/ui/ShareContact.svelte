<script lang="ts">
  // Sharing a contact (meshfu/services/contact_card.py): only the name goes on the card unless more is ticked. Then it
  // goes to a phone or computer (QR code, vCard file, the phone's own share menu with Bluetooth and the rest), or to
  // another contact: as a card line to a mesh node (other MeshFu servers offer to add it), as plain lines by SMS or email.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'

  let { person, close }: { person: any; close: () => void } = $props()
  const can = $derived(app.me.role !== 'viewer')
  const CHOICES: [string, string, (p: any) => boolean][] = [
    ['nodes', 'Their nodes on each network', (p) => (p.nodes?.length || 0) + (p.pending?.length || 0) > 0],
    ['phones', 'Phone numbers', (p) => !!p.phones?.length],
    ['emails', 'Email addresses', (p) => !!p.emails?.length],
    ['calls', 'Call signs', (p) => !!p.calls?.length],
    ['lxmf', 'Reticulum addresses', (p) => !!p.lxmf?.length],
    ['notes', 'Notes', (p) => !!(p.notes || '').trim()],
    ['position', 'Last known position', (p) => !!p.nodes?.length],
  ]
  const offered = $derived(CHOICES.filter(([, , has]) => has(person)))
  let ticks = $state<Record<string, boolean>>({}), card = $state<any>(null)
  const fields = $derived(Object.keys(ticks).filter((k) => ticks[k]))
  $effect(() => { const f = fields; attempt(async () => { card = await api(`/api/people/${person.id}/card`, 'POST', { fields: f }) }) })

  const fileName = $derived((person.name || 'contact').replace(/[^\p{L}\p{N} _-]+/gu, '').trim().replace(/\s+/g, '-') + '.vcf')
  const vcardUrl = $derived(card ? URL.createObjectURL(new Blob([card.vcard], { type: 'text/vcard' })) : '')
  $effect(() => { const u = vcardUrl; return () => { if (u) URL.revokeObjectURL(u) } })
  const canShareFiles = $derived(typeof navigator !== 'undefined' && !!navigator.canShare && !!card && navigator.canShare({ files: [new File([card.vcard], fileName, { type: 'text/vcard' })] }))
  async function shareHere() {
    try { await navigator.share({ files: [new File([card.vcard], fileName, { type: 'text/vcard' })], title: person.name }) }
    catch (e: any) { if (e?.name !== 'AbortError') say('This browser could not share the file. Download it instead.') }
  }

  // to another contact, by one of their ways
  let to = $state<number | ''>(''), ways = $state<any[]>([]), way = $state('')
  const others = $derived(app.people.filter((p) => p.id !== person.id).sort((a, b) => a.name.localeCompare(b.name)))
  async function pickTo(id: number | '') {
    to = id; ways = []; way = ''
    if (id === '') return
    const out: any = await attempt(() => api(`/api/people/${id}/ways`))
    ways = (out?.ways || []).filter((w: any) => w.can_send)
    if (ways.length) way = ways[0].radio + '|' + ways[0].node_id
  }
  const chosen = $derived(ways.find((w) => w.radio + '|' + w.node_id === way))
  const offMesh = (w: any) => w && (w.protocol === 'sms' || w.protocol === 'email')
  let sending = $state(false)
  async function send() {
    if (!chosen) return
    sending = true
    const out: any = await attempt(() => api(`/api/people/${person.id}/share`, 'POST', { fields, to, radio: chosen.radio, node_id: chosen.node_id }))
    sending = false
    if (out) { say(`Card sent to ${app.people.find((p) => p.id === to)?.name || ''} through ${out.way.radio_label}.`); close() }
  }
</script>

<div class="card share">
  <div class="row"><h3 class="grow" style="margin:0">{`Share ${person.name}`}</h3><button onclick={close}>Close</button></div>
  <p class="small soft">Only the name goes on the card unless you select more.</p>
  {#if offered.length}
    <fieldset><legend>Also on the card</legend>
      {#each offered as [k, label]}<label class="row"><input type="checkbox" bind:checked={ticks[k]} /> <span>{label}</span></label>{/each}
    </fieldset>
  {/if}
  {#if card}
    <pre class="preview" translate="no">{card.readable}</pre>
    <h4>On a phone or computer</h4>
    <div class="row here">
      {#if card.qr}<div class="qr" role="img" aria-label="QR code of the card, for a phone's camera">{@html card.qr}</div>{:else}<p class="small soft">Too much for one QR code. Clear some of the details, or use the file.</p>{/if}
      <div class="col">
        <a class="button" href={vcardUrl} download={fileName}>Download the vCard</a>
        {#if canShareFiles}<button onclick={shareHere}>Share from this phone…</button><span class="small soft">Bluetooth, messages and the other apps this phone offers.</span>{/if}
      </div>
    </div>
    {#if can}
      <h4>To another contact</h4>
      <div class="row" style="flex-wrap:wrap">
        <select value={to} onchange={(e) => pickTo(e.currentTarget.value === '' ? '' : Number(e.currentTarget.value))} aria-label="Contact to send the card to">
          <option value="">Choose a contact</option>
          {#each others as o}<option value={o.id}>{o.name}</option>{/each}
        </select>
        {#if to !== '' && ways.length}
          <select bind:value={way} aria-label="Send method">
            {#each ways as w}<option value={w.radio + '|' + w.node_id}>{`${w.name} on ${w.radio_label}`}</option>{/each}
          </select>
          <button class="primary" disabled={sending} onclick={send}>Send the card</button>
        {/if}
      </div>
      {#if to !== '' && !ways.length}<p class="small soft">That contact cannot be reached from here now.</p>{/if}
      {#if chosen}
        {#if offMesh(chosen)}<p class="small">It goes as plain lines. SMS and email leave the mesh and are not end-to-end encrypted.</p>
        {:else}<p class="small soft">{`It goes as one card line of ${card.mesh_bytes} bytes. Other MeshFu servers offer to add it.`}</p>{/if}
      {/if}
    {/if}
  {/if}
</div>

<style>
  .share { border: 1px solid var(--accent); }
  fieldset { border: 1px solid var(--line); border-radius: 6px; padding: 0.3em 0.7em; margin: 0.5em 0; }
  .preview { white-space: pre-wrap; word-break: break-word; background: var(--panel); padding: 0.5em; border-radius: 6px; font-size: 0.9em; max-height: 12em; overflow: auto; }
  h4 { margin: 0.8em 0 0.3em; }
  .here { align-items: flex-start; flex-wrap: wrap; gap: 0.8em; }
  .qr { width: 11em; max-width: 100%; background: #fff; padding: 0.3em; border-radius: 6px; }
  .qr :global(svg) { width: 100%; height: auto; display: block; }
  .col { display: flex; flex-direction: column; gap: 0.4em; align-items: flex-start; }
  a.button { display: inline-block; border: 1px solid var(--line); border-radius: 6px; padding: 0.3em 0.8em; text-decoration: none; color: inherit; background: var(--panel); }
  select { max-width: 100%; }
</style>
