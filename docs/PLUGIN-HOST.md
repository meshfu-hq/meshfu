# The plugin host, interface version 2

Status: in use since 0.99. Decided 2026-12-09: **full isolation before 0.99** (every plugin, official included, uses only the checked interface, so any can run in its own process) and **a stable page interface** (plugins bring their own panes and their additions to the main views). The permissions and API rules are in [API-PLAN.md](API-PLAN.md), the release
shape (Lite and Super) in [RELEASE-PLAN.md](RELEASE-PLAN.md). This page says how the server and the page load and
run plugins.

## What a plugin is, on disk

A plugin is a folder with a manifest, `meshfu-plugin.json`, and up to three parts:

```
weather/
  meshfu-plugin.json      the manifest (below)
  server/                 a Python package: the server part (optional)
  page/                   the page part: one ES module, page/index.js, with its own assets (optional)
  driver/                 a radio driver (optional; radio plugins)
  wheels/                 Python dependencies for this machine type (optional)
```

Shipped as one file, `<id>-<version>-<any|x86_64|arm64>.mfp`: a zip of the folder, with `SIGNATURES` beside the
manifest (the SHA-256 of every file, signed). Installed to `<data>/plugins/<id>/<version>/`; dependencies unpacked
into `<data>/plugins/<id>/<version>/site/`. Plugins bundled with an image (Lite's and the Super pack) live in
`/app/plugins/<id>/<version>/` the same way; one in the data folder with a higher version wins.

## The manifest

```json
{
  "manifest": 2,
  "id": "weather",
  "name": "Weather",
  "version": "1.0.0",
  "api": 2,
  "meshfu": ">=0.99",
  "machine": "any",
  "author": "The MeshFu project",
  "license": "GPL-3.0-only",
  "project": "https://github.com/meshfu-hq/meshfu-plugins/tree/main/weather",
  "about": "Forecasts and warnings for this server's area",
  "icon": "⛅",
  "kind": ["server", "page"],
  "routes": ["/api/weather"],
  "requires": ["location:read", "internet:fetch@api.weather.gov,api.open-meteo.com"],
  "optional": [{"scope": "map:draw", "why": "show warning areas on the map"}],
  "options": [{"key": "units", "label": "Units", "type": "select", "choices": [["us", "US"], ["si", "Metric"]], "default": "us"}],
  "on": false,
  "protocols": {},
  "lite": false
}
```

- `routes`: the API prefixes the plugin owns. They keep today's paths (`/api/weather`), so nothing that calls them
  breaks; new plugins use `/api/p/<id>/...`.
- `protocols`: for radio plugins, the radio kinds they provide, `{"meshtastic": "Meshtastic"}`.
- `lite`: true for the plugins MeshFu Lite ships with.
- `bundle`: the id of the bundle the plugin belongs to (`tak` is SifuTAK). The Plugin manager shows the bundle's name
  as a label and the left bar lists the plugin in the bundle's box. Only an official plugin carries the label; in any
  other plugin the key is read and ignored.
- `on`: how a fresh install starts (every new one starts off, by the project's rule; a few long-standing ones keep
  their current start).

## The server part

The package exposes `setup(ctx)`. `ctx` is the whole interface version 2, and the only thing a plugin may use:

| `ctx.` | What it gives | Scope checked |
|---|---|---|
| `router` | a FastAPI router mounted at the plugin's routes; its handlers declare the role they need with `need(role)` | per route |
| `need(role)` | a route dependency for the role the caller must have, as MeshFu's own routes. It gives the handler who asks: `{"name", "role", "kind"}`, where kind is how they signed in: `password` (an account), `token` (the program token, named `api`) or `breakglass` (an emergency session, named `break-glass`); the same in a plugin's own process | per route |
| `radios()` | the radios and their state | `radios:read` |
| `channels(radio)` | a radio's channels as last read, without their keys | `radios:read@<radio>` |
| `nodes(radio=None, heard_since=None)` | nodes, positions blurred to the grant (none without `positions:read`); never a node's private notes, pin or public key. `heard_since` (a time in seconds) gives only those heard since then, for a plugin that reads a busy radio often | `nodes:read`, `positions:read` |
| `channel_members(radio, slot)` | the nodes heard on one of a radio's channels | `nodes:read@<radio>` |
| `tracks(radio, node_id=None, hours=24)` | trails, cut to the grant's `since` and blurred to its `precision` | `tracks:read@<radio>` |
| `messages(radio, channel=None, peer=None, limit=100)` | stored messages of one channel or peer; refused while the lock keeps the history closed | `messages:read@<radio>/channel/<n>` or `/direct/<peer>` |
| `send(radio, text, channel=0, peer=None)` | send a message | `messages:send` with its rates |
| `contacts()` | the contacts: name, call signs, linked nodes and phone numbers (never e-mail addresses or notes); while the lock on contacts is closed, `locked: true` with only the nodes | `contacts:read` |
| `incidents(state=None)` | the incident list (emergency reports heard or sent) | `incidents:read` |
| (services) | `patients:read` and `patients:write` guard patients and incident forms another plugin keeps (Teams and incidents offers them only to a caller that holds them, through `offer(..., needs=)`) | `patients:read`, `patients:write` |
| `tak_devices()` | the TAK devices connected to this server (SifuTAK): uid, callsign, team, role, app, battery, position, course, speed, and the groups it sends to and hears (`groups_out`, `groups_in`, by name) | `tak:read` |
| `on("tak", fn)` | what those devices report: `{"what": "report", "device": {...}}`, `"gone"`, `"chat"` (a line said to everyone: `from`, `text`, `id`), `"alert"`, and `"event"` (anything else meant for everyone, with its type, uid and XML). What devices send each other privately is never given. What is addressed to a contact this plugin made arrives with `to` set to that contact's id, and goes to this plugin alone | `tak:read` |
| `tak_put(id, name=, lat=, lon=, ...)` | show a thing on every TAK device's map, or show it anew: optional `alt`, `ce` (how far off the place may be, in meters), `type` (a CoT type), `how`, `course`, `speed`, `battery`, `team`, `role`, `remarks`, `color`, `icon`, `stale` (seconds, 10 to 7 days), `contact` (devices may write to it), `geometry` (a GeoJSON line or area), `detail` (extra XML). MeshFu makes the event: a plugin never writes one, and cannot show a chat line, an alert or anything of a connection's own. The thing lasts until its stale time; put it again to keep it. What a plugin shows or says goes to the devices connected to this server whose groups see it (`groups=[...]`, a list of group names; default Everyone), and to an outside TAK server only when an administrator opens the uplink's plugins gate | `tak:write` |
| `tak_drop(id)` | take a thing off the devices' maps | `tak:write` |
| `tak_say(text, sender=None, to=None)` | a chat line: from a contact this plugin made or from the server; for everyone or for one device | `tak:write` |
| `tak_file(path, name=None, public=True)`, `tak_file_drop(hash)` | keep a file from the plugin's own folder for the TAK devices (their app lists it among the server's data packages); remove one it kept | `tak:write` |
| `location()` | this server's position, blurred to the grant | `location:read` |
| `metrics_latest(...)`, `metrics_since(...)`, `metrics_series(...)` | telemetry readings | `metrics:read` |
| `stats()`, `server_stats()` | this machine and MeshFu's processes; the servers MeshFu manages | `stats:read` |
| `on(event, fn)` | live events: `node`, `message`, `packet`, `position`, `tool`, `alert`, `incident`, `incidents`, `location`. Each is filtered as the matching call is: node events without notes, pins or keys and with positions blurred, messages only of the channels and peers granted, `location` only the blurred fix. Any other event name is refused | the event's scope (`nodes:read`, `messages:read`, `packets:read`, `positions:read`, `radios:control`, `alerts:read` or `alerts:raise`, `incidents:read`, `location:read`) |
| `places(q)`, `place_near(lat, lon)` | this server's place names: places matching words, and the place a point is named for (the municipality it is inside where boundaries are kept, else the nearest) | `places:read` |
| `fill(text, radio=, node=, message=, given=)` | fills the variables in a text from the one list every message uses (`{node}`, `{hops}`, `{municipality}`, `{time}`...; Help, Variables in messages): `{"text", "missing"}`. `given` are values the plugin knows itself and go first. A variable the plugin has no grant for counts as having no value; a message counts only if `messages()` would give it (its radio, channel or peer granted, the lock open) | per variable: `nodes:read`, exact `positions:read`, `location:read`, `messages:read` |
| `call(radio, method, **args)` | one of a radio driver's own methods (settings, node tools); `set_channel` and `clear_channel` go through MeshFu's own path, so the channel list every page shows is current at once | `radios:control@<radio>` |
| `fetch(url, ...)`, `download(url, name, ...)` | an HTTP request, or a large file into its own folder, from granted hosts only (every redirect hop too); refused while dark. Under a grant that does not name the host (`internet:fetch` or `@all`), an address on this machine or a private, link-local or shared (CGNAT) network is refused at every hop, and MeshFu connects to the address it checked; a grant that names a host reaches it wherever it is. `fetch(url, https_only=True)` refuses an address that is not https at every hop (for an address a person typed) | `internet:fetch@<host>` |
| `connect(host, port)` | a TCP connection MeshFu opens and checks (an MQTT broker, for example); handed over to a plugin in its own process, which has no network of its own; refused while dark | `network:connect@local` (this machine and private networks) or `@any` |
| `listen(port)` | a listening TCP socket (port 1024 or above) on the address MeshFu listens on | `network:listen` |
| `routed()` | `with ctx.routed():` connections that this thread's libraries open go through `connect` | `network:connect` |
| `sign_in(name, password)` | checks a MeshFu name and password (for a gateway): name and role, or nothing | `signin:check` |
| `overlay(...)`, `overlay_remove(id)` | a map layer listed with MeshFu's own | `map:draw` |
| `layers()`, `deployment()`, `tile(z, x, y)`, `layer_tile(...)` | MeshFu's map layers and tiles, and how it was set up for maps | `maps:use` |
| `printers()`, `print_file(path, printer)` | this machine's printers | `devices:print` |
| `serial_ports()` | serial devices on the server | `devices:serial` |
| `folder(name, write=False)` | one of MeshFu's data folders by name (never those with keys, backups or other plugins' data) | `files:read@<name>` / `files:write@<name>` |
| `containers(args, ...)` | the container tool (official plugins only) | `containers:manage` |
| `alert(kind, text, ...)` | raise an alert | `alerts:raise@<kind>` |
| `offer(name, fn, needs=None)`, `use("plugin.name", ...)`, `has(plugin)` | services between plugins: `use` reaches only a plugin listed in its `depends` or `uses`, and only while that one is on. A service that gives out what a permission guards names it in `needs` (a scope or a list): MeshFu then lets only a caller that holds it itself use the service, checked at every call (the offering plugin cannot see who calls) | the other plugin's own checks, and `needs` |
| `db()` | the plugin's own SQLite database, in its folder | its own |
| `data_dir` | its own folder | its own |
| `seal(text)`, `unseal(token)` | encrypt a secret with MeshFu's key; only this plugin opens it again | its own |
| `options()`, `granted()`, `dark()` | its options, what it was granted, whether MeshFu is dark | its own |
| `emit(kind, data)` | an event of its own to its page part (`<plugin id>.<kind>`) | its own |
| `on_start(fn)`, `on_stop(fn)` | run at start (unless dark, and again when MeshFu goes light) and at stop or when it is disabled | its own |
| `audit(text)` | write to the audit log under its name | always |
| `log` | a logger named after the plugin | always |

