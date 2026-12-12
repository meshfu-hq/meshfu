# Reticulum in MeshFu: plan for full integration

Status: phases 1 to 5 built; released as the MeshFu 0.98 testing preview with MeshFu Loom 0.98 (2026-12-08). Goal of MeshFu 1.0 (see [ROADMAP.md](../ROADMAP.md)).

**Decided (2026-12-07):** the engine is built from MeshChatX's backend. The engine's core stays small; most
features are plugins, because most people will not use every one. No firmware flasher in MeshFu: flashing stays
with the external flashers, which track the many third-party firmwares; MeshFu provisions RNodes that already have
their firmware.

## Goal

Reticulum as a first-class network in MeshFu, beside Meshtastic and MeshCore: over LoRa and over everything else
Reticulum runs on (local networks, the internet, I2P, packet radio, serial links), with the features people know
from Sideband and Reticulum MeshChat, and easy enough that nobody has to edit a configuration file. The same code
also runs **on its own**, for someone who wants a Reticulum client and node without the rest of MeshFu.

"Protocol-agnostic" means: a person writes to a person. Whether the message goes over Meshtastic, MeshCore or
Reticulum, and over which Reticulum interface, is the system's business, shown when wanted and never required.

## Where MeshFu is now

The Reticulum driver (`meshfu/drivers/reticulum_driver.py`, radio kind `rns:HOST:PORT`) makes MeshFu one LXMF
peer behind a Reticulum node that runs elsewhere (rnsd, a RadioHead, another program), reached over one TCP
connection. It has: direct LXMF messages with delivery confirmation, announces (peers become nodes), files,
reading Nomad Network pages, and choosing and syncing a propagation node. On LoRa it works only through such a
node with an RNode or the LoRaHAM daemon (the RadioHead's Reticulum role).

What it does not have: its own Reticulum instance and interfaces, any interface type besides that one TCP link,
hosting (propagation node, pages, files), telemetry and location, images and voice notes in the chat, voice calls,
paper messages, replies and reactions over LXMF, identity management, network tools, and a standalone form.

## What the reference programs do (read 2026-12-07)

| | Sideband | Reticulum MeshChat |
|---|---|---|
| Messaging | LXMF text, images, files, audio messages (Codec2, Opus), paper messages (QR, `lxm://`) | LXMF text, files, inline images, voice recordings; resend when the recipient announces |
| Propagation | uses; hosting through lxmd / Nomad Network | sends to and syncs from; can run a local propagation node |
| Discovery | announces | announce with a name; Peers and Nodes lists, searchable |
| Telemetry, map | P2P telemetry and location, 20+ sensor types, offline maps | none |
| Voice | calls over LXST | audio calls (beta, Codec2) |
| Nomad Network | compatible | browse pages and download files; hosting planned |
| Interfaces | by editing `~/.reticulum/config` | by editing the config file |
| Tools | remote commands (ping, signal reports, echo), plugins | none |
| Platforms | Android, Linux, macOS, Windows; headless daemon | web UI (Python + WebSocket), desktop, Docker, Pi, Termux |
| License | CC BY-NC-SA 4.0 (+ binary grant) | MIT |

LXST, the voice and streaming layer, is CC BY-NC-ND 4.0: usable as a library, no derivatives, no commercial use
without the author's license. Sideband's sources moved to distribution over Reticulum itself.

### The rest of the ecosystem (read 2026-12-07)

The manual's list of programs using Reticulum is the closest thing to a directory
(https://reticulum.network/manual/software.html).

- **MeshChatX** (v4.12, MeshChat's successor; own code 0BSD, upstream MeshChat parts MIT): Python backend and a web
  page, like MeshFu. Messaging, RRC rooms, LXST calls with voicemail and a phonebook, an offline map with LXMF
  telemetry, Nomad Network browsing and page hosting with a Micron editor, file transfer, bots, interface
  discovery, multiple identities, banishment (blocking), backups. After its v5.0 it goes into maintenance only,
  with end of life on 2028-01-01. The closest program to this plan, and its license allows reuse.
- **Nomad Network** (terminal): Micron pages, browsing and hosting, propagation node hosting, RRC.
- **Columba** (Android, MPL-2.0): LXMF messaging, LXST calls, location sharing on offline MBTiles maps, page
  browsing, multiple identities with import from Sideband and QR sharing; reaches Reticulum over Bluetooth LE
  (`ble-reticulum`), TCP or an RNode.
- **Reticulum Relay Chat (RRC)**: IRC-style rooms (`#general`) on a hub (`rrcd`, destination aspect `rrc.hub`),
  over Reticulum links with CBOR messages, not LXMF. The hub keeps no history; no federation. Spec 0.1.3.
  Clients: Nomad Network, MeshChatX, Eridanus, rrc-gui, rrc-web. License not stated.
- **Voice**: `rnphone` (in the LXST package; command line and hardware phones) and LXST Phone (desktop).
- **Tools in the `rns` package**: `rnsd`, `rnstatus`, `rnpath`, `rnprobe`, `rncp` (file transfer), `rnid`
  (identities), `rnx` (remote commands), `rnsh` (remote shell; also a separate program by another author) and
  `rngit` (Git over Reticulum, `rns://` addresses, since RNS 1.2.0).
- **Micron Parser JS**: the Micron renderer most web-based page browsers use.
- **Pages and files**: RNS Page Node (serves pages and files to Nomad Network clients), Retipedia (serves ZIM
  archives such as Wikipedia as pages), Ren Browser (a standalone page browser on Reticulum-Go, alpha), RNS
  FileSync (file synchronization between devices without a central server).
- **Chat and voice**: RetiBBS (a bulletin board system), Partyline (group voice on LXST, like Mumble), Ren TUI
  (a terminal LXMF client).
- **Radio and links**: Modem73 with Modem73Interface (a software modem for any HF, VHF or UHF radio with 2400 Hz
  of bandwidth), RNS over HTTP (an interface module), guides for Reticulum over HF, ICMP and DNS.
- **Bots and monitoring**: LXMFy (a bot framework for LXMF, with bots for Home Assistant and others), RNMon
  (a monitoring daemon that sends metrics to InfluxDB), Reticulated (a Reticulum network simulator with a web page).
- **RNode flashing**: `rnodeconf` (in `rns`), community web flashers, and the offline flashers built into Sideband
  and MeshChatX.

Neither Sideband nor MeshChat sets up interfaces from its own screens; MeshChatX discovers interfaces. Easy
interface setup is where MeshFu can make Reticulum easy for everyone.

## Architecture

### One engine, two shells

**The engine** (**MeshFu Loom**, Python package `meshfu-loom`), built from MeshChatX's backend (its own code is
0BSD, the MeshChat parts MIT), owns a complete Reticulum node:

- its own Reticulum instance (with transport on or off), its identities, and its interfaces, configured through
  an API instead of a file (it writes the Reticulum config itself);
- an LXMF router: delivery, propagation (use and host), stamps and tickets;
- a plugin host: everything beyond the core is a plugin (see "Core and plugins" below);
- a store (SQLite) for conversations, peers, telemetry and settings;
- an HTTP and WebSocket API, in the shape of MeshFu's own (see [API.md](API.md)), so MeshFu, its own page or any
  other program can drive it.

It runs in its own process, the way the Handheld radios plugin runs CHIRP: a stalled interface or a long
transfer never stops MeshFu. Its version is pinned and tested, and can be updated from the page and undone.

**Inside MeshFu** the engine is a built-in plugin and a radio kind: the inbox, map, nodes, bridges, alerts,
plugins and API treat Reticulum like the other networks. MeshFu starts and stops the engine and talks to it over
its API on the local machine. Several engines (identities or separated networks) can run at once, each a radio.

**On its own** the engine ships with a small web page of its own (inbox, peers, map, interfaces, pages, tools),
built from MeshFu's page parts. It installs with `pip install meshfu-loom`, as a container, or on a Raspberry Pi
image (the RadioHead's Reticulum role becomes this engine, so a RadioHead is a full Reticulum node by itself). A
standalone engine can later be adopted by a MeshFu: MeshFu connects to its API instead of starting its own.

### Core and plugins

The **core** is what everyone needs to talk over Reticulum, and nothing more:

- interfaces: setup by forms and presets, discovery, transport on or off, and RNode provisioning (below);
- identities, announces and the people list, contacts across networks, blocking;
- LXMF messaging: delivery states, resend, replies and reactions, images and files, paper messages, stamps and
  tickets, and using propagation nodes (choose, sync);
- location and telemetry on the map, in Sideband's format;
- the API, the store, and settings export and import.

**Plugins**, each switched on by an administrator like MeshFu's other plugins, with their own pane in MeshFu and in
the standalone page:

| Plugin | What it adds |
|---|---|
| Voice | LXST calls and push-to-talk; LXST is installed separately, never bundled |
| Voice rooms | group voice compatible with Partyline (needs Voice) |
| Rooms | RRC chat rooms: join, and host a hub |
| Bulletin board | RetiBBS-style boards, joined with MeshFu's bulletin boards |
| Pages | browse Nomad Network pages and download files |
| Page hosting | serve pages and files from this node, with a Micron editor and preview |
| Libraries | serve ZIM archives (Wikipedia and the like) as pages |
| File sync | keep folders in step between nodes |
| Propagation node | host store-and-forward for others |
| HF and sound-card modems | Modem73 and its interface, with Hamlib rig control |
| More interfaces | I2P (with i2pd), RNS over HTTP, Bluetooth LE to Columba phones, Pipe-based links |
| Bots | answer messages and rooms; LXMFy bots beside MeshFu |
| Remote administration | `rnx` commands and, opt-in, an `rnsh` shell, for allowed identities only |
| Network tools | path, probe, status, announce stream, `rncp` file transfer |
| Monitoring | interface and traffic metrics to MeshFu's telemetry, Prometheus and InfluxDB |

A plugin has an engine part (a Python module loaded into the engine when switched on, with its own routes under
the engine's API) and a page part. Plugins that need outside programs (LXST, i2pd, Modem73, LXMFy) find them
installed beside the engine, the way the Handheld radios plugin finds CHIRP, and say plainly when they are missing.

### RNode provisioning (no flashing)

For a board that already runs RNode firmware, however it was flashed:

- find it on USB or Bluetooth and read what it is (`rnodeconf`'s information: firmware version, board, frequency
  range, whether it is provisioned);
- set it up for use: frequency, bandwidth, spreading factor, coding rate and power, checked against the region's
  rules; TNC mode on or off; Bluetooth on, off or pairing; display settings;
- add it as an interface in the same step, or update an interface after a change;
- back up and restore its settings.

Writing or updating firmware, and the first-time device provisioning that flashers do together with the firmware
(`rnodeconf --autoinstall`), stay with the external flashers. MeshFu says so and links to them when a board has no
or outdated RNode firmware.

### Compatibility rules

- Reuse MeshChatX's code with its notices kept (0BSD, MIT); never copy Sideband's (CC BY-NC-SA) or LXST's (CC
  BY-NC-ND). Speak the protocols: LXMF fields as defined by LXMF, Sideband's telemetry format, Nomad
  Network's page and file requests, LXST through the LXST package itself. Sideband, MeshChat, MeshChatX, Nomad
  Network and lxmd must all see a MeshFu node as one of their own.
- Never break the Reticulum default: an interface set up in MeshFu is an ordinary Reticulum interface; the
  generated config can be read and used by `rnsd`.

## Features

### 1. Interfaces, made easy

- **Add an interface** with a form per type, not a file: RNode (LoRa) over USB, Bluetooth or WiFi; TCP client
  and server; Backbone; UDP; AutoInterface (local network, zero-config); I2P (with a local i2pd); serial; KISS
  and AX.25 KISS (packet radio TNCs, Direwolf); Pipe; RNode Multi; and Bluetooth LE to phones running Columba
  (`ble-reticulum`), where the server has Bluetooth; Modem73 (Reticulum through any HF, VHF or UHF radio with a
  sound card interface, using MeshFu's rig control from Hamlib when it is there); RNS over HTTP, for places where
  only web traffic gets through.
- **Provision RNodes** from the page (see "RNode provisioning" above); flashing firmware stays outside MeshFu.
- **Presets**: "Join the public testnet", "My local network", "LoRa with my RNode (US 915)", "Connect to my
  RadioHead", "Run a hub for others" (TCP server with transport on), "Over I2P".
- **Finding things**: list serial ports and RNodes found on USB, RadioHeads found on the local network, and
  discoverable interfaces announced nearby (Reticulum's `discoverable = yes`).
- Per interface: on and off, mode (full, gateway, access point, roaming, boundary), bitrate and airtime limits
  for radio, IFAC network name and passphrase (private networks), and live state: up, traffic, announces heard.
- LoRa radio settings checked against the region's rules, as the Handheld radios plugin does for frequencies.
- Transport (routing for others) as one switch, with a plain explanation of what it means.

### 2. Messaging (the shared inbox)

- Direct LXMF conversations in MeshFu's inbox, with delivery states (sent, delivered, via propagation node,
  failed), resend when the recipient announces again (as MeshChat), and the outbox kept across restarts.
- Replies, quotes and reactions with LXMF's own fields (`FIELD_REPLY_TO`, `FIELD_REPLY_QUOTE`, `FIELD_REACTION`),
  shown like Meshtastic replies and reactions.
- Images (`FIELD_IMAGE`), files (`FIELD_FILE_ATTACHMENTS`), voice notes (`FIELD_AUDIO`, Codec2 for radio links,
  Opus otherwise), with a size limit per interface kind so nobody sends 5 MB over LoRa by accident.
- Message formatting: plain, Markdown and Micron as LXMF renderers.
- **Groups**: LXMF has no channels. Three kinds: **RRC rooms** (join rooms on any RRC hub, live like IRC, and
  host a hub on this server, so MeshChatX and Nomad Network users meet MeshFu users in the same rooms); a group of
  people (each message sent to each member, shown as one conversation, `FIELD_GROUP` where peers understand it,
  stored and forwarded like any LXMF message); and channels bridged from Meshtastic or MeshCore.
- **Paper messages**: print or show a message as an encrypted QR code or `lxm://` link, and read one with the
  camera or by pasting: for when there is no network at all.
- Stamps (proof of work) and tickets against unwanted messages, with sensible defaults.

### 3. Propagation (store and forward)

- Use: choose a propagation node by hand or automatically (nearest, most reliable), sync on a schedule and on
  demand, show what is waiting.
- Host: run a propagation node on this server (lxmd-equivalent), with storage limits, peering with other
  propagation nodes, and statistics. One switch on a RadioHead or a field server makes it the area's mailbox.

### 4. People, identities and discovery

- Peers list from announces: name, how far (hops), over which interface, last heard; search and favorites.
- Contacts across networks: one person can have a Meshtastic node, a MeshCore contact and an LXMF address,
  linked as one person (MeshFu's people already do this for nodes).
- Identities: several per server (for example a personal one and a team one), import and export (base32, as
  Sideband), a QR card to share an address, and announce on a schedule or by hand with a display name.

### 5. Telemetry and the map

- Sideband-compatible telemetry and location: send this server's position and readings, receive and show
  Sideband users on MeshFu's map, with trails, as MeshFu does for Meshtastic positions.
- Requests: ask a peer for its telemetry; answer requests from allowed peers only.
- Sensors from the server's own readings and from plugins (as Sideband's telemetry plugins).

### 6. Nomad Network: pages and files

- Browse pages (Micron rendered in MeshFu's page, with the renderer most web browsers of pages use if its license
  allows) and download files, from the Nodes list; bookmarks.
- Host: a small set of pages and files served from this server (a status page, a bulletin board mirror, maps
  and documents), edited on the page with a Micron editor and preview, compatible with RNS Page Node.
- Libraries: serve ZIM archives (Wikipedia and the like, as Retipedia does) from this server to Nomad Network
  clients, for knowledge that works with no internet.
- File sync: keep a folder in step between MeshFu nodes, compatible with RNS FileSync where possible.

### 7. Voice

- Calls with Sideband and MeshChatX users through LXST, in the browser (needs https for the microphone), with a
  codec chosen by the link (Codec2 on radio, Opus on networks).
- Push-to-talk "radio" channels over LXST for a team, and group voice rooms compatible with Partyline.
- LXST's license allows use, not modification: it is an optional add-on installed separately, never bundled.

### 8. Commands and tools

- Remote commands compatible with Sideband (ping, signal report, echo) and MeshFu's own (status of a RadioHead,
  for example), allowed per peer.
- Network tools on the page: path to a destination and its hops (`rnpath`), probe (`rnprobe`), interface
  statistics (`rnstatus`), the announce stream, and the routing table, with plain explanations.
- File transfer compatible with `rncp` (send to and receive from command-line users), and identity tools as
  `rnid` (make, import, export, sign).
- Remote administration of a RadioHead or another MeshFu node over Reticulum: compatible with `rnx` for single
  commands; an `rnsh` remote shell only as an administrator's opt-in, off by default, allowed identities only.
- Blocking (banishment): ignore an identity's messages and announces, and drop its paths.
- Bots: plugins that answer LXMF messages and RRC rooms (MeshFu's automation rules, extended to Reticulum), and
  room for LXMFy bots to run beside MeshFu.
- Bulletin boards: MeshFu's boards readable and writable from RetiBBS-style clients.
- Monitoring: interface and traffic metrics in MeshFu's telemetry, its Prometheus feed for Grafana and, like
  RNMon, InfluxDB.

### 9. Bridges and protocol-agnostic sending

- Bridges between a Reticulum group or person and a Meshtastic or MeshCore channel (MeshFu's bridges, rate limited).
- **Reach a person**: when a person has several addresses, MeshFu picks the way that works (the one heard most
  recently, or the one the person prefers) and says which it used; one tap to choose another.

## Standalone form

- MeshFu Loom (`meshfu-loom`): the engine and its own page. Minimal install: Python, Reticulum, LXMF; optional LXST for voice,
  codec2 and Opus for voice notes.
- Runs as a service with a web page on the local network, like MeshChat, without accounts beyond one password,
  or with MeshFu's accounts when run inside MeshFu.
- On the RadioHead: replaces the separate rnsd and LoRaHAM pieces of the Reticulum role with one engine that can
  also host propagation and pages, and is managed from the page.
- Exports and imports its settings in the same YAML form as MeshFu's instance settings, so a node can be moved
  between standalone and MeshFu.

## Testing

- A test network on one machine: several engines in containers linked by TCP, UDP and AutoInterface (in network
  namespaces), with Reticulum's own tools and a Sideband and a MeshChat instance as peers, run on every change;
  Reticulated (the Reticulum simulator) for larger, lossy and multi-hop networks.
- Interoperability checks against Sideband, MeshChatX, Columba, Nomad Network, lxmd, `rrcd` and the `rns`
  tools: message, image, file, voice note, telemetry, page, propagation, room, `rncp` transfer, in both directions.
- Radio tests on real RNodes and the RadioHead, kept short (airtime) and by arrangement.

## Phases

1. **Engine core from MeshChatX's backend** (built 2026-12-07, see "Phase 1 status" below): own Reticulum instance, interfaces by API with presets (TCP,
   AutoInterface, UDP, RNode, KISS), RNode provisioning, identities, LXMF messaging with delivery states and
   resend, replies and reactions, the plugin host, the driver in MeshFu switched to the engine. *Ends when MeshFu
   talks to Sideband and MeshChat over the local network, the internet and LoRa, with no config file edited.*
2. **Core completed, first plugins** (built 2026-12-07, see "Phase 2 status" below): peers list, identities and QR cards, stamps and tickets, paper messages,
   blocking (core); Propagation node and Rooms (plugins).
3. **Rich messages and the map** (built 2026-12-07, see "Phase 3 status" below): images, files, voice notes, Sideband telemetry and location on the map,
   groups, bridges, "reach a person".
4. **Plugins** (partly built 2026-12-07, see "Phase 4 status" below): Pages, Page hosting, Libraries, File sync, Network tools, Remote administration, Bots, Bulletin
   board, Monitoring, More interfaces, HF and sound-card modems.
5. **Voice plugins**: Voice (LXST calls and push-to-talk) and Voice rooms, installed separately.
6. **Standalone**: MeshFu Loom (`meshfu-loom`) with its own page, container and RadioHead role, settings export and adoption by
   MeshFu.

MeshFu 1.0 is phases 1 to 5 (voice included, as plugins); the standalone form follows as it is ready.

## Decisions to make

0. **Decided 2026-12-07: start from MeshChatX** (option b below). **Build the engine, or start from MeshChatX.** MeshChatX already does much of this plan in the same shape (a
   Python backend with a web page), and its 0BSD and MIT licenses allow MeshFu to reuse its code. Its own
   maintenance ends in 2028, so MeshFu would own whatever it takes. Options: (a) write the engine fresh, reading
   MeshChatX for guidance; (b) start the engine from MeshChatX's backend and keep its compatible behavior;
   (c) bring MeshChatX in as an integrated external app, the way the Handheld radios plugin brings in CHIRP, and
   build MeshFu's shared inbox and map on its API. Recommended: (b) for the backend, MeshFu's own page parts for
   the screens.

1. **Decided 2026-12-07: an additional permission.** MeshFu stays GPL-3.0-only with an additional permission
   (GPL section 7) for linking and combining with Reticulum and LXMF: `LICENSE-EXCEPTION`. It covers MeshFu's own
   code only; other GPL libraries (the Meshtastic Python library) keep their authors' terms, so Reticulum and the
   Meshtastic library are not loaded into the same process: Loom runs in its own process (as planned), and the
   in-process Reticulum driver moves into Loom in phase 1. LXST stays a separately installed add-on.
2. **Decided 2026-12-07: the name is MeshFu Loom** (`meshfu-loom`). Its license: MIT, matching the MeshChat code
   it builds on, unless decided otherwise.
3. **Decided 2026-12-07: join the public testnet by default.** A new node connects to a public testnet hub as
   well as the local network. The first-run screen says so plainly, with one switch to stay local, and the
   display name announced starts empty until the person sets one.
4. **Decided 2026-12-07: voice is in 1.0, as the Voice plugin** (with Voice rooms), LXST installed separately.

## Phase 1 status (2026-12-07)

MeshFu Loom 0.1.0 is its own repository (`meshfu-loom`, MIT) and runs on its own (`meshfu-loom serve`, its own page)
or inside MeshFu. MeshChatX's backend is one 14,000-line program woven into its own app, so Loom takes its behavior
and its self-contained parts (delivery logic, reply and reaction fields, the public hub list) rather than the
program whole; NOTICE credits it.

Done:
- own Reticulum instance; interfaces by API with checks and presets (local network, public hubs, RadioHead, any
  node, RNode, hub for others, Direwolf, plus TCP, UDP, Backbone, KISS, AX.25, serial by hand); LoRa settings checked
  against the region; restart in place to apply;
- the public network: two community hubs that answer fastest, on by default for a standalone or "loom:" node, with
  a first-run notice and one switch to stay off (there is no official testnet any more; the manual points to
  community directories);
- RNode provisioning through `rnodeconf`'s settings commands only (never firmware);
- identities: several, import and export in Sideband's format, switch;
- LXMF messages: direct and opportunistic, delivery states, replies, reactions, files, pictures, voice notes kept;
  propagation fallback (which MeshFu's earlier driver set but LXMF never acted on); resend when a peer is heard;
  messages to peers not heard yet wait; a large message over a slow radio path asks first;
- propagation nodes: heard, chosen by hand or the nearest, collected on a schedule;
- plugin host, with Pages (Nomad Network) as the first plugin;
- MeshFu: the Reticulum driver starts a Loom per radio (or reaches one elsewhere), takes over the earlier
  identity, propagation node and files, and shows Loom's page to administrators at /loom/<radio id>/; Reticulum no
  longer loads in any MeshFu process.

Tested: Loom's own tests (unit, and real nodes over TCP with a real `lxmd` propagation node and a page server);
MeshFu's tests, including the earlier Reticulum end-to-end test, now through Loom; a browser test of both pages;
the dev instance's Reticulum radio now runs through Loom with its address unchanged.

Interoperability (2026-12-07, against the clients on a field server, through the dev instance's Reticulum radio):
Reticulum MeshChat 2.4.0 both ways (text, files, a picture, delivery confirmations; replies arrive as text), a message
left on a propagation node running LXMF 1.2.1 and collected by MeshChat, and Sideband 2.3.1 both ways (a message from
Sideband, a reply and a reaction back). LXMF 1.2 propagation nodes refuse LXMF 1.3's new propagation stamps (also
Sideband's); Loom now retries once with the older kind.

Not yet: MeshChatX and Columba themselves; a message over LoRa end to end; RNode provisioning on a real board; publishing Loom (GitHub and PyPI), which MeshFu's
release depends on before these MeshFu changes can be pushed.

## Phase 2 status (2026-12-07)

MeshFu Loom 0.2.0. Done:
- peers list: favorites first, search, the identity behind each address, the stamp cost each asks for, whether a
  ticket is held, whether its key and a path are known; forget a peer;
- address cards: this node's `lxma://address:key` (MeshChatX's format) as text and QR code; add a peer from a card
  (the key is checked against the address, so messages can go before the peer is ever heard), an `lxmf://` link or
  an address;
- blocking: LXMF ignores the address and Reticulum blackholes the identity (announces and paths dropped, every
  address of that identity), kept across restarts; on a node that routes for others that also stops routing for them;
- stamps and tickets: proof of work asked of unknown senders (none, 8, 12, 16, 20), enforced when set and announced;
  messages sent then carry a ticket so the people written to can answer without one;
- paper messages: an encrypted `lxm://` link and QR code to print or show, and reading one in (pasted, or scanned
  with the camera where the browser can);
- the slow-link check now measures the whole path with a short link when the peer is more than one hop away (the
  LoRa test showed that a RadioHead's fast first hop hid the LoRa hop after it);
- plugins can show a panel in Loom's page (a tab each), also through MeshFu's proxy;
- Propagation node plugin: this node as the area's mailbox, as lxmd (name, storage limit, peering with nodes found
  or always, from-static-only, announce interval; stored messages, clients and peers shown);
- Rooms plugin: Reticulum Relay Chat. Join rooms on any hub heard, and host a hub (rooms open on first join, the
  sender is checked against the link's identity, limits and rate limit as MeshChatX's hub); the host's own user takes
  part in process.

Tested: Loom's tests (22, real nodes: cards, favorites, blocking, stamps and tickets, paper messages, a message left
on a Loom propagation node and collected, three nodes in a room); Rooms against LXMFy's RRC client in both
directions; MeshFu's tests; the dev instance's Reticulum radio on 0.2.0 through MeshFu's proxy.

Not yet: Rooms against MeshChatX's and rrcd's hubs; paper messages and address cards against Sideband (its own
address QR may use another form); the new plugins on the dev instance (it reaches the public network, so a hub or
mailbox there would be announced to strangers: to be switched on deliberately).

## Phase 3 status (2026-12-07)

MeshFu Loom 0.3.0 and MeshFu. Done:
- location and telemetry in Sideband's format (read as MeshChatX reads it; no Sideband code, whose license does not
  allow it): this server's position (from MeshFu's location service, or typed in on a node of its own) is answered to
  signed requests from nobody, favourites (the default) or anyone, and optionally sent with every message; people's
  telemetry and collectors' streams (others' entries from favourites only) become positions and trails; requests and
  telemetry-only answers stay out of the conversations;
- MeshFu: Sideband users' positions on the map like any node's, "Request position" as a node tool, the contact card
  is the node's address card (and adds one), forgetting a node forgets the peer;
- groups: one message to every member, shown once with how far it got to each; LXMF's FIELD_GROUP carries the group's
  id, name and members, so Loom and MeshFu members see one conversation (other clients see direct messages); in MeshFu
  a group is a private channel of the Reticulum radio, so it can be bridged to a Meshtastic or MeshCore channel;
- voice notes received are kept and play in the page (Opus); Codec2 ones can be downloaded;
- reach a person: MeshFu sends to a person by the way they prefer, else the one heard last on a connected radio, says
  which it used, and offers the others.

Tested: Loom's tests (25: telemetry format, requests answered for favourites only, location with messages, groups
across three nodes); MeshFu's tests (189: a position asked of a peer that answers as Sideband does lands on the map,
this server's position reaches Loom, a group as a channel, reaching a person by the preferred way and by another when
its radio is off).

