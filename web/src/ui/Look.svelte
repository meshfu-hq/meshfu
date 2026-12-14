<script lang="ts">
  // Colors and where things sit. All of it is kept in this browser, so each device can be set its own way.
  import { prefs, look, ACCENTS, resetLook, arrange, useUnits, useRegion, REGIONS, regionName, locale } from '../lib/prefs.svelte'
  import Themes from './Themes.svelte'
  import { app, radioColor, attempt, say, unlistedCount } from '../lib/state.svelte'
  import { api } from '../lib/api'
  const hiddenNow = $derived(unlistedCount())
  import { t, lang, useLanguage } from '../lib/i18n.svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'
  import SortTh from './SortTh.svelte'
  import Hint from './Hint.svelte'
  import ViewCard from './ViewCard.svelte'

  let { items }: { items: [string, string, string][] } = $props()
  const ordered = $derived(arrange(items, prefs.order))
  function move(id: string, by: number) {
    const ids = ordered.map((x) => x[0]), i = ids.indexOf(id), j = i + by
    if (j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j], ids[i]]
    prefs.order = ids
  }
  const flip = (list: 'hidden' | 'pinned', id: string, on: boolean) => { prefs[list] = on ? [...prefs[list].filter((x) => x !== id), id] : prefs[list].filter((x) => x !== id) }
  const zones: string[] = (Intl as any).supportedValuesOf ? (Intl as any).supportedValuesOf('timeZone') : ['America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles', 'Europe/London', 'Europe/Berlin']
  async function setZone(v: string) {
    prefs.tz = v
    if (v === 'location') { const z = await attempt(() => api('/api/timezone')); if (z?.zone) prefs.tzLocation = z.zone; else say(z?.why || 'The time zone could not be determined.') }
  }
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  // the regions offered for formats, by their names in the page's language; and today's date in each form, to choose by
  const regions = $derived(REGIONS.map(([country, loc]) => [loc, regionName(country)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1], prefs.lang)))
  const isoToday = $derived.by(() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` })
  const regionToday = $derived.by(() => { void prefs.region; void prefs.lang; try { return new Intl.DateTimeFormat(locale(), { year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date()) } catch { return isoToday } })
  const zoneMode = $derived(['device', 'location', 'UTC'].includes(prefs.tz) ? prefs.tz : 'chosen')
  const admin = $derived(app.me.role === 'admin')
  const minePaint = (color: string | null) => attempt(async () => { app.prefs = await api('/api/prefs', 'PUT', { mine_color: color }) })
  const radioPaint = (id: string, color: string | null) => attempt(async () => { await api('/api/radios/' + id, 'PATCH', { color }); app.radios = await api('/api/radios') })
  // both lists sort by what they show; the sidebar's own order is the menu order, the only one the arrows change
  // a color's place around the color wheel, so colors sort as a rainbow (grays first)
  const hue = (c: string) => { const x = /^#?([0-9a-f]{6})$/i.exec(c || ''); if (!x) return null; const n = parseInt(x[1], 16), r = (n >> 16) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255, hi = Math.max(r, g, b), d = hi - Math.min(r, g, b); return !d ? -1 : (((hi === r ? (g - b) / d : hi === g ? (b - r) / d + 2 : (r - g) / d + 4) * 60) + 360) % 360 }
  const radioSort = sorter<any>('look-radio-colors', {
    order: { label: 'Default order', get: (r) => app.radios.indexOf(r), kind: 'order' },
    name: { label: 'Radio', get: (r) => r.label },
    color: { label: 'Color', get: (r) => hue(radioColor(r.id)), kind: 'number' },
  }, 'order')
  const itemSort = sorter<[string, string, string]>('look-sidebar', {
    order: { label: 'Order', get: (x) => ordered.indexOf(x), kind: 'order' },
    item: { label: 'Item', get: (x) => x[1] },
    sidebar: { label: 'Sidebar', get: (x) => x[0] === 'look' || !prefs.hidden.includes(x[0]), kind: 'flag' },
    top: { label: 'Top bar', get: (x) => prefs.pinned.includes(x[0]), kind: 'flag' },
  }, 'order')
</script>

<div class="page">
  <ViewCard />
  <h2>{t('Appearance')}</h2>
  <p class="small soft">{t('These settings are stored in this browser. Each device has its own.')}</p>
  <div class="card">
    <h3>{t('Language and units')}</h3>
    <label for="lg">{t('Language')}</label>
    <select id="lg" value={prefs.lang} onchange={(e) => useLanguage(e.currentTarget.value)}>{#each lang.list as l}<option value={l.code}>{l.name}</option>{/each}</select>
    <p class="small soft">{t('MeshFu is written in US English. Any text missing from a language file stays in US English.')}</p>
    <label for="lr">{t('Region, for formats')}<Hint text="How numbers and, if you choose, dates are written, and with it the clock and the units, as people in that region use them. The words stay in the language chosen above." /></label>
    <select id="lr" value={prefs.region} onchange={(e) => { useRegion(e.currentTarget.value); if (prefs.region) say(t('The clock and the units are set as in that region. Each can still be changed below.')) }}>
      <option value="">{t('As the language')}</option>{#each regions as [code, name] (code)}<option value={code}>{name}</option>{/each}
    </select>
    <label for="ld">{t('Dates')}</label>
    <select id="ld" bind:value={prefs.dateForm}><option value="iso">{t('{date} (year, month, day: the same everywhere)', { date: isoToday })}</option><option value="region">{t('{date} (as the region writes it)', { date: regionToday })}</option></select>
    <label for="lh">{t('Time')}</label>
    <select id="lh" value={prefs.hour12 ? '12' : '24'} onchange={(e) => (prefs.hour12 = e.currentTarget.value === '12')}><option value="12">{t('12 hour (3:05 PM)')}</option><option value="24">{t('24 hour (1505h)')}</option></select>
    <label for="lz">{t('Time zone')}<Hint text="Which clock times are shown in. The device's own time zone suits most people; UTC is the same everywhere, for working with people far away." /></label>
    <!-- two steps on purpose: a list of every zone in one dropdown changes by itself when the page is scrolled with the pointer over it -->
    <select id="lz" value={zoneMode} onchange={(e) => setZone(e.currentTarget.value === 'chosen' ? (zones.includes(prefs.tz) ? prefs.tz : deviceZone) : e.currentTarget.value)}>
      <option value="device">{t('This device\'s time zone')}</option><option value="location">{t('Automatic, from the server\'s position')}{prefs.tz === 'location' && prefs.tzLocation ? ' (' + prefs.tzLocation + ')' : ''}</option><option value="UTC">UTC (Zulu)</option>
      <option value="chosen">{t('A time zone I choose…')}</option>
    </select>
    {#if zoneMode === 'chosen'}
      <input list="lz-all" value={prefs.tz} aria-label={t('Time zone name')} placeholder="America/New_York" autocomplete="off" spellcheck="false" translate="no"
        onchange={(e) => { const v = e.currentTarget.value.trim(); if (zones.includes(v)) setZone(v); else { say(t('Choose a time zone from the list, for example America/New_York.')); e.currentTarget.value = prefs.tz } }} />
      <datalist id="lz-all">{#each zones as z}<option value={z}></option>{/each}</datalist>
      <p class="small soft">{t('Type part of a city or region name and pick from the list.')}</p>
    {/if}
    <label class="row check"><input type="checkbox" bind:checked={prefs.topClock} /> {t('Show the day, date and time in the top bar')}</label>
    <label for="lu">{t('Units')}<Hint text="Miles or kilometers for distances, and the units below for the weather. Only how they are shown changes; nothing sent over the radio changes." /></label>
    <select id="lu" value={prefs.units} onchange={(e) => useUnits(e.currentTarget.value as 'imperial' | 'metric')}><option value="imperial">{t('Imperial (miles, °F, mph, inches)')}</option><option value="metric">{t('Metric (kilometers, °C, km/h, millimeters)')}</option></select>
    <div class="row three">
      <label>{t('Temperature')}<select bind:value={prefs.tempUnit}><option value="f">°F</option><option value="c">°C</option></select></label>
      <label>{t('Wind')}<select bind:value={prefs.windUnit}><option value="mph">mph</option><option value="kmh">km/h</option><option value="ms">m/s</option><option value="kn">{t('knots')}</option></select></label>
      <label>{t('Precipitation')}<select bind:value={prefs.precipUnit}><option value="in">{t('inches')}</option><option value="mm">mm</option></select></label>
    </div>
  </div>

  <Themes />

  <div class="card">
    <h3>{t('Colors')}</h3>
    <span class="label">{t('Accent color')}</span>
    <div class="row swatches">
      {#each ACCENTS as [c, title]}
        <button class="swatch" class:on={prefs.accent === c} style={c ? `background:${c}` : ''} title={t(title)} aria-label={t(title)} aria-pressed={prefs.accent === c} onclick={() => (prefs.accent = c)}>{c ? '' : '↺'}</button>
      {/each}
      <input type="color" value={prefs.accent || '#1f6fd0'} onchange={(e) => (prefs.accent = e.currentTarget.value)} aria-label={t('Custom color')} title={t('Custom color')} />
    </div>
    {#if String(prefs.theme).startsWith('my:') || String(prefs.theme).startsWith('srv:')}<p class="small soft">The accent color applies to the built-in themes; your own themes have their own (Edit, under Themes).</p>{/if}
    <label for="ls">{t('Text size: {n} px', { n: prefs.size })}</label>
    <div class="row"><button onclick={() => (prefs.size = Math.max(11, prefs.size - 1))} aria-label="Smaller text">−</button><input id="ls" type="range" min="11" max="24" step="1" bind:value={prefs.size} /><button onclick={() => (prefs.size = Math.min(24, prefs.size + 1))} aria-label="Larger text">+</button><button onclick={() => (prefs.size = 15)}>Reset</button><span class="small soft">{Math.round(prefs.size / 15 * 100)}%</span></div>
    <label class="row check"><input type="checkbox" bind:checked={prefs.reduceMotion} /> Reduce motion (progress indicators still move)<Hint text="Fewer animations, for people who find moving things on screen tiring or distracting." /></label>
  </div>

  <div class="card">
    <h3>Chat and positions</h3>
    <label class="row check"><input type="checkbox" bind:checked={prefs.compact} /> Compact message view<Hint text="Shows more messages at once, in smaller rows." /></label>
    <label class="row check"><input type="checkbox" bind:checked={prefs.showActions} /> Always show message actions (reply, react)<Hint text="Shows the reply and reaction buttons under every message. Otherwise they appear when you point at or tap a message." /></label>
    <label for="lm">Messages shown in a conversation</label>
    <select id="lm" bind:value={prefs.msgLimit}><option value={0}>All that are loaded</option><option value={100}>The newest 100</option><option value={250}>The newest 250</option><option value={500}>The newest 500</option><option value={1000}>The newest 1,000</option></select>
    <label for="lc">Coordinate format<Hint text="How positions are written. Decimal degrees work with most maps and phones; MGRS is the grid used by the military and many search and rescue teams." /></label>
    <select id="lc" bind:value={prefs.coordFormat}><option value="dd">Decimal degrees (47.02000, 8.02000)</option><option value="mgrs">MGRS (32T MT 10600 22415)</option></select>
  </div>

  <div class="card">
    <h3>Map and node filtering</h3>
    <p class="small soft">Hides nodes on this device only. Nothing is deleted, and other users' views are not changed.</p>
    <label class="row check"><input type="checkbox" bind:checked={prefs.farFilter} /> Hide nodes far from the home base</label>
    <!-- an empty or zero box would hide every node with a position: keep the last good distance until a positive one is typed -->
    <div class="row"><label for="lfar" style="margin:0">Farther than</label>
      <input id="lfar" type="number" min="1" max="20000" value={prefs.farMax} oninput={(e) => { const v = Number(e.currentTarget.value); if (e.currentTarget.value !== '' && v > 0) prefs.farMax = v }} style="width:6em" /> <select bind:value={prefs.farUnit} style="width:auto" aria-label="Unit"><option value="mi">miles</option><option value="km">km</option></select></div>
    {#if prefs.farFilter && !app.location?.fix}<p class="small bad">The home base has no position yet, so no node is hidden by distance.</p>{/if}
    <label class="row check"><input type="checkbox" bind:checked={prefs.hideMqtt} /> Hide nodes heard only through an MQTT broker<Hint text="Some radios pass messages over the internet as well as the air. This hides radios known only that way, which may be far away and out of reach without the internet." /></label>
    <label class="row check"><input type="checkbox" bind:checked={prefs.anonPeers} /> {!prefs.anonPeers && hiddenNow ? `Show Reticulum peers without a name (${hiddenNow} not listed now)` : 'Show Reticulum peers without a name'}</label>
    <label class="row check"><input type="checkbox" checked={prefs.trails !== 'off'} onchange={(e) => (prefs.trails = e.currentTarget.checked ? 'tracked' : 'off')} /> Show movement paths<Hint text="Draws a line on the map behind each tracked node (or every node, chosen beside the map) that has moved, so you can see where it has been." /></label>
    <label for="lt">Path history window<Hint text="How far back the movement lines on the map go." /></label>
    <select id="lt" bind:value={prefs.trailHours}><option value={1}>1 hour</option><option value={4}>4 hours</option><option value={6}>6 hours</option><option value={24}>24 hours</option><option value={72}>3 days</option><option value={168}>7 days</option><option value={720}>30 days</option></select>
  </div>

  <div class="card">
    <h3>{t('Node colors')}</h3>
    <p class="small soft">Saved on the server and the same for every user. A node uses the first color that applies: its own color (set in its details), its group's (personal, then team, then a tag with a color), or otherwise the color of the radio it was heard on. A disabled group is not offered in node details and gives no color.</p>
    <div class="row"><span class="label grow">{t('By radio: every node heard through a radio, regardless of owner')}</span>{#if app.radios.length}<SortPick s={radioSort} />{/if}</div>
    <p class="small soft">{t("You can also change a radio's name, label and color from the top bar: click the radio.")}</p>
    {#each radioSort.sort(app.radios) as r (r.id)}
      <div class="row line">
        <span class="dot" style="background:{radioColor(r.id)}"></span><span class="grow ellipsis">{r.label}</span>
        {#if admin}
          <input type="color" value={radioColor(r.id)} onchange={(e) => radioPaint(r.id, e.currentTarget.value)} aria-label={'Color of ' + r.label} />
          {#if r.color}<button onclick={() => radioPaint(r.id, null)}>{t('Default')}</button>{/if}
        {/if}
      </div>
    {:else}<span class="soft small">{t('No radios yet.')}</span>{/each}
    <span class="label">Node groups</span>
    <p class="small soft">{app.plugins.some((p) => p.id === 'groups' && p.enabled) ? 'Personal, team and tags with a color are set in the Node groups plugin.' : 'Personal, team and tags with a color are set in the Node groups plugin (enable it in the Plugin manager).'}</p>
    {#if !admin}<p class="small soft">{t('Only administrators can change these.')}</p>{/if}
  </div>

  <div class="card">
    <h3>{t('Control locations')}</h3>
    <label for="ll">{t('Lists next to the map and chats')}</label>
    <select id="ll" bind:value={prefs.listSide}><option value="usual">{t('Default (map list right, chat list left)')}</option><option value="right">{t('All on the right')}</option><option value="left">{t('All on the left')}</option></select>
    <label class="row check"><input type="checkbox" bind:checked={prefs.navOpen} /> {t('Show names in the sidebar (off: icons only)')}</label>
    <span class="label">{t('Sidebar and top bar')}</span>
    <p class="small soft">{t('Reorder sidebar items, hide them, and choose which ones are also pinned to the top bar, where they are always visible.')}</p>
    {#if !itemSort.natural()}<p class="small soft">Sort by order to move items.</p>{/if}
    <table>
      <thead><tr><SortTh s={itemSort} key="item" label={t('Item')} /><SortTh s={itemSort} key="sidebar" label={t('Sidebar')} /><SortTh s={itemSort} key="top" label={t('Top bar')} /><SortTh s={itemSort} key="order" label={t('Order')} /></tr></thead>
      <tbody>
        {#each itemSort.sort(ordered) as [id, title, icon], i (id)}
          <tr>
            <td><span aria-hidden="true">{icon}</span> {title}</td>
            <td><input type="checkbox" checked={id === 'look' || !prefs.hidden.includes(id)} disabled={id === 'look'} onchange={(e) => flip('hidden', id, !e.currentTarget.checked)} aria-label={'Show ' + title + ' in the sidebar'} /></td>
            <td><input type="checkbox" checked={prefs.pinned.includes(id)} onchange={(e) => flip('pinned', id, e.currentTarget.checked)} aria-label={'Show ' + title + ' in the top bar'} /></td>
            <td class="row">{#if itemSort.natural()}<button onclick={() => move(id, -1)} disabled={i === 0} aria-label={'Move ' + title + ' up'}>↑</button><button onclick={() => move(id, 1)} disabled={i === ordered.length - 1} aria-label={'Move ' + title + ' down'}>↓</button>{/if}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p><button onclick={resetLook}>{t('Reset to default')}</button></p>
  </div>
</div>

<style>
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 46em; }
  .three label { flex: 1; }
  .label { display: block; font-size: 0.9em; color: var(--soft); margin: 0.7em 0 0.2em; }
  .swatches { flex-wrap: wrap; } .swatches input { width: 3em; padding: 0; height: 2em; }
  .swatch { width: 2em; height: 2em; padding: 0; border-radius: 50%; } .swatch.on { outline: 3px solid var(--ink); outline-offset: 2px; }
  .line { padding: 0.3em 0; border-bottom: 1px solid var(--line); } .line input { width: 3em; padding: 0; height: 1.8em; }
  .check { color: var(--ink); } .check input, td input { width: auto; }
  table { border-collapse: collapse; width: 100%; } table :global(th) { text-align: left; font-weight: normal; color: var(--soft); font-size: 0.85em; } td, table :global(th) { padding: 0.25em 0.6em 0.25em 0; border-bottom: 1px solid var(--line); }
  td button { padding: 0.1em 0.6em; }
</style>
