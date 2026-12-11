<script lang="ts">
  // The TAK installer (services/installer.py): what this machine can carry, and a one-press install of the lightest server.
  import { onDestroy } from 'svelte'
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let v: any = $state(null), pick = $state(''), host = $state(location.hostname), ports: any = $state(null), oports: any = $state(null), tports: any = $state(null), sending = $state(0), sendNote = $state(''), showPorts = $state(false), withData = $state(false)
  const admin = $derived(app.me.role === 'admin')
  const LABEL: Record<string, string> = { cot: 'Devices connect (plain)', cot_tls: 'Devices connect (encrypted)', packages: 'Data packages (http)', packages_tls: 'Data packages (https)', api: 'Management, this machine only' }
  const OLABEL: Record<string, string> = { web: 'Its own web page (https)', api: 'Device API (http)', api_tls: 'Device API (https)', enroll: 'Certificate enrollment', cot: 'Devices connect (plain)', cot_tls: 'Devices connect (encrypted)', mqtt: 'MQTT', local: 'Management, this machine only' }
  const TLABEL: Record<string, string> = { stream: 'Devices connect (encrypted)', api: 'Web page and device API (https)', federation: 'Federation', enroll: 'Certificate enrollment' }
  const FIT: Record<string, string> = { fits: 'Fits this machine', tight: 'Fits, with little to spare', 'too small': 'This machine is too small for it' }
  async function load() {
    const out = await api('/api/installer').catch(() => null)
    if (!out) return
    v = out
    if (!ports) ports = { ...out.fts_ports }
    if (!oports) oports = { ...out.ots_ports }
    if (!tports) tports = { ...out.official_ports }
    if (!pick) pick = out.suggested || 'existing'
  }
  $effect(() => { if (admin) load() })
  const timer = setInterval(() => { if (v?.job?.state === 'working') load() }, 3000)
  onDestroy(() => clearInterval(timer))
  const f = $derived(v?.facts)
  const chosen = $derived(v?.choices.find((c: any) => c.id === pick))
  async function install() {
    if (!confirm('Download and start FreeTAKServer on this machine now?')) return
    const job = await attempt(() => api('/api/installer/freetakserver', 'POST', { host, ports }))
    if (job) { v = { ...v, job }; say('Install started.') }
  }
  async function installOts(again = false) {
    if (!again && !confirm('Download, build and start OpenTAKServer on this machine now? It takes ten minutes or more.')) return
    const job = await attempt(() => api('/api/installer/opentakserver', 'POST', { host, ports: oports, again }))
    if (job) { v = { ...v, job, ots_missing: false }; say('Install started.') }
  }
  async function removeOts() {
    if (!confirm(withData ? 'Remove OpenTAKServer and everything it stored (accounts, certificates, missions)?' : 'Stop and remove the OpenTAKServer containers? What it stored is kept for a later start.')) return
    if (await attempt(() => api('/api/installer/opentakserver' + (withData ? '?data=true' : ''), 'DELETE'))) { say('Removed.'); load() }
  }
  function handOver(e: Event) {
    const input = e.currentTarget as HTMLInputElement, file = input.files?.[0]
    if (!file) return
    sending = 0.001; sendNote = ''
    const x = new XMLHttpRequest()                      // XMLHttpRequest, for the progress of a large file
    x.open('PUT', '/api/installer/official/file?name=' + encodeURIComponent(file.name))
    x.upload.onprogress = (p) => { if (p.lengthComputable) sending = Math.max(0.001, p.loaded / p.total) }
    x.onload = () => { sending = 0; input.value = ''; if (x.status === 200) { say('Release file received.'); load() } else { try { sendNote = JSON.parse(x.responseText).detail } catch { sendNote = 'The file was not accepted.' } } }
    x.onerror = () => { sending = 0; input.value = ''; sendNote = 'The file could not be sent.' }
    x.send(file)
  }
  async function installTak(again = false) {
    if (!again && !confirm('Build and start the TAK Server on this machine now? It takes ten minutes or more.')) return
    const job = await attempt(() => api('/api/installer/official', 'POST', { host, ports: tports, again }))
    if (job) { v = { ...v, job, official_missing: false }; say('Build started.') }
  }
  async function removeTak() {
    if (!confirm(withData ? 'Remove the TAK Server and everything it stored (users, certificates, its certificate authority, missions)? Devices enrolled with it will no longer be able to connect to a new one.' : 'Stop and remove the TAK Server containers? What it stored is kept for a later start.')) return
    if (await attempt(() => api('/api/installer/official' + (withData ? '?data=true' : ''), 'DELETE'))) { say('Removed.'); load() }
  }
  async function go() {
    const out = await attempt(() => api('/api/installer/choose', 'POST', { id: pick }))
    if (out) { app.plugins = await api('/api/plugins'); app.tab = 'plugin:' + out.plugin }
  }
  async function remove() {
    if (!confirm(withData ? 'Remove FreeTAKServer and everything it stored (users, data packages)?' : 'Remove the FreeTAKServer container? What it stored is kept for a later install.')) return
    if (await attempt(() => api('/api/installer/freetakserver' + (withData ? '?data=true' : ''), 'DELETE'))) { say('Removed.'); load() }
  }
  // the steps of an install, as they happen (oldest first) or sorted by their words
  const stepSort = sorter<any>('takinstall-steps', {
    t: { label: 'Time', get: (x) => x.t, kind: 'time' },
    text: { label: 'Step', get: (x) => x.text },
  }, 't', 'asc')
