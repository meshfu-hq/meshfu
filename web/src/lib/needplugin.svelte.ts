// "You need the Map files plugin to read GeoTIFF pictures. [Install it]": when the server answers that something needs
// a plugin (409, code plugin_needed), a dialog offers to get it in one press (administrators) and the request is tried
// again once it is installed and on. Anyone else is told to ask an administrator.
export type Need = { plugin: string; name: string; why: string; installed: boolean; available: boolean; about: string; kind: string[]; requires: string[];
  optional: string[]; trust: string; source: string; bytes?: number; mode: string;
  // a part we may not ship (Get it): what it is, its license and where it comes from
  component?: { id: string; version: string; license: string; license_url: string; site: string; file_type: string; downloadable: boolean; plugin_name: string } }

export const need = $state<{ ask: null | (Need & { busy: boolean; error: string; resolve: (ok: boolean) => void }) }>({ ask: null })

let pending: Promise<boolean> | null = null

/** Shows the dialog (one at a time) and resolves true once the plugin is installed and on. */
export function askForPlugin(n: Need): Promise<boolean> {
  if (pending) return pending
  pending = new Promise<boolean>((resolve) => { need.ask = { ...n, busy: false, error: '', resolve: (ok) => { need.ask = null; pending = null; resolve(ok) } } })
  return pending
}

/** The plugin_needed answer in a failed response, if that is what it is. */
export async function neededIn(r: Response): Promise<Need | null> {
  if (r.status !== 409) return null
  try {
    const d = await r.clone().json()
    if (d && d.code === 'component_needed')
      return { plugin: d.plugin, name: d.name, why: d.why, installed: false, available: true, about: '', kind: [], requires: [], optional: [], trust: '', source: '', mode: '',
        component: { id: d.id, version: d.version, license: d.license, license_url: d.license_url, site: d.site, file_type: d.file_type, downloadable: !!d.downloadable, plugin_name: d.plugin_name } }
    return d && d.code === 'plugin_needed'
      ? { plugin: d.plugin, name: d.name, why: d.why, installed: !!d.installed, available: !!d.available, about: d.about || '', kind: d.kind || [], requires: d.requires || [],
          optional: d.optional || [], trust: d.trust || '', source: d.source || '', bytes: d.bytes, mode: d.mode || 'standard' }
      : null
  } catch { return null }
}
