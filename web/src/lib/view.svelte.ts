// Which view this account uses: the full view, the simple view (four big buttons) or the kids' screen (three buttons,
// a PIN to leave it). The server keeps it per account (services/views.py), so it follows the person to any device;
// /api/me brings it at sign-in.
import { api } from './api'
import { app, attempt, say } from './state.svelte'
import { t } from './i18n.svelte'

export type Mode = 'full' | 'simple' | 'kids'
export type View = { mode: Mode; start: Mode; may_leave: boolean; pin: boolean; chosen_by_admin: boolean }

const FULL: View = { mode: 'full', start: 'full', may_leave: true, pin: false, chosen_by_admin: false }

/** The view the page shows now, from the signed-in account. */
export const viewOf = (): View => (app.me?.view as View) || FULL

/** Move to another view. Leaving the kids' screen needs its PIN; entering it the first time sets one (newPin).
 *  Returns an error sentence, or '' when done. */
export async function chooseView(mode: Mode, pin = '', newPin = ''): Promise<string> {
  try {
    const v = await api('/api/view', 'POST', { mode, ...(pin ? { pin } : {}), ...(newPin ? { new_pin: newPin } : {}) })
    if (app.me) app.me = { ...app.me, view: v }
    return ''
  } catch (e: any) {
    return e?.message || t('Something went wrong.')
  }
}

/** The account's view again from the server (an administrator may have changed it). */
export async function reloadView() {
  const v = await attempt(() => api('/api/view'))
  if (v && app.me) app.me = { ...app.me, view: v }
}

export function plainError(e: string) { if (e) say(e) }

window.addEventListener('meshfu-views', () => { if (app.me) reloadView() })
