<script lang="ts">
  import VoiceNote from './VoiceNote.svelte'
  import { askForPlugin } from '../lib/needplugin.svelte'
  // The Reticulum plugin's pane: files, pages and the node that holds messages. All of it goes through the chosen
  // Reticulum radio; nothing here reaches the internet by itself.
  import { onDestroy } from 'svelte'
  import { app, attempt, say, nodeName, ago, taps, listed, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { micron, linkTarget, linkFields, type Line } from '../lib/micron'
  import { voiceAudio, startCallAudio, stopCallAudio } from '../lib/voice.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'

  const radios = $derived(app.radios.filter((r) => r.protocol === 'reticulum'))
  let rid = $state('')
  $effect(() => { if (!radios.some((r) => r.id === rid)) rid = radios[0]?.id || '' })
  const up = $derived(radios.find((r) => r.id === rid)?.status?.state === 'connected')
  const can = $derived(app.me.role !== 'viewer')
  let view = $state<'node' | 'pages' | 'files' | 'hold' | 'rooms'>('node')
  async function setRnxRole(sel: HTMLSelectElement) {
    const role = sel.value
    if (role !== 'admin' && !confirm('Let operators, not only administrators, run commands on other Reticulum nodes? Any node that accepts this server\'s identity would run what they send, including commands that change or stop it.')) { sel.value = app.prefs?.rnx_role || 'admin'; return }
    const p = await attempt(() => api('/api/prefs', 'PUT', { rnx_role: role }))
    // the select is one-way: on failure it goes back to the stored value, so it never shows a role that was not saved
    if (p) app.prefs = p; else sel.value = app.prefs?.rnx_role || 'admin'
  }
  const call = async (method: string, args: object = {}) => (await api(`/api/radios/${rid}/call`, 'POST', { method, args })).result

  // ---- pages
  let hosts = $state<any[]>([]), at = $state<{ node: string; path: string } | null>(null), lines = $state<Line[]>([]), waiting = $state(0), trouble = $state(''), back = $state<{ node: string; path: string }[]>([])
  async function loadHosts() { if (rid && up && can) hosts = (await attempt(() => call('page_nodes'))) || [] }
  let inputs = $state<Record<string, string>>({})          // the page's input fields, sent by links that name them
  async function open(node: string, path = '/page/index.mu', keep = true, fields: Record<string, string> = {}) {
    trouble = ''
    const out = await attempt(() => call('page_ask', { node, path, ...(Object.keys(fields).length ? { fields } : {}) }))
    if (!out) return
    if (keep && at) back.push(at)
    waiting = out.ask; at = { node, path }
    if (path.startsWith('/page/')) lines = []
    if (early[out.ask]) { const d = early[out.ask]; delete early[out.ask]; got(d) }      // on a fast link the answer can be here already
  }
  function follow(link: string, spec?: string) {
    const t = at && linkTarget(link, at.node)
    if (t) open(t.node, t.path, t.path.startsWith('/page/'), linkFields(spec, inputs)); else say('This link type is not supported.')
  }
  let early: Record<number, any> = {}
  function got(d: any) {
    waiting = 0
    if (!d.ok) trouble = d.error || 'No response.'
    else if (d.file) { say(`Downloaded "${d.file.name}". Find it under Files.`); loadFiles(); at = back.pop() || at }
    else {
      lines = micron(d.text)
      inputs = Object.fromEntries(lines.flatMap((l) => l.parts.filter((p) => p.input).map((p) => [p.input!.name, p.input!.value])))
    }
  }
  // ---- files
  let files = $state<any[]>([]), peer = $state(''), note = $state(''), picker = $state<HTMLInputElement>(), sending = $state(false)
  async function loadFiles() { if (rid && up) files = (await attempt(() => api(`/api/radios/${rid}/files`))) || [] }
  const peers = $derived((app.nodes[rid] || []).filter((n) => n.node_id !== app.my[rid]?.id && listed(n)).sort((a, b) => (b.last_heard || 0) - (a.last_heard || 0)))
  async function send() {
    const f = picker?.files?.[0]
    if (!f || !peer) return
    if (f.size > 512 * 1024) { say('Files can be up to 512 KB.'); return }
    sending = true
    const bytes = new Uint8Array(await f.arrayBuffer())
    let bin = ''
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
    if (await attempt(() => api(`/api/radios/${rid}/files`, 'POST', { peer, name: f.name, data_b64: btoa(bin), text: note }))) { say('Sent. The chat shows when it is delivered.'); note = ''; if (picker) picker.value = '' }
    sending = false
  }
  const size = (n: number) => (n < 1024 ? n + ' bytes' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB')
  // ---- the holding node
  let hold = $state<any>(null), manual = $state('')
  async function loadHold() { if (rid && up && can) hold = await attempt(() => call('propagation')) }
  const choose = async (node: string | null) => { hold = (await attempt(() => call('set_propagation', { node }))) || hold }

  // ---- the node itself (MeshFu Loom)
  let node = $state<any>(null)
  async function loadNode() { if (rid && up) node = await attempt(() => call('loom_status')) }
  const admin = $derived(app.me.role === 'admin')

  $effect(() => { void rid; void up; at = null; lines = []; back = []; loadNode(); loadHosts(); loadFiles(); loadHold() })
  // ---- voice rooms (Partyline servers, through Loom's Voice plugin)
  let rooms = $state<any>(null), servers = $state<any[]>([]), srvPick = $state(''), srvAddr = $state(''), srvRoom = $state(''), roomText = $state(''), roomLog = $state<string[]>([])
  let talking = $state(false)
  let vm = $state<any>(null), vmPlaying: HTMLAudioElement | null = null, vmUrl = ''
  onDestroy(() => { vmPlaying?.pause(); if (vmUrl) URL.revokeObjectURL(vmUrl) })
  // voice needs LXST, which MeshFu may not ship: an administrator gets it here (the same dialog as Plugins, Parts to get)
  let lxst = $state<any>(null)
  $effect(() => { if (rooms && !rooms.available && app.me?.role === 'admin' && !lxst)
    api('/api/plugins/v2-components').then((d: any) => { lxst = (d.components || []).find((c: any) => c.id === 'lxst') || { installed: true } }).catch(() => {}) })
  async function getLxst() {
    const c = lxst
    const ok = await askForPlugin({ plugin: c.plugin, name: c.name, why: c.why, installed: false, available: true, about: '', kind: [], requires: [], optional: [], trust: '', source: '', mode: '',
      component: { id: c.id, version: c.version, license: c.license, license_url: c.license_url || '', site: c.site, file_type: c.file_type || '', downloadable: c.downloadable, plugin_name: c.plugin_name } })
    if (ok) { lxst = null; setTimeout(() => location.reload(), 8000) }
  }
  async function loadVm() { if (rid && up && can) vm = await attempt(() => call('voicemail_list')) }
  async function playVm(id: string) {
    const r = await fetch(`/api/radios/${rid}/voicemail/${id}`)
    if (!r.ok) return say('That message could not be played.')
    // one message's audio is kept at a time: the previous one's object URL is let go
    vmPlaying?.pause(); if (vmUrl) URL.revokeObjectURL(vmUrl)
    vmUrl = URL.createObjectURL(await r.blob()); vmPlaying = new Audio(vmUrl); vmPlaying.play(); setTimeout(loadVm, 800)
  }
  async function loadRooms() {
    if (!rid || !up || !can) return
    rooms = await attempt(() => call('rooms_status'))
    voiceAudio.inRoom = !!rooms && rooms.state && rooms.state !== 'idle'
    if (rooms?.available && !voiceAudio.inRoom) servers = (await attempt(() => call('rooms_servers'))) || []
  }
  async function joinRoom() {
    const server = srvAddr.trim().toLowerCase() || srvPick
    if (!server) return say('Choose a server, or enter its address.')
    await startCallAudio(rid)                                  // the microphone, asked while the click counts
    voiceAudio.inRoom = true
    const r = await attempt(() => call('rooms_connect', { server, room: srvRoom.trim() || null }))
    if (r) rooms = r; else voiceAudio.inRoom = false
  }
  async function leaveRoom() { await attempt(() => call('rooms_leave')); voiceAudio.inRoom = false; if (!app.call || app.call.status === 'idle') stopCallAudio(); loadRooms() }
  function ptt(down: boolean) {
    if (talking === down) return
    talking = down
    call('rooms_talk', { down }).catch(() => {})
  }
  function key(e: KeyboardEvent, down: boolean) {
    if (view !== 'rooms' || e.code !== 'Space' || e.repeat || !voiceAudio.inRoom || rooms?.mode !== 'ptt') return
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes((document.activeElement as HTMLElement)?.tagName)) return
    e.preventDefault(); ptt(down)
  }
  const here = $derived((rooms?.people || []).filter((p: any) => p.room === rooms?.room))
  $effect(() => { if (view === 'rooms') { loadRooms(); loadVm(); const t = setInterval(loadRooms, 2000); return () => clearInterval(t) } })

  const tap = (e: { radio: string | null; kind: string; data: any }) => {
    if (e.radio !== rid) return
    if (e.kind === 'page_nodes') loadHosts()
    else if (e.kind === 'files') { loadFiles(); say('File received from ' + nodeName(rid, e.data.peer)) }
    else if (e.kind === 'page') { if (e.data.ask === waiting) got(e.data); else early[e.data.ask] = e.data }
    else if (e.kind === 'voicemail') loadVm()
    else if (e.kind === 'room') { rooms = e.data.status; if (e.data.text) roomLog = [`${e.data.text.from}: ${e.data.text.text}`, ...roomLog].slice(0, 30) }
  }
  taps.add(tap)
  onDestroy(() => taps.delete(tap))

  // every list here sorts by what it shows (the room log is a live conversation and stays as it comes)
  const ifaceSort = sorter<any>('reticulum-interfaces', {
    name: { label: 'Interface', get: (i) => i.name },
    kind: { label: 'Type', get: (i) => i.kind },
    up: { label: 'Up', get: (i) => !!i.online, kind: 'flag' },
  }, 'name')
  const hostSort = sorter<any>('reticulum-pages', {
    t: { label: 'Heard', get: (h) => h.t, kind: 'time' },
    name: { label: 'Name', get: (h) => h.name },
    hops: { label: 'Hops', get: (h) => h.hops, kind: 'number' },
  }, 't')
  const fileSort = sorter<any>('reticulum-files', {
    t: { label: 'Received', get: (f) => f.t, kind: 'time' },
    name: { label: 'Name', get: (f) => f.name },
    size: { label: 'Size', get: (f) => f.size, kind: 'number' },
  }, 't')
  const vmSort = sorter<any>('reticulum-voicemail', {
    t: { label: 'Time', get: (m) => m.t, kind: 'time' },
    new: { label: 'New', get: (m) => !m.heard, kind: 'flag' },
    from: { label: 'From', get: (m) => m.name || nodeName(rid, m.from) },
    seconds: { label: 'Duration', get: (m) => m.seconds, kind: 'number' },
  }, 't')
  const roomSort = sorter<any>('reticulum-rooms', {
    name: { label: 'Room', get: (r) => r.name },
    people: { label: 'Users', get: (r) => (Array.isArray(r.people) ? r.people.length : r.people), kind: 'number' },
  }, 'name')
  const propSort = sorter<any>('reticulum-propagation', {
    t: { label: 'Heard', get: (h) => h.t, kind: 'time' },
    name: { label: 'Name', get: (h) => h.name },
    id: { label: 'Address', get: (h) => h.id },
    hops: { label: 'Hops', get: (h) => h.hops, kind: 'number' },
  }, 't')
</script>

<div class="page">
  <div class="row">
    <h2 style="margin:0">Reticulum</h2>
    {#if radios.length > 1}<select bind:value={rid} style="width:auto" aria-label="Radio">{#each radios as r}<option value={r.id}>{r.label}</option>{/each}</select>{/if}
    <span class="grow"></span>
    {#each [['node', 'Node'], ['pages', 'Pages'], ['files', 'Files'], ['hold', 'Propagation node'], ['rooms', 'Voice rooms']] as [id, title]}<button class:primary={view === id} onclick={() => (view = id as typeof view)}>{title}</button>{/each}
  </div>
  {#if !radios.length}<p class="soft">No Reticulum radio added. Add one under Radios.</p>
  {:else if !up}<p class="soft">The Reticulum radio is not connected.</p>
  {:else if view === 'node'}
    <div class="card">
      {#if node}
        <div class="row"><h3 class="grow" style="margin:0">{node.name || 'This node'}</h3>{#if node.pending_restart?.length}<span class="small warn">Changes wait for a restart on the node page.</span>{/if}</div>
        <p class="small soft">Address <code>{node.address}</code>{' · '}<span>{`MeshFu Loom ${node.version}${node.managed ? ', run by this server' : ', running elsewhere'}${node.public ? ' · on the public network' : ''}${node.transport ? ' · routes for others' : ''}`}</span></p>
        <table class="small ifaces">{#if node.interfaces.length}<thead><tr><SortTh s={ifaceSort} key="name" /><SortTh s={ifaceSort} key="kind" /><SortTh s={ifaceSort} key="up" /></tr></thead>{/if}<tbody>
          {#each ifaceSort.sort(node.interfaces) as i}<tr><td>{i.name}</td><td class="soft">{i.kind}</td><td>{i.online ? 'up' : 'down'}</td></tr>
          {:else}<tr><td class="soft">No interfaces: this node reaches nobody.</td></tr>{/each}
        </tbody></table>
        <div class="row" style="margin-top:.6em">
          {#if admin}<a class="button primary" href={`/loom/${rid}/`} target="_blank" rel="noopener">Open the node page</a>{/if}
          <button onclick={loadNode}>Refresh</button>
        </div>
        {#if admin}
          <div class="row small" style="margin-top:.6em"><span>Run commands on other Reticulum nodes (remote administration):</span>
            <select style="width:auto" value={app.prefs?.rnx_role || 'admin'} onchange={(e) => setRnxRole(e.currentTarget)} aria-label="Who may run commands on other nodes">
              <option value="admin">Administrators only</option><option value="operator">Operators and administrators</option></select></div>
          {#if app.prefs?.rnx_role === 'operator'}<p class="small warn">Warning: operators can now run commands on any node that accepts this server's identity, including commands that change or stop those nodes.</p>{/if}
        {/if}
        <p class="small soft">{admin ? 'The node page sets up interfaces (local network, public hubs, a RadioHead, LoRa boards), identities and plugins.' : 'An administrator sets up the node’s interfaces on its node page.'}</p>
      {:else}<p class="soft">Reading the node…</p>{/if}
    </div>
  {:else if view === 'pages'}
    {#if !can}<p class="soft">Reading pages requires the operator role, because each page is requested over the air.</p>{:else}
    <div class="cols">
      <div class="card hosts">
        <h3>Nodes serving pages</h3>
        {#if hosts.length}<div class="sortrow"><SortPick s={hostSort} /></div>{/if}
        {#each hostSort.sort(hosts) as h (h.id)}
          <button class="host" class:on={at?.node === h.id} onclick={() => { back = []; open(h.id, '/page/index.mu', false) }}><strong class="ellipsis" translate="no">{h.name}</strong><span class="small soft">{h.hops == null ? `heard ${ago(h.t)}` : h.hops === 1 ? `heard ${ago(h.t)} · 1 hop` : `heard ${ago(h.t)} · ${h.hops} hops`}</span></button>
        {:else}<p class="soft small">None heard yet. A node appears here after it announces itself, which can take a while.</p>{/each}
      </div>
      <div class="card reader">
        {#if at}
          <div class="row small bar"><button onclick={() => { const b = back.pop(); if (b) open(b.node, b.path, false) }} disabled={!back.length}>← Back</button>
            <button onclick={() => at && open(at.node, at.path, false)}>Reload</button><code class="grow ellipsis" translate="no">{at.node.slice(0, 8)}…{at.path}</code></div>
          {#if trouble}<p class="bad">{trouble}</p>
          {:else if waiting}<p class="soft">Requesting the page… Over a slow link this can take a minute.</p>
          {:else}
            <!-- a page written by a stranger: shown as written, never put through the page's translator -->
            <div class="mu" translate="no">
              {#each lines as l}
                {#if l.kind === 'rule'}<hr />
                {:else}
                  <div class={l.kind === 'heading' ? 'h h' + Math.min(3, l.level || 1) : 'l'} style={l.align ? `text-align:${l.align}` : ''}>
                    {#each l.parts as p}{#if p.input}<input class="fld" type={p.input.masked ? 'password' : 'text'} size={p.input.width} bind:value={inputs[p.input.name]} aria-label={p.input.name} />{:else if p.link}<button class="lnk" onclick={() => follow(p.link!, p.fields)}>{p.text}</button>{:else}<span style="{p.bold ? 'font-weight:700;' : ''}{p.italic ? 'font-style:italic;' : ''}{p.under ? 'text-decoration:underline;' : ''}{p.color ? `color:${p.color};` : ''}">{p.text}</span>{/if}{/each}{#if !l.parts.length}&nbsp;{/if}
                  </div>
                {/if}
              {/each}
            </div>
          {/if}
        {:else}<p class="soft">Select a node to read its pages. Pages are text written by other users. Their links lead only to other pages and files on Reticulum.</p>{/if}
      </div>
    </div>{/if}
  {:else if view === 'files'}
    {#if can}
      <div class="card">
        <h3>Send file</h3>
        <div class="row wrap">
          <select bind:value={peer} aria-label="To" style="width:auto;max-width:16em"><option value="">To…</option>{#each peers as n}<option value={n.node_id} translate="no">{nodeName(rid, n.node_id)}</option>{/each}</select>
          <input type="file" bind:this={picker} aria-label="File" style="width:auto" />
          <input bind:value={note} placeholder="Note (optional)" aria-label="Note" class="grow" maxlength="500" />
          <button class="primary" onclick={send} disabled={!peer || sending}>{sending ? 'Sending…' : 'Send'}</button>
        </div>
        <p class="small soft">Up to 512 KB. Over a radio link, even a small file can take minutes. The chat with that peer shows when it has been delivered.</p>
      </div>
    {/if}
    <div class="card">
      <div class="row hd"><h3 class="grow">Received and downloaded files</h3>{#if files.length}<SortPick s={fileSort} />{/if}</div>
      {#each fileSort.sort(files) as f (f.id)}
        <div class="row line"><span class="grow ellipsis" translate="no">{f.name}</span><span class="small soft">{size(f.size)} · {ago(f.t)}</span>
          {#if /^voice-note(-[0-9a-z]+)?\.(c2|ogg)$/.test(f.name)}<VoiceNote radio={rid} file={f.id} />{/if}
          <a class="button" href={`/api/radios/${rid}/files/${f.id}`} download={f.name}>Download</a>
          {#if can}<button class="danger" onclick={async () => { if (!confirm(`Delete "${f.name}"?`)) return; await attempt(() => api(`/api/radios/${rid}/files/${f.id}`, 'DELETE')); loadFiles() }}>Delete</button>{/if}</div>
      {:else}<p class="soft">No files yet.</p>{/each}
      <p class="small soft">Files from other users are untrusted. They are saved exactly as received and never opened here. Treat them as you would an attachment from a stranger.</p>
    </div>
  {:else if view === 'rooms'}
    {#if !can}<p class="soft">Voice rooms require the operator role.</p>
    {:else if rooms && !rooms.available}<p class="soft">{rooms.why}</p>
      {#if lxst && !lxst.installed && app.me?.role === 'admin'}<button class="primary" onclick={getLxst}>Get LXST</button>{/if}
    {:else}
    {#if vm && (vm.settings?.on || vm.messages?.length)}
      <div class="card">
        <div class="row hd"><h3 class="grow">Voicemail</h3>{#if vm.messages?.length}<SortPick s={vmSort} />{/if}</div>
        {#each vmSort.sort(vm.messages || []) as m (m.id)}
          <div class="row line"><span class="grow">{clock(m.t)}{m.heard ? '' : ' · new'} · <span translate="no">{m.name || nodeName(rid, m.from)}</span> · {m.seconds} s</span>
            <button onclick={() => playVm(m.id)}>Play</button>
            <button class="danger" onclick={async () => { if (confirm('Delete this message?')) { await attempt(() => call('voicemail_delete', { mid: m.id })); loadVm() } }}>Delete</button></div>
        {:else}<p class="small soft">No messages. Voicemail answers calls nobody takes; it is set up on the node page (Voice).</p>{/each}
      </div>
    {/if}
    <div class="card">
      {#if !voiceAudio.inRoom}
        <h3>Voice rooms</h3>
        <p class="small soft">Partyline servers: group voice, like a radio net. They need a link of more than about 6 kbit/s, so not a slow LoRa setting.</p>
        <div class="row wrap"><select bind:value={srvPick} class="grow" aria-label="Server"><option value="">Servers heard…</option>{#each servers as x (x.hash)}<option value={x.hash} translate="no">{x.name || x.hash.slice(0, 8)}{x.hops != null ? ` · ${x.hops} hops` : ''}{x.password ? ' 🔒' : ''}</option>{/each}</select>
          <input bind:value={srvAddr} placeholder="or the server's address" maxlength="32" aria-label="Server address" />
          <input bind:value={srvRoom} placeholder="room (optional)" aria-label="Room" style="width:9em" /><button class="primary" onclick={joinRoom}>Join</button></div>
      {:else}
        <div class="row wrap"><h3 class="grow" style="margin:0"><span translate="no">{rooms?.server_name || rooms?.server}</span>{rooms?.state !== 'connected' ? ` (${rooms?.state})` : ''}</h3>
          <select value={rooms?.mode} onchange={async (e) => { rooms = await attempt(() => call('rooms_mode', { mode: e.currentTarget.value })) }} aria-label="How to talk" style="width:auto">
            <option value="ptt">Push to talk</option><option value="vox">When I speak</option><option value="open">Open microphone</option></select>
          <label class="row"><input type="checkbox" checked={rooms?.muted} onchange={(e) => attempt(() => call('rooms_mute', { muted: e.currentTarget.checked }))} style="width:auto" /> Mute</label>
          <button class="danger" onclick={leaveRoom}>Leave</button></div>
        {#if rooms?.motd}<p class="small soft" translate="no">{rooms.motd}</p>{/if}
        {#if rooms?.mode === 'ptt'}<div class="row"><button class="ptt" class:on={talking} onpointerdown={(e) => { e.preventDefault(); ptt(true) }} onpointerup={() => ptt(false)} onpointerleave={() => ptt(false)}>Hold to talk</button>
          <span class="small soft">or hold the space bar</span>{#if rooms?.transmitting}<span class="small on-air">● on the air</span>{/if}</div>{/if}
        <table class="small"><thead><tr><SortTh s={roomSort} key="name" /><SortTh s={roomSort} key="people" /><th></th></tr></thead><tbody>
          {#each roomSort.sort(rooms?.rooms || []) as r (r.id)}<tr><td><span translate="no">{#if r.id === rooms.room}<b>{r.name}</b>{:else}{r.name}{/if}</span>{r.locked ? ' 🔒' : ''} <span class="soft">{r.profile}</span></td><td>{r.people}</td>
            <td>{#if r.id === rooms.room}You are here{:else}<button onclick={async () => { await attempt(() => call('rooms_move', { room: r.name })); loadRooms() }}>Go here</button>{/if}</td></tr>{/each}
        </tbody></table>
        <p class="small"><b>Here:</b> {#each here as p, i (p.id)}{i ? ', ' : ''}<span class:on-air={p.talking}>{p.talking ? '🔊 ' : ''}<span translate="no">{p.name}</span>{p.me ? ' (you)' : ''}{p.muted ? ' 🔇' : ''}</span>{:else}Nobody{/each}</p>
        <form class="row" onsubmit={async (e) => { e.preventDefault(); if (roomText.trim()) { await attempt(() => call('rooms_say', { text: roomText.trim() })); roomText = '' } }}>
          <input bind:value={roomText} placeholder="A text message to the room" maxlength="500" class="grow" aria-label="Text to the room" /><button>Send</button></form>
        {#each roomLog as l}<div class="small soft" translate="no">{l}</div>{/each}
        {#if rooms?.error}<p class="small" style="color:var(--bad, #c0392b)">{rooms.error}</p>{/if}
        {#if voiceAudio.error}<p class="small" style="color:var(--bad, #c0392b)">{voiceAudio.error}</p>{/if}
      {/if}
    </div>{/if}
  {:else}
    {#if !can}<p class="soft">This requires the operator role.</p>{:else}
    <div class="card">
      <h3>Propagation node</h3>
      <p class="small soft">A propagation node stores messages for peers that are offline, and each peer retrieves its messages later. Use "Sync now" to retrieve messages waiting for this radio.</p>
      <p>{#if hold?.node}Selected: <code>{hold.node}</code> <button onclick={() => choose(null)}>Clear</button> <button class="primary" onclick={async () => { const t = await attempt(() => call('sync')); if (t) say(t) }}>Sync now</button>{:else}<span class="soft">None selected. Messages to offline peers will fail.</span>{/if}</p>
      {#if hold?.heard?.length}<div class="row"><span class="grow"></span><SortPick s={propSort} /></div>{/if}
      {#each propSort.sort(hold?.heard || []) as h (h.id)}
        <div class="row line"><span class="grow ellipsis"><span translate="no">{h.name}</span> <code class="small soft">{h.id.slice(0, 12)}…</code></span><span class="small soft">heard {ago(h.t)}{h.hops != null ? ` · ${h.hops} hops` : ''}</span>
          <button onclick={() => choose(h.id)} disabled={hold?.node === h.id}>{hold?.node === h.id ? 'Selected' : 'Select'}</button></div>
      {:else}<p class="soft small">No propagation nodes heard yet.</p>{/each}
      <form class="row" onsubmit={(e) => { e.preventDefault(); if (/^[0-9a-fA-F]{32}$/.test(manual.trim())) { choose(manual.trim().toLowerCase()); manual = '' } else say('An address is 32 hexadecimal characters.') }}>
        <input bind:value={manual} placeholder="Or enter an address" aria-label="Propagation node address" class="grow" /><button>Select</button></form>
    </div>{/if}
  {/if}
</div>

<svelte:window onkeydown={(e) => key(e, true)} onkeyup={(e) => key(e, false)} />

<style>
  .ptt { border-radius: 30px; padding: 0.7em 2em; font-size: 1.1em; user-select: none; touch-action: none; } .ptt.on { background: var(--bad); color: var(--bg); border-color: var(--bad); }
  .on-air { color: var(--ok); font-weight: 600; }
  .warn { color: color-mix(in srgb, var(--ok) 40%, var(--bad)); }
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; min-width: 0; }
  .cols { display: flex; gap: 0.8em; align-items: flex-start; flex: 1; min-height: 0; } .hosts { width: 17em; flex: none; } .reader { flex: 1; min-width: 0; }
  .host { display: flex; flex-direction: column; width: 100%; text-align: left; margin-bottom: 0.3em; } .host.on { border-color: var(--accent); }
  .bar { margin-bottom: 0.6em; }
  .mu { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 0.92em; white-space: pre-wrap; overflow-wrap: anywhere; }
  .h { font-weight: 700; margin: 0.5em 0 0.2em; } .h1 { font-size: 1.25em; } .h2 { font-size: 1.1em; }
  .lnk { border: 0; background: none; padding: 0; color: var(--accent); text-decoration: underline; font: inherit; }
  .fld { width: auto; display: inline-block; padding: 0.1em 0.3em; font: inherit; }
  .line { padding: 0.3em 0; border-bottom: 1px solid var(--line); } .wrap { flex-wrap: wrap; }
  .ifaces :global(th) { text-align: left; padding-right: 1em; } .sortrow { margin-bottom: 0.4em; } .hd { margin-bottom: 0.5em; } .hd h3 { margin: 0; }
  .button { border: 1px solid var(--line); border-radius: 6px; padding: 0.3em 0.7em; text-decoration: none; color: var(--ink); }
  @media (max-width: 800px) { .cols { flex-direction: column; } .hosts { width: 100%; } }
</style>
