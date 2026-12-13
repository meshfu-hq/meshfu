<script lang="ts">
  import NodeLink from './NodeLink.svelte'
  import { app, attempt, say, radioLabel, radioColor, nodeName, channelTitle, clock, ago, openConv } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  const can = $derived(app.me.role !== 'viewer')
  const SEV: [string, string][] = [['MAYDAY', '#c0392b'], ['URGENT', '#d35400'], ['SAFETY', '#b7950b'], ['ROUTINE', '#5d6b7a']]
  let words = $state<any>(null), composing = $state(false)
  let conv = $state(''), severity = $state(3), picked = $state<string[]>([]), cat = $state('M'), text = $state(''), pax = $state<number | null>(null), position = $state(true)
  $effect(() => { if (!words) attempt(async () => { words = await api('/api/mecp') }) })
  $effect(() => { if (app.mecpFor) { conv = app.mecpFor; app.mecpFor = ''; composing = true } })      // opened from a chat's MECP button
  const convs = $derived(app.radios.filter((r) => r.status?.state === 'connected').flatMap((r) => r.channels.map((c) => ({ key: r.id + '|' + c.index, label: r.label + ': ' + (c.name || c.title) }))))
  const line = $derived('MECP/' + severity + '/' + (picked.join(' ') || '…') + (pax ? ' ' + pax + 'pax' : '') + (position && app.location?.fix ? ' ' + app.location.fix.lat.toFixed(5) + ',' + app.location.fix.lon.toFixed(5) : '') + (text.trim() ? ' ' + text.trim() : ''))
  const bytes = $derived(new TextEncoder().encode(line).length)
  const toggle = (c: string) => (picked = picked.includes(c) ? picked.filter((x) => x !== c) : [...picked, c])
  let sending = false                        // a second press while the first is on its way would send the report twice
  async function send() {
    if (sending) return
    const [radio, channel] = conv.split('|')
    if (severity <= 1 && !picked.some((c) => c.startsWith('D')) && !confirm(`Send a real ${SEV[severity][0]} report? It triggers an alarm on every station that receives it.`)) return
    sending = true
    try {
      const m = await attempt(() => api(`/api/radios/${radio}/mecp`, 'POST', { severity, codes: picked, text, pax: pax || undefined, position, channel: Number(channel) }))
      if (m) { composing = false; picked = []; text = ''; pax = null; severity = 3; say('Report sent.') }
    } finally { sending = false }
  }
  const act = (id: number, action: string) => attempt(() => api(`/api/incidents/${id}/${action}`, 'POST'))
  // both lists sort by any of what they show; the server's order (worst first, then newest) is the first choice
  const what = (i: any) => i.words.replace(/^[A-Z]+: /, '')
  const sender = (i: any) => (i.mine ? null : nodeName(i.radio_id, i.from_id, i.from_name))
  const openSort = sorter<any>('incident-open', {
    severity: { label: 'Severity', get: (i) => 3 - i.severity, kind: 'number' },
    drill: { label: 'Drill', get: (i) => !!i.drill, kind: 'flag' },
    unseen: { label: 'Not seen', get: (i) => !i.seen && !i.drill, kind: 'flag' },
    what: { label: 'Report', get: what },
    radio: { label: 'Radio', get: (i) => (i.radio_id === 'tak' ? 'TAK' : radioLabel(i.radio_id)) },
    text: { label: 'Note', get: (i) => i.text },
    from: { label: 'From', get: sender },
    channel: { label: 'Channel', get: (i) => (i.peer ? null : channelTitle(i.radio_id, i.channel)) },
    t: { label: 'Time', get: (i) => i.t, kind: 'time' },
    acks: { label: 'Acknowledgements', get: (i) => i.acks, kind: 'number' },
    status: { label: 'Status', get: (i) => i.note },
    position: { label: 'With a position', get: (i) => i.lat != null, kind: 'flag' },
  }, 'severity', 'desc')
  const closedSort = sorter<any>('incident-resolved', {
    severity: { label: 'Severity', get: (i) => 3 - i.severity, kind: 'number' },
    drill: { label: 'Drill', get: (i) => !!i.drill, kind: 'flag' },
    what: { label: 'Report', get: what },
    from: { label: 'From', get: sender },
    t: { label: 'Time', get: (i) => i.t, kind: 'time' },
    status: { label: 'Status', get: (i) => i.note },
  }, 'severity', 'desc')
  const open = $derived(openSort.sort(app.incidents.filter((i) => i.state === 'open'))), closed = $derived(closedSort.sort(app.incidents.filter((i) => i.state !== 'open')).slice(0, 40))
</script>