Not yet: telemetry against Sideband itself (its location sharing must be allowed for the asking node); sending voice
notes (recording in the browser gives WebM in some browsers, which LXMF clients do not play; to come with the Voice
plugin); Codec2 playback; rooms as MeshFu channels (open rooms are never bridged, but could be shown).

## Phase 4 status (2026-12-07)

MeshFu Loom 0.4.0. Each plugin is switched on in Loom's settings and shows its own tab on the node page (also inside
MeshFu, through the node page proxy). Done:
- Network tools: interfaces and traffic, the routing table by distance, the path to a destination, asking the network
  for one, a probe (a short link: round trip and speed, end to end), and the announces heard with what each is;
- Page hosting: Micron pages and files served at this node's Nomad Network destination, with an editor and preview;
  files go as Nomad Network sends them (a stream with its name); pages are only served, never run;
- Pages: a browsing panel that follows links; files are read in all three forms nodes use;
- Monitoring: Prometheus metrics (scraped with the API token) and an InfluxDB 2 push;
- Bots: answers by rule (exact, start, anywhere; anyone or favourites), ping, an away message; at most three answers
  a minute per person and never an answer to an answer;
- More interfaces: I2P (with i2pd on the same computer).

Built later (Loom 0.5.0, 2026-12-08):
- Remote administration (rnx): "accept commands" in Loom (off at first; who may send them; commands run without a
  shell, with a time limit, all logged); in MeshFu for administrators, or operators after a warning.
