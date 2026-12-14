# API plan: permissions for each app, and never breaking the API

> **Status, 2026-12-12.** A working paper of 2026-12-09, kept as written. Most of it is built in 0.99
> (`meshfu/plugin_host/`): scopes, app keys, the superseded countdown, break glass, operators' own choices, the
> `permission_denied` and `rate_limited` answers. Not built: the `/api/apps` routes, a Scope column in the reference,
> the `features` list, `RateLimit` headers, the API snapshot test; the API level has stayed 3. Interface version 1 (a
> plugin as one HTML file) is removed, and the official plugins are in the meshfu-plugins repository. The present is
> described in [PLUGIN-HOST.md](PLUGIN-HOST.md), [PLUGINS.md](PLUGINS.md), [API.md](API.md) and [CONTAINER.md](CONTAINER.md).

Two numbers, kept apart: the server's **API level** (`api` in `GET /api/config`, now 3; it has not been raised as
routes were added, see API.md); and the **plugin interface version** (`meshfu.api`), which this plan raised from 1 to 2. Version 1 is removed:
every plugin is written for version 2.

Written 2026-12-09, before it was built. It turns the roadmap's "Permissions for each app" into the API
that MeshFu, Loom and plugin authors will build against, so it is settled before the features that depend on it.

Guiding principle: nothing written by others gets the keys to the kingdom. Every app and plugin gets only what an
administrator granted it.

## Decisions

