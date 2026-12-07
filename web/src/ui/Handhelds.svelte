<script lang="ts">
  // The Handheld radios plugin (services/handhelds.py): CHIRP CSV channel lists, edited here and written into analog
  // handhelds over their programming cable through CHIRP. A write always reads the radio first and keeps that image.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { dateText, timeText } from '../lib/prefs.svelte'

  const TONE_MODES = ['', 'Tone', 'TSQL', 'DTCS', 'DTCS-R', 'TSQL-R', 'Cross']
  const DUPLEXES = ['', '+', '-', 'split', 'off']
  const MODES = ['FM', 'NFM', 'AM', 'NAM', 'WFM', 'USB', 'LSB', 'CW', 'DV', 'DIG']
  const TONES = [67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3,
    131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9, 171.3, 173.8, 177.3, 179.9, 183.5, 186.2, 189.9, 192.8,
    196.6, 199.5, 203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1].map((t) => t.toFixed(1))

  let v: any = $state(null), cur: any = $state(null), dirty = $state(false), models: any[] = $state([]), ports: any[] = $state([])
  let model = $state(localStorage.getItem('meshfu-hh-model') || ''), port = $state(''), find = $state(''), job: any = $state(null), newName = $state('')
  const admin = $derived(app.me.role === 'admin')
  const staff = $derived(app.me.role === 'admin' || app.me.role === 'operator')
  // anyone signed in keeps lists of their own; operators and administrators change anyone's
  const canEdit = $derived(!!cur && (staff || cur.owner === app.me.name))
  let picked: Set<number> = $state(new Set())
  // the channel library (NOAA, FRS, GMRS, MURS, ...): whole blocks or single channels, added where the user chooses
  let lib: any[] = $state([]), libOpen = $state(false), block = $state(''), libPick: Set<number> = $state(new Set()), where = $state('end'), startAt = $state('')
  const blk = $derived(lib.find((b) => b.id === block))
  async function openLibrary() {
    if (!lib.length) { const out = await attempt(() => api('/api/handhelds/library')); if (out) lib = out.blocks }
    libOpen = true; if (!block && lib.length) pickBlock(lib[0].id)
  }
  async function shareBlock() {
    if (dirty) { say('Save the list first.'); return }
    const name = prompt('Name of the library block (for example a state or county plan):', cur.name); if (!name) return
    const note = prompt('A note for users (where the frequencies come from, whether they may transmit):', '') ?? ''
    const out = await attempt(() => api('/api/handhelds/library', 'POST', { list: cur.id, name, note })); if (out) { lib = out.blocks; say('Added to the library for everyone on this server.') }
  }
  async function removeBlock() {
    if (!confirm(`Remove the library block "${blk.name}" from this server? Lists that used it keep their channels.`)) return
    const out = await attempt(() => api('/api/handhelds/library/' + blk.id, 'DELETE')); if (out) { lib = out.blocks; block = ''; if (lib.length) pickBlock(lib[0].id) }
  }
  const pickBlock = (id: string) => { block = id; const b = lib.find((x) => x.id === id); libPick = new Set(b ? b.rows.map((_: any, i: number) => i) : []) }
  // inserted channels take the slots from the chosen place on; channels after them move down only where they would collide
  function addFromLibrary() {
    const add = blk.rows.filter((_: any, i: number) => libPick.has(i)).map((r: any) => ({ ...r }))
    if (!add.length) return
    const rows = [...cur.rows]
    let at = rows.length, first: number
    if (where === 'after' && picked.size) at = Math.max(...picked) + 1
    if (where === 'slot') {
      first = Math.max(0, parseInt(startAt) || 0)
      at = rows.findIndex((r: any) => +r.Location >= first); if (at < 0) at = rows.length
    } else first = at > 0 ? +rows[at - 1].Location + 1 : rows.length ? Math.min(...rows.map((r: any) => +r.Location)) : 0
    add.forEach((r: any, i: number) => (r.Location = String(first + i)))
    rows.splice(at, 0, ...add)
    for (let i = at + add.length; i < rows.length; i++) if (+rows[i].Location <= +rows[i - 1].Location) rows[i].Location = String(+rows[i - 1].Location + 1)
    cur.rows = rows; picked = new Set(add.map((_: any, i: number) => at + i)); dirty = true
    say(`Added ${add.length} channel${add.length > 1 ? 's' : ''}. Save the list to keep them.`)
  }
  const stamp = (t: number) => { const x = new Date(t * 1000); return dateText(x) + ' ' + timeText(x) }

  async function load() { v = (await attempt(() => api('/api/handhelds'))) || v; job = v?.job }
  load()
  async function loadRadioParts() {
    if (!v?.available || models.length) return
    const m = await attempt(() => api('/api/handhelds/models')); if (m) models = m.models
    if (admin) { ports = (await api('/api/ports').catch(() => [])) || []; if (!port && ports.length) port = ports[0].device }
  }
  $effect(() => { if (v?.available && staff) loadRadioParts() })
  $effect(() => { if (model) localStorage.setItem('meshfu-hh-model', model) })
  const shown = $derived(models.filter((m) => !find.trim() || `${m.vendor} ${m.model} ${m.variant}`.toLowerCase().includes(find.trim().toLowerCase())).slice(0, 300))

  async function open(id: string) {
    if (dirty && !confirm('Leave this list without saving the changes?')) return
    cur = await attempt(() => api('/api/handhelds/lists/' + id)); dirty = false; picked = new Set()
  }
  async function create() {
    const out = await attempt(() => api('/api/handhelds/lists', 'POST', { name: newName.trim() || 'New list', rows: [] }))
    if (out) { newName = ''; await load(); cur = out; dirty = false }
  }
  async function importFile(e: Event) {
    const f = (e.currentTarget as HTMLInputElement).files?.[0]; if (!f) return
    const out = await attempt(() => f.text().then((csv) => api('/api/handhelds/lists', 'POST', { name: f.name.replace(/\.csv$/i, ''), csv })))
    ;(e.currentTarget as HTMLInputElement).value = ''
    if (out) { await load(); cur = out; dirty = false; say(`Imported ${out.channels} channels.`) }
  }
  async function save() {
    const out = await attempt(() => api('/api/handhelds/lists/' + cur.id, 'PUT', { name: cur.name, rows: cur.rows }))
    if (out) { cur = out; dirty = false; load(); say('List saved.') }
  }
  async function remove() {
    if (!confirm(`Delete the list "${cur.name}"? Its last saved versions stay in the data folder.`)) return
    if (await attempt(() => api('/api/handhelds/lists/' + cur.id, 'DELETE'))) { cur = null; dirty = false; load() }
  }
  function addRow() {
    const used = new Set(cur.rows.map((r: any) => +r.Location))
    let n = cur.rows.length ? Math.min(...cur.rows.map((r: any) => +r.Location)) : 0
    while (used.has(n)) n++
    cur.rows = [...cur.rows, { Location: String(n), Name: '', Frequency: '', Duplex: '', Offset: '0.000000', Tone: '', rToneFreq: '88.5', cToneFreq: '88.5', DtcsCode: '023', DtcsPolarity: 'NN', RxDtcsCode: '023', CrossMode: 'Tone->Tone', Mode: 'FM', TStep: '5.00', Skip: '', Power: '', Comment: '' }]
    dirty = true
  }
  // manager-style moves: the channels change places and the slot numbers stay in order (they are the radio's memory slots)
  function move(rows: number[], by: number) {
    const order = [...cur.rows], slots = order.map((r: any) => r.Location)
    const sel = [...rows].sort((a, b) => (by < 0 ? a - b : b - a))
    if (sel.some((i) => i + by < 0 || i + by >= order.length)) return
    for (const i of sel) [order[i], order[i + by]] = [order[i + by], order[i]]
    order.forEach((r: any, i: number) => (r.Location = slots[i]))
    cur.rows = order
    picked = new Set([...rows].map((i) => i + by)); dirty = true
  }
  function delRows(rows: number[]) {
    if (rows.length > 1 && !confirm(`Delete ${rows.length} channels from the list?`)) return
    cur.rows = cur.rows.filter((_: any, j: number) => !rows.includes(j)); picked = new Set(); dirty = true
  }
  const togglePick = (i: number, on: boolean) => { const s = new Set(picked); if (on) s.add(i); else s.delete(i); picked = s }
  const allPicked = $derived(!!cur && cur.rows.length > 0 && picked.size === cur.rows.length)
  async function moveList(i: number, by: number) {
    const ids = v.lists.map((l: any) => l.id)
    if (i + by < 0 || i + by >= ids.length) return
    ;[ids[i], ids[i + by]] = [ids[i + by], ids[i]]
    const out = await attempt(() => api('/api/handhelds/order', 'POST', { ids })); if (out) v.lists = out.lists
  }
  async function delList(l: any) {
    if (!confirm(`Delete the list "${l.name}"? Its last saved versions stay in the data folder.`)) return
    if (await attempt(() => api('/api/handhelds/lists/' + l.id, 'DELETE'))) { if (cur?.id === l.id) { cur = null; dirty = false } load() }
  }

  let check: any = $state(null)
  const dday = (d: string) => (d ? dateText(new Date(d)) : '?')
  async function checkDrivers() { check = await attempt(() => api('/api/handhelds/drivers/check', 'POST')) }
  async function updateDrivers() {
    if (!confirm(`Update the radio drivers to CHIRP of ${dday(check.available.date)}?\n\nThe new drivers are tested here before they are used, and the current ones are kept so the update can be undone.`)) return
    const out = await attempt(() => api('/api/handhelds/drivers/update', 'POST')); if (out) { job = out; check = null; poll() }
  }
  async function undoDrivers() {
    if (!confirm('Go back to the radio drivers used before the last update?')) return
    const out = await attempt(() => api('/api/handhelds/drivers/undo', 'POST')); if (out) { models = []; await load(); say('Back to the earlier radio drivers.') }
  }
  async function poll() {
    job = await api('/api/handhelds/job').catch(() => job)
    if (job?.state === 'running') setTimeout(poll, 700)
    else { load(); if (job?.state === 'done' && job.kind === 'read' && job.result?.list) open(job.result.list); if (job?.kind === 'drivers') models = [] }
  }
  async function readRadio() {
    if (!confirm('Read the radio into a new list? Nothing on the radio changes.')) return
    const out = await attempt(() => api('/api/handhelds/read', 'POST', { model, port, name: '' })); if (out) { job = out; poll() }
  }
  async function writeRadio() {
    if (dirty) { say('Save the list first.'); return }
    if (!confirm(`Write "${cur.name}" (${cur.rows.length} channels) into the radio?\n\nThe radio is read first and that copy is kept, so it can be put back. Channels the list does not have are emptied on the radio.`)) return
    const out = await attempt(() => api('/api/handhelds/write', 'POST', { list: cur.id, model, port })); if (out) { job = out; poll() }
  }
  async function restore(b: any) {
    if (!confirm(`Write the saved copy from ${stamp(b.t)} back into the ${b.model}? Everything on the radio is replaced by it.`)) return
    const out = await attempt(() => api('/api/handhelds/restore', 'POST', { backup: b.file, port })); if (out) { job = out; poll() }
  }
  const modelName = (id: string) => { const m = models.find((x) => x.id === id); return m ? `${m.vendor} ${m.model}${m.variant ? ' ' + m.variant : ''}` : id }