Every call checks the plugin's grants first and raises `PermissionDenied` (HTTP 403, `code: permission_denied`).

## Two ways to run, chosen at first start

- **Standard:** official plugins are imported into MeshFu's process and called directly through `ctx`. Third-party
  plugins always run in a child process.
- **High security:** every plugin runs in a child process.

A child process runs `python -m meshfu.plugin_host.runner <folder>`: the same `setup(ctx)`, with a `ctx` whose calls go
over a local socket to MeshFu with the plugin's app key, and whose router is served by MeshFu passing requests on. The
plugin's code is the same either way. The child gets `no_new_privs` and limits on memory and open files (no limit on
processor time). When MeshFu runs as root (its container) the child runs as a user of its own, with its own folder
as the only writable place; when MeshFu runs as a normal user (installed with pip, or on a desktop) the child runs as
that same user and can read and write everything MeshFu can, its database and keys included: there is no file
separation then. It has no network of its own only where the kernel lets it make a user namespace (see below); its
`ctx.fetch` and `ctx.connect` go through MeshFu either way. Disabling a plugin stops its process at once. A request to a
child's routes is passed on in one message, so its body is held in memory: an upload over 48 MB is refused (413).

**Dependencies in one process:** plugins imported into MeshFu share its Python. Official plugins are built against
one constraints file (the versions MeshFu ships), so they agree. MeshFu does not detect a plugin whose dependencies
cannot agree with its own: run such a plugin in high-security mode.

