// What can be customized per panel, from its right-click menu (or the "⋯" button). Kept per device.
// Every panel gets the appearance choices; a panel adds its own function choices here.
export type PaneOption = { key: string; label: string; type: 'bool' | 'select'; choices?: [string, string][]; default: boolean | string; group: 'Appearance' | 'Behavior' }

export const COMMON: PaneOption[] = [
  { key: 'size', label: 'Text size', type: 'select', choices: [['0.85', 'Small'], ['1', 'Normal'], ['1.15', 'Large'], ['1.3', 'Extra large']], default: '1', group: 'Appearance' },
  { key: 'dense', label: 'Compact spacing', type: 'bool', default: false, group: 'Appearance' },
  { key: 'tint', label: 'Background', type: 'select', choices: [['', 'Default'], ['panel', 'Lighter'], ['accent', 'Accent tint']], default: '', group: 'Appearance' },
]
export const PANES: Record<string, PaneOption[]> = {
  map: [
    { key: 'span', label: 'Default view', type: 'select', choices: [['10', '10 km across'], ['25', '25 km across'], ['50', '50 km across'], ['100', '100 km across'], ['250', '250 km across'], ['500', '500 km across'], ['fit', 'Fit every node']], default: '50', group: 'Behavior' },
    { key: 'list', label: 'Show the node list', type: 'bool', default: true, group: 'Behavior' },
    { key: 'only', label: 'List only nodes with a position', type: 'bool', default: false, group: 'Behavior' },
  ],
  inbox: [
    { key: 'empty', label: 'Show channels with no messages', type: 'bool', default: true, group: 'Behavior' },
    { key: 'preview', label: 'Show the last message under each conversation', type: 'bool', default: true, group: 'Behavior' },
  ],
}
