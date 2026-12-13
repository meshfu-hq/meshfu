<script lang="ts">
  import { app, attempt, radioColor, say, ago } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { untrack } from 'svelte'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  const admin = $derived(app.me.role === 'admin')
  let protocol = $state(''), conn = $state(''), label = $state(''), busy = $state(false)
  const kinds = $derived(Object.entries(app.config?.protocols || {}) as [string, string][])
  // every kind of radio is in the program; a kind is switched on (by an administrator) before a radio of it can be added
  let kindsList = $state<any[]>([]), switching = $state('')
  const loadKinds = () => api('/api/kinds').then((v) => (kindsList = v)).catch(() => {})
  loadKinds()
  const needs = $derived(kindsList.find((k) => k.id === protocol && !k.on))
  async function switchOn(k: any) {
    if (k.accept && !confirm(k.accept + '\n\nEnable this type of radio?')) return
    switching = k.id
    const out = await attempt(() => api('/api/kinds/' + k.id, 'POST', { accept: !!k.accept }))
    switching = ''
    if (out) { kindsList = out; say(`${k.name} is enabled.`) }
  }
  $effect(() => { if (!protocol && kinds.length) protocol = kinds[0][0] })
  const ICON: Record<string, string> = { meshtastic: '📡', meshcore: '🛰️', 'meshtastic-mqtt': '☁️', reticulum: '🕸️', meshcom: '📻', 'lora-sdr': '📶', aprs: '📍', sms: '📱', iridium: '🛰️', adsb: '✈️', ais: '🚢', rtl433: '🌡️', same: '📢', demo: '🧪', email: '✉️', analog: '📻' }
  const ABOUT: Record<string, string> = {
    meshtastic: 'A Meshtastic node connected to this server by USB, network or Bluetooth.',
    meshcore: 'A MeshCore companion radio connected by USB, network or Bluetooth.',
    'meshtastic-mqtt': 'Meshtastic traffic from an MQTT broker. No radio needed.',
    reticulum: 'Reticulum and LXMF messaging through MeshFu Loom: over the local network, the internet, a RadioHead or a LoRa board (RNode). Direct conversations, files, Nomad Network pages and messages left for later.',
    demo: 'A simulated radio with a few nodes, for trying things out.',
    'lora-sdr': 'Meshtastic heard with a software-defined radio and a LoRa decoder. Hears every packet in range on its frequency. Receive only.',
    meshcom: 'A MeshCom node that passes what it hears to this server over UDP. Receive only until you give your amateur call sign.',
    aprs: 'Amateur radio positions and messages, from the APRS internet service or from a radio modem (Direwolf). Receive only until you give your call sign.',
    sms: 'Text messages through a cellular modem in this server. Each phone number becomes a conversation.',
    email: 'Email through an ordinary mailbox. Each address becomes a conversation, and replies are read back from the mailbox. Email leaves the mesh and is not end-to-end encrypted.',
    iridium: 'Short texts by satellite through a RockBLOCK or similar modem. Works anywhere with open sky. Carrier data rates apply: every exchange uses a credit.',
    adsb: 'Aircraft from an ADS-B decoder (dump1090, readsb or tar1090) on this server or another one, or from a free online service. Receive only.',
    ais: 'Ships from an AIS decoder (AIS-catcher, rtl_ais and others) on this server or another one, or from a free online service. Receive only.',
    rtl433: 'Weather stations, thermometers, rain gauges and other wireless sensors, received with an SDR receiver through rtl_433. Each sensor is a node, its readings in Telemetry. Receive only.',
    analog: 'An analog radio (FM or other voice) on this server\'s sound card, keyed by a radio interface. It speaks text messages and carries voice in voice bridges. It transmits only under your license.',
    same: 'The alert codes NOAA Weather Radio and Weatheradio Canada broadcast, received with an SDR receiver and decoded by multimon-ng: each alert a message, and warnings and watches as MeshFu alerts. Receive only.',
  }
  // how the radio is reached; the connection string is built from these choices
  let via = $state<'serial' | 'tcp' | 'ble'>('serial'), port = $state(''), host = $state(''), tcpPort = $state(''), bleAddr = $state(''), advanced = $state(false)
  const DEFAULT_PORT: Record<string, number> = { meshtastic: 4403, meshcore: 5000, reticulum: 4242 }
  let rnsHow = $state<'here' | 'node' | 'loom'>('here'), loomToken = $state(''), loomTls = $state(false)
  // only a change of radio type resets the connection choice: reading ports here would reset it (and a hand-edited string) on every hardware reload
  $effect(() => { void protocol; untrack(() => { advanced = false; via = ports.length ? 'serial' : 'tcp' }) })
  const BROKERS: Record<string, { name: string; host: string; tls: boolean; user: string; password: string }> = {
    public: { name: 'Meshtastic public server', host: 'mqtt.meshtastic.org', tls: true, user: 'meshdev', password: 'large4cats' },
    local: { name: 'Broker on this server', host: '127.0.0.1', tls: false, user: '', password: '' },
    custom: { name: 'Another broker', host: '', tls: false, user: '', password: '' },
  }
  const REGIONS = ['US', 'EU_868', 'EU_433', 'ANZ', 'CN', 'JP', 'KR', 'TW', 'RU', 'IN', 'NZ_865', 'TH', 'UA_868', 'UA_433', 'MY_433', 'MY_919', 'SG_923', 'LORA_24', 'BR_902', 'PH_915']
  const PRESETS = ['LongFast', 'LongSlow', 'MediumFast', 'MediumSlow', 'ShortFast', 'ShortSlow', 'ShortTurbo', 'LongModerate']
  let broker = $state('public'), mq = $state({ host: 'mqtt.meshtastic.org', port: '', tls: true, user: 'meshdev', password: 'large4cats', region: 'US', sub: '', listen: true, other: '' })
  let mqChan = $state<Record<string, boolean>>({ LongFast: true }), lib = $state<any[]>([]), mqLib = $state<Record<number, boolean>>({})
  function pickBroker(id: string) { broker = id; const b = BROKERS[id]; mq.host = b.host; mq.tls = b.tls; mq.user = b.user; mq.password = b.password; mq.port = '' }
  let sdrKind = $state('udp')
  let gw = $state({ kind: 'is', call: '', node: '', passcode: '', filter: '', modem: '', allow: '', del: false, group: false, checkMin: '0' })      // APRS, SMS and satellite choices
  let em = $state({ address: '', smtp: '', smtpPort: '587', smtpSec: 'starttls', user: '', password: '', imap: '', imapPort: '993', imapSec: 'ssl', allow: '' })      // email
  // the same call-sign rules as the server (aprs_driver.call_kind): a valid call sign switches APRS sending on
  const callKind = $derived.by(() => {
    const c = gw.call.trim().toUpperCase()
    if (!c || ['N0CALL', 'NOCALL', 'MYCALL'].includes(c.split('-')[0])) return ''
    if (/^(?:[A-Z]{4}\d{3}|[A-Z]{3}\d{4})$/.test(c)) return 'gmrs'
    return /^(?=[A-Z0-9]{3,6}(?:-|$))[A-Z0-9]{1,3}\d[A-Z0-9]{0,2}[A-Z](?:-(?:1[0-5]|[0-9]))?$/.test(c) ? 'ham' : ''
  })
  $effect(() => { if ((protocol === 'meshtastic-mqtt' || protocol === 'lora-sdr') && admin) attempt(async () => { lib = await api('/api/library') }) })
  // aircraft and ships: where the decoder's output is read from
  const FEEDS: Record<string, [string, string, string][]> = {
    adsb: [['local', 'Decoder on this server (dump1090 or readsb, port 8080)', 'adsb:http://127.0.0.1:8080/data/aircraft.json'], ['tar1090', 'tar1090 on this server', 'adsb:http://127.0.0.1/tar1090/data/aircraft.json'],
           ['url', 'Another server: aircraft.json address', ''], ['sbs', 'BaseStation feed over TCP (port 30003)', '']],
    ais: [['local', 'AIS-catcher on this server (port 8100)', 'ais:http://127.0.0.1:8100/api/ships.json'], ['url', 'Another server: AIS-catcher ships.json address', ''],
          ['tcp', 'AIS sentences over TCP', ''], ['udp', 'AIS sentences sent to this server by UDP', '']],
  }
  // wireless sensors and weather radio: MeshFu runs the decoder with a receiver on this server, or reads one elsewhere
  const SDR_FREQ: Record<string, [string, string][]> = {
    rtl433: [['433.92M', '433.92 MHz: most sensors'], ['915M', '915 MHz: many sensors sold in North America'], ['868M', '868 MHz: many sensors sold in Europe'],
             ['315M', '315 MHz: tire pressure sensors in North America'], ['345M', '345 MHz: some home security sensors']],
    same: [['162.550M', '162.550 MHz (WX1)'], ['162.400M', '162.400 MHz (WX2)'], ['162.475M', '162.475 MHz (WX3)'], ['162.425M', '162.425 MHz (WX4)'],
           ['162.450M', '162.450 MHz (WX5)'], ['162.500M', '162.500 MHz (WX6)'], ['162.525M', '162.525 MHz (WX7)']],
  }
  let dec = $state({ how: 'sdr', freq: '', device: '', areas: '' })
  let ana = $state({ device: 'standin', ptt: 'cm108', keyDev: '', pin: 3, freq: '', licensed: false })    // an analog radio on a sound card
  $effect(() => { void protocol; dec = { how: 'sdr', freq: SDR_FREQ[protocol]?.[0][0] || '', device: '', areas: '' } })
  let feed = $state('local'), feedUrl = $state('')
  $effect(() => { void protocol; feed = 'local'; feedUrl = '' })
  // online services (from the plugin's manifest, through /api/kinds): each with its own key, limits and credit
  const svcs = $derived((kindsList.find((k: any) => k.id === protocol)?.services || []) as any[])
  const svc = $derived(feed.startsWith('svc:') ? svcs.find((x) => 'svc:' + x.id === feed) : null)
  let online = $state({ key: '', tier: 'none', every: 0, radius: 100 })
  $effect(() => { void feed; online = { key: '', tier: 'none', every: 0, radius: 100 } })
  const svcTier = $derived(svc ? ((online.key.trim() && svc.tiers.find((t: any) => t.id === online.tier)) || svc.tiers.find((t: any) => t.id === 'none') || svc.tiers[0]) : null)
  const EVERY: [number, string][] = [[10, '10 seconds'], [15, '15 seconds'], [30, '30 seconds'], [60, '1 minute'], [90, '1½ minutes'], [180, '3 minutes'], [300, '5 minutes'], [600, '10 minutes']]
  const everyChoices = $derived(svcTier ? EVERY.filter(([v]) => v >= svcTier.min_every_s) : [])
  const radiusChoices = $derived(svc ? [25, 50, 100, 250, 460].map((r) => Math.min(r, Math.floor(svc.max_radius_km || 460))).filter((r, i, a) => a.indexOf(r) === i) : [])
  $effect(() => { if (svcTier && (!online.every || online.every < svcTier.min_every_s)) online.every = Math.max(svcTier.min_every_s, svc?.id === 'adsb.lol' ? 180 : 60) })
  const built = $derived.by(() => {
    if (protocol === 'meshcom') return 'meshcom:udp:' + (tcpPort || 1799)
    if (protocol === 'aprs') return gw.kind === 'is' ? `aprs:is:${host || 'rotate.aprs2.net'}:${tcpPort || 14580}` : host ? `aprs:kiss:${host}:${tcpPort || 8001}` : ''
    if (protocol === 'sms') return 'sms:mm' + (gw.modem.trim() ? ':' + gw.modem.trim() : '')
    if (protocol === 'email') return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em.address.trim()) ? 'email:' + em.address.trim() : ''
    if (protocol === 'iridium') return port ? 'iridium:serial:' + port : ''
    if (protocol === 'lora-sdr') return sdrKind === 'udp' ? 'sdr:udp:' + (tcpPort || 20000) : host ? `sdr:${sdrKind === 'zmq' ? 'zmq:tcp://' : 'tcp:'}${host}:${tcpPort || 20000}` : ''
    if (protocol === 'adsb' || protocol === 'ais') {
      if (svc) return `${protocol}:online:${svc.id}`
      const f = FEEDS[protocol].find((x) => x[0] === feed)!
      if (f[2]) return f[2]
      if (feed === 'url') return feedUrl.trim() ? protocol + ':' + feedUrl.trim() : ''
      if (feed === 'udp') return tcpPort ? `ais:udp:${tcpPort}` : ''
      return host ? `${protocol}:${feed}:${host}:${tcpPort || (feed === 'sbs' ? 30003 : 10110)}` : ''
    }
    if (protocol === 'rtl433' || protocol === 'same') {
      if (dec.how === 'sdr') return protocol + ':sdr'
      if (dec.how === 'udp') return tcpPort ? `${protocol}:udp:${tcpPort}` : ''
      if (dec.how === 'http') return host ? `rtl433:http://${host}:${tcpPort || 8433}` : ''
      return host && tcpPort ? `${protocol}:tcp:${host}:${tcpPort}` : ''
    }
    if (protocol === 'demo') return 'demo'
    if (protocol === 'analog') return ana.device.trim() ? 'analog:' + ana.device.trim() : ''
    if (protocol === 'meshtastic-mqtt') return mq.host ? `${mq.tls ? 'mqtts' : 'mqtt'}:${mq.host}${mq.port ? ':' + mq.port : ''}` : ''
    if (protocol === 'reticulum') {
      if (rnsHow === 'here') return 'loom:'
      if (rnsHow === 'node') return host ? `rns:${host}:${tcpPort || DEFAULT_PORT.reticulum}` : ''
      return host ? `loom:${loomTls ? 'https' : 'http'}://${host}:${tcpPort || 8740}` : ''
    }
    if (via === 'serial') return port ? 'serial:' + port : ''
    if (via === 'ble') return bleAddr ? 'ble:' + bleAddr : ''
    return host ? `tcp:${host}${tcpPort ? ':' + tcpPort : protocol === 'meshcore' ? ':' + DEFAULT_PORT.meshcore : ''}` : ''
  })
  $effect(() => { if (!advanced) conn = built })
  async function add(e: Event) {
    e.preventDefault()
    if (!conn) { say('Choose how the radio is connected first.'); return }
    busy = true
    let options: any
    if (protocol === 'lora-sdr') {
      const names = [...PRESETS.filter((n) => mqChan[n]), ...mq.other.split(',').map((n) => n.trim()).filter(Boolean)]
      options = { channels: [...names.map((name) => ({ name, key_b64: 'AQ==' })), ...lib.filter((l) => mqLib[l.id]).map((l) => ({ lib_id: l.id, name: l.name.slice(0, 11) }))] }
    }
    if (protocol === 'aprs') options = { call: gw.call.trim() || undefined, passcode: (gw.kind === 'is' && gw.passcode.trim()) || undefined, filter: gw.filter.trim() || undefined }
    if (protocol === 'meshcom') options = { call: gw.call.trim() || undefined, node: gw.node.trim() || undefined }
    if (protocol === 'reticulum' && rnsHow === 'loom') options = { token: loomToken.trim() || undefined }
    if (protocol === 'sms') options = { allow: gw.allow.split(/[,\n]+/).map((n) => n.trim()).filter(Boolean), delete_read: gw.del, group: gw.group }
    if (protocol === 'iridium') options = { check_min: Number(gw.checkMin) || 0 }
    if (protocol === 'email') {
      if (!em.smtp.trim()) { say('Enter the outgoing mail server.'); busy = false; return }
      options = { smtp_host: em.smtp.trim(), smtp_port: Number(em.smtpPort) || 587, smtp_security: em.smtpSec, user: em.user.trim() || em.address.trim(), password: em.password || undefined,
        imap_host: em.imap.trim() || undefined, imap_port: Number(em.imapPort) || 993, imap_security: em.imapSec, allow: em.allow.split(/[,\s]+/).map((a) => a.trim()).filter(Boolean) }
    }
    if (protocol === 'analog') options = { licensed: ana.licensed, frequency: ana.freq.trim() || undefined, ptt: ana.ptt, ptt_port: ana.keyDev.trim() || undefined, cm108_pin: Number(ana.pin) || 3 }
    if (protocol === 'rtl433' || protocol === 'same') {
      const areas = dec.areas.split(/[,\s]+/).map((a) => a.trim()).filter(Boolean)
      if (protocol === 'same' && areas.some((a) => !/^\d{6}$/.test(a))) { say('Each area is a six-digit SAME code, such as 029095.'); busy = false; return }
      options = dec.how === 'sdr' ? { frequency: dec.freq, device: dec.device.trim() || undefined } : {}
      if (areas.length) options.areas = areas
    }
    if (svc) {
      if (!app.location?.fix) { say('Set the home base first (Settings, Location): an online source shows the area around it.'); busy = false; return }
      options = { key: online.key.trim() || undefined, tier: online.key.trim() ? online.tier : 'none', every_s: online.every, radius_km: online.radius }
      const made: any = await attempt(() => api('/api/radios', 'POST', { protocol, conn, label: label || undefined, options }))
      // it follows the home base, given to the service rounded to about 5 km
      if (made?.id) await attempt(() => api(`/api/radios/${made.id}/position`, 'POST', { mode: 'follow', blur_m: 5000 }))
      if (made) { say(`Added. It asks ${svc.name} for the area around the home base.`); label = ''; online.key = '' }
      busy = false
      return
    }
    if (protocol === 'meshtastic-mqtt') {
      const names = [...PRESETS.filter((n) => mqChan[n]), ...mq.other.split(',').map((n) => n.trim()).filter(Boolean)]
      options = { root: 'msh/' + mq.region + (mq.sub.trim() ? '/' + mq.sub.trim().replace(/^\/+|\/+$/g, '') : ''), user: mq.user || undefined, password: mq.password || undefined, listen_only: mq.listen,
        channels: [...names.map((name) => ({ name, key_b64: 'AQ==' })), ...lib.filter((l) => mqLib[l.id]).map((l) => ({ lib_id: l.id, name: l.name.slice(0, 11) }))] }
    }
    if (await attempt(() => api('/api/radios', 'POST', { protocol, conn, label: label || undefined, options }))) {
      say('Radio added.'); host = ''; port = ''; bleAddr = ''; label = ''; advanced = false
      // secrets are not kept in the form once used, nor sent again with the next radio
      em.password = ''; mq.password = BROKERS[broker].password; loomToken = ''; online.key = ''
    }
    busy = false
  }
  // hardware found on the server: serial ports, USB transceivers, Bluetooth radios in range
  let ports = $state<any[]>([]), sticks = $state<any>(null), blue = $state<any>(null), found = $state<any[] | null>(null), scanning = $state(false), number = $state('')
  let portsLoaded = false
  async function hardware() {
    if (!admin) return
    ports = (await attempt(() => api('/api/ports'))) || []
    // the first list sets the starting choice (USB when a device is plugged in); later reloads leave the person's choice alone
    if (!portsLoaded) { portsLoaded = true; if (!advanced) via = ports.length ? 'serial' : 'tcp' }
    sticks = await attempt(() => api('/api/sticks'))
    blue = await attempt(() => api('/api/bluetooth/status'))
  }
  $effect(() => { void app.radios.length; hardware() })
  async function scan() {
    scanning = true; found = null
    found = ((await attempt(() => api('/api/bluetooth?seconds=6'))) || { devices: [] }).devices
    scanning = false
  }
  const pair = (address: string, num?: string) => attempt(() => api('/api/bluetooth/pair', 'POST', num ? { address, number: num } : { address }))
  const answer = (body: object) => attempt(async () => { await api('/api/bluetooth/pair/answer', 'POST', body); number = '' })
  // once per finished pairing: app.pairing keeps 'done' until the next one, and scan() changes found, so without this the effect rescanned forever
  let pairSeen = ''
  $effect(() => {
    const key = app.pairing?.state === 'done' ? 'done:' + (app.pairing.address || '') : ''
    if (key && key !== pairSeen) untrack(() => { hardware(); if (found) scan() })
    pairSeen = key
  })
  async function addBle(d: any) { await attempt(() => api('/api/radios', 'POST', { protocol: d.protocol, conn: 'ble:' + d.address, label: d.name })) }
  async function stick(serial: string, proto: string) {
    if (!confirm(`Switch this transceiver to ${proto}? It runs one protocol at a time, so its current radio will be disconnected.`)) return
    busy = true
    await attempt(() => api('/api/sticks/' + serial, 'POST', { protocol: proto }))
    busy = false
    hardware()
  }
  const words: Record<string, string> = { connected: 'Connected', connecting: 'Connecting…', disconnected: 'Disconnected', error: 'Error' }
  // linked to the radio program, but nothing heard for an hour or ever: the link is up, the radio may not be
  const silent = (r: any) => r.protocol !== 'demo' && (!r.last_heard || Date.now() / 1000 - r.last_heard > 3600)
  // every list here sorts by any of what it shows; the radios first in the order they were added
  const radioSort = sorter<any>('radios-list', {
    added: { label: 'Added', get: (r) => app.radios.indexOf(r), kind: 'time' },
    name: { label: 'Name', get: (r) => r.label },
    type: { label: 'Type', get: (r) => r.about?.title || r.protocol },
    id: { label: 'ID', get: (r) => r.id },
    state: { label: 'State', get: (r) => (r.status?.state === 'connected' && silent(r) ? 'Linked, silent' : words[r.status?.state] || null) },
    how: { label: 'Connected by', get: (r) => r.link?.how },
    me: { label: 'Own name', get: (r) => r.status?.me?.name },
    nodes: { label: 'Nodes known', get: (r) => (app.nodes[r.id] || []).length, kind: 'number' },
    up: { label: 'Link up since', get: (r) => r.status?.connected_at, kind: 'time' },
    heard: { label: 'Last heard', get: (r) => (r.protocol === 'demo' ? null : r.last_heard), kind: 'time' },
    restarts: { label: 'Driver restarts', get: (r) => r.restarts || 0, kind: 'number' },
    channels: { label: 'Channels', get: (r) => r.channels.length, kind: 'number' },
  }, 'added', 'asc')
  const stickSort = sorter<any>('radios-transceivers', {
    name: { label: 'Name', get: (s) => s.product || 'Transceiver' },
    serial: { label: 'Serial number', get: (s) => s.serial },
    protocol: { label: 'Protocol', get: (s) => s.protocol },
  }, 'name')
  const bleSort = sorter<any>('radios-bluetooth', {
    rssi: { label: 'Signal', get: (d) => d.rssi, kind: 'number' },
    name: { label: 'Name', get: (d) => d.name || d.address },
    type: { label: 'Type', get: (d) => app.config.protocols[d.protocol] || d.protocol },
    paired: { label: 'Paired', get: (d) => !!d.paired, kind: 'flag' },
    used: { label: 'Added as', get: (d) => d.used_by },
  }, 'rssi', 'desc')
  const pairedSort = sorter<any>('radios-paired', {
    name: { label: 'Name', get: (d) => d.name || d.address },
  }, 'name')
  const pairedOnly = $derived((blue?.devices || []).filter((d: any) => d.paired && !d.used_by))
  // a source's name with what it needs, each a whole phrase for translation
  const svcTitle = (x: any) => (x.key === 'optional' ? (x.personal_only ? `${x.name}: no key needed, personal use` : `${x.name}: no key needed`)
    : x.key === 'required' ? (x.personal_only ? `${x.name}: key needed, personal use` : `${x.name}: key needed`)
    : x.personal_only ? `${x.name}, personal use` : x.name)
  async function disconnect(r: any) {
    if (!confirm(`Disconnect "${r.label}"? It stops sending and receiving for everyone until it is connected again.`)) return
    await attempt(() => api(`/api/radios/${r.id}/disconnect`, 'POST'))
  }
  async function remove(r: any) {
    // the demo network holds only simulated data, so it goes in one click
    if (r.protocol === 'demo' || confirm(`Remove ${r.label} and all data stored for it (nodes, messages, positions)? The radio itself is not changed.`))
      await attempt(() => api('/api/radios/' + r.id, 'DELETE'))
  }