- The pipe interface, only when switched on in Loom's settings (off at first).
- Location sharing as a switch (off at first), with a precision for each person and group, as in Meshtastic.
- Libraries (ZIM archives): the add-on `meshfu-loom-library` (GPL-3.0-or-later, because of libzim).

Left for after 1.0 (decided 2026-12-08):
- File sync, Bulletin board (RetiBBS): their wire formats still to be read, and RetiBBS's license is not stated.
- HF and sound-card modems (Modem73, Hamlib), Bluetooth LE to Columba phones, RNS over HTTP: outside programs and
  hardware to try first.

Tested: Loom's tests (28: tools on real nodes including a probe, pages served and fetched with the Pages plugin, a file
in the stream form, metrics, bots between two nodes without an endless exchange); a browser check of the panels.

## Phase 5 status (2026-12-08)

Built, in a separate package `meshfu-loom-voice` (MIT; LXST and Partyline are installed beside Loom, never
bundled: LXST is CC BY-NC-ND, Partyline public domain):

- **Calls** (LXST): a phone on the node's identity; who may call is nobody at first (and the phone is not announced
  then), favourites or anyone. The browser is microphone and speaker (16-bit 48 kHz PCM over a WebSocket; LXST's
  LineSource/LineSink pointed at browser stand-ins, as MeshChatX does). The codec follows the whole way to the other
  phone: Codec2 when it is slow or cannot be measured, Opus otherwise; longer call setup on slow ways.
