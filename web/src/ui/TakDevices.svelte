<script lang="ts">
  // TAK devices: the server part of SifuTAK (services/tak.py, "serve"). ATAK, iTAK and WinTAK connect straight to
  // MeshFu. Paused while MeshFu is connected to an external TAK server: one TAK home at a time.
  import { app, attempt, say, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'
  import TakShared from './TakShared.svelte'
  import TakGroups from './TakGroups.svelte'

  const admin = $derived(app.me.role === 'admin'), can = $derived(app.me.role !== 'viewer')
  const tak = $derived(app.tak)
  let takPort = $state<number | null>(null), device = $state('')
  // a link with a QR code for a phone: the package is fetched by scanning, instead of carrying the file over
  let link = $state<{ name: string; url: string; qr: string; until: number } | null>(null), linking = $state(false)
  async function makeLink() {
    linking = true
    link = (await attempt(() => api('/api/tak/package-link', 'POST', { name: device.trim() }))) || null
    linking = false
  }
  const takPut = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', body)); if (v) app.tak = v }
  // the devices connected now, by any of what is shown
  const deviceSort = sorter<any>('tak-devices', {
    name: { label: 'Name', get: (c) => c.callsign || '' },
    team: { label: 'Team', get: (c) => [c.team, c.role].filter(Boolean).join(', ') },
    app: { label: 'App', get: (c) => c.app || '' },
    battery: { label: 'Battery', get: (c) => (typeof c.battery === 'number' ? c.battery : null), kind: 'number' },
    peer: { label: 'Address', get: (c) => c.peer },
    since: { label: 'Connected since', get: (c) => c.since, kind: 'time' },
    last: { label: 'Last heard', get: (c) => c.last || null, kind: 'time' },
  }, 'name')
  // the shelf: files the devices sent each other through this server, and files kept here for all of them
  let shelf = $state<{ files: any[]; usage: any; note: string } | null>(null), pick = $state<HTMLInputElement>(), busy = $state(false), filesPort = $state<number | null>(null)
  const loadShelf = async () => { if (can) shelf = (await api('/api/tak/files').catch(() => null)) || shelf }
  $effect(() => { void app.tak; loadShelf() })
  const size = (n: number) => (n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB')
  const fileSort = sorter<any>('tak-files', {
    name: { label: 'Name', get: (f) => f.name },
    size: { label: 'Size', get: (f) => f.size, kind: 'number' },
    from: { label: 'From', get: (f) => f.creator || f.device || '' },
    all: { label: 'For every device', get: (f) => f.tool === 'public', kind: 'flag' },
    t: { label: 'Time', get: (f) => f.t, kind: 'time' },
  }, 't')
  async function addFile() {
    const f = pick?.files?.[0]
    if (!f) { say('Choose a file first.'); return }
    busy = true
    try {
      const r = await fetch('/api/tak/files?name=' + encodeURIComponent(f.name), { method: 'POST', body: f, credentials: 'same-origin' })
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
      say('Added. TAK devices find it in their list of the server\'s data packages.')
    } catch (e) { say((e as Error).message) }
    busy = false; if (pick) pick.value = ''; loadShelf()
  }
  // missions (Data Sync): shared folders of map items and files that devices subscribe to
  let missions = $state<{ missions: any[]; most: any } | null>(null), open = $state(''), inside = $state<{ items: any[]; files: any[] } | null>(null)
  let mName = $state(''), mText = $state(''), mWord = $state(''), mFile = $state('')
  const loadMissions = async () => {
    if (!can) return
    missions = (await api('/api/tak/missions').catch(() => null)) || missions
    if (open && !missions?.missions.some((m) => m.name === open)) { open = ''; inside = null }       // deleted meanwhile
    if (open) inside = (await api('/api/tak/missions/' + encodeURIComponent(open)).catch(() => null))
  }
  $effect(() => { void app.tak; loadMissions() })
  const missionSort = sorter<any>('tak-missions', {
    name: { label: 'Name', get: (m) => m.name },
    items: { label: 'Map items', get: (m) => m.items, kind: 'number' },
    files: { label: 'Files', get: (m) => m.files, kind: 'number' },
    subs: { label: 'Subscribers', get: (m) => m.subscribers.length, kind: 'number' },
    last: { label: 'Last change', get: (m) => m.last?.t ?? m.created ?? null, kind: 'time' },
  }, 'name')
  const itemSort = sorter<any>('tak-mission-items', {
    name: { label: 'Name', get: (i) => i.callsign || i.title || i.uid },
    type: { label: 'Type', get: (i) => i.type || '' },
    by: { label: 'Added by', get: (i) => i.by || '' },
    t: { label: 'Time', get: (i) => i.t, kind: 'time' },
  }, 't')
  const subSort = sorter<any>('tak-mission-subs', {
    name: { label: 'Device', get: (s) => s.callsign || s.uid },
    role: { label: 'Role', get: (s) => s.role || '' },
    live: { label: 'Connected', get: (s) => !!s.live, kind: 'flag' },
    since: { label: 'Since', get: (s) => s.since, kind: 'time' },
  }, 'name')
  const roleWord = (r: string) => ({ MISSION_OWNER: 'Owner', MISSION_SUBSCRIBER: 'Subscriber', MISSION_READONLY_SUBSCRIBER: 'Read only' } as Record<string, string>)[r] || r
  async function makeMission() {
    if (await attempt(() => api('/api/tak/missions', 'POST', { name: mName.trim(), description: mText.trim(), password: mWord }))) { mName = ''; mText = ''; mWord = ''; loadMissions() }
  }
  async function openMission(name: string) { open = open === name ? '' : name; inside = null; if (open) loadMissions() }
  async function removeMission(m: any) {
    if (confirm(t('Delete the mission {name}? Its subscribers are told, and its map items are no longer kept here. Its files stay among the files.', { name: m.name })) && (await attempt(() => api('/api/tak/missions/' + encodeURIComponent(m.name), 'DELETE')))) loadMissions()
  }
  async function takeOut(what: string) { if (await attempt(() => api('/api/tak/missions/' + encodeURIComponent(open) + '/content/' + encodeURIComponent(what), 'DELETE'))) loadMissions() }
  async function endSub(uid: string) { if (confirm(t('End this device\'s subscription to the mission?')) && (await attempt(() => api('/api/tak/missions/' + encodeURIComponent(open) + '/subscribers/' + encodeURIComponent(uid), 'DELETE')))) loadMissions() }
  async function putFile() {
    if (!mFile) { say('Choose a file first.'); return }
    if (await attempt(() => api('/api/tak/missions/' + encodeURIComponent(open) + '/files', 'POST', { hash: mFile }))) { mFile = ''; loadMissions() }
  }
  // enrollment: a device asks for its own certificate with a name and a one-time password; and the certificates made here
  let enroll = $state<{ people: any[]; issued: any[]; note: string } | null>(null), person = $state(''), given = $state<{ name: string; password: string; until: number } | null>(null)
  let enrollPort = $state<number | null>(null), trustLink = $state<{ url: string; qr: string; until: number } | null>(null)
  const loadEnroll = async () => { if (admin) enroll = (await api('/api/tak/enroll').catch(() => null)) || enroll }
  $effect(() => { void app.tak; loadEnroll() })
  async function addPerson() { const out = await attempt(() => api('/api/tak/enroll/people', 'POST', { name: person.trim() })); if (out) { given = out; person = ''; loadEnroll() } }
  async function removePerson(p: any) { if (confirm(t('Take {name} off the enrollment list?', { name: p.name })) && (await attempt(() => api('/api/tak/enroll/people/' + encodeURIComponent(p.name), 'DELETE')))) loadEnroll() }
  async function revoke(c: any) { if (confirm(t('Revoke the certificate of {name}? A device using it is disconnected and cannot connect again.', { name: c.name })) && (await attempt(() => api('/api/tak/certificates/' + c.serial + '/revoke', 'POST')))) loadEnroll() }
  async function makeTrustLink() { trustLink = (await attempt(() => api('/api/tak/enroll/package-link', 'POST'))) || null }
  const STATE: Record<string, string> = { waiting: 'Not enrolled yet', enrolled: 'Enrolled', expired: 'Password expired' }
  const peopleSort = sorter<any>('tak-enroll-people', {
    name: { label: 'Name', get: (p) => p.name },
    state: { label: 'State', get: (p) => STATE[p.state] || p.state },
    until: { label: 'Password valid until', get: (p) => p.until, kind: 'time' },
    used: { label: 'Enrolled', get: (p) => p.used || null, kind: 'time' },
  }, 'name')
  const certSort = sorter<any>('tak-certs', {
    name: { label: 'Name', get: (c) => c.name },
    how: { label: 'Made by', get: (c) => (c.how === 'enrollment' ? 'Enrollment' : 'Package') },
    made: { label: 'Made', get: (c) => c.made, kind: 'time' },
    until: { label: 'Valid until', get: (c) => c.until, kind: 'time' },
    revoked: { label: 'Revoked', get: (c) => !!c.revoked, kind: 'flag' },
  }, 'made')
  async function removeFile(f: any) { if (confirm(t('Remove {name} from this server?', { name: f.name })) && (await attempt(() => api('/api/tak/files/' + f.hash, 'DELETE')))) loadShelf() }
</script>

<div class="page">
  <h2 style="margin:0">TAK devices</h2>
  <p class="small soft">SifuTAK's own small TAK server. ATAK, iTAK and WinTAK connect straight to MeshFu and see each other, the mesh nodes, one chat channel and the drawings on the map. No other TAK server is needed.</p>
  {#if !tak}<p class="soft">Loading…</p>
  {:else}
    {#if tak.outside}<p class="paused">{t('MeshFu is also connected to an outside TAK server ({host}). What passes between the two is set under TAK Server, Uplink.', { host: tak.outside })}</p>{/if}
    {#if app.dark.on}<p class="bad">MeshFu is dark: TAK devices cannot connect.</p>{/if}
    <div class="card">
      <h3 style="margin-top:0">Connection</h3>
      {#if admin}
        <div class="row wrap">
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.serve.on} onchange={(e) => takPut({ serve: { on: e.currentTarget.checked, port: takPort ?? tak.serve.port } })} style="width:auto" /> Let TAK devices connect on port</label>
          <input type="number" value={takPort ?? tak.serve.port} oninput={(e) => (takPort = Number(e.currentTarget.value))} onchange={() => { if (takPort && takPort !== tak.serve.port) takPut({ serve: { port: takPort } }) }} style="width:6em" aria-label="Port for TAK devices" />
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.serve.tls} onchange={(e) => takPut({ serve: { tls: e.currentTarget.checked } })} style="width:auto" /> TLS with certificates</label>
        </div>
        <p class="small soft">With TLS enabled, only devices with a certificate issued here can connect. Without it, the connection is plain TCP, for trusted networks only.</p>
        {#if tak.serve.tls}
          <div class="row wrap small"><span>Connection package for a TAK device:</span><input bind:value={device} placeholder="Device name" style="width:12em;min-width:0" maxlength="40" aria-label="TAK device name" />
            <a class:off={!device.trim()} href={'/api/tak/package?name=' + encodeURIComponent(device.trim())} download>Download</a>
            <button onclick={makeLink} disabled={!device.trim() || linking}>Show a QR code</button></div>
          <p class="small soft">Import it in the TAK app. It contains that device's own certificate.</p>
          {#if link}
            <div class="qrbox">
              <div class="qr" aria-label="QR code">{@html link.qr}</div>
              <div class="small"><p style="margin-top:0"><strong translate="no">{link.name}</strong></p>
                <p>{t('Scan the code with the phone, open the link and save the file. Then import the file in the TAK app. The link works until {time}, and only for this device.', { time: clock(link.until) })}</p>
                <p class="soft" translate="no" style="overflow-wrap:anywhere">{link.url}</p>
                <button onclick={() => (link = null)}>Hide</button></div>
            </div>
          {/if}
        {/if}
      {/if}
      <div class="small soft">{tak.note.serve || 'Not listening for TAK devices.'}</div>
    </div>
    <div class="card">
      <div class="row"><h3 class="grow" style="margin:0">Connected devices</h3>{#if tak.clients.length > 1}<SortPick s={deviceSort} />{/if}</div>
      {#if tak.clients.length}
        <div class="scroll"><table class="small"><thead><tr><SortTh s={deviceSort} key="name" /><SortTh s={deviceSort} key="team" /><SortTh s={deviceSort} key="app" /><SortTh s={deviceSort} key="battery" /><SortTh s={deviceSort} key="peer" /><SortTh s={deviceSort} key="since" /><SortTh s={deviceSort} key="last" /></tr></thead>
          <tbody>{#each deviceSort.sort(tak.clients) as c (c.peer)}<tr><td translate="no">{c.callsign || '–'}</td><td translate="no">{[c.team, c.role].filter(Boolean).join(', ') || '–'}</td><td translate="no" title={c.device || ''}>{c.app || '–'}</td>
            <td>{typeof c.battery === 'number' ? c.battery + '%' : '–'}</td><td translate="no">{c.peer}</td><td>{clock(c.since)}</td><td>{c.last ? clock(c.last) : '–'}</td></tr>{/each}</tbody></table></div>
        <p class="small soft">A name appears once the device has reported itself. A message for one device goes to that device only; a device that connects later is given what the others last reported and placed on the map.</p>
      {:else}<p class="soft">No TAK device is connected.</p>{/if}
    </div>
    {#if admin && tak.serve.tls}
      <div class="card">
        <div class="row"><h3 class="grow" style="margin:0">Enrollment</h3>{#if (enroll?.people.length || 0) > 1}<SortPick s={peopleSort} />{/if}</div>
        <p class="small soft">With enrollment a device makes its own key and gets its certificate from this server, with a name and a one-time password from you. No file with a key in it has to be carried to the device.</p>
        <div class="row wrap small">
          <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.enroll.on} onchange={(e) => takPut({ enroll: { on: e.currentTarget.checked } })} style="width:auto" /> Let devices enroll, on port</label>
          <input type="number" value={enrollPort ?? tak.enroll.port} oninput={(e) => (enrollPort = Number(e.currentTarget.value))} onchange={() => { if (enrollPort && enrollPort !== tak.enroll.port) takPut({ enroll: { port: enrollPort } }) }} style="width:6em" aria-label="Port for enrollment" />
        </div>
        {#if tak.note.enroll}<div class="small" class:bad={tak.note.enroll.startsWith('Could not')}>{tak.note.enroll}</div>{/if}
        {#if tak.enroll.on}
          <p class="small" style="margin-bottom:0.2em"><strong>1.</strong> <span>Give each device the enrollment package. It is the same for every device and holds no key and no password.</span></p>
          <div class="row wrap small"><a href="/api/tak/enroll/package" download>Download</a><button onclick={makeTrustLink}>Show a QR code</button></div>
          {#if trustLink}
            <div class="qrbox"><div class="qr" aria-label="QR code">{@html trustLink.qr}</div>
              <div class="small"><p style="margin-top:0">{t('Scan the code with the phone, open the link and save the file. Then import the file in the TAK app. The link works until {time}.', { time: clock(trustLink.until) })}</p>
                <p class="soft" translate="no" style="overflow-wrap:anywhere">{trustLink.url}</p><button onclick={() => (trustLink = null)}>Hide</button></div></div>
          {/if}
          <p class="small" style="margin-bottom:0.2em"><strong>2.</strong> <span>Add the person. The TAK app asks for this name and password when the package is imported.</span></p>
          <div class="row wrap small"><input bind:value={person} placeholder="Name" style="width:12em;min-width:0" maxlength="40" aria-label="Name for enrollment" /><button class="primary" onclick={addPerson} disabled={!person.trim()}>Add</button></div>
          {#if given}
            <div class="given small"><p style="margin:0">{t('Password for {name}, valid until {time}. It is shown only now and works once.', { name: given.name, time: clock(given.until) })}</p>
              <p class="pw" translate="no">{given.password}</p><button onclick={() => (given = null)}>Hide</button></div>
          {/if}
          {#if enroll?.people.length}
            <div class="scroll"><table class="small"><thead><tr><SortTh s={peopleSort} key="name" /><SortTh s={peopleSort} key="state" /><SortTh s={peopleSort} key="until" /><SortTh s={peopleSort} key="used" /><th></th></tr></thead>
              <tbody>{#each peopleSort.sort(enroll.people) as p (p.name)}<tr><td translate="no">{p.name}</td><td>{STATE[p.state] || p.state}</td><td>{clock(p.until)}</td><td>{p.used ? clock(p.used) : '–'}</td>
                <td class="acts"><button onclick={() => { person = p.name; addPerson() }}>New password</button> <button class="danger" onclick={() => removePerson(p)}>Remove</button></td></tr>{/each}</tbody></table></div>
          {/if}
        {/if}
      </div>
    {/if}
    {#if admin && enroll?.issued.length}
      <div class="card">
        <div class="row"><h3 class="grow" style="margin:0">Certificates</h3>{#if enroll.issued.length > 1}<SortPick s={certSort} />{/if}</div>
        <p class="small soft">Every device certificate made here, by a package or by enrollment. Revoke one when a device is lost: it is disconnected and cannot connect again.</p>
        <div class="scroll"><table class="small"><thead><tr><SortTh s={certSort} key="name" /><SortTh s={certSort} key="how" /><SortTh s={certSort} key="made" /><SortTh s={certSort} key="until" /><SortTh s={certSort} key="revoked" /><th></th></tr></thead>
          <tbody>{#each certSort.sort(enroll.issued) as c (c.serial)}<tr class:gone={!!c.revoked}><td translate="no">{c.name}</td><td>{c.how === 'enrollment' ? 'Enrollment' : 'Package'}</td><td>{clock(c.made)}</td><td>{clock(c.until)}</td>
            <td>{c.revoked ? clock(c.revoked) : 'No'}</td><td class="acts">{#if !c.revoked}<button class="danger" onclick={() => revoke(c)}>Revoke</button>{/if}</td></tr>{/each}</tbody></table></div>
      </div>
    {/if}
    {#if can}
      <div class="card">
        <div class="row"><h3 class="grow" style="margin:0">Files</h3>{#if (shelf?.files.length || 0) > 1}<SortPick s={fileSort} />{/if}</div>
        <p class="small soft">A file, photo or data package that one device sends another through this server is kept here, and a file added here is offered to every device. Files are removed after {shelf?.usage.keep_days ?? 30} days.</p>
        {#if admin}
          <div class="row wrap small">
            <label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" checked={tak.files.on} onchange={(e) => takPut({ files: { on: e.currentTarget.checked } })} style="width:auto" /> Take files from devices, on port</label>
            <input type="number" value={filesPort ?? tak.files.port_now} oninput={(e) => (filesPort = Number(e.currentTarget.value))} onchange={() => { if (filesPort && filesPort !== tak.files.port_now) takPut({ files: tak.serve.tls ? { port: filesPort } : { plain_port: filesPort } }) }} style="width:6em" aria-label="Port for files" />
          </div>
          <p class="small soft">TAK apps look for files on port 8443 with TLS and on port 8080 without it. Another port must also be set in each device's app.</p>
        {/if}
        {#if tak.note.files}<div class="small" class:bad={tak.note.files.startsWith('Could not')}>{tak.note.files}</div>{/if}
        {#if shelf?.files.length}
          <div class="scroll"><table class="small"><thead><tr><SortTh s={fileSort} key="name" /><SortTh s={fileSort} key="size" /><SortTh s={fileSort} key="from" /><SortTh s={fileSort} key="all" /><SortTh s={fileSort} key="t" /><th></th></tr></thead>
            <tbody>{#each fileSort.sort(shelf.files) as f (f.hash)}<tr><td translate="no" style="overflow-wrap:anywhere">{f.name}</td><td>{size(f.size)}</td><td translate="no">{f.creator || f.device || '–'}</td><td>{f.tool === 'public' ? 'Yes' : 'No'}</td><td>{clock(f.t)}</td>
              <td class="acts"><a href={'/api/tak/files/' + f.hash} download={f.name}>Download</a>{#if admin} <button class="danger" onclick={() => removeFile(f)}>Remove</button>{/if}</td></tr>{/each}</tbody></table></div>
          <p class="small soft">{t('{n} files, {used} of {most} used.', { n: shelf.usage.files, used: size(shelf.usage.bytes), most: size(shelf.usage.most_bytes) })}</p>
        {:else}<p class="soft">No files yet.</p>{/if}
        <div class="row wrap small"><span>Add a file for every device:</span><input type="file" bind:this={pick} style="width:auto;max-width:100%" /><button onclick={addFile} disabled={busy}>Add</button></div>
      </div>
      <div class="card">
        <div class="row"><h3 class="grow" style="margin:0">Missions</h3>{#if (missions?.missions.length || 0) > 1}<SortPick s={missionSort} />{/if}</div>
        <p class="small soft">A mission is a shared folder of map items and files. Devices that subscribe to it in their TAK app (Data Sync) all get the same items, and a device that was away catches up when it subscribes again.</p>
        {#if missions?.missions.length}
          <div class="scroll"><table class="small"><thead><tr><SortTh s={missionSort} key="name" /><SortTh s={missionSort} key="items" /><SortTh s={missionSort} key="files" /><SortTh s={missionSort} key="subs" /><SortTh s={missionSort} key="last" /><th></th></tr></thead>
            <tbody>{#each missionSort.sort(missions.missions) as m (m.name)}<tr><td translate="no" style="overflow-wrap:anywhere">{m.name}{#if m.protected} 🔒{/if}</td><td>{m.items}</td><td>{m.files}</td><td>{m.subscribers.length}</td><td>{m.last ? clock(m.last.t) : clock(m.created)}</td>
              <td class="acts"><button onclick={() => openMission(m.name)}>{open === m.name ? 'Close' : 'Open'}</button>{#if admin} <button class="danger" onclick={() => removeMission(m)}>Delete</button>{/if}</td></tr>{/each}</tbody></table></div>
        {:else}<p class="soft">No missions yet.</p>{/if}
        {#if open && inside}
          {@const m = missions?.missions.find((x) => x.name === open)}
          <div class="inside">
            <h4 translate="no" style="margin:0.2em 0">{open}</h4>
            {#if m?.description}<p class="small" translate="no">{m.description}</p>{/if}
            <div class="row"><h4 class="grow" style="margin:0.4em 0 0.2em">Map items</h4>{#if inside.items.length > 1}<SortPick s={itemSort} />{/if}</div>
            {#if inside.items.length}
              <div class="scroll"><table class="small"><thead><tr><SortTh s={itemSort} key="name" /><SortTh s={itemSort} key="type" /><SortTh s={itemSort} key="by" /><SortTh s={itemSort} key="t" /><th></th></tr></thead>
                <tbody>{#each itemSort.sort(inside.items) as i (i.uid)}<tr><td translate="no" style="overflow-wrap:anywhere">{i.callsign || i.title || i.uid}</td><td translate="no">{i.type || '–'}</td><td translate="no">{i.by || '–'}</td><td>{clock(i.t)}</td>
                  <td class="acts"><button onclick={() => takeOut(i.uid)}>Take out</button></td></tr>{/each}</tbody></table></div>
            {:else}<p class="small soft">No map items in this mission.</p>{/if}
            <h4 style="margin:0.6em 0 0.2em">Files</h4>
            {#if inside.files.length}
              <ul class="small plain">{#each inside.files as f (f.hash)}<li><span translate="no" style="overflow-wrap:anywhere">{f.name}</span> <span class="soft">{size(f.size)}</span> <button onclick={() => takeOut(f.hash)}>Take out</button></li>{/each}</ul>
            {:else}<p class="small soft">No files in this mission.</p>{/if}
            {#if shelf?.files.length}
              <div class="row wrap small"><select bind:value={mFile} style="width:auto;max-width:100%"><option value="">Choose a file…</option>{#each shelf.files.filter((f) => !inside?.files.some((x) => x.hash === f.hash)) as f (f.hash)}<option value={f.hash}>{f.name}</option>{/each}</select><button onclick={putFile}>Add to the mission</button></div>
            {/if}
            <div class="row"><h4 class="grow" style="margin:0.6em 0 0.2em">Subscribers</h4>{#if (m?.subscribers.length || 0) > 1}<SortPick s={subSort} />{/if}</div>
            {#if m?.subscribers.length}
              <div class="scroll"><table class="small"><thead><tr><SortTh s={subSort} key="name" /><SortTh s={subSort} key="role" /><SortTh s={subSort} key="live" /><SortTh s={subSort} key="since" /><th></th></tr></thead>
                <tbody>{#each subSort.sort(m.subscribers) as s (s.uid)}<tr><td translate="no" style="overflow-wrap:anywhere">{s.callsign || s.uid}</td><td>{roleWord(s.role)}</td><td>{s.live ? 'Yes' : 'No'}</td><td>{clock(s.since)}</td>
                  <td class="acts"><button class="danger" onclick={() => endSub(s.uid)}>End subscription</button></td></tr>{/each}</tbody></table></div>
            {:else}<p class="small soft">No device has subscribed yet.</p>{/if}
          </div>
        {/if}
        <div class="row wrap small make">
          <input placeholder="Mission name" bind:value={mName} maxlength="200" style="flex:1 1 10em;min-width:0" />
          <input placeholder="Description (optional)" bind:value={mText} maxlength="500" style="flex:2 1 14em;min-width:0" />
          <input type="password" placeholder="Password to subscribe (optional)" bind:value={mWord} autocomplete="new-password" style="flex:1 1 12em;min-width:0" />
          <button onclick={makeMission} disabled={!mName.trim()}>Make a mission</button>
        </div>
      </div>
    {/if}
    {#if admin}<TakGroups />{/if}
    <TakShared />
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 50em; min-width: 0; }
  .wrap { flex-wrap: wrap; } .off { pointer-events: none; opacity: 0.5; } .bad { color: var(--bad); font-weight: 600; }
  .paused { border: 1px solid var(--line); border-left: 4px solid var(--accent); border-radius: 6px; padding: 0.6em 0.8em; margin: 0; background: color-mix(in srgb, var(--accent) 8%, transparent); }
  .given { border: 1px solid var(--accent); border-radius: 6px; padding: 0.6em 0.8em; margin: 0.5em 0; } .pw { font: 600 1.4em ui-monospace, monospace; letter-spacing: 0.06em; margin: 0.3em 0; overflow-wrap: anywhere; }
  tr.gone { opacity: 0.55; }
  .inside { border-top: 1px solid var(--line); margin-top: 0.6em; padding-top: 0.4em; min-width: 0; } .plain { list-style: none; padding: 0; margin: 0.2em 0; } .plain li { margin: 0.2em 0; }
  .make { margin-top: 0.6em; }
  .qrbox { display: flex; flex-wrap: wrap; gap: 0.8em; align-items: flex-start; margin-top: 0.5em; } .qr { width: 12em; max-width: 100%; background: #fff; border-radius: 6px; padding: 0.3em; }
  .qr :global(svg) { display: block; width: 100%; height: auto; }
  .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } table :global(th) { text-align: left; color: var(--soft); font-weight: 600; }
  table :global(th), td { padding: 0.25em 0.8em 0.25em 0; } .acts { white-space: nowrap; }
</style>
