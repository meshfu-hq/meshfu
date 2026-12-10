// Themes: the built-in ones (app.css), each device's own (prefs.themes) and those the server offers to everyone
// (server preference "themes"). A theme is ten colors and whether it is light or dark underneath.
// prefs.theme names the one in use: system, light, dark, night, contrast, dark:<palette>, my:<id> or srv:<id>.

export type Colors = Record<ColorKey, string>
export type ColorKey = 'bg' | 'panel' | 'ink' | 'soft' | 'line' | 'accent' | 'bad' | 'ok' | 'head' | 'head-ink'
export type ThemeDef = { id: string; name: string; base: 'light' | 'dark'; colors: Colors }

export const COLOR_KEYS: [ColorKey, string][] = [
  ['bg', 'Background'], ['panel', 'Cards and panels'], ['ink', 'Text'], ['soft', 'Quiet text'], ['line', 'Lines and borders'],
  ['accent', 'Accent (buttons, links)'], ['ok', 'Good (green)'], ['bad', 'Warning (red)'], ['head', 'Top bar'], ['head-ink', 'Top bar text'],
]

const LIGHT: Colors = { bg: '#f4f5f7', panel: '#ffffff', ink: '#1c2530', soft: '#5d6b7a', line: '#d9dee4', accent: '#1f6fd0', bad: '#c0392b', ok: '#2e7d32', head: '#1d2733', 'head-ink': '#eef2f6' }
const DARK: Colors = { bg: '#12171d', panel: '#1b222b', ink: '#e6ebf0', soft: '#9aa7b4', line: '#2c3743', accent: '#5aa2ff', bad: '#ef6b5c', ok: '#5cc267', head: '#0d1217', 'head-ink': '#eef2f6' }
const PAL: Record<string, [string, Partial<Colors>]> = {
  midnight: ['Midnight', { bg: '#0b1020', panel: '#121933', line: '#25305a', head: '#070b18' }],
  slate: ['Slate', { bg: '#0f172a', panel: '#1e293b', line: '#334155', head: '#0b1220' }],
  zinc: ['Zinc', { bg: '#18181b', panel: '#27272a', line: '#3f3f46', head: '#101012' }],
  graphite: ['Graphite', { bg: '#111111', panel: '#1c1c1c', line: '#333333', head: '#0a0a0a' }],
  deepsea: ['Deep sea', { bg: '#06202b', panel: '#0b2f3f', line: '#17475c', head: '#04161e' }],
  dusk: ['Dusk', { bg: '#1d1425', panel: '#2a1d36', line: '#44305a', head: '#140d1a' }],
  evergreen: ['Evergreen', { bg: '#0e1c16', panel: '#162a21', line: '#254436', head: '#09130f' }],
}

/** The built-in themes, as they look (the colors are those of app.css). */
export const BUILTIN: (ThemeDef & { key: string })[] = [
  { key: 'light', id: 'light', name: 'Light', base: 'light', colors: LIGHT },
  { key: 'dark', id: 'dark', name: 'Dark', base: 'dark', colors: DARK },
  ...Object.entries(PAL).map(([id, [name, c]]) => ({ key: 'dark:' + id, id: 'dark-' + id, name: 'Dark: ' + name, base: 'dark' as const, colors: { ...DARK, ...c } })),
  { key: 'night', id: 'night', name: 'Night (red on black)', base: 'dark', colors: { bg: '#000000', panel: '#0a0000', ink: '#d23a2a', soft: '#8a2a20', line: '#3a0f0a', accent: '#a8281c', bad: '#ff5a47', ok: '#c2442f', head: '#000000', 'head-ink': '#d23a2a' } },
  { key: 'contrast', id: 'contrast', name: 'High contrast', base: 'light', colors: { bg: '#ffffff', panel: '#ffffff', ink: '#000000', soft: '#1a1a1a', line: '#000000', accent: '#0033cc', bad: '#b00000', ok: '#005a00', head: '#000000', 'head-ink': '#ffffff' } },
]

/** The themes this server offers to everyone (set from the server's preferences as they arrive). */
export const offered = $state({ themes: [] as ThemeDef[], dflt: '' })

/** A theme as found in a file or the server: checked, every color present. Null when it isn't one. */
export function cleanTheme(t: any, fallbackId = ''): ThemeDef | null {
  if (!t || typeof t !== 'object' || !t.colors || typeof t.colors !== 'object') return null
  const colors: any = {}
  for (const [k] of COLOR_KEYS) {
    const v = String(t.colors[k] || '')
    if (!/^#[0-9a-fA-F]{6}$/.test(v)) return null
    colors[k] = v.toLowerCase()
  }
  const id = (String(t.id || fallbackId || t.name || '').toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40)) || 'theme'
  return { id, name: String(t.name || id).trim().slice(0, 40) || id, base: t.base === 'dark' ? 'dark' : 'light', colors }
}

/** How readable one color is on another (WCAG contrast ratio, 1 to 21). */
export function contrast(a: string, b: string): number {
  const lum = (h: string) => {
    const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
  }
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}

/** What is hard to read in a theme: [what, ratio]. */
export function problems(c: Colors): string[] {
  const out: string[] = []
  const check = (fg: ColorKey, bg: ColorKey, min: number, what: string) => { const r = contrast(c[fg], c[bg]); if (r < min) out.push(`${what}: ${r.toFixed(1)} to 1 (needs ${min})`) }
  check('ink', 'bg', 4.5, 'Text on the background')
  check('ink', 'panel', 4.5, 'Text on cards')
  check('soft', 'panel', 3, 'Quiet text on cards')
  check('head-ink', 'head', 4.5, 'Top bar text')
  check('accent', 'panel', 3, 'Accent on cards')
  return out
}

export function download(t: ThemeDef) {
  const blob = new Blob([JSON.stringify({ meshfu_theme: 1, ...t }, null, 1)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `meshfu-theme-${t.id}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
