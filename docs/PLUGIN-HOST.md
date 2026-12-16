# The plugin host, interface version 2

How MeshFu loads, checks and runs plugins, on the server and in the page. A plugin whose whole screen is one HTML
file (kind `frame`) is described on its own in [PLUGINS.md](PLUGINS.md); the manifest and the permissions here apply
to every plugin.

Every plugin, official or not, uses only the interface below, so any plugin can run in a process of its own. The
official plugins are in the [meshfu-plugins](https://github.com/meshfu-hq/meshfu-plugins) repository. MeshFu Lite
ships with the Meshtastic and MeshCore radio plugins; MeshFu Super ships with every official plugin. A Lite install
lists every official plugin in the Plugin manager and downloads one when an administrator installs it (see
[Getting official plugins](#getting-official-plugins)).

## What a plugin is, on disk

A plugin is a folder with a manifest, `meshfu-plugin.json`, and some of these parts:

```
weather/
  meshfu-plugin.json      the manifest (below)
  server/                 a Python package: the server part (kind server)
  page/index.js           the page part: one ES module, with its own assets (kind page)
  page/index.html         a one-file screen run in a locked frame (kind frame, PLUGINS.md)
  driver/                 a radio driver (kind driver)
  site/                   its Python dependencies for this machine type (made by the release tool)
```

It is shipped as one file, `<id>-<version>-<any|x86_64|arm64>.mfp`: a zip of the folder, with `SIGNATURES` beside the
manifest (the SHA-256 of every file, signed with Ed25519). A file holding compiled Python (`.pyc`) is refused, since
the signature does not cover it. A plugin is installed to `<data>/plugins/<id>/<version>/`. Plugins bundled with an
image live in `/app/plugins/<id>/<version>/` the same way; a copy in the data folder with a higher version wins.

**Trust.** A plugin file is *official* when it is signed with one of the project's keys
(`meshfu/plugin_host/keys/`), *approved* when its file list is in the project's signed approvals list, and *unchecked*
otherwise. Only an administrator adds a plugin, and an unchecked one comes with a stronger warning. A file less
trusted than the copy already installed under the same id and version is refused, and a less trusted copy that turns
up under an id starts disabled with nothing granted.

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
  "lite": false
}
```

Required: `manifest` (2), `id`, `name`, `version`, `api` (2), `author` and `license`. The rest:

| Key | What it says |
|---|---|
| `id` | lowercase letters, digits, `-` or `_`, up to 32; the folder's name |
| `version` | up to four numbers, with an optional `-tag` (a tag sorts before the release) |
| `meshfu` | the MeshFu versions it runs on, as conditions separated by commas: `>=0.99,<2` |
| `machine` | `any`, `x86_64` or `arm64` |
| `kind` | some of `server`, `page`, `frame`, `driver`, `companion` |
| `routes` | the API prefixes the plugin owns (`/api/weather`); new plugins use `/api/p/<id>/...`, which every plugin owns without listing it. Besides `/api/`, only `/<id>` itself is allowed (a page of its own) |
| `requires`, `optional` | the scopes it cannot work without, and those an administrator may leave out (`{scope, why}`); see [Permissions](#permissions) |
| `options` | settings shown in the Plugin manager: `{key, label, type, default, choices, quick}` with type `text`, `number`, `bool`, `select` or `list` |
| `depends`, `uses` | ids of plugins it needs, and of plugins whose services it uses when they are there |
| `protocols` | for a radio plugin, the radio kinds it provides (see [Radio plugins](#radio-plugins)) |
| `companion` | for a companion plugin, its container (see [Companion plugins](#companion-plugins)) |
| `components` | parts the project may not ship, fetched from their own project with **Get it** after their license is shown: `{id, name, site, version, license, install: wheel\|file, sha256, url}` |
| `instance` | tables of its own database that are settings, carried by **Export instance settings** |
| `replaces`, `adopts` | for a plugin that took over a feature once built into MeshFu: the built-in ids, and the tables, folders (`dir:`) and settings (`pref:`) it takes over |
| `bundle` | the bundle it belongs to (`tak` is SifuTAK): shown as a label in the Plugin manager, and the left bar lists the plugin in the bundle's box. Read only for official plugins |
| `on` | whether a fresh install starts with it enabled |
| `lite` | true for the plugins MeshFu Lite ships with |
| `project`, `about`, `icon` | where its source is, one line on what it does, and an emoji |

A plugin whose manifest or signatures do not pass these checks is not loaded. One that cannot run here (another
machine type, a MeshFu version outside its range, a plugin it depends on missing) is listed with the reason.

## Permissions

A scope is written `area:action[@target][?setting=value&...]`:

    messages:send@mt1/channel/3?rate=lora:6/h,ip:60/h
    positions:read@all?precision=1500m
    tracks:read@mt1?since=24h
    internet:fetch@api.weather.gov,api.open-meteo.com
    network:connect@local

A grant covers a request when the area and action match and its target covers the request's: no target or `all`
covers everything, a path covers itself and everything below it (`mt1` covers `mt1/channel/3`), and a list covers
each of its members. The covering grant's settings then apply:

- `precision`: positions are blurred to a grid of that size (`exact`, `none`, or a size in `m` or `km`, rounded up to
  the next coarser step). The blur always gives the same point for the same cell.
- `since`: how far back history reaches (`24h`, `7d`).
- `rate`: how many messages it may send, per kind of link: `lora`, `hf`, `ip`, `other`, or `*` for all
  (`lora:6/h,ip:60/h`). Without one: 6 an hour over LoRa, 3 over HF, 60 over IP and 10 over anything else.
  `lora:0/h` never allows a send.
- `per`: `account` (default) or `app`, whether the rate is counted for each signed-in account or for the plugin.

| Area | Actions | Covers |
|---|---|---|
| `radios` | `read`, `configure`, `control` | the radios and their channels; adding radios; a driver's own methods and node tools |
| `nodes` | `read` | the node list (never private notes, pins or public keys) |
| `positions` | `read`, `request` | nodes' positions; asking one named node for its position (never `@all`) |
| `tracks` | `read` | trails |
| `location` | `read` | this server's position |
| `messages` | `read`, `send` | stored and live messages; sending |
| `packets` | `read` | the packet log |
| `metrics` | `read` | telemetry readings |
| `contacts` | `read`, `write` | contacts |
| `history` | `read` | the message history |
| `incidents` | `read` | the incident list |
| `patients` | `read`, `write` | patients and incident forms another plugin keeps (guarded on that plugin's services) |
| `tak` | `read`, `write` | the TAK devices connected to this server; showing things on their maps, chat, files |
| `alerts` | `read`, `raise` | alerts (`alerts:raise@<kind>`) |
| `map` | `draw` | shapes and layers on the main map |
| `maps` | `use` | MeshFu's map layers and tiles |
| `places` | `read` | place names kept on the server |
| `files` | `read`, `write` | one of MeshFu's data folders, by name |
| `internet` | `fetch` | HTTP to the hosts named (`@all` for any public host) |
| `network` | `connect`, `listen` | a TCP connection, `@local` (this machine and private networks) or `@any`; a listening port of 1024 or above |
| `web` | `public` | routes that answer people who are not signed in |
| `signin` | `check` | checking a MeshFu name and password (for a gateway) |
| `containers` | `manage` | the container tool on this machine (official plugins only) |
| `stats` | `read` | this machine's and MeshFu's resource use |
| `logs` | `read` | MeshFu's log |
| `devices` | `serial`, `print` | serial ports; printers |

Accounts, plugins, settings, backups, secrets and keys can never be granted.

An administrator sees the scopes before enabling a plugin and can allow or withdraw the optional ones at any time.
A plugin never gets more than the signed-in account may do. A call outside the grants raises `PermissionDenied`
(HTTP 403, `code: permission_denied`) and is written to the audit log.

## The server part

The package exposes `setup(ctx)`. `ctx` is the whole server interface, and the only thing a plugin may use:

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
| `layers()`, `deployment()`, `tile(z, x, y)`, `layer_tile(layer, z, x, y)` | MeshFu's map layers and tiles, and how it was set up for maps | `maps:use` |
| `printers()`, `print_file(path, printer)` | this machine's printers | `devices:print` |
| `serial_ports()` | serial devices on the server | `devices:serial` |
| `radio_add(protocol, conn, label=None, options=None)` | adds a radio as an administrator would; one with the same kind and connection is not added twice (its row is returned) | `radios:configure` |
| `companion(method, path, body=None)`, `companion_host()` | one HTTP call to the plugin's companion container: `(status, answer)`; the host name MeshFu reaches it by (see Companion plugins) | its own (kind `companion`) |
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

## Where a plugin runs

The mode is chosen at first start, in the Plugin manager, and can be changed there (it takes effect after a restart):

- **Standard:** official plugins are imported into MeshFu's process and called directly through `ctx`. Every other
  plugin runs in a process of its own.
- **High security:** every plugin runs in a process of its own.

A plugin in its own process runs `python -m meshfu.plugin_host.runner <folder>`: the same `setup(ctx)`, with a `ctx`
whose calls go over a private Unix socket to MeshFu with the plugin's app key (a new key at every start), and whose
router is served by MeshFu passing requests on without the caller's cookies or tokens (only the caller's name and
role go along). The plugin's code is the same either way. A request body passed on is held in memory: an upload over
48 MB is refused (413). Disabling a plugin stops its process at once; a process that stops by itself is started again
after a growing wait, up to five times.

The process is limited before the plugin starts:

| | |
|---|---|
| Privileges | `no_new_privs` |
| Memory | 2 GB of address space |
| Open files | 256 |
| Processes and threads | 64, when it runs as a user of its own |
| Core dumps | none |
| Network | none unless it was granted a `network:` or `internet:` scope: its own network namespace where the kernel allows one, otherwise a seccomp filter that allows only local (Unix) sockets and refuses io_uring and system calls of another architecture (x86-64 and arm64) |
| User | a user of its own when MeshFu runs as root (below) |

**A user of its own.** When MeshFu runs as root (the container image's default) each such plugin runs as a user of
its own, from uid 61000 (kept in the settings, so a plugin keeps its uid), in group 60999. The data folder is closed
to it: it can pass through, not list it, and MeshFu's database, keys, backups and other folders keep nothing for other
users. It reads its own code and writes only its own folder under `plugin-data/<id>/`. It cannot signal MeshFu or
another plugin, and its process limit counts only its own processes. When MeshFu runs as an ordinary user (its own,
uid 60000, or installed with pip) a plugin in its own process runs as that same user and can read and write what
MeshFu can, its database and keys included; the Plugin manager says so.

What a plugin asks MeshFu for (`ctx.fetch`, `ctx.connect` and the rest) is checked against its grants however it runs.

**Dependencies.** Plugins imported into MeshFu share its Python. The release tool leaves out of each plugin the
packages MeshFu itself brings, so the interpreter holds one copy of each. A third-party plugin whose dependencies
cannot agree with MeshFu's runs in its own process, where its `site/` folder comes first.

**Radio drivers** run in MeshFu's radio processes with MeshFu's own access, so only an official or approved plugin may
provide one.

**Routes.** A plugin whose routes would catch MeshFu's own (templated ones such as `/api/radios/{radio_id}/...`
included), another plugin's, or anything under `/api/p/` but its own `/api/p/<id>`, is held back. A route added outside
the manifest's `routes`, or one that does not check who is asking (`ctx.need`) without `web:public`, stops the plugin
from loading.

**What it serves.** Its page files and the answers of its routes are sent with `X-Content-Type-Options: nosniff`, and
anything that could be a document (HTML, SVG, XML, any type that is not a script, style sheet, font, picture or plain
data) with `Content-Security-Policy: sandbox allow-scripts allow-forms`, so a link straight to it runs in an origin of
its own, never with the signed-in person's session.

**Plugins inside Loom** (MeshFu Loom, the Reticulum node) run in Loom's process: their permissions keep a plugin to
what it was allowed and show what it does, but do not contain code written to get around them.

## Radio plugins

A radio plugin's `driver/` holds a package with a driver class, a subclass of `meshfu.drivers.base.Driver`. Each
radio runs in a process of its own (`meshfu.drivers.runner`), which finds the driver through the plugin's manifest:

```json
"protocols": {
  "meshtastic": {"name": "Meshtastic", "prefix": "mt", "module": "mfdrv_meshtastic.meshtastic_driver", "class": "MeshtasticDriver",
                 "settings": [{"key": "region", "label": "Region", "kind": "choice", "choices": [["US", "United States"]]}]}
}
```

`prefix` is the two letters of the radio ids MeshFu gives radios of that kind (`mt1`). `settings` are the connection
options shown in the radio's settings (`kind` one of `text`, `secret`, `number`, `bool`, `list`, `channels`,
`choice`; `conn` limits one to addresses that start with it). `services` lists online services a kind can read from
instead of a device (`{id, name, key: none|optional|required, tiers}`). `PROTOCOLS` in `GET /api/config` lists the
kinds the installed radio plugins provide. A new install has only Meshtastic enabled; an administrator enables the
other kinds under Settings, Server, Radio types, and a kind that is off has no driver processes.

What a driver writes to its error output (a traceback, its libraries' own messages) is kept, the last 200 lines across
its restarts, and shown to administrators (`GET /api/radios/{id}/driver-log`); tracebacks and error lines also go into
MeshFu's log.

A driver can offer regional defaults with `regions()`: `[{id, name, values, note, source}]`, where `values` maps its
settings keys to values. The radio's settings show them in a **Region** menu; **Load defaults** fills the settings form
and nothing is sent to the radio until the settings are saved (`GET /api/radios/{id}/regions`).

A radio with the same kind and connection as one already there is refused (409).

## Companion plugins

A companion plugin (kind `companion`) works with a container of its own that runs beside MeshFu, for what MeshFu
cannot reach from its own container (raw USB radios, for example). The plugin talks to it over HTTP with
`ctx.companion(method, path, body)`; MeshFu adds the token and refuses paths that leave the container's own. The
manifest describes the container:

```json
"companion": {
  "name": "escrima",
  "image": "ghcr.io/meshfu-hq/meshfu-escrima:0.1",
  "url": "http://escrima:8790",
  "health": "/api/health",
  "dark": "/api/dark",
  "token": true,
  "token_env": "ESCRIMA_TOKEN",
  "about": "What the container does and what it reaches of the machine",
  "compose": "  escrima:\n    image: ...\n"
}
```

- `compose`: the service to add to `compose.yaml`, shown to the administrator in the Plugin manager. MeshFu does not
  start, stop or change the container.
- `url`: where MeshFu reaches it; an administrator can change it in the Plugin manager.
- `token`, `token_env`: a shared secret sent as `Authorization: Bearer`. It is entered in the Plugin manager (kept
  sealed), or read from the environment variable named, so one env file given to both containers is enough.
- `health`: checked by the Plugin manager's **Check** (`GET /api/plugins/v2/{id}/companion`).
- `dark`: when MeshFu goes dark or comes back, it POSTs `{"on": true|false}` there, and the answer is part of the
  go-dark report. `ctx.companion` also works while MeshFu is dark.

An answer over 4 MB, or no answer, raises an error the page shows plainly (HTTP 502, or 504 when it was too slow).
The first companion plugin is **USB LoRa sticks (Escrima)**, with the container
[MeshFu Escrima](https://github.com/meshfu-hq/meshfu-escrima): it drives USB LoRa sticks with no firmware of their own
as Meshtastic, MeshCore or Reticulum radios and adds each one to MeshFu as a radio (`ctx.radio_add`).

## The page part

`page/index.js` is an ES module exporting `mount(element, meshfu)` and `unmount()`, built by the plugin's own build
(Svelte compiled with its own runtime, so the plugin does not depend on MeshFu's copy). `meshfu` is the page side of
the interface: `get(what)` reads what the matching `ctx` call gives (`radios`, `nodes`, `tracks`, `location`,
`messages`, `granted`, `channels`, `members`, `ports`) and `send(...)` sends, both through the server with the grants
checked there; `api(path)` calls the plugin's own routes and nothing else (the path is resolved first, so `..` or an
encoded slash never reaches another route).

- **Official plugins, standard mode:** loaded into the page with `import()`.
- **Third-party plugins, and every plugin in high-security mode:** loaded in a locked frame, talking to the page by
  messages. That frame has only `api(path)` (its own routes), `me()`, `theme()`, `say(text)` and `granted()`: it
  reads and does everything else through its own server routes, where its grants are checked. The places below are
  for module page parts only.

A plugin of kind `frame` has a `page/index.html` in place of `index.js`: one HTML file, run in the locked frame with
the `meshfu` object of [PLUGINS.md](PLUGINS.md). Nearby, Radar, Trip, Signal log, Stopwatch and timer and
Municipalities are of this kind.

Besides `get` and `send`, a module page part has `me()`, `prefs()` (units, language, clock), `format` (dates, times,
distances in the person's units), `languages()` (the languages this server has) and `usePrefs({lang, units})`, which
switches the page to them; call it only after the person agreed on the page. It adds to MeshFu's views through these
places:

| Place | What a plugin adds |
|---|---|
| `pane` | its own pane, opened from the left bar |
| `map.layer(id, {data, style})` | a layer on the main map: GeoJSON and a MapLibre style, updated when it wants |
| `map.control(...)` | a small control on the map (a legend, a button) |
| `node.action(id, {label, icon, protocols}, run)` | a button in a node's box; MeshFu calls it with the node |
| `bar.show(id, {text, tone, buttons}, press)`, `bar.hide(id)` | a strip above the main views (a call bar, a countdown) |
| `settings.section(id, title, mount)` | a section in Settings |
| `chat` | additions to a conversation |
| `on(event, fn)`, `get(...)` | live events and the state it was granted (nodes, positions blurred to its grant, ...) |
| `on('granted', fn)` | told when an administrator changes what it may do (fn gets its permissions now); no reload needed. In a frame, `granted()` always answers with what it may do now |
| `open({permissions: true})` | for an administrator: the Plugin manager, at this plugin's permissions (to ask for an optional one) |
| `api(path, ...)` | its own server routes only |

## Loading and switching

- At start MeshFu reads every manifest, checks the signatures, the machine type, the `meshfu` version range and
  the interface version, and lists the plugins with their state and any reason one is held back.
- Server parts of enabled plugins are set up at start; their routes answer 404 while the plugin is disabled.
  Enabling a plugin starts its server part at once. Installing a new version of an enabled plugin, or changing the
  mode, takes effect after a restart, which the Plugin manager offers; the radios keep running in their own processes.
- Grants belong to the copy they were given to: a copy less trusted than the one before under the same id starts
  disabled with nothing granted.
- Grants, app keys and each account's own choices among the optional scopes are kept in MeshFu's database
  (`plugin_grants`, `app_keys`, `plugin_choices`).
- The Resources page shows each plugin's memory, and the ports and network MeshFu uses.

## Getting official plugins

MeshFu carries the list of every official plugin (`meshfu/plugin_index.json`, written at each release), so a Lite
install lists them all. Installing one fetches its file, and the plugins it depends on first, from:

1. folders on this machine: those named in `MESHFU_PLUGIN_STORE` (separated by `:`), `<data>/plugin-store` and
   `/app/plugin-store`, each holding the release's `plugins-<machine>.json` (or `plugins.json`) and `.mfp` files, as
   an offline bundle or a USB stick brings them;
2. the [meshfu-plugins](https://github.com/meshfu-hq/meshfu-plugins/releases) release for this MeshFu version on
   GitHub, while MeshFu is not dark.

Only files signed with the project's key are installed this way, each after its size and SHA-256 match the list.
Nothing is enabled beyond what the plugin requires: its optional scopes stay off until an administrator allows them.
An administrator can also install a `.mfp` file in the Plugin manager (**Install a plugin file**) or with
`meshfu plugins install FILE.mfp` (a Super pack `.tar` works the same way).

## Interface version 1

Version 1, a plugin as one HTML file with its permissions as `needs` words in comment lines, is no longer loaded. The
Plugin manager names any such file still in `<data>/plugins/`, and [PLUGINS.md](PLUGINS.md#moving-a-single-file-plugin)
says how to turn one into a folder with a manifest.
