// The variables that can be written in a message filled in before it is sent ({node}, {hops}, {municipality}...).
// The list is the server's, and the only one (meshfu/services/variables.py, GET /api/variables); it is loaded once
// and shown as one table (ui/VariableTable.svelte) under Help, Variables in messages, All variables.
import { api } from './api'

export type Variable = { name: string; group: string; group_title: string; about: string; example: string; also: string[] }

export const variables = $state<{ list: Variable[]; state: '' | 'loading' | 'ready' | 'failed' }>({ list: [], state: '' })

export async function loadVariables() {
  if (variables.state === 'ready' || variables.state === 'loading') return
  variables.state = 'loading'
  try { variables.list = await api('/api/variables'); variables.state = 'ready' } catch { variables.state = 'failed' }
}

/** The Help page that holds the whole list: opened from wherever a message with variables is written. */
export const VARIABLES_TOPIC = 'var-all'
