<script lang="ts">
  // Which devices of the machine MeshFu's container may use, changed through the device helper on the machine
  // (services/hostdevices.py, tools/host/meshfu-devices.py). Off until an administrator enables it here.
  import { onMount } from 'svelte'
  import { attempt, say } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { t } from '../lib/i18n.svelte'

  let v = $state<any>(null), want = $state<string[]>([]), busy = $state(false)
  const take = (x: any) => { v = x; want = x.asked || x.current?.length ? [...(x.asked || x.current)] : x.kinds.filter((k: any) => k.always).map((k: any) => k.id) }
  const load = async () => { const x = await api('/api/host-devices').catch(() => null); if (x) take(x) }
  onMount(() => { load(); const id = setInterval(() => { if (v?.pending) load() }, 5000); return () => clearInterval(id) })
  async function setOn(on: boolean) { const x = await attempt(() => api('/api/host-devices', 'PUT', { enabled: on })); if (x) take(x) }
  async function apply() {
    if (!confirm(t('MeshFu restarts with the devices chosen, which takes a minute. Go ahead?'))) return
    busy = true
    const x = await attempt(() => api('/api/host-devices', 'PUT', { devices: want }))
    busy = false
    if (x) { take(x); say('Asked. MeshFu restarts in a moment.') }
  }
  const changed = $derived(!!v && [...want].sort().join() !== [...(v.current || [])].sort().join())
  const compose = $derived(v ? want.flatMap((k: string) => v.rules[k] || []).map((r: string) => `      - "${r}"`).join('\n') : '')
</script>

{#if v}
  <div class="card">
    <h3 style="margin:0 0 0.4em">Devices MeshFu may use</h3>
    <p class="small soft">MeshFu runs in a container, which sees only the devices it was given when it was made. The device helper, a small service on this machine, can give it more. It does nothing until it is enabled here.</p>
    <label class="row check"><input type="checkbox" checked={v.enabled} onchange={(e) => setOn(e.currentTarget.checked)} /> <span>Let MeshFu change which devices its container may use</span></label>
    {#if v.setup === 'full'}<p class="small note">This is the Full setup: MeshFu's container already has every device.</p>
    {:else}
      {#each v.kinds as k (k.id)}
        <label class="row check" class:off={!v.enabled}>
          <input type="checkbox" checked={want.includes(k.id) || k.always} disabled={k.always || !v.enabled || busy} onchange={(e) => (want = e.currentTarget.checked ? [...want, k.id] : want.filter((x) => x !== k.id))} />
          <span class="grow"><strong>{k.name}</strong>{#if v.current.includes(k.id)}<span class="chip">Allowed now</span>{/if}<span class="small soft block">{k.about}</span></span>
        </label>
      {/each}
      {#if v.enabled && v.helper}<p class="row wrap end"><button class="primary" onclick={apply} disabled={busy || v.pending || !changed}>{v.pending ? 'Waiting for the device helper…' : 'Allow these devices'}</button></p>{/if}
      {#if v.last}<p class="small" class:bad={v.last.ok === false}>{v.last.message}</p>{/if}
      {#if !v.helper}
        <p class="small note">The device helper is not installed on this machine. Run MeshFu's install.sh again (it keeps your settings) to install it, or add these lines under device_cgroup_rules in compose.yaml and start MeshFu again:</p>
        <pre class="small" translate="no">{compose}</pre>
      {/if}
    {/if}
  </div>
{/if}

<style>
  .check { color: var(--ink); align-items: flex-start; margin: 0.35em 0; } .check input { width: auto; margin-top: 0.25em; } .off { opacity: 0.6; }
  .block { display: block; } .grow { flex: 1; min-width: 0; } .end { justify-content: flex-end; }
  .chip { margin-left: 0.4em; font-size: 0.75em; padding: 0.05em 0.45em; border-radius: 8px; background: color-mix(in srgb, var(--ok) 25%, transparent); }
  .note { border-left: 3px solid var(--accent); padding: 0.3em 0.6em; } .bad { color: var(--bad); }
  pre { overflow-x: auto; max-width: 100%; background: var(--bg); padding: 0.4em; border-radius: 6px; }
</style>
