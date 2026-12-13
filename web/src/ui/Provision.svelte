<script lang="ts">
  // The Provisioner plugin (services/provision.py): kits, a printable sheet of QR codes, and writing a kit into a radio.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { dateText, timeText } from '../lib/prefs.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let v: any = $state(null), edit: any = $state(null), kitId = $state(''), who = $state(''), base = $state(location.origin), radio = $state(''), withTak = $state(false)   // off by default: a TAK account is made only when the admin asks for it
  let sheet: any = $state(null), busy = $state(''), wrote: any = $state(null), sheetEl: HTMLElement | undefined = $state()
  const admin = $derived(app.me.role === 'admin')
  async function load() { v = (await attempt(() => api('/api/provision'))) || v; if (v && !kitId && v.kits.length) kitId = v.kits[0].id }
  $effect(() => { if (admin) load() })
  const kit = $derived(v?.kits.find((k: any) => k.id === kitId))
  const radios = $derived(app.radios.filter((r: any) => r.status?.state === 'connected' && ['meshtastic', 'demo'].includes(r.protocol)))
  const libName = (id: number) => v.library.find((l: any) => l.id === id)?.name || '?'
  const roleName = (id: string) => (v.mesh_roles.find((r: string[]) => r[0] === id) || ['', id])[1]
  const blank = () => ({ id: '', name: '', channels: [] as number[], mesh_role: 'CLIENT', region: '', preset: '', tak: { server: '', team: 'Cyan', role: 'Team Member' }, maps: [] as string[], note: '' })
  const toggle = <T,>(list: T[], x: T, on: boolean) => (on ? [...list.filter((y) => y !== x), x] : list.filter((y) => y !== x))
  async function saveKit(e: Event) {
    e.preventDefault()
    const out = await attempt(() => api('/api/provision/kits', 'POST', edit))
    if (out) { v = out; kitId = out.kits.find((k: any) => k.name === edit.name.trim())?.id || kitId; edit = null; say('Kit saved.') }
  }
  async function makeSheet() {
    busy = 'sheet'; wrote = null
    const out = await attempt(() => api('/api/provision/sheet', 'POST', { kit: kitId, who, base, tak: withTak }))
    busy = ''
    if (out) sheet = out
  }
  async function write() {
    if (!confirm(`Write the kit "${kit.name}" into this radio? Its name, role, region, modem preset and channels are replaced.`)) return
    busy = 'write'; sheet = null
    const out = await attempt(() => api('/api/provision/write', 'POST', { kit: kitId, radio, who }))
    busy = ''
    if (out) { wrote = out; say('Written.') }
  }
  // printing: the sheet alone, in a frame of its own, so that nothing of the rest of the page comes out with it
  function print() {
    if (!sheetEl) return
    const f = document.createElement('iframe')
    f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0'
    document.body.appendChild(f)
    const d = f.contentDocument!
    d.open(); d.write(`<!DOCTYPE html><html><head><meta charset="utf-8"><title>${sheet.who}</title><style>${SHEET_CSS}</style></head><body>${sheetEl.outerHTML}</body></html>`); d.close()
    setTimeout(() => { f.contentWindow!.focus(); f.contentWindow!.print(); setTimeout(() => f.remove(), 60000) }, 300)
  }
  const SHEET_CSS = `body{margin:0;font:11pt/1.35 system-ui,sans-serif;color:#000;background:#fff}.sheet{padding:10mm;max-width:190mm}h1{font-size:18pt;margin:0}h2{font-size:12pt;margin:6mm 0 2mm;border-bottom:1px solid #000}p{margin:1mm 0}
.top{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid #000;padding-bottom:2mm}.roles{display:flex;gap:8mm;flex-wrap:wrap;margin:3mm 0}.roles div{border:1px solid #000;padding:2mm 4mm}.roles b{display:block;font-size:14pt}
.codes{display:flex;gap:8mm;flex-wrap:wrap}.code{width:56mm;break-inside:avoid}.code svg,.code img{width:52mm;height:52mm;display:block}.small{font-size:8.5pt}.warn{border:1px solid #000;padding:2mm;margin-top:6mm;font-size:8.5pt}section{break-inside:avoid}`
  const stamp = (t: number) => { const x = new Date(t * 1000); return dateText(x) + ' ' + timeText(x) }
  // the kits sort by anything their line shows
  const kitSort = sorter<any>('provision-kits', {
    name: { label: 'Name', get: (k) => k.name },
    channels: { label: 'Channels', get: (k) => k.channels.length, kind: 'number' },
    role: { label: 'Mesh role', get: (k) => roleName(k.mesh_role) },
    region: { label: 'Region', get: (k) => k.region },
    team: { label: 'TAK team', get: (k) => (k.tak.server ? k.tak.team : null) },
    takRole: { label: 'TAK role', get: (k) => (k.tak.server ? k.tak.role : null) },
    maps: { label: 'Map files', get: (k) => k.maps.length, kind: 'number' },
  }, 'name')
