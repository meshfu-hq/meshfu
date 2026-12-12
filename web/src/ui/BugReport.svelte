<script lang="ts">
  // Report a bug (services/bugs.py): the user's words plus a log dump, kept on the server, with a Markdown document to paste into a
  // GitHub issue. Nothing is sent anywhere by MeshFu.
  import { app, attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs, dateText, timeText } from '../lib/prefs.svelte'
  import { trouble } from '../lib/bug'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  let what = $state(''), steps = $state(''), expected = $state(''), hide = $state(true), busy = $state(false), made: any = $state(null), list: any = $state(null), issue: any = $state(null), copied = $state(false)
  const admin = $derived(app.me.role === 'admin')
  const load = async () => { list = (await api('/api/bugs').catch(() => null)) || list }
  load()
  const page = () => ({
    build: app.config?.build, url_path: location.pathname + location.hash.split('?')[0], screen: app.tab, settings_tab: app.settingsTab, theme: prefs.theme, language: (prefs as any).lang,
    browser: navigator.userAgent, browser_languages: navigator.languages, window: `${innerWidth}x${innerHeight}`, pixel_ratio: devicePixelRatio, secure: isSecureContext,
    online: app.online, stale: app.stale, dark: app.dark?.on, radios: app.radios.map((r: any) => ({ id: r.id, protocol: r.protocol, state: r.status?.state })), trouble,
  })
  async function send(e: Event) {
    e.preventDefault(); busy = true
    const out = await attempt(() => api('/api/bugs', 'POST', { what, steps, expected, hide_addresses: hide, page: page() }))
    busy = false
    if (out) { made = out; say('Report saved.'); load(); showIssue(out.id) }
  }
  // the saved reports sort by anything they show, newest first to begin with
  const reportSort = sorter<any>('bug-reports', {
    title: { label: 'Title', get: (r) => r.title },
    t: { label: 'Time', get: (r) => r.t, kind: 'time' },
    ...(app.me.role === 'admin' ? { by: { label: 'Reported by', get: (r: any) => r.by } } : {}),     // only an administrator sees who
    size: { label: 'Size', get: (r) => r.bytes, kind: 'number' },
  }, 't')
  const stamp = (t: number) => { const x = new Date(t * 1000); return dateText(x) + ' ' + timeText(x) }
  const close = () => (app.showBug = false)
  async function showIssue(id: string) { copied = false; issue = await attempt(() => api(`/api/bugs/${id}/issue`)); if (issue) issue.id = id }
  async function copyIssue() {
    try { await navigator.clipboard.writeText(issue.markdown); copied = true }
    catch { const t = document.getElementById('bi') as HTMLTextAreaElement | null; t?.select(); say('Press Ctrl+C (or ⌘C) to copy the selected text.') }
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape') close() }} />
<div class="veil" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) close() }}>
  <div class="card box" role="dialog" aria-modal="true" aria-label="Report a bug">
    <div class="row"><h3 class="grow">Report a bug</h3><button class="plain" onclick={close} aria-label="Close">✕</button></div>
    {#if !made}
      <form onsubmit={send}>
        <label for="bw">What went wrong?</label><textarea id="bw" bind:value={what} rows="4" maxlength="6000" required placeholder="The map stayed blank after I added a second radio."></textarea>
        <label for="bs">What did you do just before? (optional)</label><textarea id="bs" bind:value={steps} rows="3" maxlength="6000"></textarea>
        <label for="be">What did you expect instead? (optional)</label><textarea id="be" bind:value={expected} rows="2" maxlength="6000"></textarea>
        <label class="row pick"><input type="checkbox" bind:checked={hide} /> Leave network addresses out of the report</label>
        <p class="small soft">With your words go: the server log, versions, the state of each radio, row counts and settings, and what this page knew (its build, your browser, the screen that was open, errors it ran into). Text that looks like a key, password, token, channel link or position is replaced first. No messages are included.</p>
        {#if admin}<p class="small soft">The log in memory starts again at every restart. To have the log from before a restart in a report, switch on the log file under Settings, Server.</p>{/if}
        <p class="small soft">{#if admin}The report is saved on this server. MeshFu sends it nowhere.{:else}The report is saved on this server for the administrator. MeshFu sends it nowhere.{/if}</p>
        <div class="row"><button class="primary" disabled={busy || what.trim().length < 10}>{busy ? 'Saving…' : 'Save the report'}</button><button type="button" onclick={close}>Cancel</button></div>
      </form>
    {:else}
      <p><strong>Report {made.id} is saved.</strong></p>
      {#if !admin}<p class="small">The administrator of this MeshFu finds it under Settings, About. To post it yourself, use the document below.</p>{/if}
      <div class="row"><button onclick={() => { made = null; what = steps = expected = '' }}>Another report</button><button class="primary" onclick={close}>Done</button></div>
    {/if}
    {#if issue}
      <h3 style="margin-top:1em">For a GitHub issue</h3>
      <p class="small">Read it first: secrets are removed by pattern, which can miss things, and the log can name radios, nodes and users.</p>
      <textarea id="bi" readonly rows="12" class="mono" value={issue.markdown}></textarea>
      <div class="row wrap">
        <button class="primary" onclick={copyIssue}>{copied ? 'Copied' : 'Copy for GitHub'}</button>
        <a class="button" href={`/api/bugs/${issue.id}.md`} download>Download .md</a>
        <a class="button" href={issue.url} target="_blank" rel="noopener noreferrer">Open a new issue</a>
        <a class="button" href={`/api/bugs/${issue.id}.zip`} download>Full report (.zip)</a>
      </div>
      <p class="small soft">Open a new issue fills in the title; paste the copied text as the description. It needs the internet and a GitHub account. The .zip has the whole log and can be attached to the issue.</p>
    {/if}
    {#if list?.reports.length}
      <div class="row" style="margin:1em 0 0.5em"><h3 class="grow" style="margin:0">{admin ? 'Reports on this server' : 'Your reports'}</h3><SortPick s={reportSort} /></div>
      {#each reportSort.sort(list.reports) as r (r.id)}
        <div class="row line small"><div class="grow"><span translate="no">{r.title}</span><div class="soft">{stamp(r.t)}{admin ? ' · ' + r.by : ''} · {Math.max(1, Math.round(r.bytes / 1024))} KB</div></div>
          <button onclick={() => showIssue(r.id)}>For GitHub</button>
          <a class="button" href={`/api/bugs/${r.id}.zip`} download>Download</a>
          {#if admin}<button class="danger" onclick={async () => { if (confirm('Delete this report?')) list = (await attempt(() => api('/api/bugs/' + r.id, 'DELETE'))) ? await api('/api/bugs') : list }}>Delete</button>{/if}</div>
      {/each}
      <p class="small soft">The newest 30 are kept.</p>
    {/if}
  </div>
</div>

<style>
  .veil { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); display: grid; place-items: center; z-index: 70; padding: 0.6em; }
  .box { width: min(38em, 100%); max-height: 92vh; overflow-y: auto; }
  form { display: flex; flex-direction: column; gap: 0.25em; } form label { margin-top: 0.4em; }
  .pick { color: var(--ink); } .pick input { width: auto; }
  textarea.mono { font-family: ui-monospace, monospace; font-size: 0.8em; width: 100%; }
  .wrap { flex-wrap: wrap; gap: 0.4em; }
  .line { padding: 0.35em 0; border-bottom: 1px solid var(--line); } .line button, .line a { padding: 0.15em 0.6em; }
</style>
