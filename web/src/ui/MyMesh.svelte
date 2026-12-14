<script lang="ts">
  // My mesh (services/hearme.py): "Who can hear me?", one press that sends a test marked DRILL and shows which friends'
  // radios got it and how far away they are; and the fun side, a card of figures from what MeshFu keeps, which the
  // person may download as a picture. Nothing is sent anywhere for the card: the picture is made in this browser.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { dist, dateText, timeText } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'
  import NodeLink from './NodeLink.svelte'

  // ---- Who can hear me?
  const canSend = (r: any) => { const c = r.about?.capabilities || []; return !c.includes('receive_only') && (c.includes('direct') || c.includes('channels')) }
  const radios = $derived(app.radios.filter(canSend))
  let radio = $state(''), how = $state<'direct' | 'channel'>('direct'), channel = $state(0)
  let friends = $state<any[]>([]), chosen = $state<string[]>([]), channels = $state<any[]>([])
  let test = $state<any>(null), sending = $state(false), tests = $state<any[]>([])
  $effect(() => { if (!radio && radios.length) radio = (radios.find((r) => r.status?.state === 'connected') || radios[0]).id })
  $effect(() => {
    const rid = radio
    if (!rid) return
    attempt(async () => {
      friends = await api('/api/hearme/friends?radio=' + encodeURIComponent(rid))
      chosen = friends.slice(0, 12).map((f) => f.node_id)
      channels = (await api(`/api/radios/${rid}/channels`).catch(() => [])) || []
      if (!channels.some((c) => c.index === channel)) channel = (channels.find((c) => c.private) || channels[0])?.index ?? 0
      tests = await api('/api/hearme/tests?radio=' + encodeURIComponent(rid))
      test = tests[0] || null
    })
  })
  const chan = $derived(channels.find((c) => c.index === channel))
  async function run() {
    const open = how === 'channel' && !!chan && !chan.private          // asked first; the server refuses an open channel otherwise
    if (open && !confirm(t('This is an open channel: anyone on it, strangers too, will see the test. Send it anyway?'))) return
    sending = true
    const out = await attempt(() => api('/api/hearme', 'POST', { radio, how, channel: how === 'channel' ? channel : undefined, nodes: how === 'direct' ? chosen : undefined, open_ok: open }))
    if (out) { test = out; tests = [out, ...tests.filter((x) => x.id !== out.id)] }
    sending = false
  }
  // follow a test until every friend has heard it or the time for answers is over
  $effect(() => {
    const id = test?.id
    if (!id || test.done) return
    const tick = setInterval(async () => {
      const r = await api('/api/hearme/tests/' + id).catch(() => null)
      if (r && test?.id === id) { test = r; tests = tests.map((x) => (x.id === id ? r : x)) }
    }, 5000)
    return () => clearInterval(tick)
  })
  const STATE: Record<string, [string, string]> = { heard: ['✓', 'Heard you'], waiting: ['…', 'Waiting'], 'not heard': ['–', 'Not heard yet'], 'not sent': ['!', 'Not sent'] }
  const RANK: Record<string, number> = { heard: 0, waiting: 1, 'not heard': 2, 'not sent': 3 }
  const fs = sorter<any>('hearme-friends', {
    name: { label: 'Friend', get: (f) => f.name },
    state: { label: 'Result', get: (f) => RANK[f.state] ?? 4, kind: 'order' },
    km: { label: 'Distance', get: (f) => f.km, kind: 'number' },
    seconds: { label: 'Answered in', get: (f) => f.seconds, kind: 'number' },
    hops: { label: 'Hops', get: (f) => f.hops, kind: 'number' },
  }, 'state')
  const ps = sorter<any>('hearme-pick', {
    name: { label: 'Friend', get: (f) => f.name },
    km: { label: 'Distance', get: (f) => f.km, kind: 'number' },
    heard: { label: 'Last heard', get: (f) => f.last_heard, kind: 'time' },
  }, 'name')
  const ts = sorter<any>('hearme-tests', {
    when: { label: 'When', get: (x) => x.t, kind: 'time' },
    how: { label: 'How', get: (x) => x.how },
    heard: { label: 'Heard', get: (x) => x.heard, kind: 'number' },
    far: { label: 'Farthest', get: (x) => x.furthest_km, kind: 'number' },
  }, 'when')
  const when = (s: number) => { const d = new Date(s * 1000); return dateText(d) + ' ' + timeText(d) }
  const summary = (x: any) => x.of
    ? t('{n} of {total} friends heard you', { n: x.heard, total: x.of }) + (x.furthest_km != null ? '; ' + t('the farthest {d} away', { d: dist(x.furthest_km * 1000) }) : '') + '.'
    : t('No friends to count on this network yet.')
  const trace = (node: string) => attempt(async () => say((await api(`/api/radios/${radio}/nodes/${encodeURIComponent(node)}/tool`, 'POST', { name: 'trace' })).text))
  const canTrace = $derived((app.radios.find((r) => r.id === radio)?.about?.node_tools || []).some((x: any) => x[0] === 'trace'))

  // ---- My mesh
  let days = $state(30), mine = $state<any>(null)
  $effect(() => { const d = days; attempt(async () => { mine = await api('/api/mymesh' + (d ? '?days=' + d : '')) }) })
  const PERIOD: [number, string][] = [[7, 'The last 7 days'], [30, 'The last 30 days'], [365, 'The last year'], [0, 'Everything saved']]
  const periodText = $derived(t(PERIOD.find((p) => p[0] === days)?.[1] || ''))
  const day = (d: string) => d                                   // YYYY-MM-DD, as MeshFu writes dates everywhere

  function lines(): [string, string][] {
    const m = mine
    if (!m) return []
    return [
      [t('Messages sent'), String(m.sent)], [t('Messages received'), String(m.received)], [t('Radios heard'), String(m.nodes)],
      [t('Farthest message'), m.furthest ? t('{name}, {d} away', { name: m.furthest.name, d: dist(m.furthest.km * 1000) }) : t('Not known yet')],
      [t('Heard most'), m.most ? (m.most.n === 1 ? t('{name}, 1 message', { name: m.most.name }) : t('{name}, {n} messages', { name: m.most.name, n: m.most.n })) : t('Nobody yet')],
      [t('Busiest day'), m.busiest ? (m.busiest.messages === 1 ? t('{day}, 1 message', { day: day(m.busiest.day) }) : t('{day}, {n} messages', { day: day(m.busiest.day), n: m.busiest.messages })) : t('None yet')],
    ]
  }
  function download() {
    const rows = lines(), W = 900, H = 260 + rows.length * 74
    const c = document.createElement('canvas'); c.width = W; c.height = H
    const g = c.getContext('2d')!
    const grad = g.createLinearGradient(0, 0, W, H); grad.addColorStop(0, '#1f6fd0'); grad.addColorStop(1, '#0b8a6f')
    g.fillStyle = grad; g.fillRect(0, 0, W, H)
    g.fillStyle = 'rgba(255,255,255,0.12)'; for (let i = 0; i < 5; i++) { g.beginPath(); g.arc(W - 120, 120, 40 + i * 46, 0, Math.PI * 2); g.lineWidth = 3; g.strokeStyle = 'rgba(255,255,255,0.18)'; g.stroke() }
    g.fillStyle = '#fff'; g.font = 'bold 56px system-ui, sans-serif'; g.fillText(t('My mesh'), 56, 100)
    g.font = '28px system-ui, sans-serif'; g.fillStyle = 'rgba(255,255,255,0.85)'; g.fillText(periodText, 56, 146)
    rows.forEach(([k, v], i) => {
      const y = 220 + i * 74
      g.fillStyle = 'rgba(255,255,255,0.8)'; g.font = '26px system-ui, sans-serif'; g.fillText(k, 56, y)
      g.fillStyle = '#fff'; g.font = 'bold 34px system-ui, sans-serif'; g.fillText(v.length > 40 ? v.slice(0, 39) + '…' : v, 56, y + 38)
    })
    g.fillStyle = 'rgba(255,255,255,0.7)'; g.font = '22px system-ui, sans-serif'; g.fillText(t('Made with MeshFu'), 56, H - 30)
    const a = document.createElement('a'); a.download = 'my-mesh-' + dateText(new Date()) + '.png'; a.href = c.toDataURL('image/png'); a.click()
  }
