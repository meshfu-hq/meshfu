# Reticulum in MeshFu: plan for full integration

Status: plan, 2026-12-07. Goal of MeshFu 1.0 (see [ROADMAP.md](../ROADMAP.md)).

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

**The engine** (a Python package, working name `meshfu-rns`), built from MeshChatX's backend (its own code is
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
built from MeshFu's page parts. It installs with `pip install meshfu-rns`, as a container, or on a Raspberry Pi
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

- `meshfu-rns`: the engine and its own page. Minimal install: Python, Reticulum, LXMF; optional LXST for voice,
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

1. **Engine core from MeshChatX's backend**: own Reticulum instance, interfaces by API with presets (TCP,
   AutoInterface, UDP, RNode, KISS), RNode provisioning, identities, LXMF messaging with delivery states and
   resend, replies and reactions, the plugin host, the driver in MeshFu switched to the engine. *Ends when MeshFu
   talks to Sideband and MeshChat over the local network, the internet and LoRa, with no config file edited.*
2. **Core completed, first plugins**: peers list, identities and QR cards, stamps and tickets, paper messages,
   blocking (core); Propagation node and Rooms (plugins).
3. **Rich messages and the map**: images, files, voice notes, Sideband telemetry and location on the map,
   groups, bridges, "reach a person".
4. **Plugins**: Pages, Page hosting, Libraries, File sync, Network tools, Remote administration, Bots, Bulletin
   board, Monitoring, More interfaces, HF and sound-card modems.
5. **Voice plugins**: Voice (LXST calls and push-to-talk) and Voice rooms, installed separately.
6. **Standalone**: `meshfu-rns` with its own page, container and RadioHead role, settings export and adoption by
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

1. **Licensing (recommended, 2026-12-07): keep the engine a separate program.** Reticulum's license adds conditions (no use in systems meant to harm people, no use for AI
   training) that the GPL does not allow to be added to a GPL program. Before MeshFu ships an image that contains
   Reticulum, MeshFu needs a decision: an additional permission in MeshFu's license for linking with Reticulum,
   or keeping Reticulum strictly separate (the engine as its own program, which the plan already makes possible).
   LXST stays an optional, separately installed add-on.
2. **The engine's license and name.** Recommended: MIT (matching the MeshChat code it builds on). Name proposals:
   MeshFu Loom (recommended), MeshFu Rete, MeshFu Weave, MeshFu Warp, MeshFu Strand.
3. **Decided 2026-12-07: join the public testnet by default.** A new node connects to a public testnet hub as
   well as the local network. The first-run screen says so plainly, with one switch to stay local, and the
   display name announced starts empty until the person sets one.
4. **Decided 2026-12-07: voice is in 1.0, as the Voice plugin** (with Voice rooms), LXST installed separately.
