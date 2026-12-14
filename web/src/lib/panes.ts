// What can be customized per panel, from its right-click menu (or the "⋯" button). Kept per device.
// Every panel gets the appearance choices; a panel adds its own function choices here.
import { t } from './i18n.svelte'
import { dist } from './prefs.svelte'

export type PaneOption = { key: string; label: string; type: 'bool' | 'select'; choices?: [string, string][]; default: boolean | string; group: 'Appearance' | 'Behavior' }

export const COMMON: PaneOption[] = [
  { key: 'size', label: 'Text size', type: 'select', choices: [['0.85', 'Small'], ['1', 'Normal'], ['1.15', 'Large'], ['1.3', 'Extra large']], default: '1', group: 'Appearance' },
  { key: 'dense', label: 'Compact spacing', type: 'bool', default: false, group: 'Appearance' },
  { key: 'tint', label: 'Background', type: 'select', choices: [['', 'Default'], ['panel', 'Lighter'], ['accent', 'Accent tint']], default: '', group: 'Appearance' },
]
export const PANES: Record<string, PaneOption[]> = {
  map: [
    // stored in km; shown in the chosen units (read when the menu is drawn, so a change of units shows at once)
    { key: 'span', label: 'Default view', type: 'select', get choices(): [string, string][] { return [...['10', '25', '50', '100', '250', '500'].map((km): [string, string] => [km, t('{0} across', { 0: dist(Number(km) * 1000) })]), ['fit', t('Fit every node')]] }, default: '50', group: 'Behavior' },
    { key: 'list', label: 'Show the node list', type: 'bool', default: true, group: 'Behavior' },
    { key: 'only', label: 'List only nodes with a position', type: 'bool', default: false, group: 'Behavior' },
  ],
  inbox: [
    { key: 'empty', label: 'Show channels with no messages', type: 'bool', default: true, group: 'Behavior' },
    { key: 'preview', label: 'Show the last message under each conversation', type: 'bool', default: true, group: 'Behavior' },
  ],
}
