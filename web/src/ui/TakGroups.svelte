<script lang="ts">
  // Groups and roles for the TAK devices (services/tak_groups.py): who sees whom, and what each member may do. An event
  // reaches a device only through a group both are in (the sender with "out", the receiver with "in"), as on the
  // official TAK Server. Roles: the TAK apps' own eight, and roles of MeshFu's own that the apps may not show.
  import { app, attempt } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'

  let v = $state<any>(null), open = $state(''), busy = $state(false)
  let gName = $state(''), gText = $state(''), rName = $state('')
  let mIdent = $state(''), mTyped = $state(''), mDir = $state('both'), mRole = $state('team-member')
  const load = async () => { v = (await api('/api/tak/groups').catch(() => null)) || v }
  $effect(() => { void app.tak?.clients; load() })
  const call = async (fn: () => Promise<any>) => { busy = true; const out = await attempt(fn); busy = false; if (out) v = out; return out }

  const PERM: Record<string, string> = { receive: 'Receive', send: 'Send positions and markers', chat: 'Chat', files: 'Files', alert: 'Alerts', missions: 'Missions' }
  const DIR: Record<string, string> = { both: 'Send and receive', in: 'Receive only', out: 'Send only' }
  const roleName = (id: string) => v?.roles.find((r: any) => r.id === id)?.name || id
  const groupName = (id: string) => (id === 'everyone' ? t('Everyone') : v?.groups.find((g: any) => g.id === id)?.name || id)
  const identWords = (i: string) => i.replace(/^cert:/, '🔒 ').replace(/^uid:/, '').replace(/^callsign:/, '')

  const groupSort = sorter<any>('tak-groups', {
    name: { label: 'Name', get: (g) => g.name },
    members: { label: 'Members', get: (g) => g.members, kind: 'number' },
    description: { label: 'Description', get: (g) => g.description || '' },
  }, 'name')
  const memberSort = sorter<any>('tak-group-members', {
    identity: { label: 'Member', get: (m) => identWords(m.identity) },
    kind: { label: 'Known by', get: (m) => m.kind },
    direction: { label: 'Direction', get: (m) => m.direction },
    role: { label: 'Role', get: (m) => roleName(m.role) },
  }, 'identity')
  const roleSort = sorter<any>('tak-roles', {
    name: { label: 'Name', get: (r) => r.name },
    builtin: { label: 'TAK app role', get: (r) => !!r.builtin, kind: 'flag' },
    members: { label: 'Members', get: (r) => r.members, kind: 'number' },
  }, 'name')

  const members = $derived((v?.members || []).filter((m: any) => m.group === open))
  const choices = $derived([
    ...(v?.certs || []).map((n: string) => 'cert:' + n),
    ...(v?.people || []).map((n: string) => 'cert:' + n),
    ...(v?.devices || []).flatMap((d: any) => d.keys),
  ].filter((x: string, i: number, all: string[]) => all.indexOf(x) === i))
  const loose = $derived((v?.devices || []).filter((d: any) => !d.groups.length))

  async function addGroup() { if (await call(() => api('/api/tak/groups', 'POST', { name: gName.trim(), description: gText.trim() }))) { gName = ''; gText = '' } }
  async function removeGroup(g: any) { if (confirm(t('Delete the group {name}? Its memberships go with it.', { name: g.name }))) { await call(() => api('/api/tak/groups/' + g.id, 'DELETE')); if (open === g.id) open = '' } }
  async function setMember(identity: string, direction: string, role: string) {
    const body = { identity, direction, role, confirm: false }
    let out = await call(() => api('/api/tak/groups/' + open + '/members', 'PUT', body))
    if (out?.answer?.confirm) {                    // a role of MeshFu's own: the TAK apps may not show or report it
      if (!confirm(t('{role} is not one of the TAK apps\' own roles. TAK apps may not show or report it properly. Give it anyway?', { role: out.answer.confirm.role }))) return null
      out = await call(() => api('/api/tak/groups/' + open + '/members', 'PUT', { ...body, confirm: true }))
    }
    return out
  }
  async function addMember() {
    const identity = (mIdent === '_typed' ? mTyped : mIdent).trim()
    if (identity && (await setMember(identity, mDir, mRole))?.answer?.ok) { mIdent = ''; mTyped = '' }
  }
  async function removeMember(m: any) { await call(() => api('/api/tak/groups/' + open + '/members?identity=' + encodeURIComponent(m.identity), 'DELETE')) }
  async function addRole() { if (await call(() => api('/api/tak/roles', 'POST', { name: rName.trim(), permissions: { receive: true, send: true, chat: true } }))) rName = '' }
  async function setPerm(r: any, p: string, on: boolean) { await call(() => api('/api/tak/roles/' + r.id, 'PATCH', { permissions: { [p]: on } })) }
  async function removeRole(r: any) { if (confirm(t('Delete the role {name}?', { name: r.name }))) await call(() => api('/api/tak/roles/' + r.id, 'DELETE')) }
  const setOwn = (id: string, on: boolean) => call(() => api('/api/tak/groups-settings', 'PUT', { own: on ? [...v.own, id] : v.own.filter((g: string) => g !== id) }))
