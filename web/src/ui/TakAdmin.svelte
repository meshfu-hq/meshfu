<script lang="ts">
  // The TAK management plugin's pane: the TAK servers that run on this machine. Start and stop them, onboard
  // devices, manage users and certificates, read logs, take backups. Administrators only.
  import { onMount, onDestroy } from 'svelte'
  import { app, attempt, say, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  // one screen for three plugins: `base` is the plugin's own address on the server, `title` its name
  let { base, title }: { base: string; title: string } = $props()
  const admin = $derived(app.me.role === 'admin')
  let v = $state<any>(null), sid = $state(''), tab = $state<'service' | 'onboard' | 'maint'>('service'), busy = $state('')
  let status = $state<any>(null), people = $state<any>(null), health = $state<any>(null), log = $state<any>(null), logOf = $state('')
  let add = $state<Record<string, any>>({ kind: 'official', host: location.hostname, stream_port: 8089, api_port: 8443, enroll_port: 8446 }), editing = $state(false)
  let userName = $state(''), userAdmin = $state(false), ownPassword = $state(''), certName = $state(''), certAdmin = $state(false), handout = $state<any>(null)
  const server = $derived(v?.servers.find((s: any) => s.id === sid)), kindOf = $derived(server ? v.kinds[server.kind] : null), manage = $derived(!!kindOf?.manage)
  const users = $derived(!!kindOf?.users), certs = $derived(!!kindOf?.certs), needSignIn = $derived(!!kindOf?.login && !server?.signed_in)
  let adminUser = $state(''), adminPassword = $state(''), team = $state('Cyan'), device = $state('mobile')
  let joining = $state<any>(null), streams = $state<any>(null)
  const installs = $derived(!!kindOf?.install), missing = $derived(!!status?.containers?.length && status.containers.every((c: any) => c.state === 'missing'))
  // a container of the same name that MeshFu did not make (another program's): shown, and nothing here acts on it
  const other = $derived((status?.containers || []).find((c: any) => c.other)?.name || '')
  const PORTS: Record<string, string[]> = { mumble: ['Voice port', '', ''], mediamtx: ['RTSP port', 'HLS (browser) port', 'WebRTC port'] }
  const portNames = $derived(PORTS[v?.kind || ''] || ['Stream', 'Web', 'Enrollment'])
  async function install() { const out = await run('install', () => api(`${base}/${sid}/install`, 'POST', {}), 'Installed and started.'); if (out) status = out }
  async function uninstall() { if (!confirm(`Remove the container of ${server.name}? Its stored data is kept.`)) return; const out = await run('install', () => api(`${base}/${sid}/install`, 'DELETE')); if (out) status = out }
  async function loadStreams() { streams = await run('streams', () => api(`${base}/${sid}/streams`)) }
  async function announce(name: string) { await run('announce', () => api(`${base}/${sid}/streams/announce`, 'POST', { name }), 'Announced to TAK.') }
  const simple = $derived(!!kindOf?.simple), TEAMS = ['Cyan', 'Blue', 'Green', 'Yellow', 'Orange', 'Red', 'Purple', 'Magenta', 'Maroon', 'Teal', 'Dark Blue', 'Dark Green', 'Brown', 'White']
  async function signIn() { const out = await run('signin', () => api(`${base}/${sid}/sign-in`, 'POST', { user: adminUser, password: adminPassword }), 'Signed in. MeshFu keeps this sign-in encrypted.'); if (out) { adminPassword = ''; v = out; loadPeople() } }
  let timer: ReturnType<typeof setInterval>

  async function load() {
    v = (await attempt(() => api(base))) || v
    if (v?.kind) { add.kind = v.kind; const p = v.kinds[v.kind].ports; if (!v.servers.length && p.stream_port) add = { ...add, stream_port: p.stream_port, api_port: p.api_port || add.api_port, enroll_port: p.enroll_port || add.enroll_port } }
    if (v && !v.servers.some((s: any) => s.id === sid)) sid = v.servers[0]?.id || ''
    if (sid) refresh()
  }
  async function refresh() { if (sid) status = (await api(`${base}/${sid}/status`).catch(() => null)) || status }
  onMount(() => { load(); timer = setInterval(() => { if (tab === 'service' && !busy && document.visibilityState === 'visible') refresh() }, 10000) })
  onDestroy(() => clearInterval(timer))
  const run = async (what: string, job: () => Promise<any>, done = '') => { busy = what; const out = await attempt(job); busy = ''; if (out !== undefined && done) say(done); return out }

  async function control(action: string, container = '') {
    if (action !== 'start' && !confirm(container ? `${action === 'stop' ? 'Stop' : 'Restart'} ${container}?` : `${action === 'stop' ? 'Stop' : 'Restart'} ${server.name}? Connected devices are disconnected.`)) return
    const out = await run(action + container, () => api(`${base}/${sid}/control`, 'POST', { action, container: container || undefined }), action === 'stop' ? 'Stopped.' : 'Started. A TAK Server needs a minute or two before it accepts connections.')
    if (out) status = out
  }
  // editing starts from the selected server and keeps its id and containers: without them saving made a second entry
  function edit() {
    if (editing || !server) { editing = !editing; return }
    const { id, name, kind, containers, main, host, stream_port, api_port, enroll_port, ctl_port } = server
    add = { id, name, kind, containers, main, host, stream_port, api_port, enroll_port, ...(ctl_port ? { ctl_port } : {}) }; names = (containers || []).join(' '); editing = true
  }
  // a TAK server is installed by its owner: the containers are theirs to name. Empty means the names its makers use.
  let names = $state('')
  const given = () => names.split(/[\s,]+/).filter(Boolean)
  async function saveServer() {
    const id = add.id || add.kind, list = given(), was = (add.containers || []).join(' ')
    const body = v.kinds[add.kind].install ? add : { ...add, containers: list.length ? list : undefined, main: list.join(' ') !== was ? undefined : add.main }   // other names: the server picks the main one again
    if (await run('save', () => api(base, 'PUT', { server: body }), 'Saved.')) { editing = false; await load(); sid = id }
  }
  async function removeServer() { if (confirm(`Take ${server.name} off this list? The server itself is not touched.`)) { await attempt(() => api(base + '/' + sid, 'DELETE')); sid = ''; status = null; load() } }
  function open(t: typeof tab) { tab = t; handout = null; if (t === 'onboard' && (users || certs) && !needSignIn) loadPeople(); if (t === 'onboard' && v?.kind === 'mediamtx') loadStreams(); if (t === 'maint') loadHealth() }
  async function loadPeople() { people = await run('people', () => api(`${base}/${sid}/people`)) }
  async function loadHealth() { health = await run('health', () => api(`${base}/${sid}/health`)) }
  async function showLog(container: string) { logOf = container; log = await run('log', () => api(`${base}/${sid}/logs?container=${container}&lines=300`)) }
  async function addUser() {
    const out = await run('user', () => api(`${base}/${sid}/users`, 'POST', { name: userName.trim(), admin: userAdmin, ...(ownPassword ? { password: ownPassword } : {}) }))
    if (out) { handout = { ...out, password: out.password || ownPassword }; userName = ''; ownPassword = ''; loadPeople() }
  }
  async function newPassword(name: string) { if (!confirm(`Give ${name} a new password? The old one stops working.`)) return; const out = await run('user', () => api(`${base}/${sid}/users`, 'POST', { name })); if (out) handout = out }
  async function dropUser(name: string) { if (confirm(`Delete the user ${name}?`) && (await run('user', () => api(`${base}/${sid}/users/${name}`, 'DELETE'), 'Deleted.'))) loadPeople() }
  async function addCert() { if (await run('cert', () => api(`${base}/${sid}/certs`, 'POST', { name: certName.trim(), admin: certAdmin, team, device }), 'Certificate made. Download its data package and import it on the device.')) { certName = ''; loadPeople() } }
  async function certDo(name: string, action: string) {
    if (action === 'revoke' && !confirm(`Revoke the certificate ${name}? This cannot be undone.`)) return
    if (action === 'delete' && !confirm('Delete this user and its certificate?')) return
    if (await run('cert', () => api(`${base}/${sid}/certs/${name}/${action}`, 'POST', {}), 'Done.')) loadPeople()
  }
  const size = (n: number) => (n < 1048576 ? Math.round(n / 1024) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB')
  const isAdminCert = (name: string) => people?.users.some((u: any) => u.name === name && u.admin)

  // every table sorts by each column it shows. A server's parts start in the order listed (a database before
  // what needs it), so that order is a column too, and the default.
  const UNIT: Record<string, number> = { b: 1, k: 1024, m: 1048576, g: 1073741824, t: 1099511627776 }
  const amount = (s: string) => { const m = /([\d.]+)\s*([kmgt]?)i?b/i.exec(s || ''); return m ? parseFloat(m[1]) * UNIT[m[2].toLowerCase() || 'b'] : null }
  const percent = (s: string) => { const n = parseFloat(s || ''); return Number.isNaN(n) ? null : n }
  // a certificate's end as openssl writes it ("Jun  5 12:00:00 2026 GMT"), which not every browser reads by itself
  const when = (t: unknown) => {
    if (typeof t === 'number' || !t) return t ?? null
    const n = Date.parse(String(t)), m = /^(\w{3})\s+(\d+)\s+(\d+):(\d+):(\d+)\s+(\d{4})/.exec(String(t))
    return !Number.isNaN(n) ? n : m ? Date.UTC(+m[6], 'JanFebMarAprMayJunJulAugSepOctNovDec'.indexOf(m[1]) / 3, +m[2], +m[3], +m[4], +m[5]) : null
  }
  const partSort = sorter<any>('takadmin-parts', {
    order: { label: 'Start order', get: (c) => (status?.containers || []).indexOf(c), kind: 'order' },
    name: { label: 'Part', get: (c) => c.name },
    state: { label: 'State', get: (c) => c.state },
    cpu: { label: 'Processor', get: (c) => percent(c.cpu), kind: 'number' },
    mem: { label: 'Memory', get: (c) => amount(c.mem), kind: 'number' },
  }, 'order')
  const streamSort = sorter<any>('takadmin-streams', {
    name: { label: 'Name', get: (st) => st.name },
    ready: { label: 'Live', get: (st) => !!st.ready, kind: 'flag' },
    readers: { label: 'Watching', get: (st) => st.readers, kind: 'number' },
  }, 'name')
  const userSort = sorter<any>('takadmin-users', {
    name: { label: 'Name', get: (u) => u.name },
    kind: { label: 'Kind', get: (u) => (u.admin ? 'Administrator' : 'User') },
    groups: { label: 'Groups', get: (u) => u.groups.join(', ') },
  }, 'name')
  const certKind = (c: any) => (c.revoked ? 'Revoked' : isAdminCert(c.name) ? 'Administrator' : 'User')
  const certSort = sorter<any>('takadmin-certs', {
    name: { label: 'Name', get: (c) => c.name },
    kind: { label: 'Kind', get: certKind },
    until: { label: 'Good until', get: (c) => when(c.expires), kind: 'time' },
    team: { label: 'Team', get: (c) => c.team },
    device: { label: 'Device', get: (c) => (c.device === 'wintak' ? 'WinTAK' : 'Phone or tablet') },
  }, 'name')
  const clientSort = sorter<any>('takadmin-clients', {
    callsign: { label: 'Callsign', get: (c) => c.callsign },
    user: { label: 'User', get: (c) => c.user },
    team: { label: 'Team', get: (c) => c.team },
    app: { label: 'App', get: (c) => c.app },
    last: { label: 'Last report', get: (c) => c.last, kind: 'time' },
  }, 'callsign')
</script>

<div class="page">
  <h2>{title}</h2>
  {#if !admin}<p class="soft">Only administrators manage the TAK servers.</p>
  {:else if !v}<p class="soft">Loading…</p>
  {:else}
    <div class="card">
      <div class="row wrap">
        {#each v.servers as s (s.id)}<button class:primary={sid === s.id} onclick={() => { sid = s.id; status = null; people = null; health = null; log = null; handout = null; tab = 'service'; refresh() }}>{s.name}</button>{/each}
        <button onclick={edit}>{editing ? 'Cancel' : v.servers.length ? 'Change its address and ports…' : 'Add the server…'}</button>
        <span class="grow"></span>
        <label class="row small" style="margin:0">Container tool <select value={v.tool} style="width:auto" onchange={async (e) => { await attempt(() => api(base, 'PUT', { tool: e.currentTarget.value })); load() }}>{#each v.tools as tool}<option value={tool}>{tool}</option>{/each}</select></label>
      </div>
      {#if editing || !v.servers.length}
        <div class="row wrap small" style="margin-top:0.6em">
          <label class="row" style="margin:0">Address devices use <input bind:value={add.host} style="width:13em" placeholder="192.168.1.10 or tak.example.org" /></label>
          <label class="row" style="margin:0">{portNames[0]} <input type="number" bind:value={add.stream_port} style="width:6em" /></label>
          {#if portNames[1]}<label class="row" style="margin:0">{portNames[1]} <input type="number" bind:value={add.api_port} style="width:6em" /></label>{/if}
          {#if portNames[2]}<label class="row" style="margin:0">{portNames[2]} <input type="number" bind:value={add.enroll_port} style="width:6em" /></label>{/if}
          {#if !v.kinds[add.kind].install}<label class="row" style="margin:0;max-width:100%">Containers <input bind:value={names} style="width:22em;min-width:0;flex:0 1 auto" placeholder={v.kinds[add.kind].containers.join(' ')} translate="no" /></label>{/if}
          <button class="primary" onclick={saveServer} disabled={busy === 'save'}>Save</button>
        </div>
        <p class="small soft">{#if v.kinds[add.kind].install}{t('Save the address and ports, then press Install: MeshFu fetches the image and makes the container {names}.', { names: (add.containers || v.kinds[add.kind].containers).join(', ') })}{:else}{t("MeshFu does not install this server. Install it by its makers' instructions, on this machine, in containers. Enter the container names in start order, the server itself last. Left empty, the names its makers use are taken: {names}.", { names: v.kinds[add.kind].containers.join(', ') })}{/if} Saving again changes its address and ports.</p>
      {/if}
    </div>

    {#if server}
      <div class="tabs" role="tablist">
        <button role="tab" class:on={tab === 'service'} aria-selected={tab === 'service'} onclick={() => open('service')}>Service</button>
        <button role="tab" class:on={tab === 'onboard'} aria-selected={tab === 'onboard'} onclick={() => open('onboard')}>{v.kind === 'mumble' ? 'Joining' : v.kind === 'mediamtx' ? 'Streams' : 'Onboarding and users'}</button>
        <button role="tab" class:on={tab === 'maint'} aria-selected={tab === 'maint'} onclick={() => open('maint')}>Maintenance</button>
      </div>

      {#if tab === 'service'}
        <div class="card">
          <div class="row wrap">
            <h3 class="grow" style="margin:0">{server.name}: {#if !status}checking…{:else if status.running === status.of}<span class="ok">running</span>{:else if status.running === 0}<span class="bad">stopped</span>{:else}<span class="warn">{t('{running} of {of} parts running', { running: status.running, of: status.of })}</span>{/if}</h3>
            <button class="primary big" onclick={() => control('start')} disabled={!!busy || !!other || status?.running === status?.of}>{busy === 'start' ? 'Starting…' : '▶ Start'}</button>
            <button class="big" onclick={() => control('stop')} disabled={!!busy || !!other || status?.running === 0}>{busy === 'stop' ? 'Stopping…' : '■ Stop'}</button>
            <button class="big" onclick={() => control('restart')} disabled={!!busy || !!other}>{busy === 'restart' ? 'Restarting…' : '↻ Restart'}</button>
          </div>
          <p class="small soft"><span>{`Devices reach it at ${server.host || '(no address set)'}: ${portNames[0].toLowerCase()} ${server.stream_port}${portNames[1] ? `, ${portNames[1].toLowerCase()} ${server.api_port}` : ''}${portNames[2] ? `, ${portNames[2].toLowerCase()} ${server.enroll_port}` : ''}.`}</span> Stopped, it uses no processor or memory; started again, everything is as it was.</p>
          {#if other}<p class="warn">{t('A container named {name} is on this machine, and MeshFu did not make it. MeshFu leaves it alone: remove or rename it yourself to use this name.', { name: other })}</p>{/if}
          {#if installs && missing}<p><button class="primary big" onclick={install} disabled={!!busy}>{busy === 'install' ? 'Installing… (the image is fetched the first time)' : 'Install'}</button> <span class="small soft">Fetches the image from its publisher and makes the container on the ports above.</span></p>{/if}
          <div class="scroll"><table class="small">
            <thead><tr><SortTh s={partSort} key="order" /><SortTh s={partSort} key="name" /><SortTh s={partSort} key="state" /><SortTh s={partSort} key="cpu" /><SortTh s={partSort} key="mem" /><th></th></tr></thead>
            <tbody>{#each partSort.sort(status?.containers || []) as c (c.name)}
              <tr><td class="soft">{status.containers.indexOf(c) + 1}</td><td translate="no">{c.name}</td><td><span class={c.state === 'running' ? 'ok' : 'bad'}>{c.state}</span> <span class="soft">{c.status}</span></td><td>{c.cpu || '–'}</td><td>{c.mem || '–'}</td>
                <td class="row" style="gap:0.3em">{#if c.state === 'running'}<button class="mini" onclick={() => control('restart', c.name)} disabled={!!busy}>Restart</button><button class="mini" onclick={() => control('stop', c.name)} disabled={!!busy}>Stop</button>{:else if c.state !== 'missing'}<button class="mini" onclick={() => control('start', c.name)} disabled={!!busy}>Start</button>{/if}
                  <button class="mini" onclick={() => showLog(c.name)}>Log</button></td></tr>
            {/each}</tbody>
          </table></div>
          {#if app.tak?.units?.length}<p class="small"><span>{t('{n} TAK users are on the map now.', { n: app.tak.units.length })}</span> <button class="mini" onclick={() => (app.tab = 'map')}>Open the map</button></p>{/if}
        </div>
        {#if log}<div class="card"><div class="row"><h3 class="grow" style="margin:0">Log: <span translate="no">{logOf}</span></h3><button class="mini" onclick={() => showLog(logOf)}>Refresh</button><button class="mini" onclick={() => (log = null)}>Close</button></div><pre class="log" translate="no">{log.text || '(empty)'}</pre></div>{/if}

      {:else if tab === 'onboard'}
        {#if v.kind === 'mumble'}
          <div class="card">
            <h3>Joining the voice server</h3>
            {#if !joining}<p class="small">One password lets anyone with it join. It was made when MeshFu installed the server and is kept encrypted.</p>
              <button onclick={async () => (joining = await run('joining', () => api(`${base}/${sid}/joining`)))} disabled={busy === 'joining'}>Show the joining details</button>
            {:else}
              <div class="row wrap" style="align-items:flex-start">
                <img src={joining.qr} alt="QR code to join" width="200" height="200" style="background:#fff;border-radius:6px" />
                <div class="grow small">
                  <div>{`Address: ${joining.host}, port ${joining.port}`}</div>
                  <div>Password: <code translate="no">{joining.password}</code> <button class="mini" onclick={() => navigator.clipboard?.writeText(joining.password).then(() => say('Copied.'))}>Copy</button></div>
                  <p class="soft">Use any Mumble app (Mumble on a computer, Mumla on Android, Mumble on iPhone): add a server with this address, port and password, or scan the code. Each user picks their own name.</p>
                  <details><summary>For the administrator</summary><div>The "SuperUser" password, for making channels and rules from a Mumble app: <code translate="no">{joining.superuser}</code></div></details>
                  <button class="mini" onclick={() => (joining = null)}>Hide</button>
                </div>
              </div>
            {/if}
          </div>
        {:else if v.kind === 'mediamtx'}
          <div class="card">
            <div class="row"><h3 class="grow" style="margin:0">Streams</h3><button class="mini" onclick={loadStreams} disabled={busy === 'streams'}>Refresh</button></div>
            <p class="small"><span>{`A camera, drone or phone publishes to ${streams?.publish || 'rtsp://ADDRESS:PORT/NAME'}, with a name of its own in place of NAME.`}</span> Anyone on the network can then play it. Publishing and playing are open to this network: there is no password yet.</p>
            <div class="scroll"><table class="small"><thead><tr><SortTh s={streamSort} key="name" /><SortTh s={streamSort} key="ready" label="State" /><SortTh s={streamSort} key="readers" /><th>Play</th><th></th></tr></thead>
              <tbody>{#each streamSort.sort(streams?.streams || []) as st (st.name)}
                <tr><td translate="no">{st.name}</td><td>{st.ready ? 'Live' : 'Waiting'} <span class="soft" translate="no">{st.tracks.join(', ')}</span></td><td>{st.readers}</td>
                  <td class="row" style="gap:0.3em"><a class="btn mini" href={st.hls} target="_blank" rel="noreferrer">In a browser</a><button class="mini" onclick={() => navigator.clipboard?.writeText(st.rtsp).then(() => say('Copied.'))}>Copy RTSP address</button></td>
                  <td><button class="mini" onclick={() => announce(st.name)} disabled={busy === 'announce'}>Announce to TAK</button></td></tr>
              {:else}<tr><td colspan="5" class="soft">{streams ? 'Nothing is publishing now.' : 'Loading…'}</td></tr>{/each}</tbody></table></div>
            <p class="small soft">"Announce to TAK" tells the TAK devices MeshFu is connected to about the stream, so that it appears in their video lists.</p>
          </div>
        {:else if !users && !certs}<div class="card"><p><span>{t('Users and certificates of {name} are managed in its own web page for now.', { name: v.kinds[server.kind].name })}</span> MeshFu starts, stops and watches it, and connects to it as a user (TAK Server plugin).</p></div>
        {:else if needSignIn}
          <div class="card">
            <h3>{t('Sign in to {name} once', { name: v.kinds[server.kind].name })}</h3>
            <p class="small">MeshFu manages this server's users through the server's own web interface, as one of its administrators. The password is kept encrypted on this MeshFu server and is never shown again.</p>
            <div class="row wrap"><input bind:value={adminUser} placeholder="Administrator user name" style="width:14em" aria-label="Administrator user name" autocomplete="off" />
              <input bind:value={adminPassword} type="password" placeholder="Password" style="width:14em" aria-label="Administrator password" autocomplete="new-password" />
              <button class="primary" onclick={signIn} disabled={!adminUser || !adminPassword || busy === 'signin'}>{busy === 'signin' ? 'Checking…' : 'Sign in'}</button></div>
          </div>
        {:else}
          {#if handout}
            <div class="card handout">
              <div class="row"><h3 class="grow" style="margin:0">{`Share with ${handout.name}`}</h3><button class="mini" onclick={() => (handout = null)}>Done</button></div>
              <p class="small">The password is shown this once and is not kept by MeshFu.</p>
              <div class="row wrap" style="align-items:flex-start">
                {#if handout.enroll}<img src={handout.enroll.qr} alt="Enrollment QR code" width="210" height="210" style="background:#fff;border-radius:6px" />{/if}
                <div class="grow small">
                  <div>User name: <strong translate="no">{handout.name}</strong></div>
                  <div>Password: <code translate="no">{handout.password}</code> <button class="mini" onclick={() => navigator.clipboard?.writeText(handout.password).then(() => say('Copied.'))}>Copy</button></div>
                  {#if handout.enroll}<div>{`Server: ${handout.enroll.host}, enrollment port ${handout.enroll.enroll_port}, stream port ${handout.enroll.stream_port}`}</div>
                    <p class="soft">In ATAK: scan the code, or add a TAK server with this address, choose "Enroll for client certificate" and enter the user name and password. iTAK and WinTAK take the same address, user name and password.</p>{/if}
                </div>
              </div>
            </div>
          {/if}
          {#if users}<div class="card">
            <h3>Users (sign in with a password to be issued a certificate)</h3>
            <div class="scroll"><table class="small"><thead><tr><SortTh s={userSort} key="name" /><SortTh s={userSort} key="kind" /><SortTh s={userSort} key="groups" /><th></th></tr></thead>
              <tbody>{#each userSort.sort((people?.users || []).filter((u: any) => u.password)) as u (u.name)}
                <tr><td translate="no">{u.name}</td><td>{u.admin ? 'Administrator' : 'User'}</td><td translate="no">{u.groups.join(', ')}</td>
                  <td class="row" style="gap:0.3em"><button class="mini" onclick={() => newPassword(u.name)}>New password and code</button><button class="mini danger" onclick={() => dropUser(u.name)}>Delete</button></td></tr>
              {:else}<tr><td colspan="4" class="soft">{people ? 'No users with a password yet.' : 'Loading…'}</td></tr>{/each}</tbody></table></div>
            <div class="row wrap small" style="margin-top:0.6em">
              <input bind:value={userName} placeholder="User name" maxlength="40" style="width:12em" aria-label="User name" />
              <input bind:value={ownPassword} type="password" placeholder="Password (leave blank to generate one)" style="width:15em" aria-label="Password" autocomplete="new-password" />
              <label class="row" style="margin:0"><input type="checkbox" bind:checked={userAdmin} style="width:auto" /> Administrator</label>
              <button class="primary" onclick={addUser} disabled={!userName.trim() || busy === 'user'}>{busy === 'user' ? 'Working…' : 'Add user'}</button>
            </div>
          </div>{/if}
          {#if certs}<div class="card">
            <h3>{simple ? 'Users (each with a certificate and a ready-made package for one device)' : 'Certificates (a ready-made package for one device)'}</h3>
            <div class="scroll"><table class="small"><thead><tr><SortTh s={certSort} key="name" />{#if simple}<SortTh s={certSort} key="team" /><SortTh s={certSort} key="device" />{:else}<SortTh s={certSort} key="kind" /><SortTh s={certSort} key="until" />{/if}<th></th></tr></thead>
              <tbody>{#each certSort.sort(people?.certs || []) as c (c.name)}
                <tr class:off={c.revoked}><td translate="no">{c.name}</td><td>{simple ? c.team : c.revoked ? 'Revoked' : isAdminCert(c.name) ? 'Administrator' : 'User'}</td><td>{simple ? (c.device === 'wintak' ? 'WinTAK' : 'Phone or tablet') : c.expires}</td>
                  <td class="row" style="gap:0.3em">{#if simple}{#if c.package}<a class="btn mini" href={`${base}/${sid}/certs/${c.uid}/package`} download>Data package</a>{/if}<button class="mini danger" onclick={() => certDo(c.uid, 'delete')}>Delete</button>
                  {:else if !c.revoked}<a class="btn mini" href={`${base}/${sid}/certs/${c.name}/package`} download>Data package</a>
                    <button class="mini" onclick={() => certDo(c.name, isAdminCert(c.name) ? 'user' : 'admin')}>{isAdminCert(c.name) ? 'Make user' : 'Make administrator'}</button>
                    <button class="mini danger" onclick={() => certDo(c.name, 'revoke')}>Revoke</button>{/if}</td></tr>
              {:else}<tr><td colspan="4" class="soft">{people ? 'No certificates yet.' : 'Loading…'}</td></tr>{/each}</tbody></table></div>
            <div class="row wrap small" style="margin-top:0.6em">
              <input bind:value={certName} placeholder="Device or user name" maxlength="40" style="width:14em" aria-label="Certificate name" />
              {#if simple}<select bind:value={team} style="width:auto" aria-label="Team color">{#each TEAMS as tm}<option value={tm}>{tm}</option>{/each}</select>
                <select bind:value={device} style="width:auto" aria-label="Device"><option value="mobile">Phone or tablet (ATAK, iTAK)</option><option value="wintak">WinTAK</option></select>
              {:else}<label class="row" style="margin:0"><input type="checkbox" bind:checked={certAdmin} style="width:auto" /> Administrator</label>{/if}
              <button class="primary" onclick={addCert} disabled={!certName.trim() || busy === 'cert'}>{busy === 'cert' ? 'Working…' : simple ? 'Add user' : 'Create certificate'}</button>
            </div>
            <p class="small soft">A data package holds the device's certificate, the authority to trust and this server's address. Import it in ATAK, iTAK or WinTAK. A revoked certificate is refused once the server's settings name its revocation list.</p>
          </div>{/if}
        {/if}

      {:else}
        <div class="card">
          <div class="row"><h3 class="grow" style="margin:0">Health</h3><button class="mini" onclick={loadHealth} disabled={busy === 'health'}>Refresh</button></div>
          {#if !health}<p class="soft">Loading…</p>
          {:else if health.kind !== 'official' && !health.version}<p><span>{kindOf?.login ? t('Health details of {name} are in its own web page, or here once MeshFu is signed in to it (Onboarding and users).', { name: v.kinds[server.kind].name }) : t('Health details of {name} are in its own web page.', { name: v.kinds[server.kind].name })}</span> Its logs are under Service.</p>
          {:else}
            <div class="kv small"><span>Version</span><strong translate="no">{health.version || '–'}</strong>
              <span>Database</span><strong>{health.database_bytes != null ? size(health.database_bytes) : '–'}</strong>
              <span>Logs</span><strong>{health.logs_kb != null ? size(health.logs_kb * 1024) : '–'}</strong>
              <span>Free disk</span><strong>{health.disk_free_kb != null ? size(health.disk_free_kb * 1024) : '–'}</strong>
              <span>Connected devices</span><strong>{health.clients ? health.clients.length : '–'}</strong></div>
            {#each health.notes as n}<p class="small warn">{n}</p>{/each}
            {#if health.clients?.length}<div class="scroll"><table class="small"><thead><tr><SortTh s={clientSort} key="callsign" /><SortTh s={clientSort} key="user" /><SortTh s={clientSort} key="team" /><SortTh s={clientSort} key="app" /><SortTh s={clientSort} key="last" /></tr></thead>
              <tbody>{#each clientSort.sort(health.clients) as c}<tr translate="no"><td>{c.callsign}</td><td>{c.user}</td><td>{c.team}</td><td>{c.app}</td><td>{c.last ? ago(c.last / 1000) : ''}</td></tr>{/each}</tbody></table></div>{/if}
          {/if}
        </div>
        {#if manage}<div class="card">
          <h3>Backup</h3>
          <p class="small">Saves the server's certificates, keys, settings and users to this MeshFu server's backups folder. The file holds secrets: keep it somewhere safe.</p>
          <button onclick={async () => { const b = await run('backup', () => api(`${base}/${sid}/backup`, 'POST', {})); if (b) say(`Backup saved: ${b.file} (${size(b.bytes)}).`) }} disabled={busy === 'backup'}>{busy === 'backup' ? 'Working…' : 'Take a backup now'}</button>
        </div>{/if}
        <div class="card">{#if installs && !missing && !other}<button class="danger" onclick={uninstall} disabled={!!busy}>Remove the container</button> <span class="small soft">Its stored data is kept; Install makes it again.</span><br /><br />{/if}<button class="danger" onclick={removeServer}>Take this server off the list</button> <span class="small soft">The server and its data are not touched.</span></div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 64em; min-width: 0; }
  .wrap { flex-wrap: wrap; } table { width: 100%; border-collapse: collapse; margin-top: 0.5em; } table :global(th) { text-align: left; color: var(--soft); font-weight: 600; } table :global(th), td { padding: 0.3em 0.6em 0.3em 0; border-bottom: 1px solid var(--line); vertical-align: middle; }
  .big { padding: 0.5em 1.1em; font-size: 1.05em; } .ok { color: var(--ok); font-weight: 600; } .bad { color: var(--bad); font-weight: 600; } .warn { color: var(--bad); font-weight: 600; }
  .scroll { overflow-x: auto; max-width: 100%; } .scroll table { min-width: max-content; }
  .log { max-height: 50vh; overflow: auto; background: var(--bg); padding: 0.6em; border-radius: 6px; font-size: 0.8em; white-space: pre-wrap; word-break: break-all; }
  .kv { display: grid; grid-template-columns: max-content 1fr; gap: 0.2em 1em; margin: 0.5em 0; } .handout { border-color: var(--accent); } tr.off { opacity: 0.55; }
  .btn { display: inline-block; border: 1px solid var(--line); border-radius: 6px; padding: 0.1em 0.5em; text-decoration: none; color: var(--ink); }
  .tabs { display: flex; gap: 0.3em; border-bottom: 1px solid var(--line); } .tabs button { border: 0; border-bottom: 3px solid transparent; border-radius: 0; background: none; padding: 0.4em 0.8em; } .tabs button.on { border-bottom-color: var(--accent); font-weight: 600; }
</style>
