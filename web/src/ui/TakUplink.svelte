<script lang="ts">
  // The uplink (services/tak_uplink.py): while MeshFu is connected to an outside TAK server, TAK devices here keep
  // connecting to this server; an administrator says what passes between the two, each way, by kind and by group.
  import { app, attempt } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'

  let groups = $state<{ id: string; name: string }[]>([])
  const load = async () => { const v = await api('/api/tak/groups').catch(() => null); if (v) groups = v.groups.map((g: any) => ({ id: g.id, name: g.name })) }
  $effect(() => { void app.tak?.uplink; load() })
  const up = $derived(app.tak?.uplink?.up || {}), down = $derived(app.tak?.uplink?.down || {})
  const UP: [string, string][] = [['positions', 'Positions of the devices here'], ['markers', 'Markers and drawings of the devices here'], ['chat', 'Chat for everyone'],
    ['alerts', 'Alerts'], ['plugins', 'What plugins show'], ['mesh', "MeshFu's mesh nodes and drawings"]]
  const DOWN: [string, string][] = [['positions', 'Positions'], ['markers', 'Markers and drawings'], ['chat', 'Chat for everyone'], ['alerts', 'Alerts']]
  const put = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', { uplink: body })); if (v) app.tak = v }
  const pickUp = (id: string, on: boolean) => put({ up: { groups: on ? [...(up.groups || []), id] : (up.groups || []).filter((g: string) => g !== id) } })
  const named = (id: string) => (id === 'everyone' ? t('Everyone') : groups.find((g) => g.id === id)?.name || id)
</script>

<div class="card">
  <h3>Uplink</h3>
  <p class="small soft">While MeshFu is connected to an outside TAK server, TAK devices here keep connecting to this server. These settings say what passes between the two servers. Private chat, files and the servers' own messages never pass.</p>
  <div class="cols">
    <div>
      <h4>Up, to the outside server</h4>
      {#each UP as [k, label] (k)}<label class="row check"><input type="checkbox" checked={!!up[k]} onchange={(e) => put({ up: { [k]: e.currentTarget.checked } })} /> <span>{label}</span></label>{/each}
      <p class="small">Only from the members of these groups:</p>
      {#each groups as g (g.id)}<label class="row check"><input type="checkbox" checked={(up.groups || []).includes(g.id)} onchange={(e) => pickUp(g.id, e.currentTarget.checked)} /> <span translate={g.id === 'everyone' ? undefined : 'no'}>{named(g.id)}</span></label>{/each}
    </div>
    <div>
      <h4>Down, from the outside server</h4>
      {#each DOWN as [k, label] (k)}<label class="row check"><input type="checkbox" checked={!!down[k]} onchange={(e) => put({ down: { [k]: e.currentTarget.checked } })} /> <span>{label}</span></label>{/each}
      <label class="small">Deliver to the members of the group
        <select value={down.group || ''} onchange={(e) => put({ down: { group: e.currentTarget.value || null } })} style="max-width:100%">
          <option value="">No group</option>{#each groups as g (g.id)}<option value={g.id}>{named(g.id)}</option>{/each}</select></label>
      <p class="small soft">What comes down is always shown on MeshFu's own map.</p>
    </div>
  </div>
  {#if app.tak?.uplink_says?.length}<ul class="small says">{#each app.tak.uplink_says as line, i (i)}<li>{line}</li>{/each}</ul>{/if}
</div>

<style>
  .cols { display: flex; flex-wrap: wrap; gap: 0.5em 2em; } .cols > div { flex: 1 1 15em; min-width: 0; }
  h4 { margin: 0.4em 0 0.2em; } .check { margin: 0.15em 0; color: var(--ink); } .check input { width: auto; }
  .says { margin: 0.6em 0 0; padding-left: 1.2em; }
</style>