</script>

<div class="page">
  <h2>Handheld radios</h2>
  <p class="soft small">Channel lists for analog handhelds, in CHIRP's CSV format: they open in CHIRP, and CHIRP's exports open here. Programming a radio transmits nothing; using the channels is the license holder's part.</p>
  {#if v}
    <div class="cols">
      <div class="card side">
        <h3>Lists</h3>
        {#each v.lists as l, i (l.id)}
          <div class="row lrow">
            <button class="plain item grow" class:on={cur?.id === l.id} onclick={() => open(l.id)}><strong translate="no">{l.name}</strong><span class="small soft">{l.channels} channels · {l.owner || l.by || '?'} · {stamp(l.updated)}</span></button>
            {#if staff}<div class="arrows"><button class="plain" aria-label="Move list up" disabled={i === 0} onclick={() => moveList(i, -1)}>▲</button><button class="plain" aria-label="Move list down" disabled={i === v.lists.length - 1} onclick={() => moveList(i, 1)}>▼</button></div>{/if}
            {#if staff || l.owner === app.me.name}<button class="plain del" aria-label="Delete list" onclick={() => delList(l)}>✕</button>{/if}
          </div>
        {:else}<p class="small soft">No lists yet.</p>{/each}
        {#if app.me.name}
          <div class="row"><input bind:value={newName} placeholder="New list name" /><button onclick={create}>New</button></div>
          <label class="button">Import a CHIRP CSV file<input type="file" accept=".csv,text/csv" hidden onchange={importFile} /></label>
        {/if}
      </div>

      <div class="card grow">
        {#if !cur}<p class="soft">Open a list, start a new one, import a CHIRP CSV file, or read a radio into a list.</p>
        {:else}
          <div class="row wrap"><input class="title" bind:value={cur.name} oninput={() => (dirty = true)} disabled={!canEdit} />
            {#if canEdit}<button class="primary" disabled={!dirty} onclick={save}>Save</button><button onclick={addRow}>Add channel</button><button onclick={() => (libOpen ? (libOpen = false) : openLibrary())}>{libOpen ? 'Close the library' : 'Add from the library'}</button>{/if}
            <a class="button" href={`/api/handhelds/lists/${cur.id}.csv`} download>Export CSV</a>
            {#if staff}<button onclick={shareBlock} title="Offer this list's channels in everyone's library, for example a state or county plan">Share as a library block</button>{/if}
            {#if canEdit}<button class="danger" onclick={remove}>Delete list</button>{/if}</div>
          {#if canEdit && libOpen && blk}
            <div class="lib">
              <div class="row wrap"><select bind:value={block} onchange={(e) => pickBlock(e.currentTarget.value)}><optgroup label="Built in">{#each lib.filter((b) => !b.custom) as b}<option value={b.id}>{b.name} ({b.rows.length})</option>{/each}</optgroup>{#if lib.some((b) => b.custom)}<optgroup label="Added on this server">{#each lib.filter((b) => b.custom) as b}<option value={b.id}>{b.name} ({b.rows.length})</option>{/each}</optgroup>{/if}</select>
                <button class="plain small" onclick={() => (libPick = new Set(blk.rows.map((_: any, i: number) => i)))}>All</button><button class="plain small" onclick={() => (libPick = new Set())}>None</button>{#if blk.custom && staff}<button class="plain small danger" onclick={removeBlock}>Remove this block</button>{/if}</div>
              <p class="small soft">{blk.note}</p>
              <div class="libchans">{#each blk.rows as r, i}<label class="pick small"><input type="checkbox" checked={libPick.has(i)} onchange={(e) => { const x = new Set(libPick); if (e.currentTarget.checked) x.add(i); else x.delete(i); libPick = x }} /> <span translate="no">{r.Name}</span> <span class="soft">{(+r.Frequency).toFixed(4)}{r.Duplex === 'off' ? ' · receive only' : ''}</span></label>{/each}</div>
              <div class="row wrap">
                <label class="pick small"><input type="radio" bind:group={where} value="end" /> at the end</label>
                <label class="pick small"><input type="radio" bind:group={where} value="after" disabled={!picked.size} /> after the ticked channel{picked.size ? '' : ' (tick one first)'}</label>
                <label class="pick small"><input type="radio" bind:group={where} value="slot" /> starting at channel <input class="n" bind:value={startAt} inputmode="numeric" onfocus={() => (where = 'slot')} /></label>
                <button class="primary" disabled={!libPick.size} onclick={addFromLibrary}>Add {libPick.size} channel{libPick.size === 1 ? '' : 's'}</button>
              </div>
            </div>
          {/if}
          {#if canEdit}
            <div class="row wrap tools"><span class="small soft">{picked.size ? `${picked.size} ticked:` : 'Tick channels to move or delete several at once.'}</span>
              <button disabled={!picked.size} onclick={() => move([...picked], -1)}>▲ Move up</button>
              <button disabled={!picked.size} onclick={() => move([...picked], 1)}>▼ Move down</button>
              <button class="danger" disabled={!picked.size} onclick={() => delRows([...picked])}>Delete</button></div>
          {:else}<p class="small soft">This list belongs to {cur.owner}. You can export it, or read it here.</p>{/if}
          <div class="scroll">
            <table>
              <thead><tr><th>{#if canEdit}<input type="checkbox" aria-label="Tick all" checked={allPicked} onchange={(e) => (picked = e.currentTarget.checked ? new Set(cur.rows.map((_: any, i: number) => i)) : new Set())} />{/if}</th><th></th><th>#</th><th>Name</th><th>Frequency (MHz)</th><th>Duplex</th><th>Offset</th><th>Tone mode</th><th>Tone</th><th>Squelch tone</th><th>DCS</th><th>Mode</th><th>Power</th><th>Skip</th><th>Comment</th><th></th></tr></thead>
              <tbody>
                {#each cur.rows as r, i (i)}
                  <tr class:picked={picked.has(i)} oninput={() => (dirty = true)} onchange={() => (dirty = true)}>
                    <td>{#if canEdit}<input type="checkbox" aria-label="Tick channel" checked={picked.has(i)} onchange={(e) => togglePick(i, e.currentTarget.checked)} />{/if}</td>
                    <td class="arrows">{#if canEdit}<button class="plain" aria-label="Move up" disabled={i === 0} onclick={() => move([i], -1)}>▲</button><button class="plain" aria-label="Move down" disabled={i === cur.rows.length - 1} onclick={() => move([i], 1)}>▼</button>{/if}</td>
                    <td><input class="n" bind:value={r.Location} disabled={!canEdit} /></td>
                    <td><input class="name" bind:value={r.Name} maxlength="32" disabled={!canEdit} translate="no" /></td>
                    <td><input class="f" bind:value={r.Frequency} inputmode="decimal" disabled={!canEdit} /></td>
                    <td><select bind:value={r.Duplex} disabled={!canEdit}>{#each DUPLEXES as d}<option value={d}>{d || 'none'}</option>{/each}</select></td>
                    <td><input class="f" bind:value={r.Offset} inputmode="decimal" disabled={!canEdit || !r.Duplex || r.Duplex === 'off'} /></td>
                    <td><select class="wide" bind:value={r.Tone} disabled={!canEdit}>{#each TONE_MODES as t}<option value={t}>{t || 'none'}</option>{/each}</select></td>
                    <td><select class="wide" bind:value={r.rToneFreq} disabled={!canEdit || !['Tone', 'Cross'].includes(r.Tone)}>{#each TONES as t}<option value={t}>{t}</option>{/each}</select></td>
                    <td><select class="wide" bind:value={r.cToneFreq} disabled={!canEdit || !['TSQL', 'TSQL-R', 'Cross'].includes(r.Tone)}>{#each TONES as t}<option value={t}>{t}</option>{/each}</select></td>
                    <td><input class="n" bind:value={r.DtcsCode} disabled={!canEdit || !['DTCS', 'DTCS-R', 'Cross'].includes(r.Tone)} /></td>
                    <td><select bind:value={r.Mode} disabled={!canEdit}>{#each MODES.includes(r.Mode) ? MODES : [r.Mode, ...MODES] as m}<option value={m}>{m}</option>{/each}</select></td>
                    <td><input class="n" bind:value={r.Power} placeholder="high" disabled={!canEdit} /></td>
                    <td><input type="checkbox" checked={r.Skip === 'S'} disabled={!canEdit} onchange={(e) => { r.Skip = e.currentTarget.checked ? 'S' : ''; dirty = true }} /></td>
                    <td><input bind:value={r.Comment} disabled={!canEdit} /></td>
                    <td>{#if canEdit}<button class="plain" aria-label="Delete channel" onclick={() => delRows([i])}>✕</button>{/if}</td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
          <p class="small soft">{cur.rows.length} channels. Other CHIRP columns (cross-tone, DCS polarity, tuning step, D-STAR) are kept as they are. Each radio takes what it can: anything it cannot hold is reported when the list is written.</p>
        {/if}
      </div>
    </div>

    <div class="card">
      <h3>Radio</h3>
      {#if !v.available}
        <p class="small">CHIRP is not installed on this server, so radios cannot be read or written here. Lists can still be made, edited, imported and exported. CHIRP is MeshFu's optional part <code>handhelds</code>.</p>
      {:else if !admin}
        <p class="small soft">Reading and writing radios is for administrators.</p>
      {:else}
        <div class="row wrap">
          <div><label for="hf">Radio model</label><input id="hf" bind:value={find} placeholder="Search, e.g. UV-5R" style="width:12em" /></div>
          <div class="grow"><label for="hm">&nbsp;</label><select id="hm" bind:value={model}><option value="">Choose the model…</option>{#each shown as m (m.id)}<option value={m.id}>{m.vendor} {m.model}{m.variant ? ' ' + m.variant : ''}</option>{/each}</select></div>
          <div><label for="hp">Programming cable</label><select id="hp" bind:value={port}>{#each ports as p}<option value={p.device}>{p.name}</option>{:else}<option value="">No cable found</option>{/each}</select></div>
        </div>
        <p class="small soft">Plug the cable into the server and the radio, turn the radio on and the volume up. {models.length} radio models from CHIRP.</p>
        <div class="row wrap">
          <button disabled={!model || !port || job?.state === 'running'} onclick={readRadio}>Read the radio into a new list</button>
          <button class="primary" disabled={!model || !port || !cur || job?.state === 'running'} onclick={writeRadio}>Write {cur ? `"${cur.name}"` : 'a list'} into the radio</button>
        </div>
        {#if job && job.state !== 'idle'}
          <div class="job">
            {#if job.state === 'running'}<progress max="100" value={job.progress}></progress> <span class="small">{job.kind === 'write' ? 'Writing' : job.kind === 'read' ? 'Reading' : job.kind === 'drivers' ? 'Updating the radio drivers' : 'Restoring'}: {job.msg}</span>
            {:else if job.state === 'failed'}<p class="small bad">The {job.kind === 'drivers' ? 'driver update' : job.kind} did not finish: {job.error}</p>
            {:else if job.kind === 'drivers'}<p class="small">{job.result.updated ? `Radio drivers updated: CHIRP of ${dday(job.result.date)}, ${job.result.models} models, tested here.` : 'The radio drivers are already the newest published.'}</p>
            {:else if job.kind === 'write'}<p class="small">Written: {job.result.written} channels{job.result.shift ? `, moved up by ${job.result.shift} because this radio's first channel is ${job.result.bounds[0]}` : ''}. The radio as it was is kept below.</p>
              {#if job.result.problems.length}<p class="small bad">Not written:</p><ul class="small">{#each job.result.problems as p}<li>Channel {p.channel} {p.name}: {p.problem}</li>{/each}</ul>{/if}
            {:else if job.kind === 'read'}<p class="small">Read {job.result.channels} channels into a new list.</p>
            {:else}<p class="small">The saved copy is back on the radio.</p>{/if}
          </div>
        {/if}
        {#if v.drivers}
          <div class="row wrap drivers small">
            <span>Radio drivers: CHIRP of {dday(v.drivers.date)}{v.drivers.models ? `, ${v.drivers.models} models` : ''} <span class="soft">({v.drivers.source === 'pack' ? 'updated here' : 'built in'})</span></span>
            <button class="small" disabled={job?.state === 'running'} onclick={checkDrivers}>Check for an update</button>
            {#if check}{#if check.newer}<span>CHIRP of {dday(check.available.date)} is available ({check.available.models} models, tested).</span><button class="primary small" disabled={job?.state === 'running'} onclick={updateDrivers}>Update radio drivers</button>
              {:else}<span class="soft">These are the newest published drivers.</span>{/if}{/if}
            {#if v.drivers.previous}<button class="small" disabled={job?.state === 'running'} onclick={undoDrivers}>Go back to CHIRP of {dday(v.drivers.previous.date)}</button>{/if}
          </div>
        {/if}
        {#if v.backups.length}
          <h3>Saved copies of radios</h3>
          <p class="small soft">Taken every time a radio is read or before it is written. The newest 60 are kept.</p>
          {#each v.backups.slice(0, 15) as b (b.file)}
            <div class="row line small"><div class="grow">{modelName(b.model)} · {stamp(b.t)}<div class="soft">{b.what}</div></div>
              <a class="button" href={`/api/handhelds/backups/${b.file}`} download>Download</a>
              <button disabled={!port || job?.state === 'running'} onclick={() => restore(b)}>Write back</button></div>
          {/each}
        {/if}
      {/if}
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; min-width: 0; }
  .cols { display: flex; gap: 0.8em; align-items: flex-start; flex-wrap: wrap; }
  .cols > .card { margin: 0; } .grow { flex: 1; min-width: 0; }
  .side { width: 16em; display: flex; flex-direction: column; gap: 0.3em; }
  .item { display: flex; flex-direction: column; align-items: flex-start; text-align: left; padding: 0.35em 0.5em; border-radius: 4px; }
  .item.on { background: var(--panel2, rgba(127, 127, 127, 0.15)); }
  .scroll { overflow-x: auto; }
  table { border-collapse: collapse; font-size: 0.85em; }
  td, th { padding: 0.15em 0.25em; text-align: left; white-space: nowrap; }
  td input, td select { padding: 0.15em 0.3em; }
  td select { min-width: 5.5em; } td select.wide { min-width: 7em; }
  input.n { width: 4em; } input.f { width: 7em; } input.name { width: 8em; } input.title { font-size: 1.1em; min-width: 14em; }
  .wrap { flex-wrap: wrap; gap: 0.4em; }
  .tools { margin: 0.4em 0; align-items: center; }
  .lib { border: 1px solid var(--line); border-radius: 6px; padding: 0.5em 0.7em; margin: 0.5em 0; }
  .libchans { display: grid; grid-template-columns: repeat(auto-fill, minmax(13em, 1fr)); gap: 0.1em 0.8em; margin: 0.4em 0; }
  .pick { display: inline-flex; align-items: center; gap: 0.3em; } .pick input[type=checkbox], .pick input[type=radio] { width: auto; }
  .arrows { white-space: nowrap; } .arrows button { padding: 0 0.25em; font-size: 0.8em; }
  .lrow { align-items: center; gap: 0.1em; } .del { color: var(--bad); padding: 0 0.3em; }
  tr.picked td { background: rgba(67, 176, 255, 0.12); }
  .job { margin-top: 0.6em; } .drivers { margin: 0.6em 0; align-items: center; gap: 0.5em; } progress { width: 14em; vertical-align: middle; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); }
</style>
