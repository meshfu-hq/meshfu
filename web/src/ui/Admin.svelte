<script lang="ts">
  import { onMount } from 'svelte'
  import { app, attempt, clock, say } from '../lib/state.svelte'
  import { locale } from '../lib/prefs.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'
  import ViewsCard from './ViewsCard.svelte'
  import SimpleAccessCard from './SimpleAccessCard.svelte'

  let accounts = $state<any[]>([]), audit = $state<any[]>([])
  let name = $state(''), role = $state('operator'), password = $state('')
  const levels: [string, string][] = [['kid', "Kid: the kids' screen only"], ['adult', 'Adult (simple): the simple view only'], ['viewer', 'Viewer: read-only'],
    ['operator', 'Operator: chat, node requests, map'], ['admin', 'Administrator: radios, keys, accounts']]
  // what each level may do, said plainly under the choice (the two simplified levels are enforced by the server: api/simple_access.py)
  const ABOUT: Record<string, string> = {
    kid: "Three big buttons: I'm OK, come and get me, and where am I. It can send those to its Safety circle and see where it is, nothing else. Leaving the screen is signing out.",
    adult: "The simple view, and nothing else: messages with the people of its Safety circles and the ones you add below, where those people are, I'm OK or I need help, check-ins, and Find. No settings, radios or channels.",
    viewer: 'Reads everything: messages, nodes, the map. Sends nothing and changes nothing.',
    operator: 'Chats, asks nodes, uses the map and prints. Does not change radios, keys or accounts.',
    admin: 'Everything, including radio settings, keys, plugins and accounts.',
  }

  async function load() {
    accounts = (await attempt(() => api('/api/accounts'))) || []
    audit = (await attempt(() => api('/api/audit'))) || []
  }
  onMount(load)
  // both lists sort by any of what they show
  const ROLE: Record<string, number> = { kid: -2, adult: -1, viewer: 0, operator: 1, admin: 2 }
  const acctSort = sorter<any>('admin-accounts', {
    name: { label: 'Name', get: (a) => a.name },
    role: { label: 'Role', get: (a) => ROLE[a.role] ?? 9, kind: 'number' },
    disabled: { label: 'Disabled', get: (a) => !!a.disabled, kind: 'flag' },
  }, 'name')
  const auditSort = sorter<any>('admin-audit', {
    t: { label: 'Time', get: (a) => a.t, kind: 'time' },
    who: { label: 'Who', get: (a) => a.who },
    what: { label: 'What', get: (a) => a.what + (a.detail ? ': ' + a.detail : '') },
  }, 't')

  async function add(e: Event) {
    e.preventDefault()
    const out = await attempt(() => api('/api/accounts', 'POST', { name, role, password }))
    if (out) { accounts = out; name = ''; password = ''; say('Account added.') }
  }
  async function change(a: any, body: object) {
    const out = await attempt(() => api('/api/accounts/' + a.id, 'PATCH', body))
    if (out) accounts = out
    else await load()
  }

  let placeNames = $state<any>(null), placeTimer: ReturnType<typeof setTimeout> | undefined
  // the list of place names can be fetched from here (it was a command on the server only); its progress is read until it ends
  async function readPlaces() {
    placeNames = (await api('/api/places').catch(() => null)) || placeNames
    clearTimeout(placeTimer)
    if (placeNames?.job?.step === 'fetching') placeTimer = setTimeout(readPlaces, 2500)
  }
  async function fetchPlaces(which: 'us' | 'world') {
    const out = await attempt(() => api('/api/places/fetch', 'POST', { which }))
    if (out) { placeNames = out; clearTimeout(placeTimer); placeTimer = setTimeout(readPlaces, 2500) }
  }
  onMount(() => { readPlaces(); return () => clearTimeout(placeTimer) })
</script>