</script>

<div class="page">
  <h2>TAK installer</h2>
  {#if !admin}<p class="soft">An administrator can install a TAK server.</p>
  {:else if !v}<p class="soft">Looking at this machine…</p>
  {:else}
    <p class="small soft">MeshFu works without a TAK server. If your users use ATAK, iTAK or WinTAK, MeshFu can put a TAK server beside itself, or be pointed at one you already have. Nothing here is required, and you can come back to it at any time.</p>
    <div class="card">
      <h3>This machine</h3>
      <p><span>{`${f.cores} processor cores · ${f.memory_gb ?? '?'} GB of memory (${f.memory_free_gb ?? '?'} GB free) · ${f.disk_free_gb ?? '?'} GB of disk free`}</span> · <span translate="no">{f.machine}</span></p>
      {#if f.tool_version}<p class="small soft">Container tool: <span translate="no">{f.tool} {f.tool_version}</span>.</p>
      {:else if f.no_socket}
        <p class="small"><strong>MeshFu can't install a TAK server from here.</strong> It runs in a container that has no access to Docker on this machine (the Standard setup, the safer one). You can still connect MeshFu to a TAK server you already have.</p>
        <p class="small soft">To let MeshFu install one, give its container the machine's Docker socket (the Full setup in the container guide). Whoever can use that socket controls the machine, so do it only where MeshFu's administrators are people you would trust with that.</p>
        <p class="small"><a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/CONTAINER.md" target="_blank" rel="noopener noreferrer">Container guide</a></p>
      {:else}<p class="small bad">Docker (or Podman) does not answer, and a TAK server is installed as containers. Check that it is installed and running, and that MeshFu may use it. <span class="soft" translate="no">({f.tool}: {f.tool_error})</span></p>{/if}
    </div>
    <div class="card">
      <h3>Which TAK server</h3>
      {#each v.choices as c (c.id)}
        <label class="choice" class:on={pick === c.id}>
          <input type="radio" name="tak" value={c.id} bind:group={pick} />
          <div><strong>{c.name}</strong>{#if v.suggested === c.id} <span class="tag">Suggested for this machine</span>{/if}{#if c.installed} <span class="tag ok">Installed</span>{/if}
            <div class="small">{c.about}</div>
            {#if c.needs}<div class="small soft">Wants about {c.needs.cores} cores, {c.needs.memory_gb} GB of free memory and {c.needs.disk_gb} GB of disk. <span class:bad={c.fit === 'too small'}>{FIT[c.fit]}{c.why.length ? ': ' + c.why.join('; ') + '.' : '.'}</span></div>{/if}
          </div>
        </label>
      {/each}
      <p class="small soft">The sizes are rules of thumb from running each beside MeshFu, not the makers' own figures.</p>
    </div>
    {#if chosen}
      <div class="card">
        <h3>{chosen.name}</h3>
        {#if chosen.id === 'freetakserver'}
          {#if v.job?.kind === 'freetakserver' && v.job.state !== 'failed' || chosen.installed}
            {#if v.fts_missing && v.job?.state !== 'working'}
              <p><strong>FreeTAKServer was installed with this MeshFu, but its container is not on this machine.</strong> That is what happens when the install is carried to another machine. Its data came along with the data folder.</p>
              <label for="im">Address devices will use to reach this machine</label>
              <input id="im" bind:value={host} translate="no" style="max-width:22em" />
              <p class="small soft"><span>{`It was ${v.fts?.host || ''} before.`}</span> Devices that were given the old address need the new one.</p>
              <div class="row wrap"><button class="primary" disabled={v.dark || !f.tool_version} onclick={async () => { const job = await attempt(() => api('/api/installer/freetakserver/reinstate', 'POST', { host })); if (job) { v = { ...v, job, fts_missing: false }; say('Starting it again.') } }}>Start FreeTAKServer again here</button></div>
              <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={remove}>Forget this install</button></div>
            {:else if v.job?.state === 'working'}
              <p><strong>Installing…</strong> This takes a few minutes the first time. You can leave this page.</p>
              {#if v.job.steps.length}<div class="row"><span class="grow"></span><SortPick s={stepSort} /></div>{/if}
              {#each stepSort.sort(v.job.steps) as s (s.t)}<div class="small">✓ {s.text}</div>{/each}
            {:else}
              <p><strong>FreeTAKServer is installed and running.</strong></p>
              {#if !v.job?.server && v.fts}<p class="small">{`Devices connect to ${v.fts.host}, port ${v.fts.ports.cot} (plain) or ${v.fts.ports.cot_tls} (encrypted). Data packages: port ${v.fts.ports.packages}.`}</p>{/if}
              {#if v.job?.server}<p class="small">{`Devices connect to ${v.job.server.host}, port ${v.job.server.ports.cot} (plain) or ${v.job.server.ports.cot_tls} (encrypted). Data packages: port ${v.job.server.ports.packages}.`}</p>{/if}
              <div class="row wrap"><button class="primary" onclick={() => (app.tab = 'plugin:ftsadmin')}>Open FreeTAKServer management</button><button onclick={() => (app.tab = 'plugin:takserver')}>Connect MeshFu to it</button></div>
              <p class="small soft">Under management you add the users and devices and hand out their connection packages. To have MeshFu's nodes appear in TAK, connect MeshFu to the server under TAK Server (address 127.0.0.1, the plain port).</p>
              <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={remove}>Remove FreeTAKServer</button></div>
            {/if}
          {:else}
            {#if v.job?.state === 'failed'}<p class="bad"><strong>The install did not finish.</strong> {v.job.error}</p>{/if}
            <label for="ih">Address devices will use to reach this machine</label>
            <input id="ih" bind:value={host} placeholder="192.168.1.20 or tak.example.org" translate="no" style="max-width:22em" />
            <p class="small soft">Phones and tablets are given this address. Use the machine's address on the network they will be on.</p>
            <button class="link" onclick={() => (showPorts = !showPorts)}>{showPorts ? 'Hide the ports' : 'Show the ports'}</button>
            {#if showPorts}<div class="grid">{#each Object.keys(ports) as k (k)}<label for={'ip' + k}>{LABEL[k]}</label><input id={'ip' + k} type="number" min="1" max="65535" bind:value={ports[k]} />{/each}</div>
              <p class="small soft">Filled in with ports that are free on this machine. The usual ones are 8087, 8089, 8080, 8443 and 19023.</p>{/if}
            <div class="row" style="margin-top:0.6em"><button class="primary" disabled={!f.tool_version || v.dark || chosen.fit === 'too small' || !host.trim()} onclick={install}>Install FreeTAKServer</button></div>
            {#if v.dark}<p class="small bad">MeshFu is dark: nothing is downloaded. Go live to install.</p>{/if}
            <p class="small soft">This downloads the FreeTAK team's own image (about 1.2 GB) from the internet and starts it. What it stores is kept inside MeshFu's data folder, so it moves with MeshFu.</p>
          {/if}
        {:else if chosen.id === 'opentakserver'}
          {#if v.job?.kind === 'opentakserver' && v.job.state === 'working'}
            <p><strong>Installing…</strong> The build is the long step: ten minutes or more the first time. You can leave this page.</p>
            {#if v.job.steps.length}<div class="row"><span class="grow"></span><SortPick s={stepSort} /></div>{/if}
            {#each stepSort.sort(v.job.steps) as s (s.t)}<div class="small">✓ {s.text}</div>{/each}
          {:else if v.ots_missing}
            <p><strong>OpenTAKServer was installed with this MeshFu, but its containers are not on this machine.</strong> That is what happens when the install is carried to another machine. Its data came along with the data folder.</p>
            <label for="om">Address devices will use to reach this machine</label><input id="om" bind:value={host} translate="no" style="max-width:22em" />
            <p class="small soft">{`It was ${v.ots?.host || ''} before.`}</p>
            <div class="row wrap"><button class="primary" disabled={v.dark || !f.tool_version} onclick={() => installOts(true)}>Start OpenTAKServer again here</button></div>
            <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={removeOts}>Forget this install</button></div>
          {:else if chosen.installed}
            <p><strong>OpenTAKServer is installed and running.</strong></p>
            {#if v.job?.once}
              <div class="once"><strong>Write this down now.</strong> It is the administrator sign-in of OpenTAKServer's own web page, shown once:
                <div translate="no">User: <code>{v.job.once.user}</code> · Password: <code>{v.job.once.password}</code></div>
                <button onclick={async () => { await attempt(() => api('/api/installer/noted', 'POST')); load() }}>I have written it down</button></div>
              <p class="small soft">MeshFu keeps its own sealed copy for managing the server. The password a new server comes with was replaced by this one.</p>
            {/if}
            {#if v.ots}<p class="small">Its web page: <a href={'https://' + v.ots.host + ':' + v.ots.ports.web + '/'} target="_blank" rel="noopener" translate="no">https://{v.ots.host}:{v.ots.ports.web}/</a>. <span>{`Devices connect to ${v.ots.host}, port ${v.ots.ports.cot_tls} (encrypted) or ${v.ots.ports.cot} (plain); certificate enrollment on port ${v.ots.ports.enroll}.`}</span></p>{/if}
            <div class="row wrap"><button class="primary" onclick={() => (app.tab = 'plugin:otsadmin')}>Open OpenTAKServer management</button><button onclick={() => (app.tab = 'plugin:takserver')}>Connect MeshFu to it</button></div>
            <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={removeOts}>Remove OpenTAKServer</button></div>
          {:else}
            {#if v.job?.kind === 'opentakserver' && v.job.state === 'failed'}<p class="bad"><strong>The install did not finish.</strong> {v.job.error}</p>{/if}
            <label for="oh">Address devices will use to reach this machine</label>
            <input id="oh" bind:value={host} placeholder="192.168.1.20 or tak.example.org" translate="no" style="max-width:22em" />
            <button class="link" onclick={() => (showPorts = !showPorts)}>{showPorts ? 'Hide the ports' : 'Show the ports'}</button>
            {#if showPorts}<div class="grid">{#each Object.keys(oports) as k (k)}<label for={'op' + k}>{OLABEL[k]}</label><input id={'op' + k} type="number" min="1" max="65535" bind:value={oports[k]} />{/each}</div>
              <p class="small soft">Filled in with ports that are free on this machine. The usual ones are 443, 8080, 8443, 8446, 8088, 8089, 8883 and 8081.</p>{/if}
            <div class="row" style="margin-top:0.6em"><button class="primary" disabled={!f.tool_version || !f.data_inside || v.dark || chosen.fit === 'too small' || !host.trim()} onclick={() => installOts()}>Install OpenTAKServer {v.ots_version}</button></div>
            {#if v.dark}<p class="small bad">MeshFu is dark: nothing is downloaded. Go live to install.</p>{/if}
            {#if !f.data_inside}<p class="small bad">MeshFu could not tell where its data folder is on this machine, which this install needs.</p>{/if}
            <p class="small soft">This downloads the OpenTAKServer project's container files and its released program from the internet, builds them here, and starts eight containers. Everything it stores is kept inside MeshFu's data folder, so it moves with MeshFu. The password a new server comes with is replaced at once and the new one is shown to you once.</p>
          {/if}
        {:else if chosen.id === 'existing'}
          <p class="small">Nothing is installed. On the TAK Server screen, enter the server's address and sign in, or load the connection package you were given.</p>
          <button class="primary" onclick={go}>Open TAK Server</button>
        {:else if chosen.id === 'official'}
          {#if v.job?.kind === 'official' && v.job.state === 'working'}
            <p><strong>Building…</strong> Ten minutes or more the first time. You can leave this page.</p>
            {#if v.job.steps.length}<div class="row"><span class="grow"></span><SortPick s={stepSort} /></div>{/if}
            {#each stepSort.sort(v.job.steps) as st (st.t)}<div class="small">✓ {st.text}</div>{/each}
          {:else if v.official_missing}
            <p><strong>The TAK Server was installed with this MeshFu, but its containers are not on this machine.</strong> That is what happens when the install is carried to another machine. Its data, certificates included, came along with the data folder.</p>
            <label for="tm">Address devices will use to reach this machine</label><input id="tm" bind:value={host} translate="no" style="max-width:22em" />
            <p class="small soft">{`It was ${v.official?.host || ''} before.`}</p>
            <div class="row wrap"><button class="primary" disabled={v.dark || !f.tool_version} onclick={() => installTak(true)}>Start the TAK Server again here</button></div>
            <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={removeTak}>Forget this install</button></div>
          {:else if chosen.installed}
            <p><strong>The TAK Server is installed and running.</strong></p>
            {#if v.job?.once}
              <div class="once"><strong>Write this down now.</strong> It is the password of the certificate files this server makes, the administrator's admin.p12 first of all. Shown once:
                <div translate="no">Password: <code>{v.job.once.password}</code></div>
                <button onclick={async () => { await attempt(() => api('/api/installer/noted', 'POST')); load() }}>I have written it down</button></div>
              <p class="small soft">It replaces the password every TAK Server ships with. MeshFu keeps its own sealed copy for making further certificates.</p>
            {/if}
            {#if v.official}<p class="small">Its own web page: <span translate="no">https://{v.official.host}:{v.official.ports.api}/</span>. <span>Your browser needs the administrator certificate, from TAK Server management.</span> <span>{`Devices connect to ${v.official.host}, port ${v.official.ports.stream}; certificate enrollment on port ${v.official.ports.enroll}.`}</span></p>{/if}
            <div class="row wrap"><button class="primary" onclick={() => (app.tab = 'plugin:takadmin')}>Open TAK Server management</button><button onclick={() => (app.tab = 'plugin:takserver')}>Connect MeshFu to it</button></div>
            <div class="row wrap small" style="margin-top:0.8em"><label class="row pick"><input type="checkbox" bind:checked={withData} /> also delete what it stored</label><button class="danger" onclick={removeTak}>Remove the TAK Server</button></div>
          {:else}
            {#if v.job?.kind === 'official' && v.job.state === 'failed'}<p class="bad"><strong>The build did not finish.</strong> {v.job.error}</p>{/if}
            <p><strong>1. Get the release file from tak.gov.</strong></p>
            <p class="small">The TAK Product Center gives the server only to users with a tak.gov account. MeshFu never asks for that account: sign in there in your own browser and download the Docker release of TAK Server, a file named like takserver-docker-5.7-RELEASE-14.zip.</p>
            <a class="button" href={v.official_site} target="_blank" rel="noopener noreferrer">Open tak.gov in a new tab</a>
            <p style="margin-top:0.9em"><strong>2. Give the file to MeshFu.</strong></p>
            {#if v.official_file}<p class="small">{`Received: ${v.official_file.name} (${Math.round(v.official_file.bytes / 1e6)} MB).`}</p>{/if}
            {#if sending}<p class="small">Sending… {Math.round(sending * 100)}%</p><progress max="1" value={sending} style="width:100%"></progress>
            {:else}<label class="button filebtn">{v.official_file ? 'Choose another file…' : 'Choose the downloaded file…'}<input type="file" accept=".zip,application/zip" hidden onchange={handOver} /></label>{/if}
            {#if sendNote}<p class="small bad">{sendNote}</p>{/if}
            <p style="margin-top:0.9em"><strong>3. Build and start.</strong></p>
            <label for="th">Address devices will use to reach this machine</label>
            <input id="th" bind:value={host} placeholder="192.168.1.20 or tak.example.org" translate="no" style="max-width:22em" />
            <button class="link" onclick={() => (showPorts = !showPorts)}>{showPorts ? 'Hide the ports' : 'Show the ports'}</button>
            {#if showPorts}<div class="grid">{#each Object.keys(tports) as k (k)}<label for={'tp' + k}>{TLABEL[k]}</label><input id={'tp' + k} type="number" min="1" max="65535" bind:value={tports[k]} />{/each}</div>
              <p class="small soft">Filled in with ports that are free on this machine. The usual ones are 8089, 8443, 8444 and 8446.</p>{/if}
            <div class="row" style="margin-top:0.6em"><button class="primary" disabled={!v.official_file || !f.tool_version || !f.data_inside || v.dark || chosen.fit === 'too small' || !host.trim()} onclick={() => installTak()}>Build and start the TAK Server</button></div>
            {#if v.dark}<p class="small bad">MeshFu is dark: nothing is downloaded. Go live to install.</p>{/if}
            <p class="small soft">MeshFu builds the server's two images on this machine (this downloads their base systems from the internet), gives the install its own passwords in place of the ones every TAK Server ships with, makes its certificate authority and an administrator certificate, switches on certificate enrollment, and starts it. Everything it stores is kept inside MeshFu's data folder.</p>
          {/if}
        {/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 50em; }
  .choice { display: flex; gap: 0.7em; align-items: flex-start; border: 1px solid var(--line); border-radius: 8px; padding: 0.6em 0.8em; margin: 0.4em 0; color: var(--ink); cursor: pointer; }
  .choice.on { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); } .choice input { width: auto; margin-top: 0.3em; }
  .tag { font-size: 0.75em; border: 1px solid var(--accent); color: var(--accent); border-radius: 999px; padding: 0.05em 0.6em; margin-left: 0.3em; } .tag.ok { border-color: #2e9d4f; color: #2e9d4f; }
  .grid { display: grid; grid-template-columns: 1fr 8em; gap: 0.3em 1em; align-items: center; max-width: 26em; margin-top: 0.4em; } .grid label { margin: 0; color: var(--ink); }
  .once { border: 2px solid var(--accent); border-radius: 8px; padding: 0.6em 0.8em; margin: 0.5em 0; display: flex; flex-direction: column; gap: 0.4em; align-items: flex-start; }
  .filebtn { cursor: pointer; margin: 0; color: var(--ink); display: inline-block; }
  .link { border: 0; background: none; color: var(--accent); padding: 0; } .wrap { flex-wrap: wrap; } .pick { margin: 0; color: var(--ink); } .pick input { width: auto; }
</style>
