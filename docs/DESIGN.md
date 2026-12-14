# MeshFu: design of a web-native mesh client

> **Status, 2026-12-12.** The design of 2026-12-04, agreed in outline (section 11), with dated additions to
> 2026-12-06, kept for the record. Since 0.99 the radio drivers and most features are plugins in the meshfu-plugins
> repository, and interface version 1 (a plugin as one HTML file) is removed; module paths below are as they were
> then. The API and the settings names are MeshFu's own. The present is described in [PLUGIN-HOST.md](PLUGIN-HOST.md),
> [PLUGINS.md](PLUGINS.md), [API.md](API.md) and [CONTAINER.md](CONTAINER.md).

## 1. What this is

One server program, run on the machine the radios are attached to, that serves a web page to any browser on
the network. It combines:

1. everything Multimesh does today;
2. every feature of Mesh Client (Colorado-Mesh/mesh-client v6.14.0), rebuilt for the web;
3. a location service that takes position from every kind of source, including a built-in cellular modem;
4. the route planner ("Hiking maps and routes") and the Map printer, as parts of the same map;
5. paper printing, and export of map segments for users and TAK participants.

It is written fresh. Nothing is ported line by line from Mesh Client (TypeScript, Electron) or carried over
unexamined from Multimesh. Multimesh's API is kept wherever the new design can honor it, so the TAK bridge and
other programs keep working.

License: GPL-3.0-only, as Multimesh. Mesh Client is GPL-3.0-or-later, so its behavior and its documented wire
formats can be followed freely.

## 2. Requirements carried from Multimesh (all kept)

- Runs as a server; several people use it at once from browsers, phones included. No desktop install.
- Any number of radios at once, several of one protocol included. Stored data never mixes between radios.
- One map and one inbox across radios; side-by-side panes; any pane in its own tab.
- Bridges between private channels of different networks, with key checks, loop protection and rate limits.
- Per-channel map privacy: a node is shown only where it said it is on the chosen channel.
- A node's position can be corrected by hand; names, colors, notes and "one of mine" marks.
- Linked people (one person, nodes on several networks).
- Key library; a channel written to several radios; QR codes for each network's own app.
- Backup and restore of a radio, in chosen parts.
- USB transceiver protocol switch at "Add radio".
- State kept on the server: unread counts and choices are the same in every browser.
- Documented API, live event feed, web hooks. A demo radio for use without hardware.
- Works with no internet. Anything that reaches the internet is off until switched on and says what it sends.

## 3. Architecture from first concepts

```
transports      protocol drivers        core                     services                  clients
----------      ----------------        ----                     --------                  -------
USB serial  \                        +-> packet log           chat, outbox, scheduler     web page
Bluetooth    > one driver process -> | event bus  ---------> nodes, telemetry, alerts     (REST + WebSocket)
TCP / HTTP  /   per radio            | SQLite store          bridges, MQTT, TAK gateway   other programs
MQTT broker --- (same driver API)    +-> location service    diagnostics, maps, print     (API, web hooks)
```

**3.1 One driver process per radio.** Each radio's protocol library runs in its own child process and talks
to the core over a local pipe in one small message format. A driver that hangs or leaks (as the Meshtastic
library did on one server, reaching about 7,000 threads) is seen by its resource use, killed and restarted
alone; the server and the other radios go on. Limits per driver: threads, open files, memory, reconnect rate
with back-off.

**3.2 The packet is the unit of record.** Every packet a radio hears or sends is written to a packet log
first (bounded per radio), with how it arrived (radio or MQTT), signal figures and hop data. Nodes, positions,
messages, telemetry and diagnostics are all derived from that log. Multimesh stores only the derived rows,
which is why it cannot show a packet list, statistics, duplicates or routing findings; with the log these are
queries, not new plumbing.

**3.3 One driver interface, declared capabilities.** A driver states what its protocol and its radio can do
(reactions, waypoints, rooms, remote admin, trace, flood scope...), and the page shows only that. Adding
Reticulum or MeshCom later is a new driver and its capability list, not a change to the core.

**3.4 Event bus and services.** Everything after the drivers is a service that reads events and may ask a
driver to send: chat (with a stored outbox, retries and schedules), bridges, MQTT, the TAK gateway, alerts,
web hooks, diagnostics. A service can be disabled whole. A service that sends on the air goes through one
airtime gate per radio, so no feature can flood a mesh.

**3.5 One store.** SQLite, one file, with numbered schema steps that can be undone one step (Mesh Client's
cannot). Bounded tables with retention settings. Secrets (channel keys, identity keys, MQTT, room and repeater
passwords, TAK certificates) are stored encrypted with a key file readable only by the service account, never
written to logs, and returned by the API only on the calls documented as returning keys.

**3.6 People and rights.** Because it is a shared web page, it has accounts with three levels: read only;
operator (chat, ask nodes, map, print); administrator (radio settings, keys, bridges, TAK, accounts). One
shared password remains possible for a single-user box. An audit list records who changed a radio.

**3.7 The page.** A single-page app built to static files that the server hands out; no Node.js at run time.
Written in TypeScript with a component framework and one map engine used by every map view. The current page
is 2,100 lines of hand-written JavaScript in two files; at Mesh Client's size (about 60 panels) that will not
hold. It installs to a phone's home screen and works on a narrow screen. Browser notifications and sounds as
today.