<div class="page">
  <div class="row"><h2 class="grow" style="margin:0">Incidents</h2>{#if open.length > 1}<SortPick s={openSort} />{/if}{#if can}<button class="danger" onclick={() => { composing = !composing; if (!conv && convs.length) conv = convs[0].key }}>🚨 Send emergency report…</button>{/if}</div>
  <p class="small soft">Every MECP report received or sent is listed here until it is resolved. Treat a report as unverified: a sender's identity can be forged on a mesh. Drills are listed but never trigger an alarm. A MAYDAY or URGENT report sent from here is resent until someone acknowledges it, for about an hour.</p>

  {#if composing && words}
    <div class="card compose">
      <div class="row" style="flex-wrap:wrap">
        <select bind:value={conv} style="width:auto" aria-label="Channel">{#each convs as c}<option value={c.key}>{c.label}</option>{/each}</select>
        {#each SEV as [name, color], i}<button class:on={severity === i} style={severity === i ? `background:${color};border-color:${color};color:#fff` : ''} onclick={() => (severity = i)}>{name}</button>{/each}
      </div>
      <div class="row cats" style="flex-wrap:wrap">{#each Object.entries(words.categories) as [k, name]}<button class:on={cat === k} onclick={() => (cat = k)}>{name}{picked.some((c) => c[0] === k) ? ' •' : ''}</button>{/each}</div>
      <div class="codes">{#each Object.entries(words.codes).filter(([c]) => c[0] === cat) as [c, label]}<button class:on={picked.includes(c)} onclick={() => toggle(c)}><span class="soft small">{c}</span> {label}</button>{/each}</div>
      <div class="row" style="flex-wrap:wrap"><input bind:value={text} placeholder="Short note (optional)" maxlength="150" class="grow" aria-label="Note" />
        <input type="number" min="1" bind:value={pax} placeholder="People" style="width:6em" aria-label="Number of people" />
        <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" bind:checked={position} disabled={!app.location?.fix} style="width:auto" /> Include this server's position</label></div>
      <div class="small" class:bad={bytes > 200}><code>{line}</code> · <span>{bytes}/200 bytes</span></div>
      <div class="row"><button class="primary" disabled={!picked.length || !conv || bytes > 200} onclick={send}>Send</button><button onclick={() => (composing = false)}>Cancel</button>
        <span class="small soft">To practice, add “This is a drill” from the Drill / Test group.</span></div>
    </div>
  {/if}

  {#each open as i (i.id)}
    <div class="card inc" style="border-left: 6px solid {SEV[i.severity][1]}" class:unseen={!i.seen && !i.drill}>
      <div class="row" style="flex-wrap:wrap">
        <strong style="color:{SEV[i.severity][1]}">{SEV[i.severity][0]}{i.drill ? ' (drill)' : ''}</strong>
        <span class="grow">{what(i)}</span>
        {#if i.radio_id === 'tak'}<span class="chip bundle" translate="no">TAK</span>{:else}<span class="chip" style="background:{radioColor(i.radio_id)}">{radioLabel(i.radio_id)}</span>{/if}
      </div>
      {#if i.text}<div>“{i.text}”</div>{/if}
      <div class="small soft">{#if i.radio_id === 'tak'}<span>From</span> <strong translate="no">{i.from_name || i.from_id}</strong> · <span>a TAK device connected to this server</span>
        {:else}{#if i.mine}<span>Sent from here</span>{:else}<span>From</span> <NodeLink radio={i.radio_id} node={i.from_id} name={i.from_name} />{/if}
        · <span>{i.peer ? 'a direct message' : channelTitle(i.radio_id, i.channel)}</span>{/if} · <span>{clock(i.t)} ({ago(i.t)})</span>
        · <span>{i.acks === 1 ? '1 acknowledgement' : `${i.acks} acknowledgements`}</span>{#if i.note} · <span>{i.note}</span>{/if}
        · <span>{i.lat != null ? `${i.lat.toFixed(5)}, ${i.lon.toFixed(5)}` : 'no position'}</span></div>
      <div class="row" style="flex-wrap:wrap; margin-top:0.4em">
        {#if i.radio_id !== 'tak'}<button onclick={() => { app.tab = 'inbox'; openConv({ radio: i.radio_id, channel: i.peer ? null : i.channel, peer: i.peer }) }}>Open chat</button>{/if}
        {#if can}
          {#if !i.mine && i.radio_id !== 'tak'}<button onclick={() => act(i.id, 'acknowledge')}>Acknowledge</button><button onclick={() => act(i.id, 'help_coming')}>Help coming</button>{/if}
          {#if !i.seen}<button onclick={() => act(i.id, 'seen')}>Mark as seen</button>{/if}
          {#if i.mine && i.severity <= 1 && !i.drill && !i.acks}<button onclick={() => act(i.id, 'stop_retrying')}>Stop resending</button>{/if}
          <button onclick={() => confirm('Resolve this incident on this server? Nothing is sent.') && act(i.id, 'resolve')}>Resolve locally</button>
        {/if}
      </div>
    </div>
  {:else}<p class="soft">No open incidents.</p>{/each}

  {#if closed.length}
    <div class="row"><h3 class="grow" style="margin:0">Resolved</h3>{#if closed.length > 1}<SortPick s={closedSort} />{/if}</div>
    {#each closed as i (i.id)}
      <div class="small closed row"><span style="color:{SEV[i.severity][1]}">{SEV[i.severity][0]}{i.drill ? ' (drill)' : ''}</span><span class="grow ellipsis"><span>{what(i)}</span> · {#if i.mine}<span>sent from here</span>{:else if i.radio_id === 'tak'}<span translate="no">{i.from_name || i.from_id}</span> · <span translate="no">TAK</span>{:else}<NodeLink radio={i.radio_id} node={i.from_id} name={i.from_name} />{/if} · <span>{clock(i.t)}</span>{#if i.note} · <span>{i.note}</span>{/if}</span>
        {#if can}<button class="small" onclick={() => act(i.id, 'reopen')}>Reopen</button>{/if}</div>
    {/each}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.7em; max-width: 56em; }
  .compose { display: flex; flex-direction: column; gap: 0.5em; }
  button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  .codes { display: grid; grid-template-columns: repeat(auto-fill, minmax(15em, 1fr)); gap: 0.3em; } .codes button { text-align: left; }
  .unseen { box-shadow: 0 0 0 2px var(--bad); } .closed { border-bottom: 1px solid var(--line); padding: 0.2em 0; } button.small { padding: 0 0.4em; font-size: 0.85em; }
</style>
