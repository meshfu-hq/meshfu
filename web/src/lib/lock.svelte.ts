// The lock on contacts and message history (meshfu/core/lock.py): whether it is on and locked, kept current by the
// server's "lock" events. When it opens or closes, the open conversation and the contacts are read again.
import { api } from './api'
import { app, taps, openConv } from './state.svelte'

export const lock = $state({ on: false, locked: false, idle_min: 60, waiting: 0, busy: '', since: null as number | null,
  algorithms: null as Record<string, string> | null, min_passphrase: 10, recovery_made: null as number | null, unlocked_at: null as number | null, read: false })

export async function loadLock() {
  try { Object.assign(lock, await api('/api/lock'), { read: true }) } catch { /* not signed in yet */ }
}

/** Read it once, the first time a part of the page needs it. */
export function needLock() { if (!lock.read) loadLock() }

taps.add((e) => {
  if (e.kind !== 'lock') return
  const was = lock.locked
  loadLock().then(() => {
    if (was === lock.locked) return
    api('/api/people').then((p) => (app.people = p)).catch(() => {})
    if (app.conv) openConv(app.conv)
  })
})

export const IDLE_CHOICES: [number, string][] = [[15, '15 minutes'], [30, '30 minutes'], [60, '1 hour'], [240, '4 hours'], [720, '12 hours'], [0, 'Only by hand']]