</script>

<div class="page">
  <h2>My mesh</h2>
  <div class="card">
    <h3>Who can hear me?</h3>
    <p class="small soft">One press sends a test message marked DRILL, so nobody takes it for a real call, and shows which friends' radios got it and how far away they are. Friends are the people in Contacts with a radio linked to them.</p>
    {#if !radios.length}<p class="soft">No radio that can send messages is set up yet.</p>
    {:else}
      <div class="row wrap">
        <label class="grow">Radio<select bind:value={radio}>{#each radios as r (r.id)}<option value={r.id} translate="no">{r.label}</option>{/each}</select></label>
        <label class="grow">Send to<select bind:value={how}><option value="direct">Each friend individually</option><option value="channel">A channel</option></select></label>
        {#if how === 'channel'}<label class="grow">Channel<select bind:value={channel}>{#each channels as c (c.index)}<option value={c.index}>{(c.name || c.title || t('Channel {n}', { n: c.index })) + (c.private ? ' 🔒' : ' · ' + t('open'))}</option>{/each}</select></label>{/if}
      </div>
      {#if how === 'channel'}
        {#if chan && !chan.private}<p class="small bad">This is an open channel: anyone on it, strangers too, will see the test.</p>{/if}
        <p class="small soft">On a channel, a friend counts as heard when they reply.</p>
      {:else if friends.length}
        <div class="row wrap" style="margin:0.3em 0"><span class="grow small soft">{t('{n} of {total} chosen (at most 12)', { n: chosen.length, total: friends.length })}</span><SortPick s={ps} /></div>
        <div class="pick">
          {#each ps.sort(friends) as f (f.node_id)}
            <label class="tick"><input type="checkbox" checked={chosen.includes(f.node_id)} disabled={!chosen.includes(f.node_id) && chosen.length >= 12}
              onchange={(e) => (chosen = e.currentTarget.checked ? [...chosen, f.node_id] : chosen.filter((x) => x !== f.node_id))} />
              <span translate="no">{f.name}</span>{#if f.km != null}<span class="small soft">{dist(f.km * 1000)}</span>{/if}</label>
          {/each}
        </div>
        <p class="small soft">Each friend gets the test as a direct message. Their radio answers it when it arrives, so they count as heard even if they are away.</p>
      {:else}<p class="small soft">No friends with a radio on this network yet. Add people under Contacts and link their radios, or send the test on a channel.</p>{/if}
      <div class="row"><button class="primary" onclick={run} disabled={sending || !radio || (how === 'direct' && !chosen.length)}>{sending ? t('Sending…') : t('Who can hear me?')}</button></div>
    {/if}
    {#if test}
      <div class="result">
        <p class="big">{summary(test)}</p>
        <p class="small soft">{when(test.t) + ' · ' + (test.how === 'channel' ? t('on a channel') : t('to each friend'))}{test.waiting ? ' · ' + t('still waiting for {n}', { n: test.waiting }) : ''}{test.passed_on ? ' · ' + t('another radio was heard passing it on') : ''}</p>
        {#if !test.here}<p class="small soft">Distances need a position for your radio or this server (Settings, Location).</p>{/if}
        {#if test.friends.length}
          <div class="row narrow"><span class="grow"></span><SortPick s={fs} /></div>
          <table class="nt">
            <thead><tr><SortTh s={fs} key="name" /><SortTh s={fs} key="state" /><SortTh s={fs} key="km" /><SortTh s={fs} key="seconds" /><SortTh s={fs} key="hops" />{#if canTrace}<th></th>{/if}</tr></thead>
            <tbody>
              {#each fs.sort(test.friends) as f (f.node_id)}
                <tr>
                  <td class="n"><span translate="no">{f.name}</span> <span class="small soft radio-name"><NodeLink radio={test.radio_id} node={f.node_id} /></span></td>
                  <td class:ok={f.state === 'heard'} class:bad={f.state === 'not sent'} title={f.error || ''}>{STATE[f.state]?.[0]} {t(STATE[f.state]?.[1] || f.state)}</td>
                  <td><span class="lbl">Distance: </span>{f.km != null ? dist(f.km * 1000) : '–'}</td>
                  <td><span class="lbl">Answered in: </span>{f.seconds != null ? t('{s} s', { s: f.seconds }) : '–'}</td>
                  <td><span class="lbl">Hops: </span>{f.hops ?? '–'}</td>
                  {#if canTrace}<td><button class="mini" onclick={() => trace(f.node_id)}>Trace route</button></td>{/if}
                </tr>
              {/each}
            </tbody>
          </table>
        {/if}
      </div>
    {/if}
    {#if tests.length > 1}
      <details><summary class="small">Earlier tests</summary>
        <div class="row narrow"><span class="grow"></span><SortPick s={ts} /></div>
        <table class="nt">
          <thead><tr><SortTh s={ts} key="when" /><SortTh s={ts} key="how" /><SortTh s={ts} key="heard" /><SortTh s={ts} key="far" /></tr></thead>
          <tbody>{#each ts.sort(tests) as x (x.id)}<tr><td><button class="mini linkish" onclick={() => (test = x)}>{when(x.t)}</button></td><td>{x.how === 'channel' ? t('A channel') : t('Each friend')}</td><td>{x.of ? t('{n} of {total}', { n: x.heard, total: x.of }) : '–'}</td><td>{x.furthest_km != null ? dist(x.furthest_km * 1000) : '–'}</td></tr>{/each}</tbody>
        </table>
      </details>
    {/if}
  </div>

  <div class="card">
    <div class="row wrap"><h3 class="grow" style="margin:0">My mesh in numbers</h3>
      <label class="inline">Period<select bind:value={days}>{#each PERIOD as [d, label] (d)}<option value={d}>{t(label)}</option>{/each}</select></label></div>
    {#if mine}
      <div class="mesh-card">
        <div class="mc-title">My mesh</div><div class="mc-period">{periodText}</div>
        <div class="mc-grid">{#each lines() as [k, v] (k)}<div><div class="mc-k">{k}</div><div class="mc-v" translate="no">{v}</div></div>{/each}</div>
      </div>
      <div class="row wrap"><button onclick={download}>Download as a picture</button><span class="small soft grow">Worked out from what MeshFu keeps (Settings, History). Nothing is sent anywhere: the picture is made in this browser, to share if you want.</span></div>
    {/if}
  </div>
</div>

<style>
  /* the pane's own frame, as the other panes have it: room around the edges, and it scrolls (it had neither) */
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; }
  .wrap { flex-wrap: wrap; gap: 0.5em; align-items: flex-end; }
  .pick { display: flex; flex-wrap: wrap; gap: 0.3em 1em; margin: 0.3em 0; }
  .tick { display: inline-flex; gap: 0.35em; align-items: center; margin: 0; color: var(--ink); }
  .tick input { width: auto; }
  .inline { display: inline-flex; gap: 0.4em; align-items: center; margin: 0; }
  .inline select { width: auto; }
  .result { margin-top: 0.8em; border-top: 1px solid var(--line); padding-top: 0.6em; }
  .big { font-size: 1.15em; font-weight: 600; margin: 0.2em 0; }
  .ok { color: var(--ok); } .bad { color: var(--bad); }
  .linkish { background: none; border: 0; padding: 0; color: var(--accent); text-decoration: underline; }
  .narrow { display: none; } .lbl { display: none; }
  .nt { width: 100%; border-collapse: collapse; margin: 0.3em 0 0.6em; }
  .nt td, .nt :global(th) { text-align: left; padding: 0.2em 0.5em 0.2em 0; border-bottom: 1px solid var(--line); vertical-align: top; }
  .mesh-card { border-radius: 14px; padding: 1.1em 1.2em; margin: 0.6em 0; color: #fff; background: linear-gradient(135deg, #1f6fd0, #0b8a6f); max-width: 34em; }
  .mc-title { font-size: 1.6em; font-weight: 700; } .mc-period { opacity: 0.85; margin-bottom: 0.6em; }
  .mc-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(13em, 1fr)); gap: 0.6em 1.2em; }
  .mc-k { opacity: 0.85; font-size: 0.9em; } .mc-v { font-weight: 700; font-size: 1.1em; overflow-wrap: anywhere; }
  @media (max-width: 640px) {
    .narrow { display: flex; } .lbl { display: inline; color: var(--soft); }
    .nt thead { display: none; }
    .nt, .nt tbody, .nt tr, .nt td { display: block; width: auto; }
    .nt tr { border-bottom: 1px solid var(--line); padding: 0.35em 0; }
    .nt td { border: 0; padding: 0.05em 0; }
    .nt td.n { font-weight: 600; }
  }
</style>