</script>

<div class="page">
  <div class="row"><h2 class="grow" style="margin:0">Radios</h2>{#if app.radios.length > 1}<SortPick s={radioSort} />{/if}</div>
  {#each radioSort.sort(app.radios) as r (r.id)}
    {@const known = (app.nodes[r.id] || []).length}
    <div class="card radio" style="border-left: 6px solid {radioColor(r.id)}">
      <div class="row">
        <strong class="grow">{r.label} <span class="soft small">· {r.about?.title || r.protocol} · {r.id}</span></strong>
        <span class="chip" style="background:{r.status?.state === 'connected' ? (silent(r) ? 'color-mix(in srgb, var(--ok) 45%, var(--bad))' : 'var(--ok)') : r.status?.state === 'error' ? 'var(--bad)' : 'var(--soft)'}">{r.status?.state === 'connected' && silent(r) ? 'Linked, silent' : words[r.status?.state] || '?'}</span>{#if r.link?.how}<span class="small soft">by {r.link.how}</span>{/if}
      </div>
      {#if r.status?.error}<div class="bad small">{r.status.error}</div>{/if}
      <div class="small soft">
        {#if r.status?.me?.name}<span>{`This radio is “${r.status.me.name}”.`}</span> {/if}<span>{known === 1 ? '1 node known' : `${known} nodes known`}</span>{#if r.status?.connected_at}, <span>{`connected ${ago(r.status.connected_at)}`}</span>{/if}{#if r.status?.state === 'connected' && r.protocol !== 'demo'}, <span class:warn={silent(r)}>{r.last_heard ? `last heard ${ago(r.last_heard)}` : 'nothing received yet'}</span>{/if}{#if r.restarts}, <span>{r.restarts === 1 ? 'driver restarted 1 time' : `driver restarted ${r.restarts} times`}</span>{/if}.
      </div>
      {#if r.channels.length}
        <div class="small chans">
          {#each r.channels as c}<span class="chan" title={c.private ? 'Private channel' : 'Open channel: anyone can read it'}>{c.private ? '🔒' : '🌐'} {c.name || c.title || 'Channel ' + c.index}</span>{/each}
        </div>
      {/if}
      {#if app.me.role !== 'viewer'}
        <div class="row" style="margin-top:0.6em">
          {#if r.status?.state === 'disconnected'}
            <button onclick={() => attempt(() => api(`/api/radios/${r.id}/connect`, 'POST'))}>Connect</button>
          {:else}
            <button onclick={() => disconnect(r)}>Disconnect</button>
          {/if}
          {#if admin}<button onclick={() => (app.manage = r.id)}>Channels, settings, backups…</button><button class="danger" onclick={() => remove(r)}>{r.protocol === 'demo' ? 'Remove demo' : 'Remove…'}</button>{/if}
        </div>
      {/if}
    </div>
  {:else}
    <p class="soft">No radios added yet.</p>
  {/each}

  {#if admin}
    <form class="card" onsubmit={add}>
      <h3>Add radio</h3>
      <span class="lbl">1. Type</span>
      <div class="choices">
        {#each kinds as [id, title]}<button type="button" class="choice" class:on={protocol === id} onclick={() => (protocol = id)} aria-pressed={protocol === id}><span aria-hidden="true">{ICON[id] || '📻'}</span> {title}</button>{/each}
      </div>
      <p class="small soft">{ABOUT[protocol] || ''}</p>
      {#if needs}
        <div class="partbox"><strong>{needs.name} is not enabled yet.</strong>
          <p class="small">Only the kinds of radio you use are enabled, so the others cost no memory or processor time. Enabling one takes effect at once.{#if needs.note} {needs.note}{/if}</p>
          {#if needs.accept}<p class="small">{needs.accept}</p>{/if}
          {#if admin}<button type="button" class="primary" disabled={!!switching} onclick={() => switchOn(needs)}>{needs.accept ? `Accept and enable ${needs.name}` : `Enable ${needs.name}`}</button>
          {:else}<p class="small soft">An administrator can enable it.</p>{/if}</div>
      {/if}

      {#if protocol === 'meshtastic' || protocol === 'meshcore'}
        <span class="lbl">2. Connection</span>
        <div class="choices">
          <button type="button" class="choice" class:on={via === 'serial'} onclick={() => (via = 'serial')}>🔌 USB</button>
          <button type="button" class="choice" class:on={via === 'tcp'} onclick={() => (via = 'tcp')}>🌐 Network</button>
          <button type="button" class="choice" class:on={via === 'ble'} onclick={() => { via = 'ble'; if (!found) scan() }}>🔷 Bluetooth</button>
        </div>
        {#if via === 'serial'}
          <div class="row"><select bind:value={port} aria-label="USB device"><option value="">{ports.length ? 'Select a device…' : 'No USB radios found on the server'}</option>{#each ports as p}<option value={p.device}>{p.name}</option>{/each}</select>
            <button type="button" onclick={hardware}>Refresh</button></div>
          <p class="small soft">Devices plugged into the server. A port can be used by one program at a time.</p>
        {:else if via === 'tcp'}
          <div class="row"><div class="grow"><label for="ah">Address</label><input id="ah" bind:value={host} placeholder="192.168.1.50 or radio.local" /></div>
            <div style="width:8em"><label for="ap">Port</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder={String(DEFAULT_PORT[protocol])} /></div></div>
        {:else}
          <div class="row"><select bind:value={bleAddr} aria-label="Bluetooth radio"><option value="">{scanning ? 'Scanning…' : found?.length ? 'Select a radio…' : 'No radios found'}</option>
            {#each (found || []).filter((d) => d.protocol === protocol) as d}<option value={d.address}>{d.paired ? `${d.name || d.address} (${d.rssi} dBm, paired)` : `${d.name || d.address} (${d.rssi} dBm, not paired)`}</option>{/each}</select>
            <button type="button" onclick={scan} disabled={scanning}>{scanning ? 'Scanning…' : 'Scan'}</button></div>
          <p class="small soft">A radio must be paired before it can be added. Pair it under Bluetooth below.</p>
        {/if}
      {:else if protocol === 'lora-sdr'}
        <span class="lbl">2. Where the decoder's frames come from</span>
        <div class="choices"><button type="button" class="choice" class:on={sdrKind === 'udp'} onclick={() => (sdrKind = 'udp')}>Sent to this server (UDP)</button><button type="button" class="choice" class:on={sdrKind === 'tcp'} onclick={() => (sdrKind = 'tcp')}>Read from a TCP port</button><button type="button" class="choice" class:on={sdrKind === 'zmq'} onclick={() => (sdrKind = 'zmq')}>ZeroMQ publisher</button></div>
        <div class="row">{#if sdrKind !== 'udp'}<div class="grow"><label for="sh">Address of the decoder</label><input id="sh" bind:value={host} placeholder="127.0.0.1" /></div>{/if}
          <div style="width:10em"><label for="sp">Port</label><input id="sp" bind:value={tcpPort} inputmode="numeric" placeholder="20000" /></div></div>
        <p class="small soft">MeshFu does not run the SDR itself. A LoRa decoder (for example the gr-lora_sdr flowgraphs of the Meshtastic_SDR project) tuned to your region and preset puts out each frame it hears; MeshFu reads and decrypts them. A frame is the raw bytes, the same as hexadecimal text, or JSON with "payload", "rssi" and "snr". Nothing is transmitted.</p>
        <span class="lbl">3. Channels to decrypt</span>
        <div class="choices">{#each PRESETS as n}<label class="tick"><input type="checkbox" bind:checked={mqChan[n]} /> {n}</label>{/each}</div>
        <label for="sx">Other open channels (names, separated by commas)</label><input id="sx" bind:value={mq.other} placeholder="none" />
        {#if lib.length}<span class="lbl">Private channels from the key library</span><div class="choices">{#each lib as l}<label class="tick"><input type="checkbox" bind:checked={mqLib[l.id]} /> <span translate="no">{l.name}</span></label>{/each}</div>{/if}
        <p class="small soft">Packets on channels whose key is not given here are still counted and listed, as encrypted.</p>
      {:else if protocol === 'aprs'}
        <span class="lbl">2. Source</span>
        <div class="choices"><button type="button" class="choice" class:on={gw.kind === 'is'} onclick={() => { gw.kind = 'is'; host = ''; tcpPort = '' }}>🌐 APRS internet service</button><button type="button" class="choice" class:on={gw.kind === 'kiss'} onclick={() => { gw.kind = 'kiss'; host = '127.0.0.1'; tcpPort = '' }}>📻 Radio modem (KISS over TCP)</button></div>
        <div class="row"><div class="grow"><label for="gh">Address</label><input id="gh" bind:value={host} placeholder={gw.kind === 'is' ? 'rotate.aprs2.net' : '127.0.0.1'} /></div>
          <div style="width:8em"><label for="gp">Port</label><input id="gp" bind:value={tcpPort} inputmode="numeric" placeholder={gw.kind === 'is' ? '14580' : '8001'} /></div></div>
        {#if gw.kind === 'is'}
          <label for="gf">What to receive (the server's filter)</label><input id="gf" bind:value={gw.filter} placeholder="r/LATITUDE/LONGITUDE/KILOMETERS, or p/CALLSIGN-PREFIX" translate="no" />
          <p class="small soft">The internet service sends only what a filter asks for. r/46.5/7.9/100 is everything within 100 km of that point; p/HB9 is stations whose call sign starts with HB9. The filter is sent to the APRS server, so an area filter tells that server which area you are interested in. Without a filter only messages addressed to your call sign arrive.</p>
        {:else}<p class="small soft">Direwolf and most hardware modems offer KISS over TCP on port 8001. MeshFu shows everything the radio hears.</p>{/if}
        <span class="lbl">3. Your call sign (optional)</span>
        <div class="row"><div class="grow"><label for="gc">Call sign</label><input id="gc" bind:value={gw.call} placeholder="Leave empty to listen only" translate="no" /></div>
          {#if gw.kind === 'is' && callKind === 'ham'}<div style="width:12em"><label for="gs">APRS-IS passcode</label><input id="gs" bind:value={gw.passcode} inputmode="numeric" placeholder="calculated automatically" /></div>{/if}</div>
        {#if !gw.call.trim()}<p class="small soft">Without a call sign MeshFu only listens.</p>
        {:else if callKind === 'ham'}<p class="small">Amateur call sign: sending is on. MeshFu sends only the messages you write to one station, and the acknowledgements APRS expects: no beacons and no position.</p>
        {:else if callKind === 'gmrs' && gw.kind === 'kiss'}<p class="small">GMRS call sign: sending is on, as {gw.call.trim().toUpperCase().slice(0, 6)}-{gw.call.trim().toUpperCase()[6]}. Every text ends with "de" and your call sign, is at most 40 characters and goes out at most once every 30 seconds. The FCC's GMRS rules also limit which radios, channels and power may carry data (47 CFR Part 95, Subpart E): MeshFu cannot see or set those, so keeping to them is yours.</p>
        {:else if callKind === 'gmrs'}<p class="small bad">A GMRS call sign works only with a radio modem. The APRS internet service is an amateur radio network.</p>
        {:else}<p class="small bad">That is not an amateur call sign (such as W1AW or W1AW-7) or a GMRS call sign (such as WRXX123).</p>{/if}
        <p class="small soft">Entering a call sign enables sending. Enter only a call sign whose license you hold.</p>
      {:else if protocol === 'sms'}
        <span class="lbl">2. Modem</span>
        <label for="gm">Modem number (empty for the first modem found)</label><input id="gm" bind:value={gw.modem} inputmode="numeric" placeholder="first modem" style="max-width:10em" />
        <label for="ga">Allowed phone numbers (optional, separated by commas)</label><input id="ga" bind:value={gw.allow} placeholder="+15550123, +15550456" translate="no" />
        <label class="tick"><input type="checkbox" bind:checked={gw.del} /> Delete texts from the modem once they have been read</label>
        <label class="tick"><input type="checkbox" bind:checked={gw.group} disabled={!gw.allow.trim()} /> Make the allowed numbers one group channel (ten numbers at most)</label>
        <p class="small soft">On the group channel, what any allowed number texts is shown together, and what is sent goes to each number as its own text. A bridge between that channel and a private mesh channel carries the mesh to those phones and back.</p>
        <p class="small soft">Uses ModemManager on the server. With allowed numbers set, texts from anyone else are logged but not shown, and nothing can be sent to anyone else. Carrier texting and data rates apply.</p>
      {:else if protocol === 'email'}
        <span class="lbl">2. Mailbox</span>
        <label for="ea">Email address of the mailbox</label><input id="ea" bind:value={em.address} type="email" placeholder="base@example.org" translate="no" />
        <p class="small soft">Use a mailbox kept for MeshFu, not your own: MeshFu reads replies from it.</p>
        <label for="es">Outgoing mail server (SMTP)</label>
        <div class="row" style="flex-wrap:wrap"><input id="es" class="grow" bind:value={em.smtp} placeholder="smtp.example.org" translate="no" />
          <input bind:value={em.smtpPort} inputmode="numeric" aria-label="Outgoing port" style="width:5em" />
          <select bind:value={em.smtpSec} aria-label="Outgoing security" style="width:auto"><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">None (local network only)</option></select></div>
        <label for="eu">User name (empty for the address)</label><input id="eu" bind:value={em.user} autocomplete="off" translate="no" />
        <label for="ep">Password</label><input id="ep" type="password" bind:value={em.password} autocomplete="new-password" />
        <p class="small soft">An app password, where the provider offers one. It is kept sealed on this server.</p>
        <label for="ei">Incoming mail server (IMAP), to read replies (optional)</label>
        <div class="row" style="flex-wrap:wrap"><input id="ei" class="grow" bind:value={em.imap} placeholder="imap.example.org" translate="no" />
          <input bind:value={em.imapPort} inputmode="numeric" aria-label="Incoming port" style="width:5em" />
          <select bind:value={em.imapSec} aria-label="Incoming security" style="width:auto"><option value="ssl">SSL/TLS</option><option value="starttls">STARTTLS</option><option value="none">None (local network only)</option></select></div>
        <label for="el">Also read mail from these addresses (optional, separated by commas)</label><input id="el" bind:value={em.allow} placeholder="mom@example.net" translate="no" />
        <p class="small soft">Replies to mail sent from MeshFu are always read. Other mail is left unread in the mailbox unless its sender is listed here.</p>
        <p class="small">Email leaves the mesh. It crosses the internet and the mail providers' servers and is not end-to-end encrypted.</p>
      {:else if protocol === 'analog'}
        <span class="lbl">2. Sound card and keying</span>
        <label for="ad">Sound device</label><input id="ad" bind:value={ana.device} placeholder="plughw:1,0" style="max-width:14em" />
        <p class="small soft">An ALSA sound device, such as plughw:1,0 for the second sound card, or standin to try it out with a sound card that exists only in memory (nothing is keyed). A real sound card needs the aplay and arecord programs (alsa-utils), which MeshFu's container does not have yet.</p>
        {#if ana.device.trim() !== 'standin'}
          <label for="ak">PTT method</label>
          <select id="ak" bind:value={ana.ptt} style="width:auto"><option value="cm108">A USB radio interface (CM108 sound chip)</option><option value="rts">A serial port's RTS line</option><option value="dtr">A serial port's DTR line</option><option value="vox">The radio's own VOX</option></select>
          {#if ana.ptt !== 'vox'}
            <div class="row"><div class="grow"><label for="akd">{ana.ptt === 'cm108' ? 'Its HID device' : 'Serial port'}</label><input id="akd" bind:value={ana.keyDev} placeholder={ana.ptt === 'cm108' ? '/dev/hidraw0' : '/dev/ttyUSB0'} /></div>
              {#if ana.ptt === 'cm108'}<div><label for="akp">GPIO pin</label><input id="akp" type="number" min="1" max="8" bind:value={ana.pin} style="width:5em" /></div>{/if}</div>
          {/if}
        {/if}
        <label for="af">Frequency (for the log and the radio's name)</label><input id="af" bind:value={ana.freq} placeholder="146.520 MHz" style="max-width:14em" />
        <label class="row" style="margin-top:0.5em"><input type="checkbox" bind:checked={ana.licensed} style="width:auto" /> I am licensed to transmit with this radio on this frequency, and I will set the radio to it myself.</label>
        <p class="small soft">MeshFu does not tune the radio and cannot check its frequency. It transmits only with this box ticked and with station identification enabled for the radio, with your call sign (its Radio tab, once added). Until then it only listens.</p>
      {:else if protocol === 'iridium'}
        <span class="lbl">2. Modem</span>
        <div class="row"><select bind:value={port} aria-label="USB device"><option value="">{ports.length ? 'Select a device…' : 'No USB devices found on the server'}</option>{#each ports as p}<option value={p.device}>{p.name}</option>{/each}</select>
          <button type="button" onclick={hardware}>Refresh</button></div>
        <label for="gk">Check the satellite mailbox automatically</label>
        <select id="gk" bind:value={gw.checkMin} style="width:auto"><option value="0">Never: only when I press the button, or when the network rings</option><option value="60">Every hour</option><option value="360">Every 6 hours</option><option value="1440">Once a day</option></select>
        <p class="small soft"><strong>Carrier data rates apply: every exchange with the satellite uses one credit of the account, whether it sends, receives or finds the mailbox empty.</strong> A session that finds no satellite costs nothing. Texts are up to 120 plain characters and go to the service's gateway, which passes them on as the account is set up.</p>
      {:else if protocol === 'meshcom'}
        <span class="lbl">2. Source</span>
        <label for="ap">UDP port to listen on</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder="1799" style="max-width:10em" />
        <p class="small soft">On the MeshCom node, enable its UDP output and point it at this server with these two commands, the second followed by this server's address: <code>--extudp on</code> <code>--extudpip</code></p>
        <span class="lbl">3. Your call sign (optional)</span>
        <div class="row"><div class="grow"><label for="mcc">Amateur call sign</label><input id="mcc" bind:value={gw.call} placeholder="Leave empty to listen only" translate="no" /></div>
          <div style="width:14em"><label for="mcn">Node's address</label><input id="mcn" bind:value={gw.node} placeholder="learned from the node" translate="no" /></div></div>
        {#if !gw.call.trim()}<p class="small soft">Without a call sign MeshFu only listens.</p>
        {:else if callKind === 'ham'}<p class="small">Amateur call sign: sending is on. MeshFu hands the texts you write to the node, which transmits them (up to 150 characters): to everyone, to a group, or to one station. No beacons and no position.</p>
        {:else if callKind === 'gmrs'}<p class="small bad">MeshCom is an amateur radio network: a GMRS call sign cannot send on it.</p>
        {:else}<p class="small bad">That is not an amateur call sign (such as W1AW or W1AW-7).</p>{/if}
        <p class="small soft">Entering a call sign enables sending. Enter only a call sign whose license you hold.</p>
      {:else if protocol === 'adsb' || protocol === 'ais'}
        <span class="lbl">2. Source</span>
        <select bind:value={feed} aria-label="Source">{#each FEEDS[protocol] as [id, title]}<option value={id}>{title}</option>{/each}
          {#if svcs.length}<optgroup label="Online services (over the internet)">{#each svcs as x (x.id)}<option value={'svc:' + x.id}>{svcTitle(x)}</option>{/each}</optgroup>{/if}</select>
        {#if svc}
          {#if svc.key !== 'none'}
            <label for="sk">{svc.key === 'required' ? 'Key' : 'Key (optional)'}</label><input id="sk" type="password" bind:value={online.key} autocomplete="off" placeholder={svc.key === 'required' ? '' : 'Leave empty to use it without a key'} />
            {#if online.key.trim() && svc.tiers.length > 1}<label for="st">Key type</label>
              <select id="st" bind:value={online.tier}>{#each svc.tiers.filter((t: any) => t.id !== 'none') as t (t.id)}<option value={t.id}>{t.name}</option>{/each}</select>{/if}
          {/if}
          <div class="row">
            <div class="grow"><label for="se">Check every</label><select id="se" bind:value={online.every}>{#each everyChoices as [v, w] (v)}<option value={v}>{w}</option>{/each}</select></div>
            <div class="grow"><label for="sr">Area around the home base</label><select id="sr" bind:value={online.radius}>{#each radiusChoices as r (r)}<option value={r}>{r} km</option>{/each}</select></div>
          </div>
          <p class="small soft"><span>{svcTier?.name}.</span> <span>{svcTier?.max_area_sq_deg ? 'MeshFu never asks more often, or for a larger area, than this allows (a larger area is narrowed to fit).' : 'MeshFu never asks more often, or for a larger area, than this allows.'}</span> <span>{svc.credit}</span></p>
          <p class="small soft">The area around the home base, rounded to about 5 km, is sent to {svc.name}; the source follows the home base when it moves. Like everything online, it stops while MeshFu is dark.{#if svc.terms} <a href={svc.terms} target="_blank" rel="noopener">Its terms</a>.{/if}</p>
          {#if !app.location?.fix}<p class="small bad">The home base has no position yet. Set it under Settings, Location, first.</p>{/if}
        {:else}
        {#if feed === 'url'}<label for="fu">Address</label><input id="fu" bind:value={feedUrl} placeholder={protocol === 'adsb' ? 'http://192.168.1.60:8080/data/aircraft.json' : 'http://192.168.1.60:8100/api/ships.json'} />
        {:else if feed === 'sbs' || feed === 'tcp'}
          <div class="row"><div class="grow"><label for="ah">Address</label><input id="ah" bind:value={host} placeholder="192.168.1.60" /></div>
            <div style="width:8em"><label for="ap">Port</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder={feed === 'sbs' ? '30003' : '10110'} /></div></div>
        {:else if feed === 'udp'}<label for="ap">Port to listen on</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder="10110" style="max-width:10em" />{/if}
        <p class="small soft">MeshFu reads what the decoder already produces; the receiver (an RTL-SDR, for example) belongs to the decoder. <span>{protocol === 'adsb' ? 'Aircraft appear on the map as their own radio, which can be hidden like any other.' : 'Ships appear on the map as their own radio, which can be hidden like any other.'}</span> Sightings older than a day are removed.</p>
        {/if}
      {:else if protocol === 'rtl433' || protocol === 'same'}
        <span class="lbl">2. Where {protocol === 'rtl433' ? 'rtl_433' : 'multimon-ng'} runs</span>
        <div class="choices">
          <button type="button" class="choice" class:on={dec.how === 'sdr'} onclick={() => (dec.how = 'sdr')}>Here, with a receiver on this server</button>
          {#if protocol === 'rtl433'}<button type="button" class="choice" class:on={dec.how === 'http'} onclick={() => { dec.how = 'http'; tcpPort = '' }}>Another computer (its HTTP output)</button>{/if}
          <button type="button" class="choice" class:on={dec.how === 'tcp'} onclick={() => { dec.how = 'tcp'; tcpPort = '' }}>Another computer (lines over TCP)</button>
          <button type="button" class="choice" class:on={dec.how === 'udp'} onclick={() => { dec.how = 'udp'; tcpPort = '' }}>Sent to this server (UDP)</button>
        </div>
        {#if dec.how === 'sdr'}
          <div class="row">
            <div class="grow"><label for="df">{protocol === 'rtl433' ? 'Frequency' : 'Weather radio channel'}</label><select id="df" bind:value={dec.freq}>{#each SDR_FREQ[protocol] as [v, w] (v)}<option value={v}>{w}</option>{/each}</select></div>
            <div style="width:6em"><label for="dd">Receiver</label><input id="dd" bind:value={dec.device} placeholder="0" translate="no" /></div>
          </div>
          <p class="small soft">MeshFu starts {protocol === 'rtl433' ? 'rtl_433' : 'rtl_fm and multimon-ng'} with the SDR receiver (an RTL-SDR) plugged into this server: 0 is the first receiver, 1 the second, or give a receiver's serial number. A receiver serves one radio at a time. MeshFu Super's container has the programs; a container reaches the receiver only when set up for it (docs/CONTAINER.md, SDR receivers).</p>
          {#if protocol === 'same'}<p class="small soft">Choose the channel of the nearest weather radio transmitter: the one a weather radio plays clearest here, or the one NOAA or Environment Canada lists for your area.</p>{/if}
        {:else if dec.how === 'udp'}
          <label for="du">Port to listen on</label><input id="du" bind:value={tcpPort} inputmode="numeric" placeholder={protocol === 'rtl433' ? '1433' : '7373'} style="max-width:10em" />
          <p class="small soft">{protocol === 'rtl433' ? 'On the other computer, rtl_433 sends here with its syslog output: -F syslog: followed by this server\'s address, a colon and this port.' : 'On the other computer, multimon-ng -a EAS sends each line it prints here by UDP (through a program such as socat).'}</p>
        {:else}
          <div class="row"><div class="grow"><label for="dh">Remote address</label><input id="dh" bind:value={host} placeholder="192.168.1.60" /></div>
            <div style="width:8em"><label for="dp">Port</label><input id="dp" bind:value={tcpPort} inputmode="numeric" placeholder={dec.how === 'http' ? '8433' : ''} /></div></div>
          <p class="small soft">{dec.how === 'http' ? 'rtl_433 started there with -F http:0.0.0.0:8433 serves its readings as they come; MeshFu reads them from that address.' : protocol === 'rtl433' ? 'One JSON reading a line, as rtl_433 -F json prints them, passed on over TCP by a program such as socat.' : 'The lines multimon-ng -a EAS prints, passed on over TCP by a program such as socat.'}</p>
        {/if}
        {#if protocol === 'same'}
          <label for="da">Only these areas (optional)</label><input id="da" bind:value={dec.areas} placeholder="029095, 029037" translate="no" />
          <p class="small soft">Six-digit SAME codes: 0, then the state and county numbers. Empty keeps every alert heard. Warnings, emergencies and watches ring MeshFu's alert; change that in the radio's settings.</p>
        {:else}
          <p class="small soft">Every sensor heard that reports readings becomes a node, kept every 5 minutes; tire pressure sensors (mostly cars driving by) are left out. Change both in the radio's settings.</p>
        {/if}
      {:else if protocol === 'reticulum'}
        <span class="lbl">2. Where the Reticulum node runs</span>
        <div class="choices">
          <button type="button" class="choice" class:on={rnsHow === 'here'} onclick={() => (rnsHow = 'here')}>On this server</button>
          <button type="button" class="choice" class:on={rnsHow === 'node'} onclick={() => (rnsHow = 'node')}>Here, linked to one node</button>
          <button type="button" class="choice" class:on={rnsHow === 'loom'} onclick={() => (rnsHow = 'loom')}>A MeshFu Loom elsewhere</button>
        </div>
        {#if rnsHow === 'here'}
          <p class="small soft">MeshFu runs a Reticulum node (MeshFu Loom) for this radio. It finds other nodes on the local network. Joining the public Reticulum network through community hubs can be enabled on the radio's node page, where you can also add a RadioHead, a LoRa board (RNode) or a packet radio.</p>
        {:else if rnsHow === 'node'}
          <div class="row"><div class="grow"><label for="ah">Address of the Reticulum node</label><input id="ah" bind:value={host} placeholder="192.168.1.70" /></div>
            <div style="width:8em"><label for="ap">Port</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder="4242" /></div></div>
          <p class="small soft">A node of yours that has the radios, such as a RadioHead or rnsd. MeshFu runs its own node linked to that one only, and does not join the public network.</p>
        {:else}
          <div class="row"><div class="grow"><label for="ah">Address of the Loom</label><input id="ah" bind:value={host} placeholder="192.168.1.70" /></div>
            <div style="width:8em"><label for="ap">Port</label><input id="ap" bind:value={tcpPort} inputmode="numeric" placeholder="8740" /></div></div>
          <label class="row check"><input type="checkbox" bind:checked={loomTls} /> Encrypted (https)</label>
          <label for="lt">Its token</label><input id="lt" type="password" bind:value={loomToken} autocomplete="off" />
          <p class="small soft">A MeshFu Loom running on its own, on another computer or a RadioHead. The token is in its data folder (api.token), or run <code>meshfu-loom token</code> there.</p>
        {/if}
      {:else if protocol === 'meshtastic-mqtt'}
        <span class="lbl">2. Broker</span>
        <div class="choices">{#each Object.entries(BROKERS) as [id, b]}<button type="button" class="choice" class:on={broker === id} onclick={() => pickBroker(id)}>{b.name}</button>{/each}</div>
        <div class="row"><div class="grow"><label for="mh">Address</label><input id="mh" bind:value={mq.host} readonly={broker !== 'custom'} placeholder="broker.example.org" /></div>
          <div style="width:8em"><label for="mo">Port</label><input id="mo" bind:value={mq.port} inputmode="numeric" placeholder={mq.tls ? '8883' : '1883'} /></div></div>
        <label class="row check"><input type="checkbox" bind:checked={mq.tls} /> Encrypted connection (TLS)</label>
        <div class="row"><div class="grow"><label for="mu">Username</label><input id="mu" bind:value={mq.user} autocomplete="off" /></div>
          <div class="grow"><label for="mp">Password</label><input id="mp" type="password" bind:value={mq.password} autocomplete="new-password" /></div></div>
        {#if broker === 'public'}<p class="small soft">The public server's well-known sign-in is filled in. It restricts what can be published, and anyone can read what is sent there.</p>{/if}
        <span class="lbl">3. Topic</span>
        <div class="row"><div class="grow"><label for="mg">Region</label><select id="mg" bind:value={mq.region}>{#each REGIONS as r}<option value={r}>{r}</option>{/each}</select></div>
          <div class="grow"><label for="ms">Sub-topic (optional, for example the code of an administrative division or municipality)</label><input id="ms" bind:value={mq.sub} placeholder="none" /></div></div>
        <p class="small soft">Reads this topic: <code>msh/{mq.region}{mq.sub.trim() ? '/' + mq.sub.trim() : ''}/…</code></p>
        <span class="lbl">4. Channels</span>
        <div class="choices">{#each PRESETS as n}<label class="tick"><input type="checkbox" bind:checked={mqChan[n]} /> {n}</label>{/each}</div>
        <label for="mx">Other open channels (names, separated by commas)</label><input id="mx" bind:value={mq.other} placeholder="none" />
        {#if lib.length}<span class="lbl">Private channels from the key library</span><div class="choices">{#each lib as l}<label class="tick"><input type="checkbox" bind:checked={mqLib[l.id]} /> 🔒 {l.name}</label>{/each}</div>{/if}
        <span class="lbl">5. Sending</span>
        <label class="row check"><input type="checkbox" bind:checked={mq.listen} /> Receive only (never publish to the broker)</label>
        <p class="small soft">Messages read this way arrived over the internet or a local broker, not over the air. They are labeled MQTT everywhere.</p>
      {/if}

      <label for="l">Display name (optional)</label>
      <input id="l" bind:value={label} maxlength="40" />
      {#if protocol !== 'demo'}
        <details class="small" bind:open={advanced}><summary>Advanced: edit the connection string</summary>
          <input bind:value={conn} aria-label="Connection string" placeholder="serial:/dev/ttyUSB0, tcp:HOST:PORT, ble:ADDRESS, mqtt:HOST, rns:HOST:PORT" /></details>
      {/if}
      <p class="row"><button class="primary" disabled={busy || !conn || !!needs}>Add radio</button>{#if conn && !advanced}<code class="small soft ellipsis">{conn}</code>{/if}</p>
    </form>

    {#if sticks?.enabled}
      <div class="card">
        <div class="row"><h3 class="grow" style="margin:0">USB transceivers</h3>{#if sticks.sticks.length > 1}<SortPick s={stickSort} />{/if}</div>
        <p class="small soft">A bare USB LoRa transceiver runs whichever protocol is selected here, one at a time.</p>
        {#each stickSort.sort(sticks.sticks) as s (s.serial)}
          <div class="row" style="flex-wrap:wrap"><strong>{s.product || 'Transceiver'}</strong><span class="small soft"><span>{s.serial}</span> · <span>{s.protocol ? `currently ${s.protocol}` : 'not configured'}</span></span><span class="grow"></span>
            {#each sticks.protocols as p}<button disabled={busy || s.protocol === p} onclick={() => stick(s.serial, p)}>{s.protocol === p ? '✓ ' : ''}{app.config.protocols[p] || p}</button>{/each}</div>
        {:else}<p class="small soft">None connected.</p>{/each}
      </div>
    {/if}

    <div class="card">
      <h3>Bluetooth</h3>
      {#if !blue?.available}
        <p class="small soft">{blue?.why || 'Bluetooth is not available on this server.'}</p>
      {:else}
        <p class="small soft">The server's own Bluetooth adapter connects to the radios, so they must be within range of the server. Disconnect the phone app from a radio first.</p>
        <div class="row"><button onclick={scan} disabled={scanning}>{scanning ? 'Scanning…' : 'Scan for nearby radios'}</button>
          {#if !blue.powered}<button onclick={async () => { await attempt(() => api('/api/bluetooth/power', 'POST', { on: true })); hardware() }}>Turn on adapter</button>{/if}
          {#if found && found.length > 1}<span class="grow"></span><SortPick s={bleSort} />{/if}</div>
        {#if found}
          {#each bleSort.sort(found) as d (d.address)}
            <div class="row small" style="flex-wrap:wrap; margin-top:0.4em"><strong>{d.name || d.address}</strong><span class="soft"><span>{app.config.protocols[d.protocol] || d.protocol}</span> · <span>{d.rssi} dBm</span>{#if d.paired} · <span>paired</span>{/if}{#if d.used_by} · <span>{`added as ${d.used_by}`}</span>{/if}</span><span class="grow"></span>
              {#if !d.used_by}
                {#if !d.paired}<button onclick={() => pair(d.address)}>Pair (enter PIN)</button><button onclick={() => pair(d.address, '123456')}>Pair with PIN 123456</button>{/if}
                <button class="primary" onclick={() => addBle(d)}>Add</button>
              {/if}</div>
          {:else}<p class="small soft">No mesh radios found in range.</p>{/each}
        {/if}
        {#if app.pairing && app.pairing.state && !['done', 'failed', 'idle'].includes(app.pairing.state)}
          {@const who = app.pairing.name || app.pairing.address}
          <div class="card small" style="margin-top:0.5em">
            {#if app.pairing.state === 'number'}<span>{`Pairing ${who}: the radio is showing a PIN.`}</span> <input bind:value={number} inputmode="numeric" placeholder="PIN shown on the radio" style="width:10em" /> <button onclick={() => answer({ number })}>Send</button>
            {:else if app.pairing.state === 'confirm'}<span>{`Pairing ${who}: does the radio show this PIN?`}</span> <strong>{app.pairing.number}</strong> <button onclick={() => answer({ confirm: true })}>Yes</button> <button onclick={() => answer({ confirm: false })}>No</button>
            {:else if app.pairing.state === 'show'}<span>{`Pairing ${who}: enter this PIN on the radio.`}</span> <strong>{app.pairing.number}</strong>
            {:else}<span>{`Pairing ${who}: ${app.pairing.state}…`}</span>{/if}
            <button onclick={() => attempt(() => api('/api/bluetooth/pair', 'DELETE'))}>Cancel</button>
          </div>
        {:else if app.pairing?.state === 'failed'}<p class="small bad">Pairing failed: {app.pairing.error}</p>{/if}
        {#if pairedOnly.length > 1}<div class="row small" style="margin-top:0.4em"><span class="grow"></span><SortPick s={pairedSort} /></div>{/if}
        {#each pairedSort.sort(pairedOnly) as d (d.address)}
          <div class="row small" style="margin-top:0.3em"><span class="grow">{d.name || d.address} · paired with the server, not added as a radio</span><button onclick={async () => { await attempt(() => api('/api/bluetooth/devices/' + d.address, 'DELETE')); hardware() }}>Unpair</button></div>
        {/each}
      {/if}
    </div>
  {/if}
</div>

<style>
  /* a warning shade made from the theme's own colors, so the dark and night themes keep it readable */
  .warn { color: color-mix(in srgb, var(--ok) 40%, var(--bad)); }
  .partbox { border: 1px solid color-mix(in srgb, var(--ok) 40%, var(--bad)); border-radius: 8px; padding: 0.6em 0.8em; margin: 0.4em 0; display: flex; flex-direction: column; gap: 0.3em; align-items: flex-start; }
  .lbl { display: block; font-weight: 600; margin: 0.9em 0 0.3em; }
  .choices { display: flex; flex-wrap: wrap; gap: 0.4em; }
  .choice { display: flex; gap: 0.4em; align-items: center; } .choice.on { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 16%, transparent); font-weight: 600; }
  .tick { display: inline-flex; gap: 0.3em; align-items: center; margin: 0 0.6em 0 0; color: var(--ink); } .tick input, .check input { width: auto; } .check { color: var(--ink); }
  details summary { cursor: pointer; margin: 0.6em 0 0.3em; }
  .page { flex: 1; overflow-y: auto; padding: 1em; display: flex; flex-direction: column; gap: 0.8em; max-width: 46em; }
  .chans { margin-top: 0.4em; display: flex; flex-wrap: wrap; gap: 0.4em; }
  .chan { border: 1px solid var(--line); border-radius: 999px; padding: 0.05em 0.6em; }
</style>
