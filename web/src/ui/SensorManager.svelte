<script lang="ts">
  // Sensor manager (Network): the readings nodes send from their sensors (temperature, humidity, pressure, power
  // channels, air quality, light; wireless sensors heard by a receiver too), and limits that raise an alert when a
  // reading crosses them (services/sensors.py). Sensors shown to TAK devices are set in the Sensors to TAK plugin.
  import { onMount } from 'svelte'
  import { app, attempt, radioLabel, nodeName, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { prefs } from '../lib/prefs.svelte'
  import { t } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortTh from './SortTh.svelte'

  // what each reading is called, and its unit; temperatures are kept in °C and shown in °F where the units are imperial
  const NAMES: Record<string, [string, string]> = {
    temperature: ['Temperature', '°C'], relative_humidity: ['Humidity', '%'], barometric_pressure: ['Pressure', 'hPa'], gas_resistance: ['Gas resistance', 'MΩ'],
    iaq: ['Air quality (IAQ)', ''], lux: ['Light', 'lx'], white_lux: ['White light', 'lx'], uv_lux: ['UV light', 'lx'], ir_lux: ['Infrared light', 'lx'],
    wind_speed: ['Wind speed', 'm/s'], wind_direction: ['Wind direction', '°'], wind_gust: ['Wind gust', 'm/s'], rainfall_1h: ['Rain (1 h)', 'mm'], rainfall_24h: ['Rain (24 h)', 'mm'],
    weight: ['Weight', 'kg'], distance: ['Distance', 'mm'], radiation: ['Radiation', 'µR/h'], soil_moisture: ['Soil moisture', '%'], soil_temperature: ['Soil temperature', '°C'],
    current: ['Current', 'mA'], pm10_standard: ['PM1.0', 'µg/m³'], pm25_standard: ['PM2.5', 'µg/m³'], pm100_standard: ['PM10', 'µg/m³'], co2: ['CO₂', 'ppm'],
  }
  const imperial = $derived(prefs.units !== 'metric')
  const isTemp = (k: string) => /temperature/.test(k)
  const label = (k: string) => { const m = /^ch(\d)_(voltage|current)$/.exec(k); if (m) return `Channel ${m[1]} ${m[2]}`; return NAMES[k]?.[0] || k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) }
  const unit = (k: string) => (isTemp(k) ? (imperial ? '°F' : '°C') : /_voltage$/.test(k) ? 'V' : /_current$/.test(k) ? 'mA' : NAMES[k]?.[1] || '')
  const show = (k: string, v: number | null) => (v == null ? '–' : isTemp(k) && imperial ? (v * 9 / 5 + 32).toFixed(1) : Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(Math.abs(v) >= 10 ? 1 : 2))
  const toStored = (k: string, v: number) => (isTemp(k) && imperial ? ((v - 32) * 5) / 9 : v)
  const fromStored = (k: string, v: number) => (isTemp(k) && imperial ? (v * 9) / 5 + 32 : v)

  let hours = $state(24), rows = $state<any[]>([]), rules = $state<any[]>([]), open = $state(''), hist = $state<number[][]>([])
  const WHOSE: [string, string][] = [['all', 'Every node'], ['mine', 'Personal and team nodes'], ['owned', 'Personal nodes'], ['team', 'Team nodes']]
  const whose = $derived(prefs.sensorsWho || 'all')
  const nodeOf = (r: any) => (app.nodes?.[r.radio_id] || []).find((n: any) => n.node_id === r.node_id)
  const ours = (r: any) => { if (whose === 'all') return true; const n = nodeOf(r); return !!n && (whose === 'owned' ? !!n.owned : whose === 'team' ? !!n.team : !!n.owned || !!n.team) }
  async function load() { const [a, b] = await Promise.all([api(`/api/sensors?hours=${hours}`), api('/api/sensors/rules')]); rows = a; rules = b }
  onMount(() => { attempt(load); const id = setInterval(() => attempt(load), 60000); return () => clearInterval(id) })
  $effect(() => { void hours; attempt(load) })
  const sort = sorter<any>('sensor-manager', {
    node: { label: 'Node', get: (r) => nodeName(r.radio_id, r.node_id) },
    reading: { label: 'Reading', get: (r) => label(r.key) },
    value: { label: 'Now', get: (r) => r.value, kind: 'number' },
    range: { label: 'Lowest to highest', get: (r) => r.lo, kind: 'number' },
    n: { label: 'Readings', get: (r) => r.n, kind: 'number' },
    t: { label: 'Last', get: (r) => r.t, kind: 'time' },
    radio: { label: 'Radio', get: (r) => radioLabel(r.radio_id) },
  }, 'node')
  const shown = $derived(sort.sort(rows.filter(ours)))
  const ruleSort = sorter<any>('sensor-limits', {
    what: { label: 'Reading', get: (r) => label(r.key) },
    when: { label: 'Alert when', get: (r) => (r.op === 'below' ? -r.value : r.value), kind: 'number' },
    node: { label: 'Nodes', get: (r) => (r.node ? nodeName(r.radio, r.node) : '') },
    name: { label: 'Name', get: (r) => r.name || '' },
  }, 'what')
  const span = (s: number) => (s < 90 ? Math.round(s) + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : s < 172800 ? Math.round(s / 3600) + ' h' : Math.round(s / 86400) + ' days')
  const keyOf = (r: any) => r.radio_id + '|' + r.node_id + '|' + r.key
  async function openRow(r: any) {
    if (open === keyOf(r)) { open = ''; return }
    open = keyOf(r); hist = []
    const h = await attempt(() => api(`/api/sensors/history?radio=${encodeURIComponent(r.radio_id)}&node=${encodeURIComponent(r.node_id)}&key=${encodeURIComponent(r.key)}&hours=${hours}`))
    if (h) hist = h
  }
  function line(pts: number[][], k: string): string {
    if (pts.length < 2) return ''
    const v = pts.map((p) => fromStored(k, p[1])), lo = Math.min(...v), hi = Math.max(...v), t0 = pts[0][0], t1 = pts[pts.length - 1][0]
    return pts.map((p, i) => `${i ? 'L' : 'M'}${(((p[0] - t0) / Math.max(1, t1 - t0)) * 600).toFixed(1)},${(115 - ((v[i] - lo) / Math.max(1e-9, hi - lo)) * 110).toFixed(1)}`).join('')
  }
  // a new limit
  const can = $derived(app.me?.role !== 'viewer')
  const keys = $derived([...new Set(rows.map((r) => r.key))].sort((a, b) => label(a).localeCompare(label(b))))
  let draft = $state<{ key: string; op: string; value: string; where: string; name: string }>({ key: '', op: 'below', value: '', where: '', name: '' })
  function limitFor(r: any) { draft = { key: r.key, op: 'below', value: '', where: r.radio_id + '|' + r.node_id, name: '' }; document.getElementById('sensor-limit')?.scrollIntoView({ behavior: 'smooth' }) }
  async function addRule() {
    const v = parseFloat(draft.value)
    if (!draft.key || !Number.isFinite(v)) { say('Choose a reading and enter a value.'); return }
    const [radio, node] = draft.where ? draft.where.split('|') : ['', '']
    const out = await attempt(() => api('/api/sensors/rules', 'POST', { key: draft.key, op: draft.op, value: toStored(draft.key, v), radio, node, name: draft.name }))
    if (out) { rules = [...rules, out]; draft = { ...draft, value: '', name: '' } }
  }
  async function removeRule(r: any) { if (await attempt(() => api('/api/sensors/rules/' + r.id, 'DELETE'))) rules = rules.filter((x) => x.id !== r.id) }
  const nodesWith = (k: string) => rows.filter((r) => r.key === k)
  const tak = $derived(app.plugins.find((p) => p.id === 'tak-sensors' && p.enabled))
  const wireless = $derived(app.radios.filter((r) => r.protocol === 'rtl433'))
