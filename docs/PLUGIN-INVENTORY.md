# Built-in plugins: what each touches (inventory for the move to interface version 2)

> **Status, 2026-12-12.** Working notes of 2026-12-09, kept for the record; the move they plan is done. 19 built-in
> features moved to the meshfu-plugins repository; Map layers and Reticulum files and pages became core screens; the
> TAK cluster, Provisioner and Node groups stay built in. The order, the lists of what `ctx` and the page interface
> must cover, and the problems below describe the code as it was then. Interface version 1 (a plugin as one HTML
> file) is removed. The present is described in [PLUGIN-HOST.md](PLUGIN-HOST.md) and [PLUGINS.md](PLUGINS.md).

Working notes for 0.99, 2026-12-09. Each built-in plugin moves to meshfu-plugins and may then use only `ctx`
(server) and the page interface (page). This lists what each uses today, so the interface covers it.

## Order of the move (easiest first)

1. **Trivial:** telemetry, translate, wardrive, stress, tictactoe/checkers/chess (one module), coverage, handhelds
   (with the CHIRP redo), feed, resources: all moved (2026-12-09). takstress moves with the TAK group (it drives
   the TAK server plugin's account).
2. **Moderate:** board (public reads it), public (unauthenticated routes, board, server tiles), irc (password check,
   a listening port), automation (alerts, secrets, many events), weather (special tiles in Layers, a wx-fire route,
   `forget()` on options).
3. **Entangled:** plan (maps used by /api/config, takserver, provision, instance export, map popups; planner partly
   ungated), takserver (the core TAK relay uses it as `tak.account`), takadmin/otsadmin/ftsadmin/voice/video (one shared
   service, also used by provision, resources and the core installer, and private `tak._say`), provision, reticulum
   (really radio-generic core routes and NodeBox/CallBar parts gated by the radio's extras, not by a plugin id).
4. **layers is core** (MapView, planner, public, diagnostics and /api/config use it; never gated): it stays in
   MeshFu, its pane included (decided 2026-12-09).

## The TAK cluster: how it moves (decided 2026-12-09, open to change)

Screens and per-part switches stay as they are; the shared parts become services:
- **servers** (base): the container-managing service (today services/takadmin.py) and the TAK installer screen (today
  a core screen), so the installer leaves the core too. It runs the container tool only with a permission of its own
  (containers:manage, official plugins only, and only where the Full compose setup hands MeshFu the container socket).
- **takadmin, otsadmin, ftsadmin, voice, video**: thin plugins, one screen each, depending on servers.
- **takserver**: MeshFu as a user of a standard TAK Server; the core TAK gateway takes its account through a service.
- **takstress**: depends on takserver.
- **provision**: uses servers and plan when they are there (optional dependencies: a manifest's "uses").
Other ways it could go, if preferred: one TAK plugin with several screens (one switch for all), or the container
service kept in the core.

**Decided 2026-12-09: TAK is the exception.** The TAK cluster (TAK Server, TAK stress test, the five managers, the installer) stays in MeshFu's core (the installer was removed on 2026-12-12: MeshFu installs no TAK server), and so do Provisioner (it builds TAK enrollment into its kits) and Node groups. The notes below are kept for the record.

**Was paused for a decision (2026-12-09).** Done towards it: containers:manage and ctx.containers (official plugins
only), optional dependencies (uses, ctx.has). Questions:
1. The installer switches the matching management screen on after an install, and the first-start banner offers it.
   A plugin may not switch other plugins on (the plugins area is never granted). Either (a) one plugin holds the
   installer and the five management screens (needs plugins with several screens; each screen shown once a server of
   its kind exists), or (b) the installer asks the administrator to switch the screen on, or (c) the installer and the
   container service stay in the core and only the five screens become plugins.
2. The installer keeps each server's files in the core's tak folder, which running containers have mounted. They must
   not move; a plugin would get that folder through files:write@tak and the container tool's view of paths through
   containers:manage.
3. TAK Server (connect as a user) feeds the core TAK gateway its account, and the TAK stress test uses it: these two
   can move as soon as 1 is settled. Provisioner moves with them (uses servers and plan).

## What `ctx` must grow to cover

- **Read:** radios (status, extras, me, channels), nodes (all fields allowed by grant), metrics series (an aggregate
  query, not SQL), location, dark state, options, place names, layer list and server tiles, saved routes and exports
  (the plan plugin's service, offered to others), board posts (the board plugin's service), the channel library with
  keys (provision only, its own scope), password check for an account (irc only, its own scope).
- **Act on radios:** send (channel or peer, automatic, through the rate gate), call a driver method the driver lists
  (node tools, waypoints, settings, set_channel, files), a driver's own HTTP/WebSocket endpoint (Loom).
- **Events:** consume packet, message, node, tool, alert (and for the page: page, files, voice, voicemail, room,
  page_nodes, location); emit the plugin's own kinds; raise upkeep alerts. Listeners run on driver threads: ctx hands
  them to the plugin on its own loop.
- **Storage:** the plugin's own key/value store (replaces about 15 prefs keys), its own SQLite file (replaces the
  wardrive, bulletins, games and routes tables, with a one-time copy of existing rows), sealed secrets, audit in the
  acting person's name.
- **Files:** its own folder; files it offers for download.
- **Processes:** Docker or Podman for the server-managing plugins (a scope of its own, admin only, and only in the
  Full compose setup), `lp` for printing, its own worker processes.
- **Network:** outbound only to granted hosts (through MeshFu, which also refuses everything while dark); inbound
  listeners (irc) and unauthenticated public routes (public, provision links) as scopes of their own.
- **Lifecycle:** start and stop hooks (started only when on and not dark; also started when going light again).
- **Services between plugins:** a plugin may offer named services (plan: routes and exports; board: posts; takserver:
  its account for the TAK relay and takstress; takadmin: servers to provision and resources), each a scope.

## What the page interface must grow to cover

Chat decorations and composer controls (translate), node popup and map right-click items (plan, coverage, weather),
heat-map modes (wardrive, coverage), live map layers (wind), layer-panel groups, top-bar chips, a spot or pin on the
map, opening another plugin's pane with a target (plan's route to), shared refresh signals, ringing bars (calls).

## Problems found while taking stock (to fix in the move)

- `/api/weather/radar/...` has no dark check; Handhelds' driver check and update fetch from the internet while dark;
  the manage routes of the TAK, voice and video managers never check dark (video announce included).
- board, feed and irc are not started if the server starts dark, and are not started when it goes light again: the
  board does not answer the mesh until a restart.
- Several plugins stay subscribed to events while disabled (stress does not check its switch at all).
- Lifespan starts and stops board, feed, irc, games, resources and automation without a check: with them gone, start
  would fail. The host's start and stop hooks replace this.
- Tests to rewrite: test_plugins.py `test_every_built_in_plugin_has_a_screen` and
  `test_built_in_plugins_and_their_server_parts`.
