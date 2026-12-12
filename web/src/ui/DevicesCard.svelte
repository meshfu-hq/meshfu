<script lang="ts">
  // Devices check (services/devices.py): what MeshFu can reach of the computer it runs on, with what to do where
  // something is out of reach. Administrators only; opens no serial port.
  import { attempt } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'
  import SortPick from './SortPick.svelte'

  const KIND: Record<string, string> = { serial: 'Serial port', bluetooth: 'Bluetooth', modem: 'Cellular modem', gps: 'GPS', printer: 'Printer', docker: 'Docker', sdr: 'SDR receiver' }
  const STATE: Record<string, string> = { ok: 'Reachable', no: 'Out of reach', info: 'Note' }
  const RANK: Record<string, number> = { no: 0, ok: 1, info: 2 }
  const WORDS = ['Serial ports', 'Bluetooth', 'Cellular modem', 'Printers', 'Docker', 'Devices check']     // names that are words, not a device's own name
  let res = $state<any>(null), checking = $state(false)
  async function check() { checking = true; res = await attempt(() => api('/api/devices-check')); checking = false }
  const s = sorter<any>('devices-check', {
    kind: { label: 'Kind', get: (r) => KIND[r.kind] || r.kind },
    name: { label: 'Device', get: (r) => r.name },
    state: { label: 'State', get: (r) => RANK[r.state] ?? 3, kind: 'order' as const },        // out of reach first
    detail: { label: 'Details', get: (r) => r.detail },
    fix: { label: 'What to do', get: (r) => r.fix },
  }, 'state', 'asc')
  const out = $derived(res ? res.rows.filter((r: any) => r.state === 'no').length : 0)
</script>

<div class="card">
  <div class="row" style="margin-bottom:0.4em"><h3 class="grow" style="margin:0">Devices check</h3><button onclick={check} disabled={checking}>{checking ? 'Checking…' : 'Check now'}</button></div>
  <p class="small soft">Whether MeshFu can reach the devices and services of the computer it runs on: serial ports, Bluetooth, a cellular modem, GPS, printers and Docker. Serial ports are listed but not opened.</p>
  {#if res}
    {@const a = res.about}
    <ul class="small facts">
      {#if a.container}<li>{`MeshFu runs in a container, as user ${a.user}.`}</li>
        <li>{a.own_network ? 'The container has a network of its own, where 127.0.0.1 is the container itself.' : "The container is on the computer's own network."}</li>
        <li>{a.bus ? "It has the computer's message bus, for Bluetooth and ModemManager." : "It does not have the computer's message bus, so Bluetooth and ModemManager can't be reached."}</li>
        <li>{a.serial ? 'It can see serial devices.' : 'It sees no serial devices.'}</li>
      {:else}<li>{`MeshFu runs directly on the computer, as user ${a.user}.`}</li>{/if}
      {#if a.groups.length}<li>{`Groups: ${a.groups.join(', ')}.`}</li>{/if}
    </ul>
    <div class="row wrap"><p class="small grow" style="margin:0.3em 0">{out === 0 ? 'Nothing is out of reach.' : out === 1 ? 'One thing is out of reach.' : `${out} things are out of reach.`}</p>
      <span class="narrow"><SortPick {s} /></span></div>
    <table class="nt small"><thead><tr>{#each ['kind', 'name', 'state', 'detail', 'fix'] as k}<SortTh {s} key={k} />{/each}</tr></thead>
      <tbody>{#each s.sort(res.rows) as r, i (r.kind + r.name + i)}
        <tr><td class="k">{KIND[r.kind] || r.kind}</td><td class="n" translate={WORDS.includes(r.name) ? 'yes' : 'no'}>{r.name}</td><td class={r.state === 'ok' ? 'ok' : r.state === 'no' ? 'bad' : 'soft'}>{STATE[r.state]}</td>
          <td>{r.detail}</td><td>{r.fix}</td></tr>
      {/each}</tbody></table>
    {#if a.container && out}<p class="small"><a href="https://github.com/meshfu-hq/meshfu/blob/main/docs/CONTAINER.md#devices-and-the-computers-services" target="_blank" rel="noopener noreferrer">Container guide: devices and the computer's services</a></p>{/if}
  {/if}
</div>

<style>
  .ok { color: var(--ok); } .bad { color: var(--bad); }
  .facts { margin: 0.3em 0; padding-left: 1.2em; } .facts li { margin: 0.1em 0; }
  .wrap { flex-wrap: wrap; align-items: center; } .narrow { display: none; }
  .nt { width: 100%; border-collapse: collapse; margin: 0.3em 0 0.6em; }
  .nt td, .nt :global(th) { text-align: left; padding: 0.2em 0.5em 0.2em 0; border-bottom: 1px solid var(--line); vertical-align: top; }
  /* narrow screens: each device is a block of lines, sorted with the Sort choice instead of the headings */
  @media (max-width: 640px) {
    .narrow { display: inline; }
    .nt thead { display: none; }
    .nt, .nt tbody, .nt tr, .nt td { display: block; width: auto; }
    .nt tr { border-bottom: 1px solid var(--line); padding: 0.35em 0; }
    .nt td { border: 0; padding: 0.05em 0; }
    .nt td.k, .nt td.n { display: inline; font-weight: 600; } .nt td.k::after { content: ' · '; font-weight: 400; }
  }
</style>
