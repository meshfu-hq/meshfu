// Plain words for interface version 2 scopes (meshfu/plugin_host/scopes.py), as shown before a plugin is added.
import { t } from './i18n.svelte'

const WHAT: Record<string, string> = {
  'radios:read': 'see the radios and whether they are connected',
  'radios:configure': "add radios and change radios' settings",
  'radios:control': "use the radios' own tools (such as sending waypoints)",
  'nodes:read': 'read the list of nodes',
  'positions:read': "see where nodes are now",
  'positions:request': 'ask a node over the mesh where it is',
  'tracks:read': 'see where nodes have been (their trails)',
  'location:read': "read this server's position",
  'messages:read': 'read messages',
  'messages:send': 'send messages',
  'packets:read': 'read the packet log',
  'metrics:read': "read nodes' measurements (battery, temperature and the like)",
  'contacts:read': 'read your contacts (names, call signs, their radios and phone numbers)',
  'contacts:write': 'change your contacts',
  'incidents:read': 'read the incident list',
  'tak:read': 'see the TAK devices connected to this server: who they are, where they are, and what they say to everyone and put on the map',
  'tak:write': 'show things on the TAK devices\' maps, chat with them and keep files for them',
  'history:read': 'read kept conversation history',
  'alerts:read': 'read alerts',
  'patients:read': 'read patients and incident forms (names, injuries, places)',
  'patients:write': 'add patients to the incident list',
  'alerts:raise': 'raise alerts',
  'map:draw': 'draw its own shapes on the map',
  'maps:use': 'plan routes, print maps and export map areas',
  'places:read': 'look up place names stored on this server',
  'files:read': 'read files',
  'files:write': 'write files',
  'internet:fetch': 'reach the internet through this server',
  'network:connect': 'open network connections through this server',
  'network:listen': 'listen on a network port of this server, for apps to connect to',
  'signin:check': 'check MeshFu names and passwords (it learns only the name and role)',
  'web:public': 'show pages to visitors who are not signed in',
  'containers:manage': 'run containers on this machine (full control of the machine)',
  'devices:print': "print on this machine's printers",
  'stats:read': 'read statistics',
  'logs:read': 'read logs',
  'devices:serial': 'use serial devices on the server (programming cables)',
}

const SIZE: Record<string, string> = { exact: 'exactly', none: 'without positions' }

// one part of a rate in words: "lora:6/h" is "6 an hour over LoRa"
const PER: Record<string, string> = { s: '{n} a second', m: '{n} a minute', h: '{n} an hour', d: '{n} a day' }
const OVER: Record<string, string> = { lora: 'over LoRa', hf: 'over HF', ip: 'over the internet or local network', other: 'over other links' }
function rateText(part: string): string {
  const m = part.trim().match(/^(?:([a-z]+):)?(\d+)\/([smhd])$/)
  return m ? t(PER[m[3]], { n: m[2] }) + (m[1] ? ' ' + (OVER[m[1]] ? t(OVER[m[1]]) : t('over {link}', { link: m[1] })) : '') : part.trim()
}

/** A permission in words, in the chosen language. It is put together from parts (what, on which radio, how exact,
 *  how often), so each part is translated here: the page's translator, which works on whole texts, cannot. */
export function describe(scope: string): string {
  const m = scope.match(/^(loom:)?([a-z]+:[a-z]+)(?:@([^?]+))?(?:\?(.*))?$/)
  if (!m) return scope
  const [, loom, key, target, query] = m
  let s = WHAT[key] ? t(WHAT[key]) : key
  if (loom) s = t('{what} on Reticulum (Loom)', { what: s })
  if (target && target !== 'all') {
    if (key === 'files:read' || key === 'files:write') s = t(key === 'files:read' ? "read MeshFu's {name} folder" : "change MeshFu's {name} folder", { name: target })
    else if (key === 'internet:fetch') s = t('{what}: only {hosts}', { what: s, hosts: target.split(',').join(', ') })
    else if (key === 'network:connect') s = target === 'local' ? t('{what}: only to this machine and private networks', { what: s }) : target === 'any' ? t('{what}, anywhere, the internet included', { what: s }) : s + ': ' + target
    else if (key === 'positions:request') s = t('{what}: only node {node}', { what: s, node: target.split('/').pop() || '' })
    else s = t('{what} (only {target})', { what: s, target: target.replace(/\//g, ' › ') })
  }
  const p = new URLSearchParams(query || '')
  if (p.get('precision')) s = SIZE[p.get('precision')!] ? s + ', ' + t(SIZE[p.get('precision')!]) : t('{what}, to within about {size}', { what: s, size: p.get('precision')! })
  if (p.get('since')) s = t('{what}, going back {since}', { what: s, since: p.get('since')! })
  if (p.get('rate')) s = t('{what}, at most {rate}', { what: s, rate: p.get('rate')!.split(',').map(rateText).join(', ') })
  if (p.get('airtime')) s = t('{what}, using at most {share} of the radio channel', { what: s, share: p.get('airtime')! })
  return s
}

/** A permission with the plugin's reason for it, as one line: "read alerts (to show the weather radio alerts)". */
export function describeWhy(scope: string, why?: string, comma = false): string {
  return why ? t(comma ? '{what}, to {why}' : '{what} (to {why})', { what: describe(scope), why: t(why) }) : describe(scope)
}

// where a plugin comes from: a colour of its own (never the green of "On"), a short label and a line for its card
export const TRUST: Record<string, { label: string; color: string; icon: string; line: string }> = {
  official: { label: 'Official', color: 'var(--accent)', icon: '🛡️', line: 'Official: made by the MeshFu project' },
  approved: { label: 'Third party', color: '#b7791f', icon: '⚠️', line: 'Third party: made by others, checked by the MeshFu project' },
  unchecked: { label: 'Third party, unchecked', color: 'var(--bad)', icon: '⛔', line: 'Third party: made by others, not checked by the MeshFu project' },
}

export const WARN_STANDARD = 'A plugin runs code on this server. Grant only what it needs, keep it up to date, and disable it if it behaves unexpectedly.'
export const WARN_APPROVED = 'The MeshFu project has checked this version, but it is written and maintained by a third party, not by MeshFu.'
export const WARN_UNCHECKED = 'Nobody from the MeshFu project has checked this plugin. It could do anything its permissions allow, and anything a flaw in it lets through. Where MeshFu runs outside its container, it can also read and change MeshFu\'s own files. Add it only if you trust the people who wrote it, and keep it disabled when it is not needed.'
export const REMIND_UNCHECKED = 'This is a third-party plugin that MeshFu does not check for updates. Keeping it up to date is your responsibility: check its project page regularly.'