- **Voice rooms** (Partyline): servers found by announce or address, rooms, who is there and talking, text,
  push to talk (button or space bar), "when I speak" and open microphone.
- **Push to talk** in calls as well.
- **MeshFu**: Call in a Reticulum node's box, a call bar that rings with the "Incoming call" sound (one of the 50),
  answer, hang up, mute, push to talk; Voice rooms on the Reticulum page; the sound relayed by MeshFu
  (`/api/radios/<id>/voice/audio`, operators) so Loom's token stays on the server.

Tested: calls between Loom nodes (sound both ways), a call through MeshFu's relay, a room on a real
`partyline-server` (sound heard), rooms through MeshFu's API; against MeshChatX 4.12.2 a call in both directions
of signalling, MeshChatX receiving Loom's audio.

Not usable: voice over the 915 MHz SF8 125 kHz LoRa setting (about 3 kbit/s shared, half duplex). Calls ring there
but do not hold; Partyline itself asks for more than 6 kbit/s. Voice is for IP links and faster radios.

Added later the same day:

- **Voicemail** (off at first): an unanswered call is answered after a set time (25 s at first), a greeting plays
  (two tones, or a 48 kHz mono WAV), up to a minute is kept on the node. Listed, played and deleted in Loom's Voice
  tab and in MeshFu, with a notice when one arrives.