- Only administrators add plugins and apps, of any kind.
- Three kinds by origin:
  - **official:** written and shipped by the MeshFu project (built in, or from the meshfu-plugins repository, signed with the project's key);
  - **approved third party:** written by others, checked by the MeshFu project at a given version;
  - **unchecked third party:** anything else.
- Approved third-party plugins show a notice before they are added: checked by the MeshFu project, but written and
  maintained by a third party, with a link to the official page of the project they come from and a standard warning
  about plugin safety. Unchecked third-party plugins show a stronger warning.
- **Interface version 1 is gone.** As first planned it stayed for official plugins, with its broad permissions
  (all messages, all nodes). Since then every official plugin moved to version 2, and version 1 was removed:
  a plugin written for it (one HTML file) is no longer loaded, and the Plugin manager names such files with what
  to do about them ([PLUGINS.md](PLUGINS.md), "Moving a single-file plugin").

## Who can call the API

| Caller | Signs in with | Gets |
|---|---|---|
| A person | an account session | the account's role: viewer, operator or admin (as now) |
| The server's own program token | `MESHFU_TOKEN` | administrator (as now); for the owner's scripts, never given to an app |
| An app or plugin | **its own app key** (new) | only the scopes granted to that app, and never more than the role of the account using it |

An app key is made by MeshFu when an administrator enables an app, and is shown to nothing but that app. **A key
belongs to one exact copy of the app:** it is bound to the SHA-256 of the app's file or package. An update is a new
copy with a new hash, so it gets a new key, and the old key stops working at once. Otherwise a key lasts until the app
is updated, disabled or removed; it has no clock of its own. A page plugin never holds a key at all: its frame
asks the page, and the page checks the plugin's grants before calling the server.

```
Authorization: Bearer mfa_<app id>_<random>
```

Routes for administrators: list app keys and what each has used (`GET /api/apps`), change grants
(`PATCH /api/apps/{id}`), revoke (`DELETE /api/apps/{id}/key`). Changing grants takes effect at once. (Built
instead as `GET /api/plugins/v2` for the grants, `PUT /api/plugins/v2/{id}/permissions` to change them at once, and
`PUT /api/plugins/v2/{id}` with `enabled: false` to disable a plugin, which ends its key. There are no `/api/apps`
routes.)

### When a newer version exists

- **Superseded, then a countdown.** When MeshFu learns that a newer version of an app exists (from the signed
  approvals list, or from a MeshFu update, which always ships with up-to-date official and approved plugins), the
  installed copy is marked superseded. It keeps its key and its current permissions for **30 days**, counted from
  the moment this server learned of the update, so a server that was offline is never cut off by an update it could
  not have known about.
- **Reminders.** Each time the app starts (for a page plugin, each time its pane opens), administrators see the
  countdown with an Update button: "This version of Check-in board stops working in 12 days. Update it."
  Operators see a quieter note: an update is waiting for an administrator, and how many days are left.
- **Updating** gives the new copy its new key, and the old key ends at once. If the update asks for more
  permissions, an administrator approves them first; until then the old version runs on its countdown.
- **At the end** the old version is disabled, with the reason and an Update button.
- **Withdrawn for safety:** a version the approvals list marks as withdrawn because it is unsafe stops at once, with
  no grace period.
- **Extending:** an administrator may extend an app's grace period, with a reason recorded in the audit log.
- **Break glass:** for a widespread catastrophe, when updating is not possible, an administrator can extend the
  grace period of every superseded app with no end date. It takes a typed confirmation, is recorded in the audit
  log, and shows a banner to administrators for as long as it is on. Versions withdrawn for safety are not covered
  unless an administrator names each one, with a stronger warning. Switching break glass off gives every superseded
  app a fresh 30 days.
- **Unchecked third-party apps** have no update signal: MeshFu cannot know a newer version exists. Every 6 months
  administrators see a reminder for each one: it is a third-party app, MeshFu does not check it for updates, and
  keeping it up to date is their responsibility. The reminder is recorded when dismissed.

## Scopes

Each route names its role (as now) **and** a scope. A request with an app key needs the scope; the check happens in
one place in the server, as the role check does now. The API reference gains a **Scope** column. (Not done: the
reference has no Scope column, and MeshFu's own routes take no app key; the scopes apply to plugins' calls through
`ctx` and the page interface.)

A scope is `area:action`, optionally narrowed with `@` and a target:

| Scope | Lets the app | Narrowed by |
|---|---|---|
| `radios:read` | see the radios and their state | radio |
| `radios:configure` | change a radio's settings | radio |
| `nodes:read` | read the node list | radio, network |
| `positions:read` | read nodes' **current** positions only | radio; precision (below) |
| `tracks:read` | read **trails**: where nodes have been over time (an optional permission of its own) | radio, node; precision; how far back (below) |
| `positions:request` | ask a node over the mesh for its position (a Meshtastic position request, a Sideband telemetry request) | **one named node at a time**, never all; a rate |
| `location:read` | read this server's position | precision (below) |
| `messages:read` | read messages | radio, channel, room, contact, `direct` |
| `messages:send` | send messages | radio, channel, room, contact; rate (below) |
| `packets:read` | read the packet log | radio |
| `contacts:read`, `contacts:write` | the contact manager | group |
| `history:read` | kept history | `dates` or `content`; contact, channel |
| `alerts:raise` | raise an alert (for safety plugins) | kind |
| `incidents:read` | read the incident list (emergency reports heard or sent) | |
| `map:draw` | draw on the main map | |
| `maps:use` | plan routes, print and export maps | |
| `places:read` | look up stored place names | |
| `files:read`, `files:write` | files | a folder of the app's own, or a named shared folder |
| `internet:fetch` | reach the internet through MeshFu | host names (an allow-list) |
| `stats:read`, `logs:read` | the stats page and logs | subsystem |
| `radios:control` | call a radio driver's own methods (node tools, waypoints, settings) | radio |
| `metrics:read` | read nodes' telemetry, latest values and series | radio |
| `network:connect` | open a TCP connection through MeshFu | `@local` (this machine and private networks) or `@any` |
| `network:listen` | listen on a TCP port of 1024 or above, on the address MeshFu listens on | |
| `web:public` | have routes that answer people who are not signed in | |
| `signin:check` | check a MeshFu name and password (for a gateway such as IRC); answers only name and role | |
| `containers:manage` | run the container tool (Docker, Podman) on this machine; official plugins only | |
| `devices:serial`, `devices:print` | this machine's serial ports; its printers | |
| `loom:<scope>` | the same scopes on a Reticulum radio's Loom, plus `loom:pages-host`, `loom:propagation`, `loom:settings` | radio |

Examples: `messages:send@mt1/channel/3?rate=6/h`, `positions:read@all?precision=3km`, `internet:fetch@api.weather.gov`.

Never grantable to any app: accounts, the Plugin manager and app grants, server settings, backups and the instance
export, the program token, other apps' keys, passwords and encryption keys. (In the code: a scope in the areas
`accounts`, `plugins`, `apps`, `settings`, `backups`, `instance`, `secrets` or `keys` is refused,
`meshfu/plugin_host/scopes.py`.)

## Manifest, version 2

Every plugin is a folder with a manifest, `meshfu-plugin.json` (the full description is in
[PLUGIN-HOST.md](PLUGIN-HOST.md), "The manifest"). Example:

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

