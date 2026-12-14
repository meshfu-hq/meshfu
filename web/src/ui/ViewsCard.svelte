<script lang="ts">
  // Admin: the view each account starts in (full, simple, or the kids' screen), whether it may switch to the full view
  // by itself, and the PIN that leaves the kids' screen (services/views.py). The PIN is never shown back.
  import { onMount } from 'svelte'
  import { api } from '../lib/api'
  import { attempt, say } from '../lib/state.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import { t } from '../lib/i18n.svelte'
  import SortPick from './SortPick.svelte'

  type Row = { id: number; name: string; role: string; disabled: boolean; start: string; now: string; leave: boolean; pin: boolean; by_level?: boolean }
  let rows = $state<Row[]>([]), pins = $state<Record<string, string>>({})
  const NAMES: Record<string, string> = { full: 'Full view', simple: 'Simple view', kids: "Kids' screen" }
  const sort = sorter<Row>('views', {
    name: { label: 'Account', get: (r) => r.name },
    role: { label: 'Role', get: (r) => r.role },
    start: { label: 'Starts in', get: (r) => NAMES[r.start] },
    now: { label: 'In now', get: (r) => NAMES[r.now] },
    leave: { label: 'May switch to the full view', get: (r) => r.leave, kind: 'flag' },
  }, 'name')
  onMount(async () => { rows = (await attempt(() => api('/api/views')))?.accounts || [] })
  async function put(r: Row, body: any) {
    const out = await attempt(() => api('/api/views/' + encodeURIComponent(r.name), 'PUT', { start: r.start, leave: r.leave, ...body }))
    if (out) { rows = out.accounts; pins[r.name] = ''; say(t('{account} starts in: {view}.', { account: r.name, view: t(NAMES[out.view.start]) })) }
    else rows = (await attempt(() => api('/api/views')))?.accounts || rows      // put back what the server has
  }
</script>

<div class="row"><h2 class="grow" style="margin:0">Views</h2>{#if rows.length > 1}<SortPick s={sort} />{/if}</div>
<div class="card">
  <p class="small soft">The simple view has four big buttons (messages, where everyone is, I'm OK or I need help, get directions) and no radio details. The kids' screen has three (I'm OK, come and get me, where am I) and needs a PIN to leave. They make MeshFu simpler to use; they do not change what an account may do. For a child, use the kid level: it always has the kids' screen and can reach nothing else.</p>
  {#each sort.sort(rows) as r (r.id)}
    <div class="acct">
      <strong class:soft={r.disabled}>{r.name}</strong> <span class="small soft"><span>{r.role}</span>{#if r.now !== r.start} · <span>{t('Now in: {view}', { view: t(NAMES[r.now]) })}</span>{/if}</span>
      {#if r.by_level}
        <p class="small soft">{r.role === 'kid' ? t("A kid account always has the kids' screen. Its level decides it.") : t('An adult (simple) account always has the simple view. Its level decides it.')}</p>
      {:else}
      <div class="row wrap">
        <label class="small">Starts in <select value={r.start} onchange={(e) => put(r, { start: e.currentTarget.value, ...(pins[r.name] ? { pin: pins[r.name] } : {}) })} style="width:auto">
          {#each Object.entries(NAMES) as [k, v]}<option value={k}>{t(v)}</option>{/each}</select></label>
        {#if r.start !== 'full'}<label class="small pick"><input type="checkbox" checked={r.leave} onchange={(e) => put(r, { leave: e.currentTarget.checked })} style="width:auto" /> May switch to the full view</label>{/if}
      </div>
      <div class="row wrap">
        <input class="pin" bind:value={pins[r.name]} inputmode="numeric" autocomplete="new-password" type="password" maxlength="8" placeholder={r.pin ? t('New PIN') : t('PIN, 4 to 8 digits')} aria-label={t('PIN for {account}', { account: r.name })} />
        <button disabled={!/^\d{4,8}$/.test(pins[r.name] || '')} onclick={() => put(r, { pin: pins[r.name] })}>{r.pin ? 'Change the PIN' : 'Set the PIN'}</button>
        {#if r.pin && r.start !== 'kids'}<button onclick={() => put(r, { clear_pin: true })}>Remove the PIN</button>{/if}
      </div>
      {/if}
    </div>
  {/each}
</div>

<style>
  .acct { display: flex; flex-direction: column; gap: 0.3em; padding: 0.5em 0; border-bottom: 1px solid var(--line); }
  .acct:last-child { border-bottom: 0; }
  .wrap { flex-wrap: wrap; gap: 0.5em; } .pick { display: flex; gap: 0.4em; align-items: center; margin: 0; }
  .pin { width: 10em; }
</style>
