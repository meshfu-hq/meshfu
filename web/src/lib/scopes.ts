// Plain words for interface version 2 scopes (meshfu/plugin_host/scopes.py), as shown before a plugin is added.

const WHAT: Record<string, string> = {
  'radios:read': 'see the radios and whether they are connected',
  'radios:configure': "change radios' settings",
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
  'history:read': 'read kept conversation history',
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

export function describe(scope: string): string {
  const m = scope.match(/^(loom:)?([a-z]+:[a-z]+)(?:@([^?]+))?(?:\?(.*))?$/)
  if (!m) return scope
  const [, loom, key, target, query] = m
  let s = WHAT[key] || key
  if (loom) s += ' on Reticulum (Loom)'
  if (target && target !== 'all') {
    if (key === 'files:read' || key === 'files:write') s = (key === 'files:read' ? 'read' : 'change') + " MeshFu's " + target + ' folder'
    else if (key === 'internet:fetch') s += ': only ' + target.split(',').join(', ')
    else if (key === 'network:connect') s += target === 'local' ? ': only to this machine and private networks' : target === 'any' ? ', anywhere, the internet included' : ': ' + target
    else if (key === 'positions:request') s += ': only node ' + target.split('/').pop()
    else s += ' (only ' + target.replace(/\//g, ' › ') + ')'
  }
  const p = new URLSearchParams(query || '')
  if (p.get('precision')) s += ', ' + (SIZE[p.get('precision')!] || 'to within about ' + p.get('precision'))
  if (p.get('since')) s += ', going back ' + p.get('since')
  if (p.get('rate')) s += ', at most ' + p.get('rate')!.replace(/,/g, ', ').replace(/\/h/g, ' an hour').replace(/\/d/g, ' a day').replace(/\/m/g, ' a minute').replace(/\/s/g, ' a second')
  if (p.get('airtime')) s += ', using at most ' + p.get('airtime') + ' of the radio channel'
  return s
}

// where a plugin comes from: a colour of its own (never the green of "On"), a short label and a line for its card
export const TRUST: Record<string, { label: string; color: string; icon: string; line: string }> = {
  official: { label: 'Official', color: '#2f6db5', icon: '🛡️', line: 'Official: made by the MeshFu project' },
  approved: { label: 'Third party', color: '#b7791f', icon: '⚠️', line: 'Third party: made by others, checked by the MeshFu project' },
  unchecked: { label: 'Third party, unchecked', color: 'var(--bad)', icon: '⛔', line: 'Third party: made by others, not checked by the MeshFu project' },
}

export const WARN_STANDARD = 'A plugin runs code on this server. Grant only what it needs, keep it up to date, and switch it off if it behaves unexpectedly.'
export const WARN_APPROVED = 'The MeshFu project has checked this version, but it is written and maintained by a third party, not by MeshFu.'
export const WARN_UNCHECKED = 'Nobody from the MeshFu project has checked this plugin. It could do anything its permissions allow, and anything a flaw in it lets through. Add it only if you trust the people who wrote it, and keep it switched off when it is not needed.'
export const REMIND_UNCHECKED = 'This is a third-party plugin that MeshFu does not check for updates. Keeping it up to date is your responsibility: check its project page regularly.'