## Radio plugins

A radio plugin's `driver/` is a package with a `Driver` class (today's `meshfu.drivers.base.Driver`). Drivers already
run in a child process each (`meshfu.drivers.runner`); the runner now finds the driver through the plugin registry
instead of the built-in list. `PROTOCOLS` in `/api/config` lists the kinds that installed radio plugins provide.

## The page part

`page/index.js` is an ES module exporting `mount(element, meshfu)` and `unmount()`, built by the plugin's own build
(Svelte compiled with its runtime, so the plugin does not depend on MeshFu's copy). `meshfu` is the page-side
interface version 2: `get(what)` reads what the matching `ctx` call gives (`radios`, `nodes`, `tracks`, `location`,
`messages`, `granted`, `channels`, `members`, `ports`) and `send(...)` sends, both through the server with the grants
checked there; `api(path)` calls the plugin's own routes and nothing else (the path is resolved first, so `..` or an
encoded slash never reaches another route).

- **Official plugins, standard mode:** loaded into the page with `import()`.
- **Third-party plugins, and every plugin in high-security mode:** loaded in a locked frame, talking to the page by
  messages. That frame has only `api(path)` (its own routes), `me()`, `theme()`, `say(text)` and `granted()`: it
  reads and does everything else through its own server routes, where its grants are checked. The page additions
  below (`map`, `bar`, `settings`, `node`, `chat`, `on`) are for module page parts only.