`requires` lists what the plugin cannot work without; each entry of `optional` is one permission (`scope`) and what
it is for (`why`), which the administrator may decline. (As planned, an app that runs as its own program would have
the same fields in a `meshfu-app.json`, plus what it needs from the machine: the folders it may use, the network
hosts it may reach, and limits on processor and memory.)

In the plugin, `meshfu.granted()` returns what was granted, so it can turn off the parts it may not use. A call
outside the grants is refused with HTTP 403 and `{"detail": "...", "code": "permission_denied", "scope": ...}` (the
usual error form, with two added fields), logged, and counted on the stats page; repeated attempts are shown to administrators.

## Adding a plugin: what the administrator sees

1. Name, version, author, license, and a link to the official page of the project it comes from.
2. Its origin: official; approved third party (the notice and the standard warning); or unchecked third party (the
   stronger warning).
3. What it requires, in plain words, and each optional permission with a switch, off until ticked.
4. Add, or cancel. Adding records the grants in the audit log.

An update that asks for more than was granted stays disabled until an administrator agrees. An update that asks
for less simply runs.

## Approvals

The MeshFu project publishes a list of approved third-party plugins: for each, its ID, version, the SHA-256 of the file
or package, the project page, and the scopes checked. The list is signed with the project's Ed25519 key, whose public
half is built into MeshFu, so MeshFu checks it with no internet and a changed file is never shown as approved. A
plugin whose file does not match its approved hash is treated as unchecked.

## Apps that run as their own program

- Started by MeshFu in their own container (or sandbox on a plain host), with no extra privileges, a read-only
  system, only the granted folders, and limits on processor and memory.
