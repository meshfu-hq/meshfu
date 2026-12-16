# MeshFu architecture

MeshFu is one server program, run on the machine the radios are attached to, that serves a web page to any browser
on the network. Several people use it at once; everything it keeps is on the server, so unread counts and choices
are the same in every browser. It works with no internet connection, and anything that reaches the internet is off
until an administrator switches it on.

This page describes how it is put together. How to install it is in [CONTAINER.md](CONTAINER.md), the API in
[API.md](API.md), and plugins in [PLUGIN-HOST.md](PLUGIN-HOST.md) and [PLUGINS.md](PLUGINS.md).

## Overview

```
transports      radio drivers           core                     services                  clients
----------      -------------           ----                     --------                  -------
USB serial  \                        +-> packet log           chat, outbox, scheduler     web page
Bluetooth    > one driver process -> | event bus  ---------> nodes, telemetry, alerts     (REST + WebSocket)
TCP / HTTP  /   per radio            | SQLite store          bridges, TAK, gateway        other programs
MQTT, UDP  ---  (one driver API)     +-> location service    plugins                      (API, web hooks)
```

Source layout (`meshfu/`):

| Folder | Holds |
|---|---|
| `core/` | the database and its schema steps, the packet log, accounts, sessions and break glass, the airtime gate, channel lists, the lock, secrets, backups |
| `drivers/` | the driver interface (`base.py`), the process that runs one driver (`runner.py`), the host that watches those processes (`host.py`), and the demo radio |
| `services/` | everything after the drivers: history, contacts, bridges, web hooks, location, maps and layers, places, TAK, the gateway, voice bridges, incidents, upkeep |
| `plugin_host/` | plugin manifests, signatures, grants, the `ctx` interface, plugin processes |
| `api/` | the HTTP and WebSocket routes |
| `lang/` | the page's language files |