- **Hosting a voice room server** (off at first): a Partyline server inside the node on its own identity, rooms
  with a codec each, optional password, announced. The node's own user joins it in-process; others over the mesh.
- **Sideband 2.3**: calls both ways with sound measured on both sides.

Findings: MeshChatX 4.12.2 in Docker without a sound card passes no sound through its own browser bridge (Loom's
packets arrive; nothing is played or sent, also from MeshChatX's own call page), so its side of the audio is
untested. Columba 2.4.11 cannot be tested on an x86 Android VM: its x86_64 builds carry no LXST voice libraries and
the arm64 build's Python stack does not run under ARM translation. Columba needs a real phone.

## Release 0.98 (2026-12-08)

MeshFu 0.98, a testing preview, with MeshFu Loom 0.98 and its add-ons Voice and Library at 0.98, published on GitHub
(Loom is not on PyPI yet; MeshFu's `reticulum` extra installs it from its GitHub release). Most features work; some
bugs remain in less common setups.

Open before 1.0: Columba on a real phone; MeshChatX's side of call audio; address cards, paper messages and telemetry
against Sideband; RNode setup on a real board; voice notes sent from the browser in a form other clients play, and
Codec2 playback; rooms shown as MeshFu channels; Loom on PyPI. The remaining phase 4 plugins (file sync, bulletin
board, HF and sound-card modems, Bluetooth LE to Columba phones, RNS over HTTP) come after 1.0.

## Toward 1.0 (MeshFu 0.99.3, Loom 0.99.3)

- **Voice notes play in the page.** Loom now keeps a received Codec2 note with its mode in the name
  (`voice-note-2400.c2`); Codec2 is raw frames with no header, so the mode is needed to play it. The Reticulum plugin
  turns Codec2 into a WAV file on request with pycodec2 (libcodec2, LGPL-2.1), which it already carries; Opus notes are
  handed to the browser as the Ogg file they came in. Chosen over a WebAssembly Codec2 in the page: nothing new to
  ship or build, every page stays as light as it is, and a note of a minute at 2400 bit/s is 18 KB, turned into
  sound in milliseconds. A ▶ Play button sits under the message in the chat and beside the file under Files. Notes kept
  before this have no mode in their name and are played as 2400 bit/s (what Sideband sends), with a note saying so.
  Codec2 450 and 450PWB have no binding in pycodec2 and stay download-only.
- **Rooms are channels.** Rooms joined with Loom's Rooms plugin (Reticulum Relay Chat) are MeshFu channels from
  number 64 up, after the groups: listed with the radio's channels and in the Inbox, read, sent to (up to 350 bytes a
  line), with unread counts like any channel. A room keeps its number while the radio exists; lines said while MeshFu
  was not listening are caught up once from Loom's history. A room is open to anyone on its hub, so it is never
  bridged. Rooms are joined on the node page; clearing a room's channel leaves it. A line's sender is shown by their
  LXMF address (worked out from their identity), so their name leads to the same person as their direct messages.
- **Voice and Library inside MeshFu's container**: they have been inside the Reticulum plugin since 0.99.0 (checked
  on the test install's Super image: both load), so nothing changes in the images. The container guide now says how
  to get LXST and where Library's ZIM files go.
- **Loom on PyPI**: `meshfu-loom`, `meshfu-loom-voice` and `meshfu-loom-library` 0.99.3 build as sdist and wheel and
  pass `twine check --strict`; installed from the wheels in an empty environment, Loom starts and both add-ons load.
  The names are free on PyPI. Publishing waits for the word to release.