**3.8 Stack (recommended).** Server: Python 3.11+, asyncio, FastAPI and uvicorn, as Multimesh, because the
`meshtastic` and `meshcore` libraries and Multimesh's Bluetooth code are written in Python.
Page: TypeScript, Svelte, MapLibre GL (the planner's tiles are vector tiles), charts with uPlot. Tests: pytest
for the server with a replay of recorded packet logs; Playwright for the page.

## 4. Location service

One service owns "where is this box", from any number of sources at once:

| Source | How |
|---|---|
| GPS receiver | gpsd (as today) |
| NMEA device | serial port, or NMEA over TCP/UDP (a marine or vehicle GPS, a phone app that shares NMEA) |
| A radio's own GPS | the position the attached radio reports for itself |
| Built-in cellular modem | ModemManager: the modem's GNSS where it has one; otherwise the cell-tower position (coarse, marked as such) |
| A browser | a signed-in phone or tablet can offer its own position to the server, while its page is open |
| Another program | `PUT /api/location` (kept from Multimesh) |
| Fixed place | coordinates, an address, MGRS, a map click; saved named places |

Each fix carries its source, time, accuracy and a trust level. The service picks the best fresh fix by a
priority order the administrator can change, falls back down the list, and says which source is in use. Users
of the fix: the map, "keep this radio's position set to the server's", the TAK gateway's own marker, distance
and bearing, routing checks (which pause when the position is not trusted). An internet-based guess from the
IP address, which Mesh Client offers, is left out: it is wrong for a box on a cellular link and it calls out.

## 5. Maps, planning, printing, export

One map engine and one set of map sources for every view (radio maps, the combined map, planner, print
preview, TAK units).

- **Sources:** the local tile server (street map and overlays, where one is installed), MBTiles files,
  XYZ addresses, USGS/CanTopo sheets where present. Internet sources are opt-in. A cache for tiles viewed.
- **Mesh layers:** nodes, trails (1 hour to 7 days), waypoints, routes of trace requests, sensors, emergency
  incidents, TAK units, imported GeoJSON / KML / KMZ, MGRS grid, measuring, line-of-sight profile from stored
  elevation data.
- **Planner:** routes are planned on the same map with the BRouter engine already running beside the tile
  server (by road, by trail), with pins, stops and GPX in and out. The present planner page is the third-party
  BRouter-Web with our additions; its engine and data are reused, its page is not. "Send to device" (route to
  an M9, waypoints to other Meshtastic devices) moves in, and can use a radio attached to the server as well
  as Web Bluetooth or a cable from the browser.
- **Printing:** the Map printer's renderer (headless QGIS: UTM grid, declination, sheet lettering kept clear)
  becomes an optional print worker with a job queue. From any map view: print this view or this route at
  1:24k / 1:50k / 1:100k to PDF, and send the PDF to a paper printer through CUPS on the server.
- **Export of map segments:** cut the chosen area and zoom range out of the local sources into a file a
  person can carry: MBTiles for phone map apps and ATAK, a PDF or GeoPDF, GPX/KML for the routes and pins.
  For TAK participants the gateway wraps the files as a TAK data package and can offer it to connected
  clients. (Which formats current ATAK, iTAK and WinTAK import is to be confirmed on real clients.)

## 6. TAK

The gateway becomes a service inside the server: it serves Cursor on Target to TAK clients directly and can
relay to an outside TAK server; it makes certificates and the client data package; mesh nodes are markers,
channels and direct chats are TAK contacts, emergency incidents are shown; TAK units appear on our map. The
rules of `multimesh-tak` carry over: everything opt-in per radio and channel, nothing goes round twice, a
rate limit toward the mesh. The separate `multimesh-tak` bridge keeps working against the kept API until the
built-in gateway replaces it.

## 7. API

(Superseded 2026-12-05: the API is MeshFu's own, see section 12 and [API.md](API.md).)

- `/api/...` paths, the row shapes and the `/ws` event names of Multimesh's `docs/API.md` are version 1 and
  are kept. Where the new design cannot honor one, the difference is listed in the API document.
- New features add paths in the same style. Mesh Client's small local API is not copied.
- The `multimesh-tak` test suite and a recorded session of the present page are run against the new server as
  the compatibility check.
- A one-time importer reads a Multimesh data folder (radios, nodes, messages, key library, people, bridges).

## 8. Feature map and order of building

Each phase ends with something usable before the next starts.

| Phase | Contents | Mesh Client areas covered |
|---|---|---|
| 0. Foundation | Repository, driver host, packet log, store, accounts, kept API, page shell, Meshtastic and MeshCore drivers, importer. Ends at what Multimesh does today. | Connections, multi-radio |
| 1. Chat | Reactions, replies, mentions, outbox with resend, long-message splitting, drafts, mute, pin/star/archive, search, scheduled sends and broadcasts, quick responses, export, word filter | Chat |
| 2. Nodes and radio tools | Node detail, health score, filters, groups, watch, block, exports; telemetry and environment charts; Meshtastic remote admin, store-and-forward, key verification, waypoints, channel links; MeshCore rooms, repeaters, remote command line, trace, flood scope, contact settings; full settings pages for both | Nodes, telemetry, configuration, protocol tools |
| 3. Location and maps | Location service (section 4); map sources, layers, overlays, measuring, grid, line of sight; planner | Map, position |
| 4. Print and export | Print worker, paper printing, map segments, TAK data packages | (ours) |
| 5. Diagnostics | Packet list, statistics, signal histograms, peer graph, routing findings, congestion, noise floor, log page | Diagnostics, RF |
| 6. MQTT | Meshtastic and MeshCore brokers, profiles, radio/MQTT duplicate marking, sending without a radio | MQTT |
| 7. TAK and emergency | Built-in gateway (section 6); structured emergency messages and incident page; team roster | TAK, EMCOMM, roster |
| 8. Further protocols and extras | Reticulum and MeshCom drivers; firmware flashing from the browser (our existing flashers); wardrive, site planner, live traffic map; weather layers; languages; offline translation and summaries | The rest |

Phase 8 items are in scope ("all features") but last, because each is separable and several need a decision
of their own (MeshCom needs an amateur license; summaries need a local model; weather calls the internet).

## 9. What is deliberately different from Mesh Client

- Server and browsers, not one desktop window: tray icon, OS keyring, auto-update and "keep computer awake"
  become, respectively, browser notifications, the server's encrypted store, the package manager, and nothing.
- Several radios per protocol, where Mesh Client holds one.
- No feature calls the internet unless switched on; link previews, GIF loading and the IP-based position are
  off or left out.
- Schema steps can be undone.

## 10. Risks

- **Size.** Mesh Client is about 4,700 files after nine months of fast releases. Phases 0 to 3 are the core;
  the rest is long.
- **Untested hardware paths.** Multimesh's README lists what has never been tried on a real radio; that debt
  comes along and phase 0 should pay it.
- **Protocol libraries.** The thread leak that prompted 3.1 was in or around the Meshtastic library; process isolation
  contains such faults, it does not cure them.
- **Print worker weight.** The QGIS image is large; it stays optional so a small box can run without it.
- **Moving target.** Mesh Client ships weekly; "all its features" is pinned to v6.14.0.

## 11. Decisions (2026-12-04)

1. **Name:** MeshFu; package and command `meshfu`. The settings keep Multimesh's
   `MULTIMESH_` names so an existing settings file still works. (Superseded 2026-12-05: settings are written
   `MESHFU_<NAME>`; the `MULTIMESH_` names are still read.)
2. **Stack:** agreed (Python server; TypeScript, Svelte and MapLibre page).
3. **Accounts:** three levels, agreed, plus **break glass**: when no administrator or operator can be reached,
   a person at the machine runs `meshfu break-glass`, which prints a one-time code (valid 15 minutes). Typed at
   the sign-in page it opens a short session (operator by default, 30 minutes). Making and using a code are
   both in the audit list, and administrators see a notice until they mark it reviewed.
4. **Phase order:** agreed. Summaries and translation are the very last step and lowest priority; the only
   way to run them here is an outside AI service through its API, so they stay off until that is decided.
5. **Home:** a small server (a Raspberry Pi 5 class machine) that runs the radios, this program and a
   TAK server together.

## 12. Built so far

A working prototype (2026-12-04).

Decided 2026-12-05: **the API is MeshFu's own.** It started from Multimesh's paths, but it no longer has to stay
compatible with them; programs written for Multimesh are brought across as plugins instead. Settings are written
`MESHFU_<NAME>` (the older `MULTIMESH_<NAME>` is still read). Gaps are filled with plugins first.

Decided 2026-12-05: **everything is built with the TAK server in mind.** Whatever MeshFu knows that has a place or
a time (nodes, waypoints, incidents, routes, tracked trails, places, weather warning areas, files) must have a
sensible way to reach TAK users and to come back from them; a new feature says how it does that, or why it does not.

Decided 2026-12-05: **plugins reach across views where it makes sense.** A plugin is not only its own pane: it can
put a status on the top bar (a running timer), draw on the main map, add map layers, and offer options both in the
Plugin manager (all of them) and in its own pane (the quick ones). New places for plugins to appear (chat actions,
node details, the map's context menu) are added in the same spirit. **Existing tools are used where they fit**
rather than writing from scratch, especially ones with their own add-on systems.

Added 2026-12-05, second round:
- **Built-in plugins** with a part on the server that answers only while the plugin is on. **Plan and print** is
  now one (routes, paper maps, map segments, sharing to users and TAK). **Weather** is another: rain radar on the
  map (United States NEXRAD or a world radar) and the US warnings in force, fetched by the server so that devices
  which reach only the server still get them. It starts off; it was then the only part that fetched from the
  internet. (Since 0.99 both are plugins in the meshfu-plugins repository, `plan` and `weather`.)
- **Place names** kept on the machine (`services/places.py`): Census Gazetteer for the United States, GeoNames
  cities for the world, fetched once from the Admin pane (Place names) or with `meshfu places fetch`. The **Municipalities**
  plugin (the municipality locator) uses them, and a quick response's `{municipality}` and `{admin}` are filled from them.
  The nearest place's center is the wrong answer near a boundary, so the service also keeps **municipal boundaries**,
  one administrative division at a time (the US Census Bureau's cartographic boundary files, read without any
  library; Admin, Place names, or `meshfu places bounds VT`). Where they are here, "where is this point"
  (`GET /api/places/at`) answers with the municipality the point is inside, and says which of the two it did.
  Plugins got `places` and `map` (draw on the main map).
- **Phone app:** the page installs to a home screen (manifest, icons, a worker that keeps the page's own files so
  it opens without the server and says so). Needs https, as browsers demand. Two-finger zoom works on the map and
  the Radar plugin; the page itself may be zoomed.
- **Backup of the install:** `meshfu backup FILE`, `meshfu restore FILE`, and a download under Admin.
- **Reticulum Navigation** (was Reticulum files and pages; a built-in plugin; the driver's part is in `drivers/reticulum_driver.py`; since 0.99
  a core screen, and the driver is in the meshfu-plugins repository, `radio-reticulum`): files
  sent and received as message attachments (512 KB at most, saved as they came, never opened by the page); the text
  pages that Nomad Network nodes serve, read through a small reader that keeps only headings, emphasis, colors and
  links to other pages and files; and a node that holds messages for peers that are away (choose one, collect
  now, messages that cannot be handed over directly are left there). Voice was not built then.
- Still to do from the list: Reticulum voice; languages; link previews; a cell-tower file;
  sending a route file to a handheld from the browser; MeshCom; translation and summaries (last). (Since built:
  Reticulum voice, languages, MeshCom.)

Added 2026-12-05:
- **Plugins** (`services/plugins.py`, `plugins/`, `docs/PLUGINS.md`; the `plugins/` folder is gone): small apps in one HTML file each, shown in a
  locked frame with no network; what a plugin may read or send is listed in its header and checked by the page.
  Five ship with MeshFu: Nearby, Radar, Trip, Signal log, Stopwatch and timer. An administrator adds, switches and
  removes them under Admin. A plugin has no part that runs on the server.
  (Since 0.99 a plugin is a folder with a manifest, loaded by `plugin_host/`, and may have a server part; these five,
  with Municipalities, are plugins of kind `frame` in the meshfu-plugins repository, shipped in the Super pack. The
  single-file form described here is no longer loaded: `docs/PLUGINS.md`.)
- **Page layout:** the main navigation is a bar on the left that folds to icons (a drawer on a phone); the top bar
  keeps the items the user pinned there, the position, alerts and the account, always in view.
- **Appearance** (kept per browser): light, dark, night (red on black) and high-contrast themes, a highlight
  color, text size, radio colors, the order of the left bar, what is on it and on the top bar, and the side the
  lists sit on.
- **Tracking:** nodes can be marked as tracked; their trails (1 hour to 30 days) are drawn in the node's color with
  distance and point count, a tracked node can be followed on the map, and its trail saved as GPX. Trails of every
  node can be shown at once.

Server (`meshfu/`, as it was then; since 0.99 the Meshtastic and MeshCore drivers and `maps.py` are in the
meshfu-plugins repository, `radio-meshtastic`, `radio-meshcore` and `plan`):
- `core/`: the database with schema steps that go both ways and the packet log; accounts at three levels with
  break glass and an audit list; sending through the airtime gate; channel lists.
- `drivers/`: one process per radio, watched and restarted; Meshtastic and MeshCore; a simulated radio. Messages
  (with replies and reactions on Meshtastic), channels and keys, settings, the radio's buttons, asking a node,
  contacts, backup and restore.
- `services/`: key library with QR codes, bridges, web hooks, the location service (GPS through gpsd, NMEA,
  cellular modem, a radio's own GPS, a signed-in device, a fixed place), routes and paper maps and map segments
  (`maps.py`), the TAK gateway (`tak.py`).
- `importer.py`: brings a Multimesh data folder across.
- `api/app.py`: Multimesh's API paths, plus new ones for accounts, audit, packets, location offers, routes,
  printing, exports and TAK.

Page (`web/`, built into `meshfu/static`): setup and sign-in; map with node list, trails, per-channel view, the
server's marker and TAK users; inbox and chat with replies, reactions, search and export; plan and print; links
(bridges, TAK, people); packet monitor; radio management (channels, key library, settings, backups, buttons);
node details with corrections, questions and charts; location; accounts and audit; alerts.

Added since: Bluetooth scan and pairing, USB transceiver switching, serial device list; health
findings, statistics and hop rings from the packet log; channel keys, web hook secrets and radio options sealed
at rest; messages sent later or repeating, quick responses, drafts; Meshtastic over MQTT as a kind of radio; TAK over
TLS with certificates made here, a package per device, clients relayed to each other, chat with the shared room;
waypoints; store-and-forward catch-up; MeshCore repeaters and room servers (sign-in, state, neighbors, command
line, clock, flood scope); emergency reports (MECP) with the incident list, alarms and map markers.

Then: side-by-side panes with any pane in its own browser tab; another Meshtastic node's settings read
and written through a radio; a route's stops shared as waypoints; an unanswered MAYDAY or URGENT sent again for
about an hour; presence and "message all" for linked people; a first Reticulum driver (LXMF messages and
announces through a Reticulum node's TCP port).

Not built, and why (2026-12-05; since built: MeshCom, weather layers, languages, and Reticulum voice, files, pages and
propagation nodes):
- MeshCom: needs an amateur radio license to use and a callsign to test with.
- Firmware flashing: the existing browser flashers already do this; it is not repeated here.
- Sending a route file to a handheld over a cable or Bluetooth from the browser: belongs with the firmware work.
- A tower database to turn a modem's cell into a place: needs a data set chosen and stored on the box.
- Internet weather layers, link previews: they call the internet, against the offline rule; not started.
- Languages: every sentence on the page would have to be moved into language files; not started.
- Translation and summaries: last, and only through an outside AI service once one is chosen.
- From Mesh Client's Reticulum side: voice, files, Nomad Network pages, propagation nodes.

### Added 2026-12-05: drawings to TAK, more map formats

- **Drawings and TAK.** What is drawn on the map (areas, lines, marks, and a pin shared with everyone) is sent
  to TAK as drawings (`u-d-f`) and spot markers (`b-m-p-s-m`), sent again every ten minutes so that it does not
  expire, and deleted in TAK when it is deleted here. Drawings, rectangles, circles and markers made by TAK users
  are kept while current and shown on the map, read-only. One switch under Sharing turns the sending off.
- **Map formats.** Read with existing tools (optional packages, extra `maps`): PMTiles as a file or from a web
  address (`pmtiles`), GeoTIFF and GeoPackage tiles (`rio-tiler`, GDAL), GeoPackage shapes, zipped shapefiles,
  FlatGeobuf, GML, DXF and TopoJSON (`fiona`, GDAL). Vector tiles (MBTiles or PMTiles) are drawn plainly from the
  layer names they list. A vector map style (MapLibre or Mapbox style JSON, by address or as a file) becomes a
  base map: its tiles, fonts and icons are fetched through the server and kept, like every other layer, and a
  style may name a tile file already on the server (`mbtiles://name`, `pmtiles://name`).
- **Languages (2026-12-05).** Spanish and French packs ship in `meshfu/lang/` (about 2,400 sentences each: the
  page, what the server says, the shipped plugins). Screens are still written once, in English: the page swaps
  sentences where they are shown (`web/src/lib/translate-dom.ts`), and plugin frames get a copy of the same
  translator. `tools/lang/strings.py` (with `web/tools/svelte-strings.mjs`) lists every sentence for a
  translator; `tools/lang/pack.py` makes a language file from a translated list. What people wrote (messages,
  names) is marked `translate="no"` and left alone. Dates stay YYYY-MM-DD in every language.
  English (UK), English (Canada) and English (Australia) (2026-12-11) hold only the sentences spelled differently
  (colour, centre, licence; -ise in the UK and Australia, -ize in Canada) and fall back to US English for the rest;
  `tools/lang/english_variants.py` makes them from the sentence list with a reviewed word list that never touches
  names, `{fields}`, addresses or code (`tools/lang/english_variants_review.md` lists every sentence with meter,
  center, license, program, dialog or tire and why). Until a language is picked under Look, the browser's own
  languages choose one. Numbers, sorting and zone names follow the chosen language; units are chosen separately.
- **TAK management plugin (2026-12-05).** `services/takadmin.py`, off by default, administrators only: for TAK
  servers that run on the same machine in containers, service controls (status, start, stop, restart, logs),
  onboarding (users with a password and an enrollment QR code; client certificates and their data packages;
  administrator rights; revoke), and maintenance (version, connected devices, sizes, backup). The official TAK
  Server is managed through its own tools inside its container; OpenTAKServer is started, stopped and watched.
  Names are checked against a strict pattern and passed as separate arguments, the container tool is one of a
  fixed list, and passwords go in on standard input. MeshFu's TAK Server client covers enrollment, the stream,
  groups, missions, and drawings stored by the server.

### Plan (2026-12-05)

- **Plan and print moves to brouter-web.** The planner is to be rebuilt on brouter-web, which already has what is
  wanted (profiles, trails and paths, links between them), with the map printer beside it, as one MeshFu plugin.
  A working brouter-web and map printer on another machine are the reference for what to rebuild.
- **Containers and an installer mode.** MeshFu itself is to run as a container. An installer mode then guides the
  choice of TAK server by the machine's resources, fetches and configures FreeTAKServer or OpenTAKServer, builds
  the official TAK Server, or is pointed at a server that already exists.

## Server-wide settings (2026-12-05)

`services/upkeep.py` holds the settings that belong to the install rather than to a person, shown to administrators as three
sections of Settings (Server, Upkeep and alerts, Data): radio types on and off, the log (memory, and a file on request),
scheduled adverts, saved home base positions, retention and limits, operational alerts and the callsign watchlist, blocked
nodes, the MECP options (button, Incident Command standing alarm, ignored senders, incident log export, rebroadcast bridge),
export and merge, the debug snapshot and support bundle, the clears, and About. Everything is off or harmless until set. The
only things that transmit are a scheduled advert (never at once, flood no more often than every 6 hours) and the rebroadcast
bridge (one copy per report per chosen channel, not again within 15 minutes). A tray icon, keep-awake, window memory and
self-update belong to a desktop app and have no counterpart here.

## Games (2026-12-05)

Three plugins on one service (`services/games.py`; since 0.99 the `games` plugin in the meshfu-plugins repository) and one screen: tic-tac-toe, checkers, chess, each a game between this
radio and one other node by direct message. Tic-tac-toe follows the published message format of the Mesh-Tac-Toe app
(SpecFive.com, GPL-3.0) so either side may use that app. The same maker's checkers and chess apps have published no
format, so those two use MeshFu's own lines (`CHESS 3 g1f3`, `CHECKERS 1 11-15`) and play MeshFu to MeshFu; if a format
is published later it becomes a second dialect of the same service. Nothing is sent except when a person acts. Chess
rules come from python-chess (optional extra `games`).

## APRS, SMS and Iridium as radio types (2026-12-05)

Three more radio types, each a driver like the others, so chats, the map, bridges, the bulletin board and TAK treat them
as they treat a mesh radio. APRS (`aprs:is:` the internet service, `aprs:kiss:` a modem such as Direwolf) is receive-only
unless a call sign is given and sending is switched on, and then sends only messages and their acknowledgements. SMS
(`sms:mm`) drives a cellular modem through ModemManager's mmcli; a phone number is a node. Iridium (`iridium:serial:`)
drives a RockBLOCK-family modem; it has one conversation, with the gateway, and never starts a session that costs a
credit by itself unless a timer is set. A MeshSat-style gateway is a bridge between a private mesh channel and one of
these: the Iridium gateway channel and the SMS group channel (the allowed numbers as one channel) can each be one end of
a bridge. APRS is not offered as a bridge end: passing other people's traffic onto amateur frequencies is the licensee's
responsibility and is left out. (Since 0.99 each is a radio plugin in the meshfu-plugins repository.)

## Plan and print in three modes (2026-12-05)

- **Route planner:** BRouter-Web itself, served by MeshFu at `/planner/` behind the sign-in (`services/planner.py`; since 0.99 in the `plan` plugin). The
  build is a folder in the data folder, not part of MeshFu. Its configuration is written by MeshFu for each visit, and
  every request it makes (route engine, tiles, routing profiles, place search, its print button) goes through MeshFu, so
  nothing in it reaches another host by itself and go dark covers it.
- **Saved routes:** what the planner shows is saved as a route (the engine is asked for the path exactly as the planner
  asked), with the planner's own description of it kept beside it. A saved route can be opened in the planner again and
  saved as changed; it keeps its number. A route is the pre-render: it is what gets drawn on a printed map, sent to
  devices as waypoints, exported as GPX, KML or a TAK package, and followed with guidance.
- **Map printer:** a mode of its own: the area in view at a chosen scale, with or without a saved route drawn on it.
- The earlier simple planner stays under "Saved routes and guidance" for straight-line routes and for servers without
  a BRouter-Web build.

## Public page (2026-12-05)

A plugin, off by default: one read-only page at `/public/<link>/` for people with no account, to link to or to frame in
another site (`services/public.py`; since 0.99 the `public` plugin in the meshfu-plugins repository). It shows only what an administrator chose (nodes: none, ours, all; positions rounded,
1 km unless changed; names or not; chosen bulletin boards) and never messages, channels, the home base, notes or signal
details. The link is a long random word; a new link ends the old one. The page is a single file with no outside parts and
a strict content policy; the map behind the nodes is the server's own, handed out only through the link.

## Automation (2026-12-05)

A plugin, off by default (`services/automation.py`; since 0.99 the `automation` plugin in the meshfu-plugins repository): rules of the form "when ... then ...", named circular areas
(geofences) and notification addresses for the outside world through Apprise (optional extra `notify`). It covers what
the MeshDash directory offers as separate plugins: automatic replies, welcome messages, geofence alerts, battery alerts
and forwarding to phones. The limits are part of the design: no rule fires on MeshFu's own traffic or on another
feature's commands, an answer goes only to the sender, a sent message goes only to a private channel or one node, each
rule rests at least a minute, sends pass the airtime gate, and nothing leaves while dark. Notification addresses are
sealed and never returned to the page. Node ignore is the Blocked nodes setting; quiet-node alerts are the operational
alerts; both feed rules through "the server raises an alert".

## MeshFu as a container (2026-12-05)

`Dockerfile` builds the page and the server into one image that runs as an unprivileged user with everything it keeps in
`/data`; `compose.yaml` is the example to edit and `docs/CONTAINER.md` says what each feature needs from the machine
(host networking, serial devices, the host's message bus for Bluetooth and SMS, the Docker socket for TAK management).
The installer mode (choosing a TAK server by the machine's resources, fetching and configuring it) is the next step and
is not built. (Built 2026-12-05 and 2026-12-06, see below. Since 0.99 `compose.yaml` runs MeshFu as root inside the
container, with most capabilities dropped; see CONTAINER.md.)

## TAK installer, and one folder that moves (2026-12-05)

(The TAK installer was removed on 2026-12-12, see "No TAK installer" below. This section is kept for the record.)

`services/installer.py`: after first-run setup an administrator is asked once whether they want a TAK server; the same
screen ("TAK installer") is there later. It reads the machine (cores, memory, disk, container tool, ports in use),
suggests the fullest kind of server the machine carries, and installs FreeTAKServer with one press. OpenTAKServer and the
official TAK Server are listed with what they need and lead to their management screens; installing those two from here
is not built. (Built 2026-12-06, see the next section.) "A server I already have" leads to the TAK Server client screen.

The usual container setup is now privileged, on the host's network, with `/dev`, the message bus and the Docker socket
handed in, and the same `compose.yaml` on every machine. (Since 0.99 `compose.yaml` is the Standard setup, not privileged and without
the Docker socket; `compose.full.yaml` adds both for the TAK installer and server management.) A server installed here keeps its data under `data/tak/`, and
MeshFu remembers how it was installed, so the folder holding `compose.yaml` and `data/` is the whole install: copied to
another machine and started there, MeshFu offers to start the TAK server again on its carried data.

## TAK installer: all three servers (2026-12-06)

(Removed on 2026-12-12, see "No TAK installer" below. Kept for the record.)

- **OpenTAKServer:** its makers' container project at a fixed commit, with what it needs to run added by the installer (one
  image of a released version for its four programs, the web server's settings mounted, the device certificate header),
  own container names and ports, Compose run from a helper container that sees the folder at its real path. The password
  a new server comes with is replaced at once; the new one is shown once.
- **Official TAK Server:** MeshFu never signs in to tak.gov (its sign-in needs a second factor and is not for programs).
  The person downloads the Docker release in their own browser and hands the file to the installer, which checks it,
  unpacks it, gives the install its own database and certificate passwords in place of the shipped ones, makes a root and an
  intermediate authority with server and administrator certificates, switches on certificate enrollment, builds the two
  images and starts them. A settings layout it does not recognize is refused rather than half-changed.
- Each install is registered with its management plugin, lives under `data/tak/`, and can be removed or, after a move,
  started again from the installer.

## No TAK installer (2026-12-12)

MeshFu installs no TAK server. `services/installer.py`, its screen, its routes (`/api/installer/...`), the offer after
first-run setup and the OpenTAKServer data pack are gone. The reasons: an install of OpenTAKServer or the official TAK
Server from here meant changing their makers' projects (a build file of ours, their compose file overridden, a line of
their database build file) and putting MeshFu's name on the result (image tags, container names, the certificate
authority). The project does neither. MeshFu connects to the TAK server a person has (TAK Server), and the three
management screens attach to a server that runs in containers on the same machine, by the containers' names, which
default to the names each server's makers use. A server that an earlier version installed keeps running and stays in
its management screen; it is removed with the container tool, and its data is under `data/tak/`.
`MESHFU_DATA_HOST` and `MESHFU_LOCAL_HOST`, which only the installer read, are no longer settings.

The same rule for the two servers MeshFu does fetch, Mumble (Voice) and MediaMTX (Video relay): each runs from its
makers' image as published, in a container with the program's own name (`mumble-server`, `mediamtx`; before this,
`meshfu-mumble` and `meshfu-mediamtx`). MeshFu knows a container is one it made by a label on it
(`com.meshfu.made`), and never starts, stops, replaces or removes a container of the same name that it did not make.
A server saved before the change keeps its container and its stored data under the old names.

## SifuTAK (2026-12-12)

A TAK server is more than most groups need. SifuTAK is the name for the TAK parts of MeshFu together: a measure of
what a TAK server does, inside MeshFu, added to over time, and compatible with other TAK (TAK apps connect with
nothing special; MeshFu connects to a TAK server as one of its users).

- **A bundle** is a named set of features and plugins (`BUNDLES` in `services/plugins.py`; a plugin's manifest names
  its bundle with `bundle`, and only an official plugin carries the label). The bundle's id is `tak`, so the name can
  change without touching anything else. The Plugin manager shows the name as a label on each member and sorts by
  it; the left bar gives the enabled members a box of their own, between MeshFu's own panes and the plugins' sections (Network, Maps and weather, Messaging and sharing, Safety and teams, Tools, More tools; App.svelte SECTIONS). There is
  no page for the bundle itself.
- **Members today:** TAK devices, TAK Server, the three server management screens, TAK stress test, Video relay and
  Voice. The Provisioner, Safety, Teams and Places work with TAK and are not members: they serve people who use no
  TAK at all.
- **TAK devices** (`takdevices`, disabled on a fresh install) is the server part: the gateway's "serve" side, where
  ATAK, iTAK and WinTAK connect straight to MeshFu, with its own pane (connection, device packages, the devices
  connected). An install that already let devices connect starts with it enabled.
- **One TAK home at a time.** While MeshFu is connected to an external TAK server (the gateway's relay: the TAK Server
  stream, or a server reached without signing in), TAK devices is paused: nothing listens and connected devices are
  let go. Before this, both could be on and never saw each other: a device here did not see the external server's
  units, nor the other way round. Only the server part pauses; what is shared (mesh nodes, the chat channel,
  drawings) goes to whichever side is in use, and its settings are one card shown in both panes. `serve.on` is kept,
  so disconnecting from the external server brings the devices' door back as it was. The page asks before it
  connects out, naming how many devices will be disconnected; the server enforces the rule either way.
- The gateway's settings left Data Bridges (was Connections) for the two panes; Data Bridges keeps a pointer.

### As the official server behaves (2026-12-12)

The aim is the behavior of the official TAK Server, from its published source and that of ATAK, in a small and
modular form. What the stream does is in `services/tak_route.py`, each rule taken from those sources:

- Events about the connection itself are answered or dropped, never passed on: a ping gets a pong (a TAK app that
  hears nothing for 25 seconds reconnects, and it pings after 15), and nothing of protocol negotiation is relayed
  (this server speaks XML only; a device that saw another's offer would stop sending).
- An event that names addressees goes to those devices only, by callsign or uid, matched exactly, never back to its
  sender; the `marti` element is removed before delivery; a chat that reached nobody returns to its sender as a
  delivery failure (`b-t-f-s`); a mission or group this server does not have is nobody.
- The device behind a connection is the uid and name of its first event whose contact has an endpoint.
- A device that connects later is given the newest own report of every device connected at that moment, and nothing
  else. When one disconnects the others are sent a `t-x-d-d` that names it.
- A device sends an alert once, with ten seconds to live: the server repeats it every three seconds until its cancel.
  The alert is also an incident in MeshFu (its "radio" is `tak`); resolving it there cancels it on the devices.

Files between devices (`services/tak_http.py`, `tak_api.py`, `tak_files.py`): a small HTTP server of the gateway's
own, on the port TAK apps look for (8443 with the device certificates, 8080 beside a plain stream), answers the
calls an app makes to hand a file to a contact (existence check, upload, download with resume, the list of files
kept for everyone) and the ones it makes by itself on connecting (version, who is connected, groups, device
profile). It is not MeshFu's web server: no sessions, no accounts, no page. Files are kept under their SHA-256, at
most 100 MB each and 1 GB together, for 30 days; the pane lists them and can add one for every device.

A device's package can be fetched by scanning a QR code: a link that works for fifteen minutes. The package names its
certificate stores both ways the older and the current app read them.

Certificate enrollment (`services/tak_enroll.py`): a door of its own on port 8446 (TLS with this server's
certificate; the device has none yet) answers the app's own calls: the certificate settings, the signing request
(the current app's XML answer, JSON for others, a PKCS#12 store for the older app) and the profile call, which must
answer 204 or the app reports failure. A device signs in with a name and a one-time password an administrator made
(kept only as a hash, good until it has got a certificate and ten minutes more, wrong ones counted per address and
name). Only the key is taken from the request: the name on the certificate is the one signed in with. A package that
is the same for every device and holds no secret (the authority, the connection, "enroll" asked for) starts it.

Every device certificate made here, by package or by enrollment, is remembered (`tak/issued.json`) and can be
revoked: a revoked one is refused on the stream and at the files door, and a device connected with it is cut at
once. Before this there was no way to shut out a lost device short of making a new authority.

Plugins take part through the plugin interface (`ctx.tak_devices`, `tak_put`, `tak_drop`, `tak_say`, `tak_file`, and
the event `tak`; `services/tak_things.py`, PLUGIN-HOST.md): a plugin describes a thing in plain values and MeshFu
makes the event, so nothing a plugin shows can pass for a device, an alert or someone else's chat line.

Missions (what TAK apps call Data Sync; `services/tak_missions.py`): shared folders of map items and files that devices
subscribe to, kept here so that every subscriber has the same content and one that was away can catch up. The calls
come through the files door (they are answered before the files door's own), map items travel on the stream addressed
to their mission and go to its other live subscribers only, each change is a small notice to every live subscriber,
and a live subscription ends with the device's last connection (the stored one, with its role and token, stays), as on
the official server. A mission's item moves only through its mission. Files a mission holds are kept on the shelf past
its age limit. Built from the official server's public source (research notes: research/tak/missions.md); the apps'
own mission tool is not public, so nothing here has been checked against a real TAK app. Operators see and change
missions on the TAK devices pane; deleting one is for administrators.

Services between plugins can name what their caller must hold itself (`ctx.offer(name, fn, needs=...)`): the Coverage
estimate plugin's estimates show where nodes stand, so only a plugin that may read every node's exact position gets
them. A place inside a packet's reading (a TAK packet's position) follows the plugin's position grant as every other.

Groups and roles (`services/tak_groups.py`, decided 2026-12-13): up to 256 groups and up to 256 roles. A device is a
member of a group by its certificate name, its uid or its callsign (the certificate is the only one it cannot claim),
with a direction (send, receive or both) and a role; it can be in several groups. An event reaches another device only
through a group where the sender sends and the receiver receives, and the sender's role allows that kind (positions and
markers, chat, files, alerts, missions), as on the official server; an addressee list naming a group limits the event
to it. Until a device is put in a group it is in Everyone (the switch for devices not listed can leave them out). Eight
roles are the TAK apps' own; the others are MeshFu's own, and the page warns that the apps may not show or report them,
standing and each time one is given. Plugins say which groups see what they show (`tak_put(..., groups=)`) and are told
each device's groups; MeshFu's own events go to the groups an administrator picks.

Uplink (`services/tak_uplink.py`, decided 2026-12-13): this server keeps serving its devices while MeshFu is connected
to an outside TAK server (until then it paused). An administrator gates what passes, each way: positions, markers and
drawings, chat for everyone and alerts of the devices here (only from members of the groups chosen for up), what plugins
show, MeshFu's own mesh nodes and drawings; and down, the same kinds, delivered to the members of one chosen group.
Private chat, file offers and control events never pass; an echo of what went up is not taken again.

Not built yet: tak:// links (they need a publicly trusted certificate), a flat package for iTAK (its format is not
public), missions limited to groups, the official groups list at the files door (it answers the open group).

## Version 0.9: kinds of radio switched on one by one, GMRS, resources (2026-12-06)

- Every kind of radio is in the program. A new install has only Meshtastic (and the simulated radio, where offered)
  switched on; an administrator switches on the others (`/api/kinds`, Settings > Server > Radio types). A kind that is
  off has no driver processes. Reticulum asks for its license's conditions to be accepted. An install from before this
  keeps every kind it already has radios of.
- APRS sending is never on by a call sign alone. There are two separate steps: amateur (call sign, the person's
  statement that they hold a license, the switch), and GMRS, only on a radio modem: a GMRS call sign, a short station
  name for the address, the statement, the switch; texts of at most 40 characters ending "de <call sign>", one in
  thirty seconds, nothing sent unasked.
- The Resources plugin shows processor and memory of the server, each radio's process and each managed container.

## Provisioner (2026-12-06)

A plugin (`services/provision.py`) that hands a device what it should know, and never what it runs: no firmware is
written. A kit bundles channels from the key library, a mesh role, region and preset, a TAK server with team and role,
and offline map files. From a kit: a sheet for one person or device, to print, with one QR code that sets every channel
in the Meshtastic app, one that enrolls a TAK device (a user is made for it), one per map file, and one for MeshFu; or
the kit written straight into a radio connected to the server. The Meshtastic code format has no place for the device
role, so the sheet prints it for the person to set and the direct write sets it. Map files and TAK packages are fetched
through links that need no sign-in and end after a day. A sheet holds keys: making one is logged and it says so on its
face.
