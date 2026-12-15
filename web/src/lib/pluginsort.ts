// The Plugin manager's order: by any column, either way, the same in the card view and the list view. Kept as
// "column:asc" or "column:desc"; the column is name, state (enabled or disabled), origin, author, version, permissions
// or bundle (a named set the plugin belongs to, such as SifuTAK).
import { locale } from './prefs.svelte'

export const SORTS: [string, string][] = [
  ['name:asc', 'Name, A to Z'], ['name:desc', 'Name, Z to A'],
  ['state:asc', 'Enabled first'], ['state:desc', 'Disabled first'],
  ['origin:asc', 'Official first'], ['origin:desc', 'Third party first'],
  ['author:asc', 'Author, A to Z'], ['author:desc', 'Author, Z to A'],
  ['version:desc', 'Version, newest first'], ['version:asc', 'Version, oldest first'],
  ['permissions:asc', 'Permissions, fewest first'], ['permissions:desc', 'Permissions, most first'],
  ['bundle:asc', 'In a bundle first'], ['bundle:desc', 'In a bundle last'],
]
const OLD: Record<string, string> = { name: 'name:asc', on: 'state:asc', official: 'origin:asc', third: 'origin:desc' }    // before list view
export const readSort = (s: string | null) => (s && SORTS.some(([v]) => v === s) ? s : OLD[s || ''] || 'name:asc')

const RANK: Record<string, number> = { official: 0, approved: 1, unchecked: 2 }
export const trustRank = (p: any) => RANK[p.trust] ?? 3
const parts = (v: string) => String(v || '').split(/[.+-]/).map((x) => parseInt(x, 10) || 0)
function versions(a: string, b: string) {
  const x = parts(a), y = parts(b)
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) - (y[i] || 0)
  return 0
}

const may = (p: any): string[] => p.needs || p.requires || []
/** A comparison for Array.sort; `origin` ranks a plugin's origin (official first). Ties go by name. */
export function pluginOrder(sort: string, origin: (p: any) => number = trustRank) {
  const [key, dir] = readSort(sort).split(':'), sign = dir === 'desc' ? -1 : 1
  const name = (a: any, b: any) => String(a.name).localeCompare(String(b.name), locale())
  const by: Record<string, (a: any, b: any) => number> = {
    name,
    state: (a, b) => (a.enabled ? 0 : a.notInstalled ? 2 : 1) - (b.enabled ? 0 : b.notInstalled ? 2 : 1),
    origin: (a, b) => origin(a) - origin(b),
    author: (a, b) => String(a.author || '').localeCompare(String(b.author || ''), locale()),
    version: (a, b) => versions(a.version, b.version),
    // what a plugin or a built-in feature may do: fewest first, the same number by their words
    permissions: (a, b) => (may(a).length - may(b).length) || may(a).join(' ').localeCompare(may(b).join(' '), locale()),
    // a bundle's members together, before the plugins that are in none
    bundle: (a, b) => (+!a.bundle_name - +!b.bundle_name) || String(a.bundle_name || '').localeCompare(String(b.bundle_name || ''), locale()),
  }
  const f = by[key] || name
  return (a: any, b: any) => sign * f(a, b) || name(a, b)
}

/** A column heading clicked: that column, or the same one the other way round. */
export function nextSort(sort: string, key: string) {
  const [k, d] = readSort(sort).split(':')
  return k === key ? key + ':' + (d === 'asc' ? 'desc' : 'asc') : key + ':' + (key === 'version' ? 'desc' : 'asc')
}
export const sortDir = (sort: string, key: string) => { const [k, d] = readSort(sort).split(':'); return k === key ? (d === 'asc' ? 'ascending' : 'descending') : undefined }