<div class="page">
  <div class="row"><h2 class="grow" style="margin:0">Accounts</h2><SortPick s={acctSort} /></div>
  <div class="card">
    {#each acctSort.sort(accounts) as a (a.id)}
      <div class="row acct">
        <strong class="grow" class:soft={a.disabled}>{a.name}{a.disabled ? ' (disabled)' : ''}</strong>
        <select value={a.role} onchange={(e) => change(a, { role: e.currentTarget.value })} style="width:auto">
          {#each levels as [id, title]}<option value={id}>{title}</option>{/each}
        </select>
        <button onclick={() => change(a, { disabled: !a.disabled })}>{a.disabled ? 'Enable' : 'Disable'}</button>
      </div>
    {/each}
  </div>
  <form class="card" onsubmit={add}>
    <h3>Add account</h3>
    <label for="an">Name</label><input id="an" bind:value={name} required autocomplete="off" />
    <label for="ar">Role</label>
    <select id="ar" bind:value={role}>{#each levels as [id, title]}<option value={id}>{title}</option>{/each}</select>
    <p class="small soft">{ABOUT[role]}</p>
    <label for="ap">Password (at least 8 characters)</label><input id="ap" type="password" bind:value={password} required minlength="8" autocomplete="new-password" />
    <p><button class="primary">Add</button></p>
  </form>

  <ViewsCard />
  <SimpleAccessCard {accounts} />

  <h2>Plugins</h2>
  <div class="card"><p>Plugins are managed on a separate page. <button onclick={() => (app.tab = 'plugins')}>Open plugin manager</button></p></div>

  <h2>Place names</h2>
  <div class="card">
    {#if placeNames?.places}
      <p>{placeNames.places.toLocaleString(locale())} places are stored on this server for the Town locator and other plugins. No lookups are made over the internet.</p>
      <div class="small soft">{#each placeNames.sources as s}{s.name}: {s.rows.toLocaleString(locale())}{s.credit ? ' · ' + s.credit : ''}<br />{/each}</div>
    {:else}
      <p>No place names are stored yet. Without them MeshFu cannot name the nearest town: quick responses leave the municipality and administrative division open, and the Town locator has nothing to show.</p>
    {/if}
    {#if placeNames?.job?.step === 'fetching'}
      <p role="status">Fetching the place names… This can take a minute.</p>
    {:else}
      {#if placeNames?.job?.step === 'failed'}<p class="bad">{t('The place names could not be fetched: {why}', { why: placeNames.job.error })}</p>{/if}
      {#if placeNames?.job?.step === 'done'}<p class="small soft" role="status">{t('{n} places were added.', { n: (placeNames.job.added || 0).toLocaleString(locale()) })}</p>{/if}
      <div class="row" style="flex-wrap:wrap">
        <button onclick={() => fetchPlaces('us')}>Fetch the United States</button>
        <button onclick={() => fetchPlaces('world')}>Fetch cities worldwide</button>
      </div>
      <p class="small soft">Fetched once, over the internet: the United States from the US Census Bureau (about 3 MB), cities worldwide from GeoNames (about 14 MB). After that nothing is looked up outside.</p>
      <p class="small soft"><span>The same can be done with a command on the server:</span><br /><code translate="no">meshfu places fetch us</code><br /><code translate="no">meshfu places fetch world</code></p>
    {/if}
  </div>

  <h2>Server backup</h2>
  <div class="card">
    <p class="small soft">A single file containing the database, the key that encrypts stored secrets, installed plugins and the radio backups. <strong>It contains keys and password hashes: protect it like a key.</strong> To restore it, run <code>meshfu restore FILE</code> on the server while the server is stopped.</p>
    <p><a class="button" href="/api/backup" download>Download backup</a></p>
  </div>

  <h2>Audit log</h2>
  <p class="small soft">Changes to radios, accounts and keys, and every use of emergency access.</p>
  <div class="card audit small">
    <table class="audit-t"><thead><tr><SortTh s={auditSort} key="t" /><SortTh s={auditSort} key="who" /><SortTh s={auditSort} key="what" /></tr></thead>
      <tbody>{#each auditSort.sort(audit) as a (a.id)}
        <tr class:glass={a.what.includes('BREAK GLASS')}><td class="soft when">{clock(a.t)}</td><td class="who">{a.who}</td><td>{a.what}{a.detail ? ': ' + a.detail : ''}</td></tr>
      {:else}<tr><td colspan="3" class="soft">No entries yet.</td></tr>{/each}</tbody></table>
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 52em; }
  .acct { padding: 0.3em 0; border-bottom: 1px solid var(--line); }
  .acct:last-child { border: 0; }
  .audit-t { width: 100%; border-collapse: collapse; } .audit-t td, .audit-t :global(th) { text-align: left; padding: 0.2em 0.5em 0.2em 0; vertical-align: baseline; }
  .when { width: 8.5em; white-space: nowrap; } .who { width: 9em; max-width: 9em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .glass { color: var(--bad); font-weight: 600; }
  .button { display: inline-block; border: 1px solid var(--line); border-radius: 6px; padding: 0.4em 0.8em; text-decoration: none; color: var(--ink); background: var(--panel); }
</style>