</script>

<div class="page">
  <h2>{t('Sensor manager')}</h2>
  <p class="small soft">Readings from the sensors on nodes{wireless.length ? ' and from wireless sensors' : ''}. A node's own battery and signal are in the Node manager. Click a reading to see it over time; set a limit to be alerted when a reading goes below or above it.</p>
  <div class="row wrap">
    <select value={whose} onchange={(e) => (prefs.sensorsWho = e.currentTarget.value)} aria-label="Which nodes" style="width:auto">{#each WHOSE as [id, title]}<option value={id}>{title}</option>{/each}</select>
    <select bind:value={hours} aria-label="Period" style="width:auto"><option value={1}>Last hour</option><option value={6}>Last 6 hours</option><option value={24}>Last 24 hours</option><option value={168}>Last 7 days</option><option value={720}>Last 30 days</option></select>
    {#if tak}<button onclick={() => (app.tab = 'plugin:tak-sensors')}>Sensors to TAK…</button>{/if}
    {#if wireless.length}<button onclick={() => { app.manage = wireless[0].id; app.tab = 'radios' }}>Wireless sensor receiver…</button>{/if}
  </div>

  <div class="card">
    {#if shown.length}
      <div class="scroll"><table class="small">
        <thead><tr>{#each Object.keys(sort.cols) as k (k)}<SortTh s={sort} key={k} />{/each}{#if can}<th></th>{/if}</tr></thead>
        <tbody>
          {#each shown as r (keyOf(r))}
            {@const hit = rules.some((x) => x.key === r.key && (!x.node || (x.radio === r.radio_id && x.node === r.node_id)) && r.value != null && (x.op === 'below' ? r.value < x.value : r.value > x.value))}
            <tr class:hit onclick={() => openRow(r)} class="pick">
              <td class="name">{nodeName(r.radio_id, r.node_id)}</td><td>{label(r.key)}</td>
              <td class="val">{show(r.key, r.value)} <span class="soft">{unit(r.key)}</span>{#if hit} <span class="flag" title="Past a limit">⚠</span>{/if}</td>
              <td class="nowrap">{show(r.key, r.lo)} to {show(r.key, r.hi)}</td><td>{r.n}</td>
              <td class="nowrap">{span(Math.max(0, Date.now() / 1000 - r.t))} ago</td><td>{radioLabel(r.radio_id)}</td>
              {#if can}<td><button class="mini" onclick={(e) => { e.stopPropagation(); limitFor(r) }}>Limit…</button></td>{/if}
            </tr>
            {#if open === keyOf(r)}
              <tr><td colspan={can ? 8 : 7}>
                {#if hist.length > 1}
                  <svg viewBox="0 0 600 120" class="chart" role="img" aria-label={label(r.key) + ' over time'}><path d={line(hist, r.key)} /></svg>
                  <div class="small soft">{hist.length} readings in the period, {show(r.key, r.lo)} to {show(r.key, r.hi)} {unit(r.key)}.</div>
                {:else}<p class="small soft">Only one reading in this period.</p>{/if}
              </td></tr>
            {/if}
          {/each}
        </tbody>
      </table></div>
    {:else}<p class="soft">No sensor readings in this period{whose !== 'all' ? ' from these nodes' : ''}. Nodes with sensors send them as telemetry (environment, power and air quality readings).</p>{/if}
  </div>

  <div class="card" id="sensor-limit">
    <h3>Limits</h3>
    <p class="small soft">An alert when a reading goes below or above a value, for every node or one: once when it crosses, and again only after it has come back. Alerts show like a node gone quiet (Settings, Upkeep and alerts).</p>
    {#if rules.length}
      <div class="scroll"><table class="small">
        <thead><tr>{#each Object.keys(ruleSort.cols) as k (k)}<SortTh s={ruleSort} key={k} />{/each}{#if can}<th></th>{/if}</tr></thead>
        <tbody>{#each ruleSort.sort(rules) as x (x.id)}
          <tr><td>{label(x.key)}</td><td>{x.op} {show(x.key, x.value)} {unit(x.key)}</td><td>{x.node ? nodeName(x.radio, x.node) : 'Every node'}</td><td>{x.name}</td>
            {#if can}<td><button class="mini" onclick={() => removeRule(x)}>Remove</button></td>{/if}</tr>
        {/each}</tbody>
      </table></div>
    {/if}
    {#if can}
      <div class="row wrap add">
        <select bind:value={draft.key} aria-label="Reading" style="width:auto"><option value="">Reading…</option>{#each keys as k (k)}<option value={k}>{label(k)}</option>{/each}</select>
        <select bind:value={draft.op} aria-label="Below or above" style="width:auto"><option value="below">below</option><option value="above">above</option></select>
        <input bind:value={draft.value} inputmode="decimal" placeholder="Value" aria-label="Value" style="width:6em" /> <span class="soft">{draft.key ? unit(draft.key) : ''}</span>
        <select bind:value={draft.where} aria-label="Nodes" style="width:auto"><option value="">Every node</option>{#each nodesWith(draft.key) as r (keyOf(r))}<option value={r.radio_id + '|' + r.node_id}>{nodeName(r.radio_id, r.node_id)}</option>{/each}</select>
        <input bind:value={draft.name} maxlength="60" placeholder="Name (for example: Freezing)" aria-label="Name" style="width:12em" />
        <button class="primary" onclick={addRule} disabled={!draft.key || draft.value === ''}>Add limit</button>
      </div>
    {/if}
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; min-width: 0; }
  .page h2, .page h3 { margin: 0; } .wrap { flex-wrap: wrap; gap: 0.5em; align-items: center; }
  .scroll { overflow-x: auto; max-width: 100%; } table { width: 100%; border-collapse: collapse; } td { padding: 0.3em 0.4em; border-bottom: 1px solid var(--line, #8883); vertical-align: top; }
  tr.pick { cursor: pointer; } tr.pick:hover td { background: color-mix(in srgb, var(--accent) 7%, transparent); }
  tr.hit td { background: color-mix(in srgb, var(--bad) 10%, transparent); } .flag { color: var(--bad); }
  .nowrap { white-space: nowrap; } .name { font-weight: 600; } .val { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .chart { width: 100%; height: 120px; } .chart path { fill: none; stroke: var(--accent); stroke-width: 2; }
  .add { margin-top: 0.6em; }
</style>