- No direct internet: MeshFu's proxy lets through only the granted hosts.
- They reach MeshFu over a local socket with their app key, and receive live events filtered to their grants.
- MeshFu passes calls on for them where a secret is involved (as it already does for Loom's voice audio), so no app
  sees another program's key.

## Loom

- Loom gets the same model: keys of its own, limited by scope, and the same `permission_denied` answer.
- Loom's own plugins keep running inside Loom. Plugins from others run outside it and reach it only through its API
  with their own limited key (a plugin interface over the API, instead of the in-process `setup(loom)`).
- When MeshFu grants an app `loom:` scopes, MeshFu makes the matching limited key on that radio's Loom; the app never
  sees Loom's own token.

## New live events (version 2)

`checkin.overdue`, `duress`, `sweep.reply`, `geofence.enter`, `geofence.leave`, `aid.posted`, `permission.denied`, and
`app.changed`, each delivered only to callers with the matching scope.

## Who may switch optional permissions

- **Administrators** decide, for the whole server, which of an app's optional permissions are allowed at all. That is
  the ceiling: nobody can switch on what an administrator has not allowed.
- **Operators** may switch the allowed optional permissions on or off **for themselves only**: their own use of the app,
  not anyone else's. Each starts with the administrator's setting.
- What an app can do on a request is the smallest of three: the administrator's grants, the account's role, and that
  account's own choices.

## Rates

Written `rate=<count>/<period>`, with the period `s`, `m`, `h` or `d`; several limits together are separated by
commas, and all apply: `rate=1/m,6/h,30/d`.

- Counted with a token bucket for each app and scope: a burst up to the count, then refilled evenly over the period.
- Counted per app for everyone together, and per account as well (`per=account` adds a separate allowance for each
  account using the app; without it the app shares one allowance).
- **Rates by kind of link.** A slow radio link and an internet link are limited separately, because the same app
  may reach one Reticulum contact over LoRa and another over the internet. A rate can name the kind of link:
  `rate=lora:6/h,hf:3/h,ip:60/h`. The kinds are `lora` (and other LoRa-class radios), `hf` (HF and sound-card
  modems, packet radio), `ip` (the local network, the internet, I2P) and `other` (SMS, email, satellite). A rate with
  no kind applies to all. For a Reticulum radio, Loom decides the kind from the path the message will actually take:
  the slowest link on it, which Loom already measures before a large message.
- **Airtime on radios:** sending on a LoRa radio is also limited by airtime: `airtime=<percent>` of the radio's
  channel time over the last hour (for example `airtime=2%`). MeshFu works it out from the radio's preset and the
  message size before sending, and refuses what would go over. Networks without such a budget (Reticulum over the
  internet, email) ignore it. Not built yet: `airtime=` is accepted in a scope but not applied, so today only the counted rates limit sending.
- **Defaults** when an app asks for sending without saying how much: `lora` 6 an hour and 2% airtime, `hf` 3 an hour,
  `ip` 60 an hour, `other` 10 an hour (SMS and satellite messages can cost money). An administrator can lower what an
  app asks for, or raise it.
- **When a limit is reached:** HTTP 429 with `{"detail": ..., "code": "rate_limited"}`, `Retry-After`, and `RateLimit`
  headers saying what is left (built: 429 `rate_limited` with `Retry-After`; no `RateLimit` headers yet). Nothing is queued silently: the app decides whether to wait.
- Every refusal is counted on the stats page, so an app that keeps hitting its limit is visible.

## Precision of positions

Positions are made coarser on **one grid for every network:** Meshtastic's position precision, in which a position
keeps a number of bits. So a place blurred for an app matches what Meshtastic users already know, and a position can
never be shown finer to an app than the network that carried it allowed.

| Written as | Meshtastic bits | About |
|---|---|---|
| `exact` | all | as received |
| `50m` | 19 | 45 m |
| `100m` | 18 | 91 m |
| `200m` | 17 | 182 m |
| `400m` | 16 | 364 m |
| `750m` | 15 | 729 m |
| `1500m` | 14 | 1.5 km |
| `3km` | 13 | 2.9 km |
| `6km` | 12 | 5.8 km |
| `12km` | 11 | 11.7 km |
| `25km` | 10 | 23 km |
| `none` | no position | |

(Sizes as Meshtastic documents them; the same table is `GRID` in `meshfu/plugin_host/scopes.py`.)

- Any size in meters or kilometers is accepted and rounded **up** to the next coarser step, never finer.
- A blurred position is the **center of its grid square**, the same every time. It is never a random shift, which can
  be averaged away by asking many times.
- **Current position and trails are separate permissions.** `positions:read` gives where a node is now. Where it has
  been is `tracks:read`, which an app has to ask for as its own (normally optional) permission, so an app can show
  people on a map without being able to follow them.
- **How far back:** a trail grant says how far back it reaches, `since=<period>` (for example `tracks:read@all?since=24h`).
  On MeshFu's map, and in what apps are given to draw, a trail is colored by age: the newest points red (hot),
  fading through to blue (cold) for the oldest, with a small legend for the time span.
- **Asking a node where it is** sends a request over the mesh to that person's radio. It is not polite to do that
  unasked, so `positions:request` is granted only node by node, by name (no "all"), with a low rate, and only for
  nodes whose contact allows it (a setting on the contact, off at first).
- The same applies to this server's own position (`location:read`), to trails, to positions in messages and
  telemetry, and to exports made by an app.

## Cryptography that can change, and post-quantum

Every key, signature and encrypted item in the API and in files carries the name of its algorithm (for example
`"alg": "x25519"`, `"alg": "x25519+mlkem768"`), so algorithms can be added or replaced without a break. Where MeshFu
can choose, it uses **hybrid** post-quantum schemes: a classical algorithm and a post-quantum one together, so it is
never weaker than today if the newer algorithm turns out flawed. The standards are NIST's ML-KEM (FIPS 203) for key
exchange and ML-DSA (FIPS 204) or SLH-DSA (FIPS 205) for signatures. Details by place:

| Where | Today | Post-quantum step |
|---|---|---|
| Browser to MeshFu, server to server, apps' local socket (HTTPS) | TLS with X25519 | Hybrid X25519 + ML-KEM-768 key exchange, which current OpenSSL and browsers offer; switched on when the server's TLS library has it |
| Contacts and history at rest | AES-256 under a passphrase | Already strong against quantum computers (symmetric, 256-bit); no change |
| Messages kept while locked (sealed boxes) | X25519 | Hybrid X25519 + ML-KEM sealing; size does not matter on disk |
| Encrypted exports and backups | age with a passphrase or X25519 | age's hybrid post-quantum recipients, where the age version in use has them (to check) |
| Approved-plugin list, plugin approvals | Ed25519 | Ed25519 and ML-DSA together; both must check out |
| App keys | random secrets | Not affected (no public-key cryptography) |
| Reticulum over IP (Loom to Loom) | Reticulum's own X25519 and AES | An optional extra layer between Loom nodes only: a hybrid ML-KEM key, exchanged once over a fast link, wrapping message contents in LXMF's custom fields. Other Reticulum clients are unaffected. Not on LoRa: ML-KEM keys are over a kilobyte |
| LoRa (Meshtastic, MeshCore) | X25519 for direct messages, AES with a shared key for channels | Post-quantum public keys do not fit in a LoRa packet. The protection available is a channel key (AES-256) handed over in person (join cards, QR codes), which involves no public-key exchange to record and break later. MeshFu can say which conversations depend on public keys and which on keys shared in person |
| DMR | AES-256 keys loaded into radios | Already symmetric; no change |

The main threat this answers is "record now, decrypt later": traffic carried over the internet today, stored and read
once quantum computers can break X25519. So internet links come first, slow radio links where it fits.

## Never breaking the API

The promise already in API.md ("existing paths, fields and event names keep their meaning") becomes a set of rules
that a test enforces, and it covers every contract, not only the HTTP routes.

### The rules

1. **Add, never change or remove.** A route, field, event, topic or column, once released, keeps its name, type
   and meaning. A change in meaning is a new name. The API level goes up with every addition.
2. **Deprecated, still working.** Something replaced is marked deprecated in the reference, answers with the
   `Deprecation` and `Link` headers (RFC 9745) pointing to its replacement, and keeps working. The one exception is
   a security hole, which may be closed at once and is announced in the release notes. Withdrawing plugin
   interface version 1 is a deliberate, announced exception of this kind.
3. **Readers ignore what they do not know.** Clients must ignore unknown fields and unknown event types; MeshFu and
   Loom ignore unknown fields in requests (and say so in a `warnings` list, so mistakes are not silent).
4. **Lists of values are open.** Network kinds, roles, states, event names, alert kinds and scopes will grow;
   clients must handle a value they have not seen (show it, skip it), never fail on it.
5. **Identifiers are opaque strings,** never assumed to be numbers or a fixed length; identifiers that can collide
   across networks or servers carry their network (and, once servers sync, their server).
6. **Units are fixed and named.** Times stay seconds since 1970 (UTC), positions decimal degrees, distances meters,
   as now. A different unit is a new field with the unit in its name (`..._ms`, `..._dbm`).
7. **Asking, not assuming.** `GET /api/config` gains a `features` list (and, with version 2, the scopes a caller has),
   so clients check for a feature rather than compare version numbers.
8. **Errors keep their form.** `{"detail": "a sentence"}` stays; a stable machine-readable `code` is added, so
   clients (and translations of the sentence) never depend on its wording.

### What enforces them

- **A snapshot of the API** (the OpenAPI schema FastAPI already builds, plus the event list) is kept in the
  repository. A test compares the code with it on every change and fails on anything removed, renamed, retyped or
  made required. Additions pass and update the snapshot; [oasdiff](https://github.com/oasdiff/oasdiff) (Apache-2.0)
  can do the comparison.
- **Old clients in the tests:** recorded requests from each released version are replayed against the new server,
  and the official plugins are run against it.
- The same for Loom, which keeps an API level of its own under the same rules.

### Every contract, not only the routes

The same rules apply to:

- live events (`/ws`): the envelope stays, new types are added;
- the plugin object `meshfu` in the page, for each interface version;
- the Data feed's MQTT topics and payloads, web hooks (with their `X-Multimesh-Signature`
  header), and the IRC gateway;
- files: CSV exports only gain columns at the end; JSON exports, theme files, manifests and the instance export
  carry a `schema` version, and importers read every older version;
- Loom's API and its plugin interface; the RadioHead's and Pocket's interfaces to MeshFu.

### Designed in now, so they never need a break later

- **Paging:** new list routes take a cursor and a limit from the start; existing ones gain them as options.
- **Catching up after being offline:** `since` on lists and events, so phones, the Android app and other servers
  can sync only what changed; `ETag` on large reads.
- **Sending once:** an optional `Idempotency-Key` on sends, so a retry over a poor link never sends a message twice.
- **Long jobs** (exports, coverage runs, flashing, backups) as job objects with a status route, not long requests.
- **Files and attachments** through their own upload and download routes, never inside JSON.
- **Limits stated, not assumed:** each radio reports its own message size and rate limits, so new networks with
  different limits need no change to clients.
- **Rate limits told:** `RateLimit` headers (the IETF draft) on refused or slowed requests.
- **More than one server:** identifiers that leave room for a server ID, for when two MeshFu servers are kept in
  step.
- **Language:** message text and names are plain UTF-8 with no length assumed by clients; translations rely on codes.
