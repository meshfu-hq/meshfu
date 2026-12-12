# The plugin host, interface version 2 (design for 0.99)

Status: design, 2026-12-09; being built. Decided 2026-12-09: **full isolation before 0.99** (every plugin, official included, uses only the checked interface, so any can run in its own process) and **a stable page interface** (plugins bring their own panes and their additions to the main views). The permissions and API rules are in [API-PLAN.md](API-PLAN.md), the release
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
- `on`: how a fresh install starts (every new one starts off, by the project's rule; a few long-standing ones keep
  their current start).

## The server part

The package exposes `setup(ctx)`. `ctx` is the whole interface version 2, and the only thing a plugin may use:

| `ctx.` | What it gives | Scope checked |
|---|---|---|
| `router` | a FastAPI router mounted at the plugin's routes; its handlers declare the role they need, as today | per route |
| `nodes(radio=None)`, `node(radio, id)` | nodes, positions blurred to the grant | `nodes:read`, `positions:read` |
| `tracks(radio, id, since)` | trails | `tracks:read` |
| `messages(...)`, `send(...)` | read and send | `messages:read`, `messages:send` with rates |
| `contacts()` | the contacts: name, call signs, linked nodes and phone numbers (never e-mail addresses or notes); while the lock on contacts is closed, `locked: true` with only the nodes | `contacts:read` |
| `on(event, fn)` | live events, filtered to the grants | the event's scope |
| `location()` | this server's position | `location:read` |
| `radios()` | the radios and their state | `radios:read` |
| `call(radio, method, **args)` | one of a radio driver's own methods (settings, node tools); `set_channel` and `clear_channel` go through MeshFu's own path, so the channel list every page shows is current at once | `radios:control@<radio>` |
| `incidents(state)` | the incident list (emergency reports heard or sent); events `incident` and `incidents` | `incidents:read` |
| `http` | an HTTP client that reaches only the granted hosts | `internet:fetch` |
| `connect(host, port)` | a TCP connection MeshFu opens and checks (an MQTT broker, for example); handed over to a plugin in its own process, which has no network of its own; refused while dark | `network:connect@local` (this machine and private networks) or `@any` |
| `store` | the plugin's own small database (SQLite in its data folder) | its own |
| `data_dir` | its own folder | its own |
| `options()` | its options | its own |
| `alert(kind, text, ...)` | raise an alert | `alerts:raise` |
| `audit(text)` | write to the audit log under its name | always |
| `log` | a logger named after the plugin, with its own level | always |
| `services.<name>` | other plugins' public services (for example the planner offering routes to others) | the service's scope |

Every call checks the plugin's grants first and raises `PermissionDenied` (HTTP 403, `code: permission_denied`).

## Two ways to run, chosen at first start

- **Standard:** official plugins are imported into MeshFu's process and called directly through `ctx`. Third-party
  plugins always run in a child process.
- **High security:** every plugin runs in a child process.

A child process runs `python -m meshfu.pluginrun <folder>`: the same `setup(ctx)`, with a `ctx` whose calls go over a
local socket to MeshFu with the plugin's app key, and whose router is served by MeshFu passing requests on. The
plugin's code is the same either way. The child runs as its own user where the container allows it, with
`no_new_privs`, limits on memory, processor time and open files, its own folder as the only writable place, and no
network except the socket (its `ctx.http` goes through MeshFu).

**Dependencies in one process:** plugins imported into MeshFu share its Python. Official plugins are built against
one constraints file (the versions MeshFu ships), so they agree. A plugin whose dependencies cannot agree runs in a
child process even in standard mode.

## Radio plugins

A radio plugin's `driver/` is a package with a `Driver` class (today's `meshfu.drivers.base.Driver`). Drivers already
run in a child process each (`meshfu.drivers.runner`); the runner now finds the driver through the plugin registry
instead of the built-in list. `PROTOCOLS` in `/api/config` lists the kinds that installed radio plugins provide.

## The page part

`page/index.js` is an ES module exporting `mount(element, meshfu)` and `unmount()`, built by the plugin's own build
(Svelte compiled with its runtime, so the plugin does not depend on MeshFu's copy). `meshfu` is the page-side
interface version 2: the same calls as `ctx`, made through the server with the grants checked there.

- **Official plugins, standard mode:** loaded into the page with `import()`.
- **Third-party plugins, and every plugin in high-security mode:** loaded in a locked frame (as file plugins are
  today), talking to the page by messages.

The six single-file plugins become folders with a `page/index.html` in place of `index.js`, run in the frame.

Besides the calls of `ctx`, the page side has `me()`, `prefs()` (units, language, clock), `format` (dates, times,
distances in the person's units), `map`, `bar`, `chat`, `settings` and `node`. `languages()` lists the languages this
server has, and `usePrefs({lang, units})` switches the page to them; call it only after the person agreed on the page
(the Household plugin does it when a card brings a household's settings).

## Loading and switching

- At start MeshFu reads every manifest, checks the signatures, the machine type, the `meshfu` version range and
  the interface version, and lists the plugins with their state and any reason one is held back.
- Server parts of plugins switched on are set up at start; their routes answer 404 while the plugin is off, as
  today. Installing or updating a plugin with a server part restarts the plugin host part of MeshFu (the radios
  keep running in their own processes).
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
- **Radio drivers** run in MeshFu's radio processes with MeshFu's access, so only plugins signed by the project may
  provide one.
- **Routes:** a plugin whose routes would cover MeshFu's own is held back.
- **Plugins inside Loom** run in Loom's process: their permissions keep a well-meaning plugin to what was allowed
  and show what it does, but can't stop code written to get around them.

## Interface version 1

Version 1 file plugins (one HTML file, `needs`) still load in 0.99 with a notice, mapped to the nearest version 2
scopes. Version 1 is removed in 1.0.

## The page interface (decided 2026-12-09)

A plugin's visible parts come with the plugin, through fixed places MeshFu offers. The same calls work in a module
loaded into the page (official plugins, standard mode) and in a locked frame (third-party plugins, and every plugin in
high-security mode), where they travel by messages:

| Place | What a plugin adds |
|---|---|
| `pane` | its own pane, opened from the sidebar |
| `map.layer(id, {data, style})` | a layer on the main map: GeoJSON and a MapLibre style, updated when it wants |
| `map.control(...)` | a small control on the map (a legend, a button) |
| `node.action({label, icon, when})` | a button in a node's box; MeshFu calls it with the node |
| `bar(...)` | a strip above the main views (a call bar, a countdown) |
| `settings(...)` | a section in Settings |
| `on(event, fn)`, `get(...)` | live events and the state it was granted (nodes, positions blurred to its grant, ...) |
| `on('granted', fn)` | a page part loaded as a module is told when an administrator changes what it may do (fn gets its permissions now); in a frame, `granted()` always answers with what it may do now. No reload needed |
| `open({permissions: true})` | for an administrator: the Plugin manager, at this plugin's permissions (to ask for an optional one) |
| `api(path, ...)` | its own server routes only |

Each plugin's page part is built by the plugin with its own copy of Svelte (or none), so it never depends on MeshFu's
page internals; data reaches it only through this interface, checked against its grants.
