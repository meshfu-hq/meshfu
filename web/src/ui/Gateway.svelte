<script lang="ts">
  // Settings > Gateway: the email and SMS gateway (meshfu/services/gateway.py). Off at first. A contact who is not on a
  // LoRa radio is reached by SMS or email, and their answer comes back onto the mesh; only contacts an administrator
  // allows, each with a limit an hour. SMS and email leave the mesh and are not end-to-end encrypted.
  import { onMount, onDestroy } from 'svelte'
  import { app, attempt, taps, say, clock, channelTitle, radioLabel } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  let g = $state<any>(null)
  const admin = $derived(app.me.role === 'admin')
  async function load() { g = await attempt(() => api('/api/gateway')) }
  let untap: (() => void) | null = null
  onMount(() => {
    load()
    const tap = (e: any) => { if (e.kind === 'gateway' || e.kind === 'people') load() }
    taps.add(tap); untap = () => taps.delete(tap)
  })
  onDestroy(() => untap?.())

  // a refused change puts the box back as it was, so it never shows a setting that was not saved
  const undo = (box?: HTMLInputElement) => { if (box?.type === 'checkbox') box.checked = !box.checked }
  async function put(body: any, box?: HTMLInputElement) { const out = await attempt(() => api('/api/gateway', 'PUT', body)); if (out) g = out; else undo(box) }
  async function allow(p: any, change: any, box?: HTMLInputElement) {
    const out: any = await attempt(() => api(`/api/people/${p.id}/gateway`, 'PUT', { ...p.gateway, ...change }))
    if (out) { p.gateway = out.gateway; say(`Saved for ${p.name}.`) } else undo(box)
  }
  // private channels on the radios here, for what allowed contacts send when no exchange is open
  const privateChannels = $derived(app.radios.flatMap((r) => (r.channels || []).filter((c: any) => c.private).map((c: any) => ({ radio: r.id, channel: c.index, title: `${radioLabel(r.id)}: ${channelTitle(r.id, c.index)}` }))))
  const inboxKey = $derived(g?.settings.inbox ? `${g.settings.inbox.radio}|${g.settings.inbox.channel}` : '')
  function pickInbox(v: string) {
    if (!v) return put({ inbox: null })
    const [radio, ch] = v.split('|')
    put({ inbox: { radio, channel: Number(ch) } })
  }

  const people = sorter<any>('gateway-people', {
    name: { label: 'Contact', get: (p) => p.name },
    sms: { label: 'By SMS', get: (p) => p.gateway.sms, kind: 'flag' },
    email: { label: 'By email', get: (p) => p.gateway.email, kind: 'flag' },
    send: { label: 'May send from the mesh', get: (p) => p.gateway.send, kind: 'flag' },
    limit: { label: 'Onto the mesh an hour', get: (p) => p.gateway.limit, kind: 'number' },
  }, 'name')
  const log = sorter<any>('gateway-log', {
    t: { label: 'When', get: (e) => e.t, kind: 'time' },
    direction: { label: 'Direction', get: (e) => e.direction },
    from: { label: 'From', get: (e) => e.from },
    to: { label: 'To', get: (e) => e.to },
    way: { label: 'Way', get: (e) => e.way },
    result: { label: 'What happened', get: (e) => e.result },
  }, 't')
  const DIR: Record<string, string> = { out: 'Off the mesh', in: 'Onto the mesh' }
</script>

