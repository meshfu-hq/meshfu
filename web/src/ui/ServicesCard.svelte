<script lang="ts">
  // The other services MeshFu uses (map tiles, route engine, map print service), set here with the start-up values
  // as defaults and a way back to them; and the network check (services/netcheck.py). Administrators only.
  import { onMount } from 'svelte'
  import { attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  const NAMES = ['tiles', 'router', 'printer'] as const
  const EXAMPLE: Record<string, string> = { tiles: 'http://tiles:8080/styles/basic/{z}/{x}/{y}.png', router: 'http://routes:17777', printer: 'http://mapprinter:8100' }
  const ABOUT: Record<string, string> = {
    tiles: 'A tile server for the base map, as an address with {z}, {x} and {y} where the zoom level and the tile go.',
    router: 'A BRouter route engine for planning routes. The route planner installed in Plan and print comes first while it runs.',
    printer: 'A map print service that makes printable map sheets. Without one, Plan and print makes them itself.',
  }
  let svc = $state<any>(null), edit = $state<Record<string, { value: string; attribution: string }>>({}), tests = $state<Record<string, any>>({}), busy = $state('')
  function take(v: any) {
    svc = v
    for (const n of NAMES) edit[n] = { value: v[n].value || '', attribution: v[n].attribution || '' }
  }
  onMount(async () => { const v = await attempt(() => api('/api/services')); if (v) take(v) })
  async function save(n: string) {
    const v = await attempt(() => api('/api/services/' + n, 'PUT', { value: edit[n].value, attribution: edit[n].attribution }))
    if (v) { take(v); tests[n] = null; say('Saved. In use now.') }
  }
  async function reset(n?: string) {
    const v = await attempt(() => api('/api/services' + (n ? '/' + n : ''), 'DELETE'))
    if (v) { take(v); tests = {}; say(n ? 'Back to the default.' : 'All back to the defaults.') }
  }
  async function test(n: string) {
    busy = n
    tests[n] = await attempt(() => api(`/api/services/${n}/test`, 'POST', { value: edit[n].value }))
    busy = ''
  }
  const result = (t: any) => (t.ok ? (t.status && t.status !== 200 ? `It answered in ${t.ms} ms (status ${t.status}).` : `It answered in ${t.ms} ms.`) : t.tried ? `No answer: ${t.why}` : t.why)
  const SOURCE: Record<string, string> = { here: 'Set here', startup: 'From the start-up settings', none: 'Built-in default' }

  // ---- network check
  let net = $state<any>(null), checking = $state(false)
  async function check() { checking = true; net = await attempt(() => api('/api/network-check')); checking = false }
  const addrSort = sorter<any>('services-net-addresses', { address: { label: 'Address', get: (a) => a.address }, iface: { label: 'Network interface', get: (a) => a.iface } }, 'address')
  const cols = (first: string) => ({
    name: { label: first, get: (x: any) => x.label || x.title },
    target: { label: 'Address', get: (x: any) => `${x.host}:${x.port}` },
    ok: { label: 'Answers', get: (x: any) => !!x.ok, kind: 'flag' as const },
    ms: { label: 'Time', get: (x: any) => x.ms, kind: 'number' as const },
    source: { label: 'From', get: (x: any) => x.source },
    why: { label: 'Why not', get: (x: any) => x.why },
  })
  const radioSort = sorter<any>('services-net-radios', cols('Radio'), 'ok', 'asc')
  const svcSort = sorter<any>('services-net-services', cols('Service'), 'name')
</script>

<div class="card">
  <div class="row" style="margin-bottom:0.4em"><h3 class="grow" style="margin:0">Other services MeshFu uses</h3>
    {#if svc && NAMES.some((n) => svc[n].source === 'here')}<button onclick={() => reset()}>Reset all to the defaults</button>{/if}</div>
  <p class="small soft">Each starts with its default: the address set when MeshFu was started, or else what MeshFu uses by itself. A value set here is used instead, at once, with no restart. Reset goes back to the default.</p>
  {#if !svc}<p class="soft">Loading…</p>
  {:else}
    {#each NAMES as n (n)}
      <div class="svc">
        <div class="row"><strong class="grow">{svc[n].title}</strong><span class="chip" style="background:{svc[n].source === 'here' ? 'var(--accent)' : 'var(--soft)'}">{SOURCE[svc[n].source]}</span></div>
        <p class="small soft">{ABOUT[n]}</p>
        <div class="row wrap"><input class="grow" bind:value={edit[n].value} placeholder={svc[n].startup || svc[n].builtin?.value || EXAMPLE[n]} aria-label={svc[n].title} translate="no" />
          <button class="primary" onclick={() => save(n)}>Save</button>
          <button onclick={() => test(n)} disabled={busy === n}>{busy === n ? 'Trying…' : 'Test'}</button>
          <button onclick={() => reset(n)} disabled={svc[n].source !== 'here'} title="Back to the value MeshFu was started with">Reset to default</button></div>
        {#if n === 'tiles'}<div class="row" style="margin-top:0.3em"><input class="grow" bind:value={edit[n].attribution} placeholder="© OpenStreetMap contributors" aria-label="Credit shown on the map" /></div>{/if}
        {#if tests[n]}<p class="small" class:bad={!tests[n].ok} class:ok={tests[n].ok}>{result(tests[n])}</p>{/if}
        {#if svc[n].startup}<p class="small soft"><span>Default:</span> <span translate="no">{svc[n].startup}</span></p>
        {:else if svc[n].builtin}<p class="small soft"><span>Default:</span> <span>{svc[n].builtin.text}</span>{#if svc[n].builtin.value} <span translate="no">({svc[n].builtin.value})</span>{/if}</p>{/if}
      </div>
    {/each}
  {/if}
</div>

<div class="card">
  <div class="row" style="margin-bottom:0.4em"><h3 class="grow" style="margin:0">Network check</h3><button onclick={check} disabled={checking}>{checking ? 'Checking…' : 'Check now'}</button></div>
  <p class="small soft">Whether each radio with a network address and each service above answers, and from which of this server's addresses. Useful after a change to the network MeshFu runs on.</p>
  {#if net}
    {#if net.default}<p class="small">{net.default.gateway ? `Default route: ${net.default.iface}, through gateway ${net.default.gateway}.` : `Default route: ${net.default.iface}, no gateway.`}</p>{/if}
    {#if net.container}<p class="small soft">{net.networks > 1 ? `MeshFu runs in a container on ${net.networks} networks.` : 'MeshFu runs in a container.'}</p>{/if}
    {#if net.hint}<div class="hint small"><p>{net.hint}</p><p><a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/CONTAINER.md#reaching-other-services" target="_blank" rel="noopener noreferrer">Container guide: reaching other services</a></p></div>{/if}
    {#if net.addresses.length}
      <table class="nt small"><thead><tr><SortTh s={addrSort} key="address" /><SortTh s={addrSort} key="iface" /></tr></thead>
        <tbody>{#each addrSort.sort(net.addresses) as a (a.address)}<tr><td translate="no">{a.address}</td><td translate="no">{a.iface}</td></tr>{/each}</tbody></table>
    {/if}
    {#each [['Radios', radioSort, net.radios], ['Services', svcSort, net.services]] as [title, s, rows] (title)}
      <h4>{title}</h4>
      {#if (rows as any[]).length}
        <div class="scroll"><table class="nt small"><thead><tr>{#each ['name', 'target', 'ok', 'ms', 'source', 'why'] as k}<SortTh s={s as any} key={k} />{/each}</tr></thead>
          <tbody>{#each (s as any).sort(rows) as x (x.id || x.name)}
            <tr><td translate="no">{x.label || x.title}</td><td translate="no">{x.host}:{x.port}</td><td class={x.ok ? 'ok' : 'bad'}>{x.ok ? 'Yes' : 'No'}</td>
              <td>{x.ms != null ? `${x.ms} ms` : ''}</td><td translate="no">{x.source}{x.iface ? ` (${x.iface})` : ''}</td><td>{x.why}</td></tr>
          {/each}</tbody></table></div>
      {:else}<p class="small soft">{title === 'Radios' ? 'No radio has a network address.' : 'No service is set.'}</p>{/if}
    {/each}
  {/if}
</div>

<style>
  .svc { border-top: 1px solid var(--line); padding: 0.6em 0; } .svc p { margin: 0.2em 0; }
  .wrap { flex-wrap: wrap; } .ok { color: var(--ok); }
  .hint { border-left: 4px solid var(--bad); padding: 0.3em 0.7em; margin: 0.4em 0; background: var(--panel); } .hint p { margin: 0.2em 0; }
  .scroll { overflow-x: auto; } .nt { width: 100%; border-collapse: collapse; margin: 0.3em 0 0.6em; }
  .nt td, .nt :global(th) { text-align: left; padding: 0.2em 0.5em 0.2em 0; border-bottom: 1px solid var(--line); vertical-align: top; }
  h4 { margin: 0.6em 0 0.2em; font-size: 0.95em; }
</style>
