# API plan: permissions for each app (interface version 2)

Status: plan, 2026-12-09. Nothing here is built yet. It turns the roadmap's "Permissions for each app" into the API
that MeshFu, Loom and plugin authors will build against, so it is settled before the features that depend on it.

Guiding principle: nothing written by others gets the keys to the kingdom. Every app and plugin gets only what an
administrator granted it.

## Decisions

- Only administrators add plugins and apps, of any kind.
- Three kinds by origin:
  - **official:** written and shipped by the MeshFu project (built in, or included in `meshfu/plugins/`);
  - **approved third party:** written by others, checked by the MeshFu project at a given version;
  - **unchecked third party:** anything else.
- Approved third-party plugins show a notice before they are added: checked by the MeshFu project, but written and
  maintained by a third party, with a link to the official page of the project they come from and a standard warning
  about plugin safety. Unchecked third-party plugins show a stronger warning.
- **Interface version 1 is for official plugins only.** Its broad permissions (all messages, all nodes) stay
  available to them. Third-party plugins must be written for version 2, with fine-grained permissions. From the
  release that brings version 2, a third-party plugin written for version 1 is no longer run: the Plugin manager
  shows it switched off, with the reason and a link to the plugin guide. The release before says so in its notes.

## Who can call the API

| Caller | Signs in with | Gets |
|---|---|---|
| A person | an account session | the account's role: viewer, operator or admin (as now) |
| The server's own program token | `MESHFU_TOKEN` | administrator (as now); for the owner's scripts, never given to an app |
| An app or plugin | **its own app key** (new) | only the scopes granted to that app, and never more than the role of the account using it |

An app key is made by MeshFu when an administrator switches an app on, is shown to nothing but that app, and is
revoked when the app is switched off or removed. A page plugin never holds a key at all: its frame asks the page,
and the page checks the plugin's grants before calling the server.

```
Authorization: Bearer mfa_<app id>_<random>
```

Routes for administrators: list app keys and what each has used (`GET /api/apps`), change grants
(`PATCH /api/apps/{id}`), revoke (`DELETE /api/apps/{id}/key`). Changing grants takes effect at once.

## Scopes

Each route names its role (as now) **and** a scope. A request with an app key needs the scope; the check happens in
one place in the server, as the role check does now. The API reference gains a **Scope** column.

A scope is `area:action`, optionally narrowed with `@` and a target:

| Scope | Lets the app | Narrowed by |
|---|---|---|
| `radios:read` | see the radios and their state | radio |
| `radios:configure` | change a radio's settings | radio |
| `nodes:read` | read the node list | radio, network |
| `positions:read` | read nodes' positions and trails | radio; precision `exact`, `1km`, `10km` |
| `location:read` | read this server's position | precision |
| `messages:read` | read messages | radio, channel, room, contact, `direct` |
| `messages:send` | send messages | radio, channel, room, contact; a rate (messages per hour) |
| `packets:read` | read the packet log | radio |
| `contacts:read`, `contacts:write` | the contact manager | group |
| `history:read` | kept history | `dates` or `content`; contact, channel |
| `alerts:raise` | raise an alert (for safety plugins) | kind |
| `map:draw` | draw on the main map | |
| `maps:use` | plan routes, print and export maps | |
| `places:read` | look up stored place names | |
| `files:read`, `files:write` | files | a folder of the app's own, or a named shared folder |
| `internet:fetch` | reach the internet through MeshFu | host names (an allow-list) |
| `stats:read`, `logs:read` | the stats page and logs | subsystem |
| `loom:<scope>` | the same scopes on a Reticulum radio's Loom, plus `loom:pages-host`, `loom:propagation`, `loom:settings` | radio |

Examples: `messages:send@mt1/channel/3?rate=6`, `positions:read@all?precision=10km`, `internet:fetch@api.weather.gov`.

Never grantable to any app: accounts, the Plugin manager and app grants, server settings, backups and the instance
export, the program token, other apps' keys, passwords and encryption keys.

## Manifest, version 2

A page plugin keeps its header lines, with new ones. Example:

```html
<!-- name: Check-in board -->
<!-- api: 2 -->
<!-- version: 1.2.0 -->
<!-- author: Example Developer -->
<!-- license: MIT -->
<!-- project: https://example.org/checkin-board -->
<!-- requires: nodes:read messages:read@direct -->
<!-- optional: positions:read?precision=1km | show people on a small map -->
<!-- optional: messages:send@direct?rate=12 | send reminders -->
```

`requires` lists what the plugin cannot work without; each `optional` line is one permission and what it is for, which
the administrator may decline. An app that runs as its own program has the same fields in a `meshfu-app.json`, plus
what it needs from the machine: the folders it may use, the network hosts it may reach, and limits on processor and
memory.

In the plugin, `meshfu.granted()` returns what was granted, so it can switch off the parts it may not use. A call
outside the grants is refused with `permission_denied` (HTTP 403 with `{"error": "permission_denied", "scope": ...}`),
logged, and counted on the stats page; repeated attempts are shown to administrators.

## Adding a plugin: what the administrator sees

1. Name, version, author, license, and a link to the official page of the project it comes from.
2. Its origin: official; approved third party (the notice and the standard warning); or unchecked third party (the
   stronger warning).
3. What it requires, in plain words, and each optional permission with a switch, off until ticked.
4. Add, or cancel. Adding records the grants in the audit log.

An update that asks for more than was granted stays switched off until an administrator agrees. An update that asks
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

## Open questions

- How long app keys last before they are renewed (proposed: until revoked, renewed on each update of the app).
- Whether operators may switch optional permissions of an already-added plugin, or only administrators (proposed:
  administrators only).
- The exact form of rates and precision in scopes (above is a proposal).
