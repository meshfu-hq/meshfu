// Languages. The page is written in US English; that text is also the key. A language file gives, for an English
// sentence, the sentence in that language; a sentence it does not have stays English. Files ship in meshfu/lang/
// and can be added on a server in <data folder>/lang/, so a language needs no rebuild.
// The sentences are swapped where they are shown (translate-dom.ts), so screens are written once, in English.
// The list of every sentence, for a translator, is made by tools/lang/strings.py. The English (UK, Canada, Australia)
// files hold only the sentences spelled differently and are made from that list by tools/lang/english_variants.py.
// Until a language is picked under Look, the browser's own languages choose one.
import { api } from './api'
import { prefs } from './prefs.svelte'
import { translator } from './translate-dom'

let onPage: ReturnType<typeof translator> | null = null

export const lang = $state({ list: [{ code: 'en-US', name: 'English (US)' }] as { code: string; name: string }[], words: {} as Record<string, string>, n: 0 })

// English as written outside the US and its territories follows British spelling where no file of its own is offered
const US_ENGLISH = ['US', 'PR', 'VI', 'GU', 'AS', 'MP', 'UM']

/** The offered language that best fits the browser's own list (en-GB, then en, ...); US English if none does. */
export function browserLanguage(offered: string[], wanted: readonly string[] = navigator.languages?.length ? navigator.languages : [navigator.language || 'en-US']): string {
  const has = (c: string) => offered.find((o) => o.toLowerCase() === c.toLowerCase())
  for (const w of wanted) {
    const [base, region] = String(w).split(/[-_]/)
    const hit = has(String(w).replace('_', '-')) || (region ? '' : has(base))
    if (hit) return hit
    if (base?.toLowerCase() === 'en') return !region || US_ENGLISH.includes(region.toUpperCase()) ? 'en-US' : has('en-GB') || 'en-US'
    const same = offered.find((o) => o.toLowerCase().split('-')[0] === base?.toLowerCase())   // fr-CA reads fr
    if (same) return same
  }
  return 'en-US'
}

/** The sentence in the chosen language. {name} places are filled from `fill`. */
export function t(text: string, fill?: Record<string, string | number>): string {
  void lang.n
  let out = lang.words[text] || text                // (a sentence with {name} places is looked up as written, then filled)
  if (fill) for (const k in fill) out = out.split('{' + k + '}').join(String(fill[k]))
  return out
}

export async function loadLanguages() {
  try { lang.list = await api('/api/lang') } catch { /* English only */ }
  await useLanguage(prefs.langChosen ? prefs.lang : browserLanguage(lang.list.map((l) => l.code)), prefs.langChosen)
}

/** Show the page in that language; `chosen` is false when the browser's languages picked it rather than the person. */
export async function useLanguage(code: string, chosen = true) {
  let words: Record<string, string> = {}
  if (code !== 'en-US') { try { words = await api('/api/lang/' + encodeURIComponent(code)) } catch { code = 'en-US' } }
  prefs.lang = code
  prefs.langChosen = chosen
  lang.words = words
  document.documentElement.lang = code
  if (onPage) onPage.use(words); else if (Object.keys(words).length) onPage = translator(document, words)
  lang.n++
}
