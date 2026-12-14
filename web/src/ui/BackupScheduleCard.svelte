<script lang="ts">
  // Scheduled backups with a restore test (services/backup_schedule.py), for Settings, Server: when, where to
  // (a folder such as a USB disk, or another MeshFu server), how the last one went, and backups other servers left here.
  import { onMount } from 'svelte'
  import { attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let v = $state<any>(null), d = $state<any>({}), token = $state(''), newKey = $state(''), seen = $state(''), busy = $state(false)
  async function load() { v = await attempt(() => api('/api/backup-schedule')); if (v) d = { ...v.conf } }
  onMount(load)
  async function save(keys: string[], done = 'Saved.') {
    const body: any = Object.fromEntries(keys.map((k) => [k, d[k]]))
    if (keys.includes('server_url') && token) body.server_token = token
    const r = await attempt(() => api('/api/backup-schedule', 'PUT', body))
    if (r) { v = r; d = { ...r.conf }; token = ''; say(done) } else load()
  }
  async function now() { busy = true; const s = await attempt(() => api('/api/backup-schedule/run', 'POST')); busy = false; if (s) { say(s.ok ? 'Backup created and verified.' : s.error); load() } }
  async function key() { if (v?.has_receive_key && !confirm('Make a new receiving key? Servers using the old one can no longer leave backups here.')) return; const r = await attempt(() => api('/api/backup-schedule/receive-key', 'POST')); if (r) { newKey = r.key; load() } }
  async function finger() { const r = await attempt(() => api('/api/backup-schedule/fingerprint', 'POST', { url: d.server_url })); if (r) seen = r.fingerprint }
  const size = (n: number) => (!n ? '' : n < 1048576 ? Math.round(n / 1024) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB')
  const when = (t: number) => (t ? new Date(t * 1000).toLocaleString() : '')
  const EVERY: Record<number, string> = { 6: 'Every 6 hours', 12: 'Every 12 hours', 24: 'Each day', 168: 'Each week' }
  const s = $derived(v?.status || {})
  const got = sorter<any>('backups-received', {
    from: { label: 'From', get: (r) => r.from },
    count: { label: 'Kept', get: (r) => r.count, kind: 'number' },
    t: { label: 'Last backup', get: (r) => r.t, kind: 'time' },
    size: { label: 'Size', get: (r) => r.bytes, kind: 'number' },
  }, 't')
</script>

<div class="card">
  <h3>Scheduled backups</h3>
  <p class="small soft">A copy of the whole install (accounts, radios, messages, settings and keys) made on a schedule, put back into a scratch folder to prove it can be restored, then kept on a USB disk or another MeshFu server. The copy holds keys and password hashes: keep where it goes as safe as a key.</p>
  {#if v}
    <label class="row pick"><input type="checkbox" bind:checked={d.on} onchange={() => save(['on', 'every_h', 'at', 'target', 'folder'], d.on ? 'Backups enabled.' : 'Backups disabled.')} style="width:auto" /> Scheduled backups</label>
    <div class="row wrap">
      <select bind:value={d.every_h} onchange={() => save(['every_h'])} style="width:auto" aria-label="How often">{#each v.every as e (e)}<option value={e}>{EVERY[e]}</option>{/each}</select>
      {#if d.every_h >= 24}<label class="row" style="margin:0">at <input type="time" bind:value={d.at} onchange={() => save(['at'])} style="width:auto" /></label>{/if}
      <label class="row" style="margin:0">keep the newest <input type="number" min="1" max="100" bind:value={d.keep} onchange={() => save(['keep'])} style="width:4.5em" /></label>
    </div>
    <div class="row wrap" role="radiogroup" aria-label="Backup location">
      <label class="row" style="margin:0"><input type="radio" bind:group={d.target} value="folder" onchange={() => save(['target'])} style="width:auto" /> A folder on this server, such as a USB disk</label>
      <label class="row" style="margin:0"><input type="radio" bind:group={d.target} value="server" onchange={() => save(['target'])} style="width:auto" /> Another MeshFu server</label>
    </div>
    {#if d.target === 'folder'}
      <form class="row wrap" onsubmit={(e) => { e.preventDefault(); save(['folder']) }}>
        <input bind:value={d.folder} placeholder="/media/usb/meshfu-backups" aria-label="Folder" style="flex:1;min-width:12em" /><button>Save</button>
      </form>
      <p class="small soft">A folder outside MeshFu's data folder, best on another disk. In a container, the disk must be passed into the container first (see the container guide).</p>
    {:else}
      <form class="col" onsubmit={(e) => { e.preventDefault(); save(['server_url', 'pin', 'from']) }}>
        <input bind:value={d.server_url} placeholder="https://192.168.1.20:8443" aria-label="The other server's address" aria-describedby="bk-https" />
        <p id="bk-https" class="small soft" style="margin:0">Use an https address.</p>
        <input bind:value={token} type="password" autocomplete="off" placeholder={d.has_token ? 'Receiving key: kept (enter a new one to change it)' : "The other server's receiving key"} aria-label="Receiving key" />
        <input bind:value={d.from} maxlength="40" placeholder="This server's name there, such as camp" aria-label="This server's name there" />
        <div class="row wrap"><input bind:value={d.pin} placeholder="Certificate fingerprint (only for a certificate of the server's own making)" aria-label="Certificate fingerprint" style="flex:1;min-width:12em" />
          {#if d.server_url?.startsWith('https://')}<button type="button" onclick={finger}>Show its fingerprint</button>{/if}</div>
        {#if seen}<p class="small">{`The server at that address shows ${seen}. Use it only if it matches the fingerprint shown on that server, under Settings, Server, Scheduled backups.`}</p>{/if}
        <div class="row"><button class="primary">Save</button></div>
      </form>
    {/if}
    <div class="row wrap" style="margin-top:0.4em"><button onclick={now} disabled={busy || s.running}>{busy || s.running ? 'Backing up…' : 'Back up now'}</button>
      {#if d.on && s.next}<span class="small soft">{`Next: ${when(s.next)}.`}</span>{/if}</div>
    {#if s.last}
      <div class="last" class:bad={!s.ok}>
        <p class="small"><strong>{s.ok ? 'Last backup: saved.' : 'Last backup: failed.'}</strong> {`${when(s.last)}${s.bytes ? ', ' + size(s.bytes) : ''}.`}</p>
        {#if s.test}<p class="small">{s.test.ok ? 'Restore test passed.' : 'Restore test failed.'} {s.test.said}</p>{/if}
        {#if s.error}<p class="small">{s.error}</p>{/if}
        {#if s.note === 'same_disk'}<p class="small soft">That folder is on the same disk as MeshFu's data: a failing disk would take both. A USB disk or another server is safer.</p>{/if}
      </div>
    {/if}

    <h4>Backups from other servers</h4>
    <label class="row pick"><input type="checkbox" bind:checked={d.receive} onchange={() => save(['receive', 'receive_keep'], d.receive ? 'This server now takes backups from servers with its receiving key.' : 'This server no longer takes backups.')} style="width:auto" /> Take backups from other MeshFu servers</label>
    {#if d.receive}
      <div class="row wrap">
        <button onclick={key}>{v.has_receive_key ? 'Generate new receiving key' : 'Generate receiving key'}</button>
        <label class="row" style="margin:0">keep the newest <input type="number" min="1" max="30" bind:value={d.receive_keep} onchange={() => save(['receive_keep'])} style="width:4.5em" /> from each</label>
      </div>
      {#if v.fingerprint}<p class="small soft">{`This server's certificate fingerprint, for the other server to check it by: ${v.fingerprint}`}</p>{/if}
      {#if newKey}<p class="small">Receiving key (shown once; it lets its holder leave backups here and nothing else):</p><input readonly value={newKey} onfocus={(e) => e.currentTarget.select()} aria-label="Receiving key" />{/if}
      {#if v.received?.length}
        <div class="row" style="margin-top:0.4em"><span class="grow small soft">Kept under received-backups in MeshFu's data folder.</span><SortPick s={got} /></div>
        {#each got.sort(v.received) as r (r.from)}
          <div class="row wrap line"><strong class="grow">{r.from}</strong><span class="small soft">{`${r.count} kept, newest ${when(r.t)}, ${size(r.bytes)}`}</span></div>
        {/each}
      {:else}<p class="small soft">None received yet.</p>{/if}
    {/if}
  {:else}<p class="soft">Loading…</p>{/if}
</div>

<style>
  .wrap { flex-wrap: wrap; gap: 0.5em; } .col { display: flex; flex-direction: column; gap: 0.4em; }
  .pick { margin: 0.3em 0; gap: 0.5em; }
  .last { margin-top: 0.5em; padding: 0.5em; border-radius: 6px; background: var(--bg); } .last.bad { border-left: 3px solid var(--bad, #c62828); }
  .line { border-top: 1px solid var(--line); padding: 0.3em 0; }
  h4 { margin: 0.9em 0 0.2em; }
</style>
