<script lang="ts">
  import { app, attempt, radioColor, say, clock } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'
  import { t } from '../lib/i18n.svelte'
  import Hint from './Hint.svelte'
  import KeysCard from './KeysCard.svelte'
  import { settingHelp } from '../lib/settingHelp'

  const rid = $derived(app.manage!)
  const radio = $derived(app.radios.find((r) => r.id === rid))
  const up = $derived(radio?.status?.state === 'connected')
  let part = $state<'channels' | 'settings' | 'backups' | 'tools'>('channels')
  let chans = $state<any[]>([]), library = $state<any[]>([]), settings = $state<any[]>([]), backups = $state<any[]>([])
  let values = $state<Record<string, any>>({}), busy = $state(false), share = $state<any>(null)
  let edit = $state<null | { index: number; name: string; how: string; key: string; lib: number | null; precision: number | null; used: boolean }>(null)
  const sections = $derived([...new Set(settings.map((s) => s.section))])
  let section = $state('')
  // regional defaults from the radio's plugin: choosing one fills the form; nothing is sent until Save
  let regions = $state<any[]>([]), regionId = $state('')
  const region = $derived(regions.find((r: any) => r.id === regionId))
  function loadDefaults() {
    if (!region) return
    let n = 0
    for (const [k, v] of Object.entries(region.values || {})) {
      const s = settings.find((x) => x.key === k)
      if (!s || s.off) continue
      values[k] = v
      if (v !== s.value) n++
    }
    const first = settings.find((s) => values[s.key] !== undefined && values[s.key] !== s.value)
    if (first) section = first.section
    say(n ? `Defaults for ${region.name} filled in: ${n} setting${n > 1 ? 's' : ''} to change. Check them, then Save.` : `The radio already has the defaults for ${region.name}.`)
  }
  const changed = $derived(settings.filter((s) => values[s.key] !== undefined && values[s.key] !== s.value && !(s.kept && values[s.key] === '')))

  async function load() {
    if (part === 'channels') {
      library = (await attempt(() => api('/api/library'))) || []
      if (!mf) mf = (await attempt(() => api('/api/meshfu-channel'))) || null
      if (up) chans = (await attempt(() => api(`/api/radios/${rid}/channels`))) || []
    } else if (part === 'settings') {
      settings = (await attempt(() => api(`/api/radios/${rid}/settings`))) || []
      regions = up ? ((await api(`/api/radios/${rid}/regions`).catch(() => [])) || []) : []
      values = {}
      if (!sections.includes(section)) section = sections[0] || ''
    } else if (part === 'backups') {
      backups = ((await attempt(() => api('/api/backups'))) || []).filter((b: any) => b.protocol === radio?.protocol)
    } else if (part === 'tools' && identifies) {
      sid = (await attempt(() => api(`/api/radios/${rid}/station-id`))) || null
      sidDraft = sid ? { on: sid.on, call: sid.call, how: sid.how } : null
      sidLog = app.me?.role === 'viewer' ? [] : (await attempt(() => api(`/api/radios/${rid}/station-log?days=30`))) || []
    }
  }

  // station identification for a radio used under an amateur licence (meshfu/services/station_id.py); off to begin with.
  // APRS radios name their call sign in every packet already; SMS, satellite and MQTT radios are not amateur radio.
  const identifies = $derived(!!radio && !['aprs', 'sms', 'iridium', 'meshtastic-mqtt'].includes(radio.protocol))
  const sidAdmin = $derived(app.me?.role === 'admin')
  let sid = $state<any>(null), sidDraft = $state<{ on: boolean; call: string; how: string } | null>(null), sidLog = $state<any[]>([])
  const sidChanged = $derived(!!sid && !!sidDraft && (sidDraft.on !== sid.on || sidDraft.call.trim().toUpperCase() !== sid.call || sidDraft.how !== sid.how))
  async function saveSid() {
    if (!sidDraft) return
    const out = await attempt(() => api(`/api/radios/${rid}/station-id`, 'PUT', { on: sidDraft!.on, call: sidDraft!.call, how: sidDraft!.how }))
    if (out) { sid = out; sidDraft = { on: out.on, call: out.call, how: out.how }; say(out.on ? t('Station identification is on.') : t('Station identification is off.')) }
  }
  const sidSort = sorter<any>('radio-station-log', {
    t: { label: 'Time', get: (r) => r.t, kind: 'time' },
    kind: { label: 'What', get: (r) => r.kind },
    to: { label: 'Channel or node', get: (r) => r.peer || (r.channel ?? '') },
    text: { label: 'Text', get: (r) => r.text || '' },
  }, 't')
  function sidWhat(k: string) { return k === 'message' ? t('Message') : k === 'identification' ? t('Identification') : k }
  $effect(() => { void part; void up; void rid; load() })

  const lengths = $derived((radio?.about?.key_lengths || [16]).filter((n: number) => n > 1) as number[])
  // The MeshFu channel (docs/MESHFU-CHANNEL.md): one public channel for every MeshFu user, "MeshFu" on Meshtastic (slots 1
  // to 7 only: slot 0 sets the radio's frequency) and "#meshfu" on MeshCore, the same published key. Joined by a press,
  // never by itself; MeshFu sends nothing on it by itself.
  let mf = $state<any>(null)
  const mfNet = $derived(radio?.protocol === 'meshcore' ? 'meshcore' : radio?.protocol === 'meshtastic' || radio?.protocol === 'demo' ? 'meshtastic' : '')
  const mfHere = $derived(mf && mfNet ? chans.find((c) => c.used && c.key_b64 === mf.key_b64) || null : null)
  async function joinMeshfu() {
    if (!mf || !mfNet) return
    const free = chans.filter((c) => !c.used && c.index >= 1).sort((a, b) => a.index - b.index)[0] || (mfNet === 'meshcore' ? chans.find((c) => !c.used && c.index === 0) : null)
    if (!free) { say(t('There is no free channel slot on this radio. Remove a channel first.')); return }
    const body: any = { name: mf[mfNet].name, key_b64: mf.key_b64 }
    if (mfNet === 'meshtastic') body.precision = 0                  // no position shared on it unless chosen later
    busy = true
    const out = await attempt(() => api(`/api/radios/${rid}/channels/${free.index}`, 'PUT', body))
    busy = false
    if (out) { chans = out; say(t('Joined the MeshFu channel in slot {0}.', { 0: free.index })) }
  }
  function showMeshfuCodes() {
    if (!mf) return
    share = { name: t('The MeshFu channel'), links: [
      ...(mf.meshtastic?.qr ? [{ label: t('Meshtastic app'), svg: mf.meshtastic.qr, note: t('Scan with the Meshtastic app and choose to add the channel. If the app offers to replace all your channels, do not accept.') }] : []),
      { label: t('MeshCore app'), svg: mf.meshcore.qr, note: t('Scan with the MeshCore app, or join the channel #meshfu in it.') },
    ] }
  }
  // channels everyone of this radio type knows (MeshCore's Public), offered by name so their key is never typed
  const known = $derived((radio?.about?.known_channels || []) as { name: string; key_b64: string; about: string }[])
  const toHex = (b64: string) => { try { return [...atob(b64)].map((c) => c.charCodeAt(0).toString(16).padStart(2, '0')).join('') } catch { return '' } }
  // a typed key, in hex or base64: whichever gives a length this radio type accepts (the two never overlap: 16 bytes
  // are 32 hex digits or 24 base64 characters)
  function readKey(s: string): { b64: string; as: 'hex' | 'base64'; bytes: number } | null {
    const v = s.trim().replace(/\s+/g, '')
    if (!v) return null
    if (/^(0x)?[0-9a-fA-F]+$/.test(v)) {
      const h = v.replace(/^0x/, '')
      if (h.length % 2 === 0 && lengths.includes(h.length / 2))
        return { b64: btoa(String.fromCharCode(...h.match(/../g)!.map((x) => parseInt(x, 16)))), as: 'hex', bytes: h.length / 2 }
    }
    try {
      const raw = atob(v.replace(/-/g, '+').replace(/_/g, '/'))
      if (lengths.includes(raw.length)) return { b64: btoa(raw), as: 'base64', bytes: raw.length }
    } catch { /* not base64 */ }
    return null
  }
  const typed = $derived(edit?.how === 'given' ? readKey(edit.key) : null)
  const sizes = $derived(lengths.join(' / '))
  function open(c: any) {
    edit = { index: c.index, name: c.name || '', how: c.used ? 'keep' : 'new', key: '', lib: null, precision: c.precision, used: c.used }
  }
  async function saveChannel(e: Event) {
    e.preventDefault()
    if (!edit) return
    const c = chans.find((x) => x.index === edit!.index)
    const body: any = { name: edit.name }
    if (edit.how === 'keep') body.key_b64 = c.key_b64
    else if (edit.how === 'new') body.generate = lengths[lengths.length - 1]
    else if (edit.how === 'lib') body.lib_id = edit.lib
    else if (edit.how.startsWith('known:')) body.key_b64 = known[+edit.how.slice(6)]?.key_b64
    else {
      const k = readKey(edit.key)
      if (!k) { say(t('The key must be {0} bytes, written in hex or base64.', { 0: sizes })); return }
      body.key_b64 = k.b64
    }
    if (edit.precision != null) body.precision = edit.precision
    busy = true
    const out = await attempt(() => api(`/api/radios/${rid}/channels/${edit!.index}`, 'PUT', body))
    busy = false
    if (out) { chans = out; edit = null; say('Channel saved to the radio.'); library = (await attempt(() => api('/api/library'))) || library }
  }
  async function removeChannel(c: any) {
    const shift = radio?.about?.slots_shift
    if (!confirm(`Remove “${c.name || c.title || 'channel ' + c.index}” from the radio?` + (shift ? ' Its stored messages are deleted, and the channels in higher slots move down by one.' : ' Its stored messages are retained.'))) return
    const out = await attempt(() => api(`/api/radios/${rid}/channels/${c.index}`, 'DELETE'))
    if (out) chans = out
  }
  async function saveSettings() {
    const body: Record<string, any> = {}
    for (const s of changed) body[s.key] = values[s.key]
    if (!confirm(`Save ${changed.length} setting${changed.length > 1 ? 's' : ''} to the radio? It may restart.`)) return
    busy = true
    const out = await attempt(() => api(`/api/radios/${rid}/settings`, 'PUT', { values: body }))
    busy = false
    if (out) { say('Saved: ' + out.done.join(', ')); setTimeout(load, 1500) }
  }
  async function backup(withKey: boolean) {
    if (withKey && !confirm('Include the radio\'s identity key? Anyone with that file can impersonate this radio.')) return
    const out = await attempt(() => api(`/api/radios/${rid}/backups`, 'POST', { private_key: withKey }))
    if (out) { say('Saved ' + out.file); load() }
  }
  let restoreFile = $state(''), restoreParts = $state<Record<string, boolean>>({})
  async function restore() {
    const parts = Object.keys(restoreParts).filter((k) => restoreParts[k])
    // name the parts as their check boxes do, not by their internal ids
    const titles = parts.map((id) => (radio?.about?.backup_parts || []).find((p: any) => p[0] === id)?.[1] || id)
    if (!confirm(`Restore ${titles.join(', ')} from ${restoreFile} to the radio? This replaces what is currently on the radio.`)) return
    busy = true
    const out = await attempt(() => api(`/api/radios/${rid}/restore`, 'POST', { file: restoreFile, parts }))
    busy = false
    if (out) { say('Restored: ' + out.done.join(', ')); restoreFile = '' }
  }
  async function act(a: any[]) {
    if (a[2] && !confirm(a[2])) return
    const out = await attempt(() => api(`/api/radios/${rid}/action`, 'POST', { name: a[0] }))
    if (out) say(out.text)
  }
  // channels keep their slots (the slot order is the radio's own, and the default); the library and backups sort by what they show
  const chanSort = sorter<any>('radio-channels', {
    slot: { label: 'Slot', get: (c) => c.index, kind: 'order' },
    name: { label: 'Name', get: (c) => (c.used ? c.name || c.title : null) },
    private: { label: 'Private', get: (c) => (c.used ? !!c.private : null), kind: 'flag' },
    primary: { label: 'Primary', get: (c) => (c.used ? !!c.primary : null), kind: 'flag' },
    used: { label: 'In use', get: (c) => !!c.used, kind: 'flag' },
  }, 'slot')
  const libSort = sorter<any>('radio-library', {
    name: { label: 'Name', get: (l) => l.name },
    notes: { label: 'Notes', get: (l) => l.notes },
  }, 'name')
  const backupSort = sorter<any>('radio-backups', {
    t: { label: 'Time', get: (b) => b.t, kind: 'time' },
    name: { label: 'Name', get: (b) => b.name || b.label },
    channels: { label: 'Channels', get: (b) => b.channels, kind: 'number' },
    key: { label: 'Identity key', get: (b) => !!b.has_private_key, kind: 'flag' },
  }, 't')
  const PREC: [number, string][] = [[0, 'Not shared'], [10, 'Within about 23 km'], [11, 'Within about 12 km'], [12, 'Within about 6 km'], [13, 'Within about 3 km'], [14, 'Within about 1.5 km'], [15, 'Within about 730 m'], [16, 'Within about 360 m'], [32, 'Exact']]
