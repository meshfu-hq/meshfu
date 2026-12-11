# Roadmap

Where MeshFu is going. Plans change with what people need: suggest something with **💡 Suggest a feature** in
MeshFu, or open an [issue](https://github.com/meshfu-hq/meshfu/issues/new?template=feature_request.yml).

**Guiding principle: most of what is planned here comes as plugins.** An administrator switches each one on or off
with one press, nothing new is on until someone switches it on, and a plugin that is off costs no memory, processor
time or airtime. MeshFu stays as small as each group needs it to be.

**Guiding principle: when another project already has a good tool, MeshFu brings it in rather than rebuilding it.**
The tool stays itself, under its own license and with credit to its authors, and MeshFu gives it a page, accounts,
the map and the rest of MeshFu, as the Handheld radios plugin does with CHIRP. MeshFu builds its own only where
nothing suitable exists.
What already exists for each planned feature, with a pick for each: [docs/ROADMAP-CANDIDATES.md](docs/ROADMAP-CANDIDATES.md).

**Guiding principle: nothing written by others gets the keys to the kingdom.** Every integrated app and plugin gets
only the parts of MeshFu and Loom an administrator has granted it, nothing more (see "Permissions for each app"
below).

## Now: 0.98 (testing preview)

Most features work; some bugs remain in less common setups. This preview is out so people can try it while those are
worked out. Version 0.9 stays the release GitHub points to until 1.0.

New since 0.9: full Reticulum, through **MeshFu Loom**, a separate program that MeshFu starts for each Reticulum radio.

- Reticulum over the internet and the local network, not only through a LoRa radio.
- Messages that wait for people who are offline, held by propagation nodes (mailboxes on the network).
- Nomad Network pages and files: read them, and serve your own.
- The same inbox, map, bridges and plugins as Meshtastic and MeshCore.
- Voice calls and voice rooms, with the Loom Voice add-on.

Also in this preview: Meshtastic and MeshCore radios, maps, routes, TAK, plugins and the Handheld radios plugin
(CHIRP). MeshFu Pocket 0.9 and MeshFu RadioHead 0.5.

Why Loom is a separate program, and how to run it on its own: [meshfu.com/loom.html](https://meshfu.com/loom.html).

## Next: 0.99 (testing preview), the plugin system restructured

MeshFu 0.99 restructures the plugin system to slim down the release size. Every feature beyond the core, every kind
of radio included, becomes a plugin written for interface version 2, so an install carries only what its people use:

- **MeshFu Lite** ships with the core and the Meshtastic and MeshCore radio plugins; **MeshFu Super** is exactly the
  same program with every official plugin. Loom Lite and Loom Super the same way.
- Plugins get only the permissions an administrator grants, shown before each is added; official plugins run inside
  MeshFu, others in their own locked-down process, or every one separately in high-security mode.
- Official plugins live in their own repositories, with builds for x86-64 and 64-bit ARM where they need them.
- Docker images on GitHub and Docker Hub, with files for completely offline installs.
- The Handheld radios plugin redone to look, feel and behave like the CHIRP program its users know.
- Interface version 1 is deprecated, and ends in 1.0.

Details: [docs/RELEASE-PLAN.md](docs/RELEASE-PLAN.md).

## 1.0

- Finish the checks with other Reticulum apps: voice calls with Columba on a real phone, MeshChatX's side of a call,
  address cards and paper messages with Sideband, setting up an RNode on a real board.
- Voice notes recorded in the browser that other apps can play (some browsers record a format they do not), and
  Codec2 voice notes played in the page (today they can only be downloaded).
- Location and telemetry checked against Sideband itself.
- Reticulum rooms shown as channels in MeshFu, beside Meshtastic and MeshCore channels.
- The Voice and Library add-ons available inside MeshFu's container, not only beside a Loom run on its own.
- Fix the bugs people report from 0.98.
- Publish Loom and its add-ons on PyPI, so `pip install meshfu-loom` works.

The full Reticulum plan: [docs/RETICULUM-PLAN.md](docs/RETICULUM-PLAN.md).

## First, alongside 1.0: people and safety

The most important work next, in this order.

1. **Contact manager.** One address book for people, not radios: a person's Meshtastic, MeshCore and Reticulum
   identities linked into one contact, with notes, groups and the way each prefers to be reached. Messages, the map
   and "reach a person" all use it.
   - **History, off at first.** Three levels, for each contact's conversations and for each channel or room: no
     history at all; contact dates only (when you were in touch, and on which network, without what was said); or
     the full conversation.
   - **Search** through all kept history or one conversation, by person, channel, network, date or route.
   - **Packet travel, when known:** the route each message took, hop by hop, with the locations of the sender and of
     each hop; signal and noise at each hop; which of your radios or gateways heard it; the network, frequency and
     preset; the time it took, retries and whether delivery was confirmed; how busy the channel was; and for
     Reticulum, the path and the speed of each link. Totals for each person and channel (typical hops, delay and
     delivery rate), for people who log data.
   - **Encryption, optional:** contacts and history locked with one passphrase. Messages that arrive while it is
     locked are still kept, sealed so they can be read only after it is unlocked. A lost passphrase means lost data,
     and the setup says so.
   - **Export:** contacts as CSV (and vCard for phones); history as one CSV per conversation, channel or room in a
     single zip, with the packet travel details; the same as JSON for data logging. With encryption on, the export
     warns that CSV is plain text and offers a zip locked with a passphrase.
   - **Sharing a contact** from MeshFu to a phone or another person by Bluetooth, SMS, email or over the mesh,
     choosing exactly what goes with it (name only, or also identities on each network, phone, email, notes or
     last position). Received cards are added after a look at what they contain.
   - **Email and SMS gateways (plugins, off at first):** reach a contact who is not on a LoRa radio right now.
     A message to them can go out as an SMS (through MeshFu's cellular modem, or an SMS service) or an email, and
     their answer by SMS or email comes back into the same conversation and onto the mesh. Only contacts you allow
     can send onto the mesh this way, each with a limit on how much, so the gateway cannot be used to flood the
     radio channel. Email uses an ordinary mailbox (SMTP to send, IMAP to receive).
2. **Safety.**
   - **Duress code:** a phrase or PIN that looks normal on screen but quietly alerts chosen people, with your position.
   - **Check-in timers:** "I will check in by 4 pm". If you have not, MeshFu alerts the people you chose, with your
     last known position.
   - **"Are you OK?" sweep:** after an event, one message asks everyone, and the answers become a list: OK, need help,
     no answer yet.
   - **Net control:** a roll call run as on a voice net, with who answered and when, kept as a log.
   - **Geofences:** an alert when someone enters or leaves an area you draw, such as camp or a danger zone.
3. **Mutual aid board.** Needs and offers ("need generator fuel", "have water filters"), sorted by distance, sent in
   short form over the mesh and matched with the people nearby.
4. **Coverage planner.** Predicts from the terrain what a repeater would cover at a spot you pick, and compares that
   with what nodes actually report, so weak spots and good repeater sites show on the map.
5. **Airtime advisor.** Shows which nodes, features and settings use up the channel, and flags a node that is hurting
   the network: sending too often, on the wrong region or preset, or rebroadcasting too much. It works with the
   coverage planner: the planner shows where coverage is missing, the advisor shows where airtime is wasted, and
   together they suggest the fix (a better repeater site, a different preset, a quieter node). If you switch it on,
   MeshFu can send a node's owner a short, polite direct message saying what is wrong and how to fix it, at most once
   a day per node.

## Maps

- **Topo from elevation data, sharp at any zoom.** The Contour lines plugin (0.99) draws contour lines from
  Contournado, a free dataset of US contour lines, every 20 feet, by state, laid over any base map and offline once
  downloaded, with heights on the lines in feet or meters. Still to come: Contournado's first published release (the
  plugin downloads from it), and hillshade from the same elevation files (Mapterhorn's, cut by state), which suits
  handhelds especially (the Android app, MeshFu Pocket).

## Phones and home

- **MeshFu for Android.** An app that connects to your MeshFu server: notifications for messages and alerts (check-in
  reminders, duress, "Are you OK?"), the inbox, map and contacts, and the phone's position shared with MeshFu if you
  allow it. It is also the phone side of the contact manager: contacts shared by Bluetooth, and the phone's own SMS
  usable as the SMS gateway when the server has no cellular modem. Every part is off until switched on. Published as
  an APK on GitHub, and on F-Droid if it is accepted there.
- **Home Assistant plugin.** Both ways, off at first:
  - mesh to Home Assistant: nodes, their battery, telemetry and positions as Home Assistant entities, and messages,
    alerts and check-ins as events that start automations;
  - Home Assistant to the mesh: send a message to a contact or channel from an automation (a sensor alarm, a power
    cut, a generator start), and let allowed contacts ask for a status or run a chosen action by message.
  MeshFu's Data feed plugin already passes messages and readings to Home Assistant through MQTT; this plugin makes it
  a proper integration, set up from both sides.

## Look and feel

MeshFu already follows the device's light or dark setting, and has Light, Dark, Night (red on black) and High
contrast themes, accent colors, dark palettes and a text size. Next:

- **Granular theming:** every color can be changed on its own (backgrounds, text, lines, buttons, alerts, the
  message bubbles of each network, channel colors, map markers and trails), with a live preview and a way back to
  the theme it started from.
- **Theme manager** (0.99, under Settings): one list of the built-in themes, your own and those the server offers,
  with use, duplicate, edit (the ten main colors, seen live, with a warning when text gets hard to read), rename,
  delete, and export or import as a small JSON file. An administrator offers themes to everyone and sets the one
  devices start with. Still to come: themes in the instance export.
- **A theme repository:** a public repository of its own (`meshfu-themes`) where anyone can add a theme with a pull
  request. Each theme is checked automatically before it is accepted: the file is valid, text is readable against
  its background, and it works in the Night and high-contrast cases it claims to. The theme manager browses it,
  shows previews, installs a theme with one press and offers updates; a copy of the list is kept, so themes already
  fetched stay available with no internet.
- **Following the system more closely:** besides light and dark, the system's accent color, its high-contrast and
  forced-colors modes (as on Windows), reduced motion, and its text size.
- **Night by the clock:** switch to the Night theme at dusk and back at dawn, worked out from the server's position.
- **The map along with it:** map styles and overlays that follow the theme, including a dark and a red night map.
- **The Android app** follows the phone's theme, including Android's own colors taken from the wallpaper.

## Post-quantum cryptography

Every key, signature and encrypted file names its algorithm, so algorithms can change without breaking anything.
Where MeshFu chooses, it moves to hybrid post-quantum schemes (a classical and a post-quantum algorithm together):
first the links that cross the internet (HTTPS between browsers, servers and apps; an optional extra layer between
Loom nodes over IP), then sealed messages, encrypted backups and plugin approvals. LoRa packets are too small for
post-quantum public keys; there, channel keys handed over in person (join cards) are the protection, and MeshFu shows
which conversations depend on what. Details: [docs/API-PLAN.md](docs/API-PLAN.md).

## Stats for geeks

A page for people who want every number, built on the Monitor that already shows health, statistics, signal, a graph
and a packet sniffer for one radio at a time. A plugin, off at first.

- **One dashboard for everything,** across all radios and networks at once, over any time range:
  - radios: airtime and channel use, noise floor, packets sent, heard, relayed, duplicated, dropped and bad, signal
    and noise spread, battery and temperature;
  - the mesh: nodes heard over time, hops, routes, how many messages got through and how long they took, per node,
    channel and network;
  - Reticulum through Loom: each connection's traffic and speed, paths known, announces heard, links made and lost,
    the mailbox (propagation node) and its peers, rooms, voice calls;
  - MeshFu itself: processor and memory for MeshFu, each Loom, CHIRP and each plugin's own program, database size,
    queues, open pages, bridges and gateways, API response times.
- **Every panel exportable:** CSV or JSON for its time range, a picture of the chart, and the whole dashboard as a
  Grafana dashboard. Live feeds to Prometheus and InfluxDB, as Loom already offers.
- **Logging switched part by part:** each of MeshFu's and Loom's processes and subsystems (each radio's driver, the
  bridges, TAK, MQTT, automation, each plugin, Loom's Reticulum, LXMF and each Loom plugin) can be off, errors only,
  normal or detailed, separately. Raw packet capture for each radio, off at first. A size and age limit for each log,
  logs downloadable from the page, and message text and keys left out of logs unless asked for.

## After 1.0: more Reticulum

- File sync between nodes.
- Bulletin boards, which RetiBBS-style clients can also read and write.
- Bots built with LXMFy running beside MeshFu, including its Home Assistant bots.
- Reticulum's traffic figures (each connection's speed and use) in MeshFu's telemetry charts and its Grafana feed.
- Testing on simulated networks with Reticulated (the Reticulum simulator): large, lossy and many-hop networks
  before they are tried on real radios.
- HF radios and sound-card modems.
- Bluetooth links to Columba phones.
- Reticulum over HTTP.

## Integrated external apps

Some of the best radio software already exists as its own program. MeshFu brings such programs in the way the
Handheld radios plugin brings in CHIRP: the program stays itself, and MeshFu gives it a page, accounts, the map
and the rest of MeshFu. Each one:

- runs as its own program, so one that stalls never stops MeshFu;
- is pinned to a tested version: a weekly job checks for new versions, tests them against MeshFu, and only then
  publishes them;
- updates from the page with one click, checks itself before it is used, and can go back to the version before;
- is off until an administrator switches it on, and keeps its own license.

Planned, roughly in this order:

1. **Hamlib (`rigctld`):** sets a radio's frequency and mode, for hundreds of models. Several of the tools below
   build on it.
2. **Pat (Winlink):** email over radio, used by emergency groups, with Pat's own page inside MeshFu.
3. **JS8Call:** typed chat over HF radio that can pass messages along through other stations, with its messages in
   MeshFu's inbox like any other network's.
4. **WSJT-X (FT8, FT4):** shows on MeshFu's map which bands are open and to where.
5. **rtl_433:** readings from hundreds of wireless sensors (weather stations, thermometers, tire pressure) picked up
   with a cheap SDR receiver, in MeshFu's telemetry charts.
6. **multimon-ng (SAME):** the alert codes NOAA Weather Radio broadcasts, decoded and raised as MeshFu alerts.
7. **SatDump:** weather-satellite pictures received with an SDR and laid over the map, with no internet needed.
8. **OpenWebRX+:** a radio receiver in the browser, with a waterfall and many decoders, as a page MeshFu manages.
9. **Satellite passes (predict or Gpredict):** when the ISS and the amateur satellites pass overhead. The ISS relays
   APRS, which MeshFu already speaks.
10. **Wavelog:** a logbook on the web, so contacts made with any of the above are logged by themselves.
11. **qdmr (DMR radios), with encryption:** DMR radios programmed from MeshFu (channels, talk groups, contacts), as the
    Handheld radios plugin does for analog radios with CHIRP, including their encryption: Basic Privacy, Enhanced
    Privacy (ARC4) and AES-256 where the radio supports it. Keys are kept encrypted in MeshFu, given to the radios of
    a group together, and changed on a schedule, with a list of which radio holds which key. Encryption is only for
    licences that allow it, such as business and public-safety licences; it is not allowed on amateur bands, and
    GMRS does not allow DMR. Basic Privacy is weak and is shown as such.

Each keeps its own license and runs beside MeshFu, not inside it.

### Permissions for each app

Page plugins already ask for permissions (nodes, location, messages, packets, sending, places, the map, maps, the
internet), which an administrator grants when switching one on. Every integrated app and every plugin, in MeshFu and
in Loom, gets the same, made finer:

- **Nothing by default.** An app gets only what it was granted, shown before it is switched on, as a phone shows an
  app's permissions. An update that asks for more waits until an administrator agrees.
- **A clear screen before adding one.** When an administrator adds a plugin or app, MeshFu shows, in plain words:
  - what it will have access to;
  - what it **needs** to work at all, and what is **optional**: each optional permission can be declined, and the
    plugin then works without the parts that use it;
  - who wrote it, its license and version, and a link to the official page of the project it comes from.
- **Approved plugins from other developers** show a notice before they are added: the MeshFu project has checked
  this version, but it is written and maintained by a third party, not by MeshFu. With it, a standard warning about
  plugin safety: a plugin runs code on this server, so grant only what it needs, keep it up to date, and switch it off
  if it behaves unexpectedly. Third-party plugins that have not been checked show a stronger warning.
- **Only administrators add plugins and apps,** of any kind.
- **Interface version 2 for third parties.** Version 1's broad permissions stay for official plugins only; a
  third-party plugin must be written for version 2. Third-party plugins written for version 1 stop running from the
  release that brings version 2.
- The API design for all of this: [docs/API-PLAN.md](docs/API-PLAN.md).
- **Fine-grained grants:** read or send, and for which radios, networks, channels, rooms and contacts; positions
  (this server's, or others', and how precise), and trails as a permission of their own, coloured on the map by age
  (red newest, blue oldest); contacts and history (dates only, or content); files and folders;
  the map; the internet (which addresses); radio settings; Loom's settings; accounts. Administrator rights are never
  granted to an app.
- **Its own key for each app,** limited to what it was granted and changeable or revocable at any time. Apps never
  see MeshFu's or Loom's own keys, the API tokens of other apps, passwords or encryption keys: MeshFu passes calls on
  for them, as it already does for Loom's voice audio.
- **Kept apart:** each app runs as its own program, with only the network access and folders it was granted, and a
  limit on processor, memory and how often it may send, so one cannot crowd out the radio channel or the server.
- **Seen and logged:** what each app did, in the audit log and the stats page; an app that tries something it was
  not granted is refused, logged and shown to administrators.
- **Loom too:** plugins from others run outside Loom's own process and reach it only through its API with their own
  limited key. Today a Loom plugin runs inside Loom with full access, which is fine for Loom's own plugins only.

## Further out

**Meshtastic and MeshCore**

- **Repeater power planner:** battery and solar panel sizes worked out from a repeater's own voltage and current.
- **Interference watch:** noise and signal trends at each node, with an alert when a site suddenly gets worse.
- **Compression:** a shared dictionary between MeshFu, Pocket and RadioHead, fitting two to three times more text in
  a message.
- **Short forms:** standard reports (ICS-213, situation reports, resource requests) packed into a few bytes and shown
  in full at the other end, and passed to TAK.
- **Tiny pictures:** a small picture that sharpens as its pieces arrive. Off at first, because it costs airtime.
- **Settings for many nodes:** the same channels and settings sent to a set of nodes, with a warning for any that
  has the wrong region, preset or key.
- **Changing a private channel's key** over the mesh, with a time for everyone to switch.
- **Signed announcements:** broadcasts that others can check really came from the person or group named. Today
  anyone can pretend to send one.
- **Voice radio to text, by keyword:** a handheld or other voice radio heard through a receiver on this server (an SDR
  or a radio's audio into the computer), its speech turned into text on this server, with no internet. A
  transmission that starts with a recognized keyword is passed as a text message to a chosen private channel on
  Meshtastic, MeshCore or Reticulum; anything else is ignored. One way only: speech to text, nothing is spoken back
  (no text-to-speech). Off until switched on, with the keywords, the channel and who may use it set by an
  administrator.

**Reticulum**

- **Steganography:** a message hidden inside an ordinary-looking picture or text, so that only people who know
  where to look can tell there is a message at all. Off until switched on, and never on amateur radio bands, whose
  rules forbid hiding what a message means.
- **Disappearing messages:** deleted on both ends after a time you set.
- **Dead drops:** an encrypted message or file left on a mailbox node for someone to collect later, without contact
  between the two of you.
- **Checking contacts in person:** compare a short code or scan each other's QR code, and the contact is marked as
  checked.
- **Cover traffic:** optional filler messages and timing, so someone watching cannot tell when real messages go.
- **Map tiles over Reticulum:** a node shares its offline maps, so another site has maps with no internet.
- **A shared file library:** files split into pieces that several nodes keep and pass on, with no central server.
- **Shared notes and lists:** a plan, a task list or a roster several people edit, which catches up whenever their
  nodes reach each other.
- **Group addresses:** one message to a group's own address, instead of a copy sent to every member.
- **A directory of the network:** which hubs and relay nodes are up, and how fast they are.

**Both**

- **Text to speech, also over analog radio:** messages and alerts read aloud on the server or in the browser, and
  sent as speech over a voice radio (GMRS or amateur) so people with ordinary handhelds hear them: a mesh message
  for someone without a mesh radio, a duress or check-in alert, a weather warning. Spoken offline with an existing
  voice engine (such as Piper or eSpeak NG), and keyed through a radio interface (a sound-card cable with push to
  talk, or Hamlib). Off at first, with a choice of what may be spoken and a limit on how often. It follows the rules
  of the band: the station's call sign spoken as required, only on services where the licence allows it (not FRS),
  and nothing sent that is not allowed there.
- **Drill mode:** practice traffic and events for exercises, marked so they cannot be taken for real ones.
- **Two MeshFu servers kept in step:** waypoints, drawings and rosters shared between servers, over the mesh or the
  internet.
- **Join cards:** wallet-size QR cards for a channel or a Reticulum contact, printed from MeshFu.

## MeshFu Pocket

- Maps and simple navigation.
- More of the Meshtastic app's settings on the reader itself.

## MeshFu RadioHead

- Proven on more Raspberry Pi models and radio sticks.
