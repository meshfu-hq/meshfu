// The parts of the page that are fetched when first shown, each in a file of its own, so the page starts with what the
// first screen needs and not with every pane there is. After the start the rest is fetched in the background (warm),
// so a pane opens at once later, also when the server is out of reach by then: the worker (sw.js) keeps each file as
// it is fetched.
type Loader = () => Promise<{ default: any }>

/** The components fetched so far, by their loader: one that is here is shown at once, with no empty moment. */
export const fetched = new Map<Loader, any>()
const asked = new Map<Loader, Promise<any>>()

/** Fetch one part (once; asked again, the same answer). A fetch that failed is tried anew the next time. */
export function fetchPart(load: Loader): Promise<any> {
  let p = asked.get(load)
  if (!p) {
    p = load().then((m) => { fetched.set(load, m.default); return m.default })
    p.catch(() => asked.delete(load))
    asked.set(load, p)
  }
  return p
}

export const parts = {
  MapView: () => import('../ui/MapView.svelte'),
  Incident: () => import('../ui/Incident.svelte'),
  Links: () => import('../ui/Links.svelte'),
  Contacts: () => import('../ui/Contacts.svelte'),
  Monitor: () => import('../ui/Monitor.svelte'),
  Radios: () => import('../ui/Radios.svelte'),
  RadioDetail: () => import('../ui/RadioDetail.svelte'),
  Settings: () => import('../ui/Settings.svelte'),
  Plugins: () => import('../ui/Plugins.svelte'),
  Reticulum: () => import('../ui/Reticulum.svelte'),
  Layers: () => import('../ui/Layers.svelte'),
  Waypoints: () => import('../ui/Waypoints.svelte'),
  NodeManager: () => import('../ui/NodeManager.svelte'),
  SensorManager: () => import('../ui/SensorManager.svelte'),
  TakServer: () => import('../ui/TakServer.svelte'),
  TakAdmin: () => import('../ui/TakAdmin.svelte'),
  Provision: () => import('../ui/Provision.svelte'),
  NodeGroups: () => import('../ui/NodeGroups.svelte'),
  TakStress: () => import('../ui/TakStress.svelte'),
  TakDevices: () => import('../ui/TakDevices.svelte'),
  PluginPane: () => import('../ui/PluginPane.svelte'),
  PluginPane2: () => import('../ui/PluginPane2.svelte'),
  Admin: () => import('../ui/Admin.svelte'),
  Help: () => import('../ui/Help.svelte'),
  MyMesh: () => import('../ui/MyMesh.svelte'),
  NodeBox: () => import('../ui/NodeBox.svelte'),
  LocationBox: () => import('../ui/LocationBox.svelte'),
  BugReport: () => import('../ui/BugReport.svelte'),
  FeatureIdea: () => import('../ui/FeatureIdea.svelte'),
  FirstStart: () => import('../ui/FirstStart.svelte'),
  SimpleView: () => import('../ui/SimpleView.svelte'),
  KidsView: () => import('../ui/KidsView.svelte'),
} satisfies Record<string, Loader>

/** Fetch the given parts one after another, quietly, when the browser has nothing better to do. */
export function warm(which: Loader[]) {
  let i = 0
  const idle: (f: () => void) => void = (window as any).requestIdleCallback ? (f) => (window as any).requestIdleCallback(f, { timeout: 4000 }) : (f) => setTimeout(f, 300)
  const next = () => { if (i < which.length) fetchPart(which[i++]).catch(() => {}).finally(() => idle(next)) }
  idle(next)
}
