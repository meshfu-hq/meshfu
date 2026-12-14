// Message history (meshfu/services/history.py): how much of each conversation is kept, and a message's way here.
// Shared by the chat (the level of the open conversation), Settings > History (every level, the window, export) and
// the map (the line of one message's travel).
import { api } from './api'
import { attempt, say } from './state.svelte'
import { t } from './i18n.svelte'

export type Level = 'none' | 'dates' | 'full'
export const LEVELS: [Level, string][] = [['none', 'No history'], ['dates', 'Contact dates only'], ['full', 'Full history']]
export const levelName = (l: string | null | undefined) => LEVELS.find(([k]) => k === l)?.[1] || ''

/** One sentence on what a level keeps, with the window in hours. */
export function levelMeans(level: string, hours: number): string {
  if (level === 'full') return t('Full history: every message is saved.')
  if (level === 'dates') return t('Contact dates only: each message is removed {0} hours after it arrives; the dates you were in touch, and the network used, are kept.', { 0: hours })
  return t('No history: each message is removed {0} hours after it arrives.', { 0: hours })
}

/** Change a level: {scope, radio, person|peer|channel|key, level}. A lower level first says what it removes, and goes
 * ahead only when that is accepted. Returns true when the level was changed. */
export async function setLevel(body: Record<string, unknown>, whose: string): Promise<boolean> {
  const pre = await attempt(() => api('/api/history/preview', 'POST', body))
  if (!pre) return false
  if (pre.lowered && (pre.messages || pre.days)) {
    const parts: string[] = []
    if (pre.messages) parts.push(t('This removes {0} kept messages of {1} now.', { 0: pre.messages, 1: whose }))
    if (pre.dated) parts.push(t('The days you were in touch stay as contact dates.'))
    if (pre.days) parts.push(t('{0} days of contact dates are removed too.', { 0: pre.days }))
    parts.push(t('This cannot be undone.'))
    if (!confirm(parts.join(' '))) return false
  }
  const out = await attempt(() => api('/api/history/level', 'PUT', body))
  if (out) say(t('History level changed.'))
  return !!out
}

// a message's way here, drawn on the map from Packet travel (ui/Travel.svelte): the sender, the hops known, the radio that heard it
export type TravelPoint = { lat: number; lon: number; label: string; kind: string }
export const travelMap = $state({ points: [] as TravelPoint[], title: '', fit: false, n: 0 })
export function showTravel(points: TravelPoint[], title: string) { travelMap.points = points; travelMap.title = title; travelMap.fit = true; travelMap.n++ }
export function clearTravel() { travelMap.points = []; travelMap.title = ''; travelMap.fit = false; travelMap.n++ }