</script>

<div class="page">
  <div class="row">
    <button onclick={() => (app.manage = null)}>← Radios</button>
    <h2 class="grow" style="margin:0"><span class="dot" style="background:{radioColor(rid)}"></span> {radio?.label}</h2>
    {#if !up}<span class="chip" style="background:var(--bad)">Not connected</span>{/if}
  </div>
  <div class="row tabs">
    {#each [['channels', 'Channels and keys'], ['settings', 'Settings'], ['backups', 'Backup and restore'], ['tools', 'Radio']] as [id, title]}
      <button class:on={part === id} onclick={() => (part = id as typeof part)}>{title}</button>
    {/each}
  </div>

  {#if part === 'channels'}
    {#if !up}<p class="soft">Connect the radio to view and edit its channels.</p>{/if}
    {#if mf && mfNet && up}
      <div class="card meshfu-ch">
        <div class="row"><h3 class="grow" style="margin:0">{t('The MeshFu channel')}</h3>
          {#if mfHere}<button class="danger" onclick={() => removeChannel(mfHere)} disabled={busy}>{t('Leave')}</button>
          {:else}<button class="primary" onclick={joinMeshfu} disabled={busy}>{t('Join the MeshFu channel')}</button>{/if}</div>
        <p class="small soft">{t('A public channel for everyone who uses MeshFu. Its key is published, so anyone can read it. MeshFu never sends anything on it by itself. Keep messages short and few: everyone on it shares its airtime.')}</p>
        {#if mfHere}<p class="small">{t('On this radio in slot {0}.', { 0: mfHere.index })}</p>
        {:else if mfNet === 'meshtastic'}<p class="small soft">{t('It goes in the first free slot from 1 to 7. Never slot 0: on Meshtastic that slot sets the radio\'s frequency.')}</p>{/if}
        <p class="small"><button class="link" onclick={showMeshfuCodes}>{t('QR codes for phone apps')}</button></p>
      </div>
    {/if}
    {#if chans.length}<div class="row"><span class="grow"></span><SortPick s={chanSort} /></div>{/if}
    {#each chanSort.sort(chans) as c (c.index)}
      <div class="card row">
        <span class="soft">{c.index}</span>
        <span class="grow">{#if c.used}<strong>{c.name || c.title}</strong> <span class="small soft">{c.private ? '🔒 Private' : '🌐 Open: anyone can read it'}{c.primary ? ' · Primary' : ''}</span>{:else}<span class="soft">Empty</span>{/if}</span>
        <button onclick={() => open(c)}>{c.used ? 'Edit' : 'Add'}</button>
        {#if c.used && !c.primary}<button class="danger" onclick={() => removeChannel(c)}>Remove</button>{/if}
      </div>
    {/each}
    {#if edit}
      <form class="card" onsubmit={saveChannel}>
        <h3>Slot {edit.index}</h3>
        <label for="cn">Name</label><input id="cn" bind:value={edit.name} maxlength={radio?.about?.max_name || 31} />
        <label for="ck">Key</label>
        <select id="ck" bind:value={edit.how} onchange={() => { const k = edit!.how.startsWith('known:') ? known[+edit!.how.slice(6)] : null; if (k && !edit!.name) edit!.name = k.name }}>
          {#if edit.used}<option value="keep">Keep the current key</option>{/if}
          <option value="new">Generate a new random key</option>
          {#each known as k, i}<option value={'known:' + i}>{t('The {0} channel, with its published key', { 0: k.name })}</option>{/each}
          {#if library.length}<option value="lib">Use a channel from the key library</option>{/if}
          <option value="given">Enter a key (hex or base64)</option>
        </select>
        {#if edit.how.startsWith('known:')}
          {@const k = known[+edit.how.slice(6)]}
          <p class="small soft">{k?.about}</p>
          <p class="small soft keys">{t('Hex: {0}', { 0: toHex(k?.key_b64 || '') })}<br />{t('Base64: {0}', { 0: k?.key_b64 || '' })}</p>
        {:else if edit.how === 'lib'}
          <select bind:value={edit.lib} required onchange={() => { const l = library.find((x) => x.id === edit!.lib); if (l && !edit!.name) edit!.name = l.name }} aria-label="Library channel">
            <option value={null}>Choose…</option>{#each library as l}<option value={l.id}>{l.name}</option>{/each}
          </select>
        {:else if edit.how === 'given'}
          <input bind:value={edit.key} required placeholder={t('hex or base64')} autocomplete="off" spellcheck="false" aria-label={t('Key in hex or base64')} aria-describedby="keyread" />
          <p id="keyread" class="small" class:soft={!edit.key.trim() || !!typed} class:bad={!!edit.key.trim() && !typed} aria-live="polite">
            {#if !edit.key.trim()}{t('Paste the key in hex (0-9 and a-f) or base64. It must be {0} bytes.', { 0: sizes })}
            {:else if typed}{typed.as === 'hex' ? t('Read as hex: {0} bytes.', { 0: typed.bytes }) : t('Read as base64: {0} bytes.', { 0: typed.bytes })}
            {:else}{t('This is not a key of {0} bytes in hex or base64.', { 0: sizes })}{/if}
          </p>
        {/if}
        {#if radio?.protocol === 'meshtastic'}
          <label for="cp">Position precision shared by this radio on this channel</label>
          <select id="cp" bind:value={edit.precision}><option value={null}>{edit.used ? 'Leave unchanged' : 'Not shared (default)'}</option>{#each PREC as [v, w]}<option value={v}>{w}</option>{/each}</select>
        {/if}
        <p class="row"><button class="primary" disabled={busy}>Save to radio</button><button type="button" onclick={() => (edit = null)}>Cancel</button></p>
      </form>
    {/if}
    <div class="row" style="margin-top:1em"><h3 class="grow" style="margin:0">Key library</h3>{#if library.length}<SortPick s={libSort} />{/if}</div>
    <p class="small soft">Every private channel found on a radio is saved here, so it can be added to another radio or shared with a phone.</p>
    {#each libSort.sort(library) as l (l.id)}
      <div class="card row">
        <span class="grow"><strong>{l.name}</strong> <span class="small soft">{l.notes || ''}</span></span>
        <button onclick={async () => (share = await attempt(() => api(`/api/library/${l.id}/share`)))}>Show QR code</button>
        <button class="danger" onclick={async () => { if (confirm(`Remove “${l.name}” from the library? Radios that use it are not changed.`)) { await attempt(() => api('/api/library/' + l.id, 'DELETE')); load() } }}>Remove</button>
      </div>
    {:else}<p class="soft small">No saved channels.</p>{/each}
    {#if share}
      <div class="veil" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) share = null }}>
        <div class="card qr">
          <div class="row"><h3 class="grow" style="margin:0">{share.name}</h3><button onclick={() => (share = null)}>×</button></div>
          <p class="bad small">These codes contain the key. Anyone who scans one can read the channel.</p>
          <div class="row" style="align-items:flex-start; flex-wrap:wrap">
            {#each share.links as l}<div class="code"><strong>{l.label}</strong>{@html l.svg}<div class="small soft">{l.note}</div></div>{/each}
          </div>
        </div>
      </div>
    {/if}

  {:else if part === 'settings'}
    {#if !up}<p class="soft small">The radio isn't connected, so only its connection settings are shown. The rest appear once it connects.</p>{/if}
    {#if regions.length}
      <div class="card region">
        <label for="region-pick">Region</label>
        <div class="row" style="flex-wrap:wrap">
          <select id="region-pick" bind:value={regionId}><option value="">Choose a region…</option>{#each regions as r (r.id)}<option value={r.id}>{r.name}</option>{/each}</select>
          <button onclick={loadDefaults} disabled={!region}>Load defaults</button>
        </div>
        {#if region?.note}<p class="small soft">{region.note}</p>{/if}
        <p class="small soft">Fills in the standard settings for the region; nothing changes on the radio until you press Save. Use the region the radio is in: it sets which frequencies and power are legal.{#if regions[0]?.source} Source: {regions[0].source}{/if}</p>
      </div>
    {/if}
    {#if settings.length}
      <div class="row" style="flex-wrap:wrap">
        {#each sections as s}<button class:on={section === s} onclick={() => (section = s)}>{s}{changed.some((c) => c.section === s) ? ' •' : ''}</button>{/each}
      </div>
      <div class="card">
        {#each settings.filter((s) => s.section === section) as s (s.key)}
          <div class="setting">
            {#if s.kind === 'bool'}
              <label class="row" style="color:var(--ink);flex-wrap:wrap"><input type="checkbox" checked={values[s.key] ?? s.value} disabled={!!s.off} onchange={(e) => (values[s.key] = e.currentTarget.checked)} style="width:auto" /> {s.label}{#if settingHelp(radio?.protocol, s)}<Hint text={settingHelp(radio?.protocol, s)} />{/if}</label>
            {:else}
              <label for={'s-' + s.key} style="display:flex;flex-wrap:wrap;align-items:center">{s.label}{#if settingHelp(radio?.protocol, s)}<Hint text={settingHelp(radio?.protocol, s)} />{/if}</label>
              {#if s.kind === 'choice'}
                <select id={'s-' + s.key} value={values[s.key] ?? s.value} disabled={!!s.off} onchange={(e) => (values[s.key] = s.strings ? e.currentTarget.value : Number(e.currentTarget.value))}>
                  {#each s.choices as [v, w]}<option value={v}>{w}</option>{/each}
                </select>
              {:else if s.kind === 'number'}
                <input id={'s-' + s.key} type="number" value={values[s.key] ?? s.value} min={s.min} max={s.max} step={s.step || 1} disabled={!!s.off} oninput={(e) => (values[s.key] = e.currentTarget.value === '' ? undefined : Number(e.currentTarget.value))} />
              {:else}
                <input id={'s-' + s.key} type={s.secret ? 'password' : 'text'} value={values[s.key] ?? s.value} maxlength={s.max} disabled={!!s.off} placeholder={s.kept ? 'Set. Type to replace it.' : ''} autocomplete="off" oninput={(e) => (values[s.key] = e.currentTarget.value)} />
              {/if}
            {/if}
            {#if s.off}<div class="small soft">{s.off}</div>{:else if s.hint}<div class="small soft">{s.hint}</div>{/if}
          </div>
        {/each}
      </div>
      <div class="row bar">
        <span class="grow soft small">{changed.length ? changed.length + ' changed: ' + changed.map((c) => c.label).join(', ') : 'No changes.'}</span>
        <button onclick={() => (values = {})} disabled={!changed.length}>Discard changes</button>
        <button class="primary" onclick={saveSettings} disabled={!changed.length || busy}>Save to radio</button>
      </div>
    {/if}

  {:else if part === 'backups'}
    <div class="row">
      <button class="primary" onclick={() => backup(false)} disabled={!up}>Back up now</button>
      <button onclick={() => backup(true)} disabled={!up}>Back up with identity key…</button>
      {#if backups.length}<span class="grow"></span><SortPick s={backupSort} />{/if}
    </div>
    <p class="small soft">A backup contains the radio's names, channels with their keys, and settings. Backup files are stored on the server.</p>
    {#each backupSort.sort(backups) as b (b.file)}
      <div class="card">
        <div class="row">
          <span class="grow"><strong>{b.name || b.label}</strong> <span class="small soft">{clock(b.t)} · {b.channels} channels{b.has_private_key ? ' · with identity key' : ''}</span></span>
          <a href={'/api/backups/' + b.file} download>Download</a>
          <button onclick={() => { restoreFile = restoreFile === b.file ? '' : b.file; restoreParts = {} }} disabled={!up}>Restore…</button>
          <button class="danger" onclick={async () => { if (confirm('Delete this backup file?')) { await attempt(() => api('/api/backups/' + b.file, 'DELETE')); load() } }}>Delete</button>
        </div>
        {#if restoreFile === b.file}
          <div class="row" style="flex-wrap:wrap; margin-top:0.6em">
            {#each radio?.about?.backup_parts || [] as [id, title]}<label class="row" style="margin:0;color:var(--ink)"><input type="checkbox" bind:checked={restoreParts[id]} style="width:auto" /> {title}</label>{/each}
            <button class="primary" onclick={restore} disabled={busy || !Object.values(restoreParts).some(Boolean)}>Restore to radio</button>
          </div>
        {/if}
      </div>
    {:else}<p class="soft">No backups for this type of radio yet.</p>{/each}

  {:else}
    <div class="card">
      <p class="small soft">{radio?.about?.title} · {rid} · max message length {radio?.about?.max_text} bytes{radio?.status?.me?.radio ? ' · ' + radio.status.me.radio : ''}</p>
      <div class="row" style="flex-wrap:wrap">
        {#each radio?.about?.actions || [] as a}<button class:danger={!!a[2]} onclick={() => act(a)} disabled={!up}>{a[1]}{a[2] ? '…' : ''}</button>{/each}
      </div>
    </div>
    <KeysCard radio={rid} />
    {#if identifies && sid && sidDraft}
      <div class="card">
        <h3 style="margin-top:0">{t('Station identification')}</h3>
        <p class="small soft">{t('If you use this radio under an amateur license, MeshFu can identify your station: it adds your call sign to what it sends on this radio and keeps a log of what it sent.')}</p>
        <label class="row" style="color:var(--ink)"><input type="checkbox" bind:checked={sidDraft.on} disabled={!sidAdmin} style="width:auto" /> {t('Identify this station')}</label>
        <label for="sid-call">{t('Call sign')}</label>
        <input id="sid-call" bind:value={sidDraft.call} maxlength="14" disabled={!sidAdmin} autocomplete="off" autocapitalize="characters" spellcheck="false" style="max-width:12em" />
        <div style="margin-top:0.5em">
          <label class="row" style="color:var(--ink)"><input type="radio" name="sid-how" value="each" bind:group={sidDraft.how} disabled={!sidAdmin} style="width:auto" /> {t('At the end of each message ("… de {0}")', { 0: sidDraft.call.trim().toUpperCase() || 'W1AW' })}</label>
          <label class="row" style="color:var(--ink)"><input type="radio" name="sid-how" value="timer" bind:group={sidDraft.how} disabled={!sidAdmin} style="width:auto" /> {t('A short identification of its own: at least every 10 minutes while sending, and when sending stops')}</label>
        </div>
        <p class="small soft">{t('Only what MeshFu sends is identified. Packets the radio sends by itself (its position, telemetry and node details) follow the radio\'s own settings.')}</p>
        <p class="small soft">{t('Amateur rules in many countries forbid encryption. Check that the channels you use on this radio are open.')}</p>
        {#if sidAdmin}<div class="row"><span class="grow"></span><button class="primary" onclick={saveSid} disabled={!sidChanged}>{t('Save')}</button></div>{/if}
      </div>
      {#if sidLog.length || sid.on}
        <div class="card">
          <div class="row"><h3 class="grow" style="margin:0">{t('Sent on this radio (last 30 days)')}</h3><a href={`/api/radios/${rid}/station-log.csv`} download>{t('Download as CSV')}</a></div>
          {#if sidLog.length}
            {#if sidLog.length > 1}<div class="row phone"><span class="grow"></span><SortPick s={sidSort} /></div>{/if}
            <table class="small">
              <thead><tr><SortTh s={sidSort} key="t" /><SortTh s={sidSort} key="kind" /><SortTh s={sidSort} key="to" /><SortTh s={sidSort} key="text" /></tr></thead>
              <tbody>{#each sidSort.sort(sidLog) as r (r.id)}<tr><td>{clock(r.t)}</td><td>{sidWhat(r.kind)}</td><td>{r.peer || (r.channel ?? '')}</td><td class="wrap">{r.text || ''}</td></tr>{/each}</tbody>
            </table>
          {:else}<p class="soft small">{t('Nothing sent since identification was enabled.')}</p>{/if}
        </div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.6em; max-width: 52em; }
  .tabs button.on, button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
  .setting { padding: 0.3em 0 0.6em; border-bottom: 1px solid var(--line); } .setting:last-child { border: 0; }
  .bar { position: sticky; bottom: 0; background: var(--bg); padding: 0.6em 0; }
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.5); display: grid; place-items: center; z-index: 40; padding: 0.6em; }
  .qr { max-width: 44em; max-height: 92vh; overflow: auto; } .code { width: 15em; } .code :global(svg) { width: 100%; height: auto; background: #fff; }
  .keys { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
  .meshfu-ch { border-left: 3px solid var(--accent); }
  .tabs { flex-wrap: wrap; } .phone { display: none; } @media (max-width: 640px) { .phone { display: flex; } }
  table { width: 100%; border-collapse: collapse; } td, table :global(th) { padding: 0.2em 0.4em; border-top: 1px solid var(--line); vertical-align: top; text-align: left; } td.wrap { overflow-wrap: anywhere; }
  @media (max-width: 640px) { table thead { display: none; } table tr { display: block; border-top: 1px solid var(--line); padding: 0.3em 0; } table td { display: inline-block; border: 0; } table td.wrap { display: block; } }
</style>