</script>

<div class="page">
  <h2>Provisioner</h2>
  {#if !admin}<p class="soft">An administrator prepares devices.</p>
  {:else if !v}<p class="soft">Loading…</p>
  {:else}
    <p class="small soft">Get a device ready without typing into it. A kit bundles channels, a mesh role, a TAK server and maps. Hand it over as a printed sheet of QR codes, or write it straight into a radio connected to this server. Nothing here installs firmware.</p>

    <div class="card">
      <div class="row hd"><h3 class="grow">Kits</h3>{#if v.kits.length}<SortPick s={kitSort} />{/if}</div>
      {#each kitSort.sort(v.kits) as k (k.id)}
        <div class="row line"><div class="grow"><strong translate="no">{k.name}</strong>
            <div class="small soft">{k.channels.length === 1 ? '1 channel' : `${k.channels.length} channels`} · {roleName(k.mesh_role)}{k.region ? ' · ' + k.region : ''}{k.tak.server ? ` · TAK: ${k.tak.team}, ${k.tak.role}` : ''}{k.maps.length ? (k.maps.length === 1 ? ' · 1 map file' : ` · ${k.maps.length} map files`) : ''}</div></div>
          <button onclick={() => (edit = JSON.parse(JSON.stringify(k)))}>Edit</button>
          <button class="danger" onclick={async () => { if (confirm(`Delete the kit "${k.name}"?`)) { v = (await attempt(() => api('/api/provision/kits/' + k.id, 'DELETE'))) || v; if (kitId === k.id) kitId = v.kits[0]?.id || '' } }}>Delete</button></div>
      {:else}<p class="soft">No kits yet.</p>{/each}
      {#if !edit}<button class="primary" onclick={() => (edit = blank())}>New kit</button>
      {:else}
        <form class="kit" onsubmit={saveKit}>
          <label for="kn">Name</label><input id="kn" bind:value={edit.name} maxlength="40" required placeholder="Field team" />
          <span class="lbl">Channels, in the order they go onto the device (the first is its main channel)</span>
          {#each v.library as l (l.id)}
            <label class="row pick"><input type="checkbox" checked={edit.channels.includes(l.id)} onchange={(e) => (edit.channels = toggle(edit.channels, l.id, e.currentTarget.checked))} /> <span translate="no">{l.name}</span>{#if edit.channels.includes(l.id)}<span class="small soft">· {edit.channels.indexOf(l.id) + 1}</span>{/if}</label>
          {:else}<p class="small soft">The key library is empty. Channels are added to it from a radio's channel list.</p>{/each}
          <div class="row wrap">
            <div><label for="kr">Mesh role of the device</label><select id="kr" bind:value={edit.mesh_role}>{#each v.mesh_roles as [id, t]}<option value={id}>{t}</option>{/each}</select></div>
            <div><label for="kg">Region</label><select id="kg" bind:value={edit.region}>{#each v.regions as r}<option value={r}>{r || 'Leave unchanged'}</option>{/each}</select></div>
            <div><label for="kp">Modem preset</label><select id="kp" bind:value={edit.preset}>{#each v.presets as r}<option value={r}>{r ? r.replace('_', ' ') : 'Leave unchanged'}</option>{/each}</select></div>
          </div>
          <span class="lbl">TAK</span>
          <div class="row wrap">
            <div><label for="ks">Server</label><select id="ks" bind:value={edit.tak.server}><option value="">None</option>{#each v.servers as s (s.id)}<option value={s.id}>{s.name}</option>{/each}</select></div>
            {#if edit.tak.server}
              <div><label for="kt">Team</label><select id="kt" bind:value={edit.tak.team}>{#each v.tak_teams as t}<option>{t}</option>{/each}</select></div>
              <div><label for="ko">Role</label><select id="ko" bind:value={edit.tak.role}>{#each v.tak_roles as t}<option>{t}</option>{/each}</select></div>
            {/if}
          </div>
          <span class="lbl">Map files (offline map exports made under Plan and print, Map printer)</span>
          {#each v.maps as m (m.file)}
            <label class="row pick"><input type="checkbox" checked={edit.maps.includes(m.file)} onchange={(e) => (edit.maps = toggle(edit.maps, m.file, e.currentTarget.checked))} /> <span translate="no">{m.file}</span> <span class="small soft">{Math.round(m.bytes / 1e6)} MB</span></label>
          {:else}<p class="small soft">No offline map exports yet.</p>{/each}
          <label for="ke">A line for the user (optional)</label><input id="ke" bind:value={edit.note} maxlength="200" placeholder="Charge it first. Net check-in at 1900." />
          <div class="row"><button class="primary">Save kit</button><button type="button" onclick={() => (edit = null)}>Cancel</button></div>
        </form>
      {/if}
    </div>

    {#if v.kits.length}
      <div class="card">
        <h3>Transfer a kit</h3>
        <div class="row wrap">
          <div><label for="pk">Kit</label><select id="pk" bind:value={kitId}>{#each v.kits as k (k.id)}<option value={k.id}>{k.name}</option>{/each}</select></div>
          <div class="grow"><label for="pw">For (the user's or device's name)</label><input id="pw" bind:value={who} maxlength="30" placeholder="Ann, or Relay 7" translate="no" /></div>
        </div>
        <label for="pb">Address of this MeshFu, as the device will reach it</label><input id="pb" bind:value={base} translate="no" />
        {#if kit?.tak.server}<label class="row pick"><input type="checkbox" bind:checked={withTak} /> Make a TAK account for this user and put the enrollment on the sheet</label>{/if}
        <div class="row wrap" style="margin-top:0.6em">
          <button class="primary" disabled={!who.trim() || !!busy} onclick={makeSheet}>{busy === 'sheet' ? 'Creating…' : 'Create sheet'}</button>
          <span class="soft small">or</span>
          <select bind:value={radio} aria-label="Radio connected to this server" style="width:auto"><option value="">A radio connected to this server…</option>{#each radios as r (r.id)}<option value={r.id}>{r.label || r.id}</option>{/each}</select>
          <button disabled={!radio || !who.trim() || !!busy} onclick={write}>{busy === 'write' ? 'Writing…' : 'Write into this radio'}</button>
        </div>
        <p class="small soft">A sheet holds the channel keys inside its QR codes, and a TAK sign-in when asked for: hand it only to the user it is for. Making one is recorded in the audit log. Map and TAK package links on it work for one day.</p>
        {#if wrote}<p>Written: {wrote.done.join(', ') || 'nothing needed changing'}.{#if wrote.skipped.length} Not on this kind of radio: {wrote.skipped.join(', ')}.{/if}</p>{/if}
      </div>
    {/if}

    {#if sheet}
      <div class="card">
        <div class="row"><h3 class="grow">Sheet for {sheet.who}</h3><button class="primary" onclick={print}>Print</button><button onclick={() => (sheet = null)}>Close</button></div>
        <div class="preview"><div class="sheet" bind:this={sheetEl}>
          <!-- the instructions are translated; names and values (translate="no") are printed as they are -->
          <div class="top"><h1 translate="no">{sheet.who}</h1><span class="small" translate="no">{sheet.kit} · {stamp(sheet.t)}</span></div>
          <div class="roles">
            <div><span class="small">Mesh role</span><b translate="no">{sheet.mesh.role}</b></div>
            {#if sheet.tak}<div><span class="small">TAK team</span><b translate="no">{sheet.tak.team}</b></div><div><span class="small">TAK role</span><b translate="no">{sheet.tak.role}</b></div>{/if}
            {#if sheet.mesh.region}<div><span class="small">Region</span><b translate="no">{sheet.mesh.region}</b></div>{/if}
            {#if sheet.mesh.preset}<div><span class="small">Modem preset</span><b translate="no">{sheet.mesh.preset}</b></div>{/if}
          </div>
          {#if sheet.note}<p><b translate="no">{sheet.note}</b></p>{/if}
          {#if sheet.mesh.qr}
            <section><h2>1. Mesh radio</h2>
              <div class="codes"><div class="code">{@html sheet.mesh.qr}</div>
                <div style="flex:1;min-width:60mm"><p><span>In the Meshtastic app: Channels, scan this code, and accept.</span> <span>It replaces every channel on the device with these:</span> <b translate="no">{sheet.mesh.channels.join(', ') || '—'}</b></p>
                  {#if sheet.mesh.region}<p>{t('It also sets the region to {region}.', { region: sheet.mesh.region })}</p>{/if}
                  {#if sheet.mesh.preset}<p>{t('It also sets the modem preset to {preset}.', { preset: sheet.mesh.preset })}</p>{/if}
                  <p><span>Then set the device's role by hand: Settings, Device, Role.</span> <b translate="no">{sheet.mesh.role}</b> <span>A code cannot carry the role.</span></p></div></div>
              {#if sheet.mesh.meshcore.length}<p class="small">MeshCore app instead: one code for each channel.</p><div class="codes">{#each sheet.mesh.meshcore as c}<div class="code" style="width:38mm"><div style="width:34mm">{@html c.qr.replace('<svg ', '<svg style="width:34mm;height:34mm" ')}</div><span class="small" translate="no">{c.name}</span></div>{/each}</div>{/if}
            </section>
          {/if}
          {#if sheet.tak}
            <section><h2>2. TAK <span translate="no">({sheet.tak.server})</span></h2>
              <div class="codes">
                {#if sheet.tak.enroll}<div class="code"><img src={sheet.tak.enroll.qr} alt="TAK enrollment code" /></div>{/if}
                {#if sheet.tak.package}<div class="code">{@html sheet.tak.package.qr}<span class="small">Connection package</span></div>{/if}
                <div style="flex:1;min-width:60mm"><p>{sheet.tak.how}</p><p><span>User:</span> <b translate="no">{sheet.tak.user}</b></p>
                  {#if sheet.tak.host}<p><span>Server:</span> <b translate="no">{sheet.tak.host}</b></p>{/if}
                  {#if sheet.tak.enroll}<p>{t('Ports {stream} and {enroll}.', { stream: sheet.tak.enroll.stream_port, enroll: sheet.tak.enroll.enroll_port })}</p>{/if}
                  <p><span>Team:</span> <b translate="no">{sheet.tak.team}</b> · <span>Role:</span> <b translate="no">{sheet.tak.role}</b></p></div></div>
            </section>
          {/if}
          {#if sheet.maps.length}
            <section><h2>{sheet.tak ? 3 : 2}. Maps</h2>
              <div class="codes">{#each sheet.maps as m}<div class="code">{@html m.qr}<span class="small" translate="no">{m.name}</span></div>{/each}</div>
              <p class="small"><span>Scan with the phone on the same network as MeshFu to download each file, then open it in the map app (ATAK: Import Manager).</span> <span>{t('The links work until {when}.', { when: stamp(sheet.links_until) })}</span></p>
            </section>
          {/if}
          <section><h2>MeshFu</h2><div class="codes"><div class="code" style="width:38mm"><div style="width:34mm">{@html sheet.page.qr.replace('<svg ', '<svg style="width:34mm;height:34mm" ')}</div></div><div style="flex:1"><p translate="no">{sheet.page.url}</p><p class="small">Open in a browser and sign in with the account you were given.</p></div></div></section>
          <div class="warn"><span>{sheet.tak ? 'This sheet holds the keys of the channels above and a sign-in to the TAK server.' : 'This sheet holds the keys of the channels above.'}</span> <span>Keep it like a key and destroy it once the device is set up.</span></div>
        </div></div>
      </div>
    {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 60em; }
  .hd { margin-bottom: 0.5em; } .hd h3 { margin: 0; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); } .line button { padding: 0.15em 0.6em; }
  .wrap { flex-wrap: wrap; gap: 0.8em; align-items: flex-end; } .pick { margin: 0.2em 0; color: var(--ink); } .pick input { width: auto; }
  .lbl { display: block; margin-top: 0.7em; font-size: 0.9em; opacity: 0.8; }
  .kit { border: 1px solid var(--line); border-radius: 8px; padding: 0.7em; margin-top: 0.6em; display: flex; flex-direction: column; gap: 0.25em; } .kit label { margin: 0.4em 0 0; }
  .preview { background: #fff; color: #000; border: 1px solid var(--line); border-radius: 6px; overflow: auto; margin-top: 0.6em; }
  /* the sheet as it prints (the same rules are handed to the print frame) */
  .preview :global(.sheet) { padding: 10mm; max-width: 190mm; font: 11pt/1.35 system-ui, sans-serif; }
  .preview :global(h1) { font-size: 18pt; margin: 0; } .preview :global(h2) { font-size: 12pt; margin: 6mm 0 2mm; border-bottom: 1px solid #000; color: #000; }
  .preview :global(p) { margin: 1mm 0; } .preview :global(.top) { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #000; padding-bottom: 2mm; }
  .preview :global(.roles) { display: flex; gap: 8mm; flex-wrap: wrap; margin: 3mm 0; } .preview :global(.roles div) { border: 1px solid #000; padding: 2mm 4mm; } .preview :global(.roles b) { display: block; font-size: 14pt; }
  .preview :global(.codes) { display: flex; gap: 8mm; flex-wrap: wrap; } .preview :global(.code) { width: 56mm; } .preview :global(.code svg), .preview :global(.code img) { width: 52mm; height: 52mm; display: block; }
  .preview :global(.small) { font-size: 8.5pt; } .preview :global(.warn) { border: 1px solid #000; padding: 2mm; margin-top: 6mm; font-size: 8.5pt; }
</style>
