<script lang="ts">
  // What MeshFu shares with TAK, whichever way TAK is reached: devices connected to this server (TAK devices) or an
  // external TAK server (TAK Server). Shown in both panes; the settings are the same ones.
  import { app, attempt, radioColor } from '../lib/state.svelte'
  import { api } from '../lib/api'
  import { sorter } from '../lib/sorting.svelte'
  import SortPick from './SortPick.svelte'

  const admin = $derived(app.me.role === 'admin')
  const tak = $derived(app.tak)
  let callsign = $state<string | null>(null)
  const takPut = async (body: object) => { const v = await attempt(() => api('/api/tak', 'PUT', body)); if (v) app.tak = v }
  const radioSort = sorter<any>('tak-radios', {
    name: { label: 'Name', get: (r) => r.label },
    sent: { label: 'Sent to TAK', get: (r) => !!app.tak?.radios?.[r.id], kind: 'flag' },
  }, 'name')
</script>

{#if tak}
  <div class="card">
    <div class="row"><h3 class="grow" style="margin:0">Shared with TAK</h3>{#if app.radios.length > 1}<SortPick s={radioSort} />{/if}</div>
    <p class="small soft">These settings apply to TAK devices connected to this server and to an external TAK server. Nothing is sent until a radio is selected below.</p>
    {#if admin}
      <div class="row wrap"><span>Name shown in TAK</span><input value={callsign ?? tak.callsign} oninput={(e) => (callsign = e.currentTarget.value)} style="width:12em;min-width:0" aria-label="Name shown in TAK" maxlength="30" /><button onclick={() => takPut({ callsign })} disabled={callsign == null}>Set</button></div>
      <div class="row wrap" style="margin-top:0.5em"><span>Chat with TAK's “All Chat Rooms”:</span>
        <select value={tak.chat.mode} onchange={(e) => takPut({ chat: { mode: e.currentTarget.value } })} style="width:auto;max-width:100%" aria-label="Chat with TAK"><option value="off">Off</option><option value="out">Mesh channel to TAK</option><option value="both">Both directions</option></select>
        <select value={tak.chat.radio + '|' + tak.chat.channel} onchange={(e) => { const [radio, channel] = e.currentTarget.value.split('|'); takPut({ chat: { radio, channel: Number(channel) } }) }} style="width:auto;max-width:100%" aria-label="Mesh channel for TAK chat">
          <option value="|0">Choose a channel…</option>{#each app.radios as r}{#each r.channels as c}<option value={r.id + '|' + c.index}>{r.label}: {c.name || c.title}</option>{/each}{/each}</select>
      </div>
      {#if tak.chat.mode === 'both'}<div class="small soft">Messages from TAK users in that room are sent over the air as “»TAK Name: message text”, at most one message every 10 seconds.</div>{/if}
      <div style="margin-top:0.6em">Radios whose nodes are sent to TAK:
        {#each radioSort.sort(app.radios) as r (r.id)}<label class="row" style="margin:0.2em 0;color:var(--ink)"><input type="checkbox" checked={!!tak.radios[r.id]} onchange={(e) => takPut({ radios: { ...tak.radios, [r.id]: e.currentTarget.checked } })} style="width:auto" /><span class="chip" style="background:{radioColor(r.id)}">{r.label}</span></label>{/each}
      </div>
      <p class="small soft">How exactly the home base is shown, and whether drawings are sent, is under Settings, Position sharing.</p>
    {/if}
    <div class="small"><span>{tak.units.length === 1 ? '1 TAK user on the map' : `${tak.units.length} TAK users on the map`}</span>{#if tak.note.chat} · <span class="soft">{tak.note.chat}</span>{/if}</div>
  </div>
{/if}

<style>
  .wrap { flex-wrap: wrap; }
</style>