</script>

{#if v}
  <div class="card">
    <div class="row"><h3 class="grow" style="margin:0">Groups and roles</h3>{#if v.groups.length > 1}<SortPick s={groupSort} />{/if}</div>
    <p class="small soft">A device sees what another sends only through a group both are in: the sender as a member that sends, the other as one that receives. A device can be in several groups. Until a device is put in a group, it is in Everyone.</p>
    {#if !v.tls}<p class="small note">{v.identity_note}</p>{/if}
    <div class="scroll"><table class="small groups"><thead><tr><SortTh s={groupSort} key="name" /><SortTh s={groupSort} key="members" /><th></th></tr></thead>
      <tbody>{#each groupSort.sort(v.groups) as g (g.id)}<tr class:on={open === g.id}><td style="overflow-wrap:anywhere"><span translate={g.builtin ? undefined : 'no'}>{groupName(g.id)}</span>{#if g.description}<div class="soft" translate="no">{g.description}</div>{/if}</td><td>{g.members}</td>
        <td class="acts"><button class="open" onclick={() => (open = open === g.id ? '' : g.id)}>{open === g.id ? 'Close' : 'Members'}</button>{#if !g.builtin} <button class="danger" onclick={() => removeGroup(g)} disabled={busy}>Delete</button>{/if}</td></tr>{/each}</tbody></table></div>
    <div class="row wrap small form"><input placeholder="Group name" bind:value={gName} maxlength={v.limits.group_name} style="flex:1 1 9em;min-width:0" /><input placeholder="Description (optional)" bind:value={gText} maxlength={v.limits.description} style="flex:2 1 12em;min-width:0" /><button onclick={addGroup} disabled={busy || !gName.trim()}>Add a group</button></div>

    {#if open}
      <div class="inside">
        <div class="row"><h4 class="grow" style="margin:0.2em 0" translate={open === 'everyone' ? undefined : 'no'}>{groupName(open)}</h4>{#if members.length > 1}<SortPick s={memberSort} />{/if}</div>
        {#if members.length}
          <div class="scroll"><table class="small members"><thead><tr><SortTh s={memberSort} key="identity" /><SortTh s={memberSort} key="role" /><th></th></tr></thead>
            <tbody>{#each memberSort.sort(members) as m (m.identity)}<tr><td style="overflow-wrap:anywhere"><span translate="no">{identWords(m.identity)}</span><div class="soft">{m.kind === 'cert' ? 'Certificate' : m.kind === 'uid' ? 'Device ID' : 'Callsign'}</div></td>
              <td><select value={m.direction} onchange={(e) => setMember(m.identity, e.currentTarget.value, m.role)} disabled={busy} aria-label={t('Direction')}>{#each v.directions as d (d)}<option value={d}>{DIR[d]}</option>{/each}</select>
                <select value={m.role} onchange={(e) => setMember(m.identity, m.direction, e.currentTarget.value)} disabled={busy} aria-label={t('Role')}>{#each v.roles as r (r.id)}<option value={r.id}>{r.name}</option>{/each}</select></td>
              <td class="acts"><button class="danger" onclick={() => removeMember(m)} disabled={busy}>Remove</button></td></tr>{/each}</tbody></table></div>
        {:else}<p class="small soft">{open === 'everyone' && v.unlisted ? 'Every device not put in another group is in Everyone.' : 'No members yet.'}</p>{/if}
        <div class="row wrap small form">
          <select bind:value={mIdent} style="flex:1 1 100%;min-width:0;max-width:100%"><option value="">Choose a device, a person or a certificate…</option>{#each choices as c (c)}<option value={c}>{identWords(c)}</option>{/each}<option value="_typed">Type it…</option></select>
          {#if mIdent === '_typed'}<input placeholder="cert:NAME, uid:ID or callsign:NAME" bind:value={mTyped} style="flex:1 1 100%;min-width:0" />{/if}
          <select bind:value={mDir} style="flex:1 1 8em;min-width:0">{#each v.directions as d (d)}<option value={d}>{DIR[d]}</option>{/each}</select>
          <select bind:value={mRole} style="flex:1 1 8em;min-width:0">{#each v.roles as r (r.id)}<option value={r.id}>{r.name}</option>{/each}</select>
          <button onclick={addMember} disabled={busy || !(mIdent === '_typed' ? mTyped.trim() : mIdent)}>Add to the group</button>
        </div>
      </div>
    {/if}

    <label class="row check small" style="margin-top:0.8em"><input type="checkbox" checked={v.unlisted} onchange={(e) => call(() => api('/api/tak/groups-settings', 'PUT', { unlisted: e.currentTarget.checked }))} disabled={busy} /> <span>Devices not put in any group are in Everyone</span></label>
    {#if !v.unlisted && loose.length}<p class="small note">{loose.length === 1 ? t('1 connected device is in no group: it hears nothing and reaches no one.') : t('{n} connected devices are in no group: they hear nothing and reach no one.', { n: loose.length })}</p>{/if}
    <p class="small" style="margin:0.6em 0 0.2em">MeshFu's own events (its mesh nodes, drawings and this server) go to:</p>
    <div class="row wrap small">{#each v.groups as g (g.id)}<label class="row check"><input type="checkbox" checked={v.own.includes(g.id)} onchange={(e) => setOwn(g.id, e.currentTarget.checked)} disabled={busy} /> <span translate={g.builtin ? undefined : 'no'}>{groupName(g.id)}</span></label>{/each}</div>

    <div class="row" style="margin-top:1em"><h4 class="grow" style="margin:0">Roles</h4>{#if v.roles.length > 1}<SortPick s={roleSort} />{/if}</div>
    <p class="small soft">A role says what a member may do in a group. The first eight are the TAK apps' own; the others are MeshFu's own.</p>
    {#if v.note}<p class="small note">{v.note.n === 1 ? t('1 of your roles is not among the TAK apps\' own eight: TAK apps may not show or report it properly.') : t('{n} of your roles are not among the TAK apps\' own eight: TAK apps may not show or report them properly.', { n: v.note.n })}</p>{/if}
    <div class="scroll"><table class="small"><thead><tr><SortTh s={roleSort} key="name" /><SortTh s={roleSort} key="builtin" /><SortTh s={roleSort} key="members" />{#each v.permissions as p (p)}<th>{PERM[p] || p}</th>{/each}<th></th></tr></thead>
      <tbody>{#each roleSort.sort(v.roles) as r (r.id)}<tr><td translate={r.builtin ? undefined : 'no'}>{r.name}</td><td>{r.builtin ? 'Yes' : 'No'}</td><td>{r.members}</td>
        {#each v.permissions as p (p)}<td><input type="checkbox" checked={!!r.may[p]} onchange={(e) => setPerm(r, p, e.currentTarget.checked)} disabled={busy} aria-label={PERM[p] || p} style="width:auto" /></td>{/each}
        <td class="acts">{#if !r.builtin}<button class="danger" onclick={() => removeRole(r)} disabled={busy}>Delete</button>{/if}</td></tr>{/each}</tbody></table></div>
    <div class="row wrap small form"><input placeholder="Role name" bind:value={rName} maxlength={v.limits.role_name} style="flex:1 1 10em;min-width:0" /><button onclick={addRole} disabled={busy || !rName.trim()}>Add a role</button>
      <span class="soft">{t('{n} of {most} roles.', { n: v.roles.length, most: v.limits.roles })}</span></div>
  </div>
{/if}

<style>
  .wrap { flex-wrap: wrap; } .form { gap: 0.4em; }
  .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } table :global(th) { text-align: left; color: var(--soft); font-weight: 600; }
  table :global(th), td { padding: 0.25em 0.8em 0.25em 0; } .acts { white-space: nowrap; } tr.on td { background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .inside { border-top: 1px solid var(--line); margin-top: 0.6em; padding-top: 0.4em; min-width: 0; } .form { margin-top: 0.5em; } .check { color: var(--ink); margin: 0.1em 0.6em 0.1em 0; } .check input { width: auto; }
  .members td:nth-child(2) select { display: block; width: 100%; margin: 0.1em 0; } .members td:first-child { min-width: 7em; }
  .groups td:first-child { min-width: 8em; } .groups .acts { white-space: normal; text-align: right; } .groups .acts button { margin: 0.1em 0; }
  .note { border-left: 3px solid var(--accent); padding: 0.3em 0.6em; margin: 0.5em 0; } select { max-width: 100%; }
</style>