{#if g}
  <div class="card">
    <h3 style="margin-top:0">Email and SMS gateway</h3>
    <p class="small">Reach a contact who is not on a LoRa radio right now. A message goes out as an SMS or an email, and the answer comes back onto the mesh. Only the contacts allowed below can use it, each with a limit an hour, so the gateway cannot flood a radio channel.</p>
    <p class="small warn">SMS and email leave the mesh. They cross the phone network or the internet and are not end-to-end encrypted.</p>
    {#if !g.ways.sms && !g.ways.email}
      <p class="small soft">There is no SMS radio or email radio here yet. Add one under Radios: SMS needs a cellular modem (the SMS plugin), email an ordinary mailbox (the Email plugin).</p>
    {/if}
    <label class="row"><input type="checkbox" checked={g.settings.on} disabled={!admin} onchange={(e) => put({ on: e.currentTarget.checked }, e.currentTarget)} /> <span>Enable the gateway</span></label>
    <label class="row"><input type="checkbox" checked={g.settings.confirm} disabled={!admin} onchange={(e) => put({ confirm: e.currentTarget.checked }, e.currentTarget)} /> <span>Tell the sender on the mesh when a message went out</span></label>
    <label class="field"><span>When an allowed contact writes first</span>
      <select value={inboxKey} disabled={!admin} onchange={(e) => pickInbox(e.currentTarget.value)}>
        <option value="">Keep it in their SMS or email conversation</option>
        {#each privateChannels as c}<option value={`${c.radio}|${c.channel}`}>{`Forward to ${c.title}`}</option>{/each}
      </select></label>
    <p class="small soft">Only private channels are offered. Answers to a message sent through the gateway go back to the node that sent it, for a day.</p>
    <details class="small"><summary>How to use it from a radio</summary>
      <p>Send a direct message to one of this server's radios that starts with @ and the contact's name, then the message:</p>
      <p><code translate="no">@Mom running late, home by six</code></p>
      <p>The contact is reached by SMS if that is allowed and an SMS radio is connected, otherwise by email.</p>
    </details>
  </div>

  <div class="card">
    <h3 style="margin-top:0">Contacts allowed</h3>
    <p class="small soft">Nothing is allowed until it is ticked here. "By SMS" and "By email": this contact may be reached that way, and what they send that way may come onto the mesh. "May send from the mesh": this contact's own nodes may use the gateway.</p>
    <div class="scroll">
      <table class="list">
        <thead><tr><SortTh s={people} key="name" /><SortTh s={people} key="sms" /><SortTh s={people} key="email" /><SortTh s={people} key="send" /><SortTh s={people} key="limit" /></tr></thead>
        <tbody>
          {#each people.sort(g.people) as p (p.id)}
            <tr>
              <td><span translate="no">{p.name}</span>{#if !p.phones && !p.emails}<div class="small soft">No phone or email stored</div>{/if}</td>
              <td><label><input type="checkbox" checked={p.gateway.sms} disabled={!admin || !p.phones} onchange={(e) => allow(p, { sms: e.currentTarget.checked }, e.currentTarget)} /> <span class="lbl">By SMS</span></label></td>
              <td><label><input type="checkbox" checked={p.gateway.email} disabled={!admin || !p.emails} onchange={(e) => allow(p, { email: e.currentTarget.checked }, e.currentTarget)} /> <span class="lbl">By email</span></label></td>
              <td><label><input type="checkbox" checked={p.gateway.send} disabled={!admin} onchange={(e) => allow(p, { send: e.currentTarget.checked }, e.currentTarget)} /> <span class="lbl">May send from the mesh</span></label></td>
              <td><label><span class="lbl">Onto the mesh an hour</span> <input type="number" min="1" max="60" value={p.gateway.limit} disabled={!admin} style="width:4.5em"
                onchange={(e) => allow(p, { limit: Number(e.currentTarget.value) })} aria-label={`Messages an hour onto the mesh from ${p.name}`} /></label></td>
            </tr>
          {:else}<tr><td colspan="5" class="soft">No contacts yet. Add them under Contacts.</td></tr>{/each}
        </tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h3 style="margin-top:0">Recently</h3>
    <div class="scroll">
      <table class="list">
        <thead><tr><SortTh s={log} key="t" /><SortTh s={log} key="direction" /><SortTh s={log} key="from" /><SortTh s={log} key="to" /><SortTh s={log} key="way" /><SortTh s={log} key="result" /></tr></thead>
        <tbody>
          {#each log.sort(g.log) as e, i (i)}
            <tr><td>{clock(e.t)}</td><td>{DIR[e.direction] || e.direction}</td><td><span class="lbl">From</span> <span translate="no">{e.from}</span></td>
              <td><span class="lbl">To</span> <span translate="no">{e.to}</span></td><td>{e.way}</td><td class="lv">{e.result}</td></tr>
          {:else}<tr><td colspan="6" class="soft">Nothing has gone through the gateway since MeshFu started.</td></tr>{/each}
        </tbody>
      </table>
    </div>
  </div>
{/if}

<style>
  .warn { border-left: 3px solid var(--accent); padding-left: 0.6em; }
  .field { display: flex; flex-direction: column; gap: 0.2em; margin: 0.6em 0 0.2em; }
  .field select { max-width: 100%; }
  .scroll { overflow-x: auto; }
  table.list { border-collapse: collapse; width: 100%; font-size: 0.95em; }
  table.list :global(th), table.list td { text-align: left; padding: 0.3em 0.5em; border-bottom: 1px solid var(--line); vertical-align: top; }
  .lbl { display: none; }
  code { background: var(--panel); padding: 0.1em 0.3em; border-radius: 4px; }
  @media (max-width: 560px) {
    table.list, table.list tbody, table.list tr { display: block; }
    table.list thead { display: flex; flex-wrap: wrap; gap: 0.2em; }
    table.list thead tr { display: contents; }
    table.list td { display: inline-block; border: 0; padding: 0.15em 0.4em; }
    table.list td.lv, table.list td:first-child { display: block; }
    .lbl { display: inline; color: var(--soft); }
    table.list tbody tr { border-bottom: 1px solid var(--line); padding: 0.3em 0; }
  }
</style>