A plugin of kind `frame` has a `page/index.html` in place of `index.js`: one HTML file, run in the locked frame with
the `meshfu` object of [PLUGINS.md](PLUGINS.md). Nearby, Radar, Trip, Signal log, Stopwatch and timer and
Municipalities are of this kind.

Besides `get` and `send`, a module page part has `me()`, `prefs()` (units, language, clock), `format` (dates, times,
distances in the person's units), `map`, `bar`, `chat`, `settings` and `node`. `languages()` lists the languages this
server has, and `usePrefs({lang, units})` switches the page to them; call it only after the person agreed on the page
(the Household plugin does it when a card brings a household's settings).

## Loading and switching

- At start MeshFu reads every manifest, checks the signatures, the machine type, the `meshfu` version range and
  the interface version, and lists the plugins with their state and any reason one is held back.
- Server parts of plugins switched on are set up at start; their routes answer 404 while the plugin is off.
  Enabling a plugin starts its server part at once; installing a new version of a plugin that is on, or changing
  the mode, takes effect after a restart, which the Plugin manager offers (the radios keep running in their own
  processes).
- Grants belong to the copy they were given to: a copy less trusted than the one before under the same id (an
  unchecked file named like an official plugin) starts disabled with nothing granted.
- Grants, app keys, operators' own choices, superseded countdowns and break glass are stored in MeshFu's database
  (`plugin_grants`, `app_keys`, `plugin_choices`, `plugin_versions`).

## What a plugin in its own process can reach (checked 2026-12-09)

- **Files:** when MeshFu runs as root (its container), each such plugin runs as a user of its own (from uid 61000,
  kept in the settings). The data folder is closed to it: it can pass through, not list it; MeshFu's database, keys,
  backups and other folders keep nothing for other users. It reads its own code and writes only its own folder
  under `plugin-data/`. Tested in the Standard setup with a plugin trying to read `meshfu.db`, `secret.key` and
  `web-tls`: all refused.
- **Network:** it has no network of its own only where the kernel lets it make a user namespace. Docker's default
  restrictions (the Standard setup) don't, so there it can open connections itself, outside its `network:` and
  `internet:` grants. Its grants still govern everything it asks MeshFu for.
- **Radio drivers** run in MeshFu's radio processes with MeshFu's access, so only plugins signed or approved by the
  project may provide one.
- **Routes:** a plugin whose routes would catch MeshFu's own (templated ones such as `/api/radios/{radio_id}/...`
  included), another plugin's, or anything under `/api/p/` but its own `/api/p/<id>`, is held back.
- **Its pages:** what it serves on MeshFu's origin (its page files, and the answers of its routes) is sent with
  `X-Content-Type-Options: nosniff`, and anything that could be a document (HTML, SVG, XML, any type that is not a
  script, style sheet, font, picture or plain data) with `Content-Security-Policy: sandbox allow-scripts
  allow-forms`, so a link straight to it runs in an origin of its own, never with the signed-in person's session.
- **Plugins inside Loom** run in Loom's process: their permissions keep a well-meaning plugin to what was allowed
  and show what it does, but can't stop code written to get around them.

## Interface version 1

Version 1 (a plugin as one HTML file, with its permissions as `needs` words in comment lines) was deprecated in 0.99
and is removed. MeshFu no longer loads such a file; the Plugin manager names any still in `<data>/plugins/`, and
[PLUGINS.md](PLUGINS.md) says how to make one into a folder with a manifest. What stays of version 1 is in use by
version 2: the `meshfu` object of a frame, and the small store a page keeps for each account
(`/api/plugins/<id>/store`).

## The page interface (decided 2026-12-09)

A plugin's visible parts come with the plugin, through fixed places MeshFu offers. These places are offered to a module
loaded into the page (official plugins, standard mode). A plugin in a locked frame (third-party plugins, and every
plugin in high-security mode) has only `api`, `me`, `theme`, `say` and `granted` (see The page part):

| Place | What a plugin adds |
|---|---|
| `pane` | its own pane, opened from the sidebar |
| `map.layer(id, {data, style})` | a layer on the main map: GeoJSON and a MapLibre style, updated when it wants |
| `map.control(...)` | a small control on the map (a legend, a button) |
| `node.action(id, {label, icon, protocols}, run)` | a button in a node's box; MeshFu calls it with the node |
| `bar.show(id, {text, tone, buttons}, press)`, `bar.hide(id)` | a strip above the main views (a call bar, a countdown) |
| `settings.section(id, title, mount)` | a section in Settings |
| `on(event, fn)`, `get(...)` | live events and the state it was granted (nodes, positions blurred to its grant, ...) |
| `on('granted', fn)` | a page part loaded as a module is told when an administrator changes what it may do (fn gets its permissions now); in a frame, `granted()` always answers with what it may do now. No reload needed |
| `open({permissions: true})` | for an administrator: the Plugin manager, at this plugin's permissions (to ask for an optional one) |
| `api(path, ...)` | its own server routes only |

Each plugin's page part is built by the plugin with its own copy of Svelte (or none), so it never depends on MeshFu's
page internals; data reaches it only through this interface, checked against its grants.