The page is in `web/` (TypeScript, Svelte, MapLibre GL, uPlot), built to static files in `meshfu/static` that the
server hands out; no Node.js runs at run time. Radio drivers and most features are plugins, in the
[meshfu-plugins](https://github.com/meshfu-hq/meshfu-plugins) repository.

## Radios

**One process per radio.** Each radio's driver runs in its own child process and talks to the core over a pipe in
one small message format. A driver that hangs, crashes or grows is stopped and started again alone; the server and
the other radios go on. What a driver writes to its error output is kept and shown to administrators.

**Declared capabilities.** A driver states what its protocol and its radio can do (reactions, waypoints, rooms,
remote administration, trace, flood scope...), and the page shows only that. A new kind of radio is a new driver
with its capability list, in a radio plugin, not a change to the core. Every kind of radio is switched on separately
(Settings, Server, Radio types); a new install has only Meshtastic switched on, and a kind that is off has no driver
processes. Reticulum asks for its license's conditions to be accepted first.

**The packet is the unit of record.** Every packet a radio hears or sends is written to a packet log first (bounded
per radio), with how it arrived (radio or MQTT), signal figures and hop data. Nodes, positions, messages, telemetry
and diagnostics are derived from that log, so packet lists, statistics, duplicates and routing findings are queries
over it.

**The airtime gate.** Every service that sends on the air goes through one gate per radio, so no feature can flood a
mesh. Automatic messages (rules, the gateway, plugins) have limits of their own on top.

**Transmitting under a license.** APRS sends only after two steps: a call sign, the person's statement that they
hold a license, and the switch. GMRS text (on a radio modem only) has its own steps: a GMRS call sign, a short station
name, the statement and the switch; texts of at most 40 characters ending "de <call sign>", one in thirty seconds,
nothing sent unasked. Station identification for radios used under a license, with a log of what each sent, is in
`services/station_id.py`.

## Store

SQLite, one file, with numbered schema steps that go both ways (each step has an up and a down; a step that has
shipped is never changed). Tables that grow are bounded and have retention settings. Secrets (channel keys, identity
keys, MQTT, room and repeater passwords, TAK certificates, web hook secrets, radio options) are sealed with a key file
readable only by MeshFu, never written to logs, and returned by the API only on the calls documented as returning
keys. Contacts and message history can also be locked with a passphrase ([LOCK.md](LOCK.md)). What is kept of each
conversation is set by its history level ([HISTORY.md](HISTORY.md)).

Everything MeshFu keeps is in its data folder. `meshfu backup FILE` and `meshfu restore FILE` (and a download under
Settings) copy the whole install; **Export instance settings** carries only the settings, with secrets encrypted by a
passphrase.

## Accounts

Three levels: viewer (read), operator (read and send, ask nodes, maps, print), administrator (radios, keys, bridges,
TAK, accounts, plugins, settings). Two more rank below viewer and are limited by the server: adult (the simple view)
and kid (the kids' screen) ([SIMPLE-VIEW.md](SIMPLE-VIEW.md)). The program token (`MESHFU_TOKEN`) acts as an
administrator named `api`. An audit list records who changed what.

**Break glass.** When no administrator or operator can be reached, a person at the machine runs `meshfu break-glass`,
which prints a one-time code, good for 15 minutes. Typed at the sign-in page, it opens a short session. Making and
using a code are both in the audit list, and administrators see a notice until they mark it reviewed.

## Going dark

One switch stops every transmitter MeshFu controls and every request to the outside: radios are disconnected,
sending fails with a message saying so, plugins' `ctx.fetch` and `ctx.connect` are refused, companion containers are
told to stop their transmitters, and the Plan and print plugin's planner reaches no other host. The go-dark report
lists what was stopped.

## Location

One service owns where the server is, from any number of sources at once: gpsd, an NMEA device (serial, TCP or UDP),
a radio's own GPS, a cellular modem through ModemManager (its GNSS, or the cell's position, marked as coarse), a
signed-in browser that offers its position while its page is open, another program (`PUT /api/location`), or a fixed
place. Each fix carries its source, time, accuracy and trust. The service picks the best fresh fix by an order the
administrator can change, falls back down the list, and says which source is in use. There is no position guessed from
the IP address.

## Maps

One map engine and one set of sources for every view. Sources: a tile server, MBTiles, PMTiles (file or address),
GeoTIFF and GeoPackage tiles, GeoPackage shapes, zipped shapefiles, FlatGeobuf, GML, DXF, TopoJSON, GeoJSON, KML and
KMZ, and vector map styles (MapLibre or Mapbox style JSON), whose tiles, fonts and icons are fetched through the
server and kept. Base maps for an area can be downloaded once (Regions). Tiles viewed are cached, so they work
offline.

Mesh layers: nodes, trails, waypoints, trace routes, sensors, incidents, TAK units, drawings, an MGRS grid, measuring.
Place names (US Census Gazetteer, GeoNames, and municipal boundaries where downloaded: `meshfu places fetch`,
`meshfu places bounds`) answer "where is this point" with the municipality it is inside, and fill message variables
such as `{municipality}`.

The route planner (BRouter-Web), saved routes and paper maps are the **Plan and print** plugin. Every request the
planner makes goes through MeshFu.

## TAK (SifuTAK)

SifuTAK is the name for MeshFu's TAK parts together (the bundle `tak`): TAK devices, TAK Server, the three server
management screens, TAK stress test, Video relay and Voice. MeshFu installs no TAK server. It connects to the one a
person has, and the management screens attach to a server that runs in containers on the same machine, by the
containers' names.

**TAK devices** (`takdevices`) is the server side: ATAK, iTAK and WinTAK connect straight to MeshFu, over TLS with
certificates made here (each device gets a package to import, or fetches it by QR code) or plain. Mesh nodes are
markers, channels and direct chats are TAK contacts, incidents are shown, and TAK units appear on MeshFu's map. What
is drawn on the map is sent to TAK as drawings and markers.

The stream follows the official TAK Server's behavior (`services/tak_route.py`):

- events about the connection itself (ping, protocol negotiation) are answered or dropped, never passed on;
- an event that names addressees goes to those devices only, matched exactly, never back to its sender; a chat that
  reached nobody returns to its sender as a delivery failure;
- a device that connects is given the newest report of every device connected at that moment; when one disconnects
  the others are told;
- an alert is repeated every three seconds until it is cancelled, and is also an incident in MeshFu.

Other doors, on the ports TAK apps look for:

| Port | What |
|---|---|
| 8087 | the stream, plain or TLS |
| 8443 (8080 beside a plain stream) | files between devices (`services/tak_api.py`, `tak_files.py`): upload, download with resume, the list of files kept for everyone; at most 100 MB a file and 1 GB together, kept 30 days. Missions (Data Sync) are answered here too |
| 8446 | certificate enrollment (`services/tak_enroll.py`): a device signs in with a name and a one-time password an administrator made, and gets a certificate in that name |

Every device certificate made here is remembered and can be revoked; a revoked one is refused on the stream and at
the files door, and a device connected with it is cut at once.

**Groups and roles** (`services/tak_groups.py`): up to 256 groups and 256 roles. A device is a member of a group by
its certificate name, uid or callsign, with a direction (send, receive or both) and a role. An event reaches another
device only through a group where the sender sends and the receiver receives, and the sender's role allows that kind.
A device in no group is in Everyone.

**Uplink** (`services/tak_uplink.py`): while MeshFu is connected to an outside TAK server as one of its users, it keeps
serving its own devices. An administrator gates what passes each way (positions, markers and drawings, chat for
everyone, alerts, what plugins show, MeshFu's mesh nodes); private chat, file offers and control events never pass.

**Plugins** take part through `ctx.tak_devices`, `tak_put`, `tak_drop`, `tak_say`, `tak_file` and the `tak` event
([PLUGIN-HOST.md](PLUGIN-HOST.md#the-server-part)): a plugin describes a thing in plain values and MeshFu makes the
event, so nothing a plugin shows can pass for a device, an alert or someone else's chat line.

**Voice and video.** Mumble (Voice) and MediaMTX (Video relay) run from their makers' published images, in containers
named `mumble-server` and `mediamtx`. MeshFu marks the containers it made with the label `com.meshfu.made` and never
starts, stops, replaces or removes a container of the same name that it did not make. These need the Full container
setup (the Docker socket).

## Provisioner

A built-in feature (`services/provision.py`) that hands a device what it should know, and never what it runs: no
firmware is written. A kit bundles channels from the key library, a mesh role, region and preset, a TAK server with
team and role, and offline map files. From a kit: a printed sheet with QR codes (one sets every channel in the
Meshtastic app, one enrolls a TAK device, one per map file, one for MeshFu), or the kit written straight into a radio
connected to the server. Map files and TAK packages are fetched through links that need no sign-in and end after a
day. A sheet holds keys: making one is logged, and the sheet says so on its face.

## Plugins

Plugins are folders with a manifest, signed, and granted scopes one by one by an administrator. Official plugins run
inside MeshFu in standard mode; every other plugin runs in a process of its own, as a user of its own when MeshFu runs
as root, with no network unless granted. A plugin can bring a server part, a page part, a one-file screen, a radio
driver, or a companion container. See [PLUGIN-HOST.md](PLUGIN-HOST.md).

A few features are built into MeshFu and switched on and off like plugins: the SifuTAK members above, Node groups and
the Provisioner (`BUILT` in `services/plugins.py`).

## Languages

Screens are written in English; the page swaps sentences where they are shown (`web/src/lib/translate-dom.ts`), and
plugin frames get a copy of the same translator. Language files in `meshfu/lang/`: Spanish, French, and English (UK,
Canada, Australia), which hold only the sentences spelled differently and fall back to US English.
`tools/lang/strings.py` lists every sentence for a translator; `tools/lang/pack.py` makes a language file from a
translated list. What people wrote is marked `translate="no"`. Dates are YYYY-MM-DD in every language; units are
chosen separately.

## Server-wide settings

`services/upkeep.py` holds the settings that belong to the install rather than to a person, in Settings (Server,
Upkeep and alerts, Data): radio types, the log, scheduled adverts, home positions, retention and limits, operational
alerts and the call sign watchlist, blocked nodes, the MECP options, export and merge, the support bundle, and About.
Everything is off or harmless until set. Settings at start are environment variables `MESHFU_<NAME>`
(`meshfu/config.py`).
