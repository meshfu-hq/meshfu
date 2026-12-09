# Roadmap candidates: what already exists for each planned feature

MeshFu's guiding principle is to bring in a good tool from another project rather than rebuild it, and to build its
own only where nothing suitable exists (see [ROADMAP.md](../ROADMAP.md)). This page lists, for each planned feature,
the projects, libraries and standards found, with a recommendation.

Checked 2026-12-09 against the projects' own repositories, registries and documents (license files, last push,
latest release). "Unverified" marks what could not be confirmed. Licenses and activity change: check again before
building on any of these.

How license affects use:

- MeshFu is GPL-3.0-only (with an additional permission for Reticulum and LXMF); MeshFu Loom and its core are MIT.
- Permissive code (MIT, BSD, Apache-2.0, 0BSD, Unlicense, Zlib, ISC) can be used as a library in either.
- GPL-3.0 code can be a library in MeshFu, but only a separate process beside Loom (or a GPL add-on, as the Library
  add-on is).
- GPL-2.0-only, AGPL-3.0 and anything non-commercial or no-derivatives: separate process at most, never copied in.
- No license file: not used.

## People and safety

### Contact manager

| Part | Pick | License | Notes |
|---|---|---|---|
| vCard import and export | [vobject](https://github.com/py-vobject/vobject) (py-vobject) | Apache-2.0 | vCard 3.0 and 4.0, v0.9.12 (2026-12). The old skarim/vobject has no license file. Radio identities as `IMPP:` URIs or `X-MESHTASTIC` / `X-MESHCORE` / `X-LXMF` fields |
| CSV and JSON export | Python standard library | | |
| Encryption at rest | [SQLCipher](https://github.com/sqlcipher/sqlcipher) with [sqlcipher3](https://github.com/coleifer/sqlcipher3) | BSD-3, Zlib | Whole database under one passphrase; a drop-in for sqlite3 |
| Messages kept while locked | [PyNaCl](https://github.com/pyca/pynacl) `SealedBox` | Apache-2.0 | Sealed to a stored public key; the private key wrapped by the passphrase (Argon2id) |
| Encrypted exports and backups | [pyrage](https://github.com/woodruffw/pyrage) ([age](https://github.com/FiloSottile/age) format) | MIT (age BSD-3) | Opens with the standard `age` tool |
| Search | SQLite FTS5 | built in | The index stays inside the encrypted database, so it leaks nothing |
| Packet travel log | Our own CSV / JSONL (and GPX for positions), fields modelled on [Malla](https://github.com/zenitraM/malla) | MIT | No standard exists |

Related dashboards, as references or links rather than code: [potato-mesh](https://github.com/l5yth/potato-mesh)
(Apache-2.0; Meshtastic, MeshCore and Reticulum), [HopWatch](https://github.com/W9MDM/HopWatch) (GPL-3.0),
[MeshInfo](https://github.com/MeshAddicts/meshinfo) (GPL-3.0), meshview and meshmap.net (AGPL-3.0, separate only).

### Sharing a contact

- vCard 4.0 (RFC 6350) through vobject, with only the fields chosen.
- The networks' own forms, carried inside the vCard and as QR codes:
  - Meshtastic: `https://meshtastic.org/v/#<SharedContact>` (the `SharedContact` protobuf in meshtastic/protobufs);
  - MeshCore: `meshcore://contact/add?name=…&public_key=…&type=…` ([docs.meshcore.io/qr_codes](https://docs.meshcore.io/qr_codes/));
  - Reticulum: `lxma://<address>:<key>` (Columba's and MeshChatX's form; Loom already uses it).
- Recommendation: our own share sheet on these formats.

### Email and SMS gateways

- Email: Python's `smtplib` and `imaplib`, with [imap-tools](https://github.com/ikvk/imap_tools) (Apache-2.0) and,
  for receiving directly, [aiosmtpd](https://github.com/aio-libs/aiosmtpd) (Apache-2.0).
- SMS: MeshFu's existing cellular modem path (ModemManager), and as a second way the phone itself through
  [SMS Gateway for Android](https://github.com/capcom6/android-sms-gateway) (Apache-2.0, very active, REST API and
  web hooks). [Gammu](https://github.com/gammu/gammu) is GPL-2, so a separate daemon only.
- References (GPL-3.0, ideas and code usable in MeshFu): [mesh-api](https://github.com/mr-tbot/mesh-api),
  [meshing-around](https://github.com/SpudGunMan/meshing-around), [MeshSat](https://github.com/meshsat/meshsat).
- Avoid: Nnnnest/mesh-email-gateway (non-commercial license).
- Recommendation: a thin plugin on imap-tools and smtplib, with modem and phone as the two SMS backends.

### Duress code

- No standard. Prior art: GrapheneOS's duress PIN (wipes the phone), [Duress](https://github.com/x13a/Duress) and
  [Wasted](https://github.com/x13a/Wasted) (GPL-3.0), emergency keywords in mesh-api and meshing-around.
- Recommendation: build our own. A second passphrase opens a normal-looking session and quietly raises the existing
  alerts (mesh, apprise, TAK). No wipe by default; any wipe option carries a clear warning.

### Check-in timers

- Model: [Healthchecks](https://github.com/healthchecks/healthchecks) (BSD-3): a period plus a grace time, then an
  alert. Also [dead-man-hand](https://github.com/bkupidura/dead-man-hand) (GPL-3.0),
  [LastSignal](https://github.com/giovantenne/lastsignal) (MIT), meshing-around's check-in module.
- Recommendation: build our own small scheduler on that model, wired into the existing alerts.

### "Are you OK?" sweep

- Record layout: FEMA ICS-211 (check-in list) and ICS-213. Winlink's check-in forms, reachable through
  [Pat](https://github.com/la5nta/pat) (MIT), already on the external apps list.
- Recommendation: build our own sweep (reply OK or NEED HELP, track by contact, flag who has not answered), exported
  as ICS-211-style CSV.

### Net control

- [Ham.Live open-source edition](https://github.com/Constant-Digital-Holdings-LLC/hamlive-oss) (MIT; check-in and
  station order), [NetCtrl](https://codeberg.org/ThatNaysayer/NetCtrl) (MIT), JS8Call's `@GROUP` calls (GPL-3.0).
  NetLogger is freeware, not open (unverified).
- Recommendation: build our own roll-call log on Ham.Live's model; CSV, ICS-211 and ADIF export.

### Geofences

- [Shapely](https://github.com/shapely/shapely) (BSD-3) for point-in-area; areas as GeoJSON drawn on the MeshFu map.
  Models: [Traccar](https://github.com/traccar/traccar) (Apache-2.0, too heavy to embed),
  [OwnTracks Recorder](https://github.com/owntracks/recorder) regions (GPL-2.0-or-later).
- Recommendation: Shapely and GeoJSON, with enter and leave events into MeshFu's automation.

### Mutual aid board

- Platforms, too heavy to embed: [Sahana Eden](https://github.com/sahana/eden) (MIT, active),
  [Ushahidi](https://github.com/ushahidi/platform) (AGPL-3.0).
- Formats: [EDXL-RM 1.0](https://docs.oasis-open.org/emergency/edxl-rm/v1.0/EDXL-RM-SPEC-V1.0.html) (OASIS; has
  requests and responses but no offer message), [HXL](https://github.com/HXLStandard/libhxl-python) (Unlicense) for
  tagged CSV, Open Referral HSDS (describes services, not needs).
- Recommendation: build our own light board (need or offer, category, quantity, place, expiry) with HXL-tagged CSV
  and optional EDXL-RM-shaped export.

### Coverage planner

- [Meshtastic Site Planner](https://github.com/meshtastic/meshtastic-site-planner) (GPL-3.0, active): SPLAT!'s
  Longley-Rice model compiled to WebAssembly, runs in the browser, works offline once installed. It fetches terrain
  from AWS Terrain Tiles, so offline use needs a local copy of the tiles.
- [SPLAT!](https://github.com/jmcmellen/splat) (GPL-2.0, separate process) for batch runs.
  [itmlogic](https://github.com/edwardoughton/itmlogic) (MIT, pure Python, point to point only, quiet).
  Signal-Server was retired by its maintainer.
- Terrain: AWS Terrain Tiles (SRTM), USGS 3DEP and Copernicus GLO-30 (terms unverified).
- Recommendation: integrate Meshtastic Site Planner with a local terrain mirror; SPLAT! for batch work.

### Airtime advisor

- Inputs already reported by the radios: Meshtastic `channel_utilization`, `air_util_tx`, `num_packets_rx_bad`,
  `num_tx_relay`, `num_tx_relay_canceled`; MeshCore `noise_floor`, `tx_air_secs`, `rx_air_secs` through
  [meshcore_py](https://github.com/meshcore-dev/meshcore_py) (MIT).
- References: Malla (MIT, analyses reusable), [MeshSense](https://github.com/Affirmatech/MeshSense) (GPL-3.0,
  slowing), HopWatch and potato-mesh.
- Recommendation: build our own on the telemetry MeshFu already collects (utilisation trends, top senders, relay
  ratios), borrowing Malla's analyses.

## Phones and home

### MeshFu for Android

- Wrap the existing page: [Bubblewrap](https://github.com/GoogleChromeLabs/bubblewrap) (Trusted Web Activity,
  Apache-2.0) or Capacitor (MIT).
- Notifications without Google: [UnifiedPush](https://unifiedpush.org/) with [ntfy](https://github.com/binwiederhier/ntfy-android)
  (Apache-2.0).
- The phone's SMS: [SMS Gateway for Android](https://github.com/capcom6/android-sms-gateway) (Apache-2.0).
- References: [Home Assistant Companion](https://github.com/home-assistant/android) (Apache-2.0),
  [Meshtastic-Android](https://github.com/meshtastic/Meshtastic-Android) (GPL-3.0).
- Recommendation: page in a wrapper, UnifiedPush or ntfy for alerts, SMS Gateway for Android for SMS; a native app
  only where the wrapper falls short.

### Home Assistant plugin

- [MQTT Discovery](https://www.home-assistant.io/integrations/mqtt/) from MeshFu's Data feed plugin: entities appear
  in Home Assistant with no custom integration.
- Existing integrations to point people to for direct radio access:
  [meshtastic/home-assistant](https://github.com/meshtastic/home-assistant) (GitHub shows GPL-3.0 while its README
  says MIT; check) and [meshcore-ha](https://github.com/meshcore-dev/meshcore-ha) (MIT).
- Recommendation: MQTT Discovery first; a custom integration only if Discovery cannot do something needed.

## Look and feel

| Feature | Pick | License | Notes |
|---|---|---|---|
| Theme file format | [W3C Design Tokens](https://www.designtokens.org/tr/2025.10/) (first stable version 2025-10) | W3C | JSON with `$value` / `$type`, plus a small `$extensions.meshfu` block (name, author, license, light, dark and night modes) |
| Colour schemes from one colour | [material-color-utilities](https://github.com/material-foundation/material-color-utilities) | Apache-2.0 | Also Material You on Android. The Theme Builder itself is archived |
| Contrast checks in the editor | [culori](https://github.com/danburzo/culori) | MIT | WCAG 2 contrast, OKLCH. Not APCA: its license is restrictive |
| Theme file checks | [ajv](https://github.com/ajv-validator/ajv) JSON Schema | MIT | In the editor and in the theme repository |
| Theme repository | `meshfu-themes` with a GitHub Action (schema, contrast for each mode, optional preview picture) | | Models: [HACS](https://github.com/hacs/default) (MIT), Obsidian's community themes |
| Following the system | CSS `prefers-contrast`, `forced-colors`, `prefers-reduced-motion`, `rem` sizes; Svelte's `MediaQuery` | | All widely supported. `AccentColor` returns the real colour only in some cases (installed apps in Chrome), so it is a hint with a fallback |
| Night by the clock | [SunCalc](https://github.com/mourner/suncalc) | BSD-2 | Active again (v2.1.4, 2026-11). astral (Apache-2.0) if the server decides |
| Map following the theme | [Protomaps basemaps](https://github.com/protomaps/basemaps) flavors | code BSD-3, design CC0 | light, dark, white, grayscale, black; a red night flavor is a colour object on `black`. No maintained red MapLibre style exists |
| Android colours | a seed colour passed from the app to the page, schemes made with material-color-utilities | | WebView does not expose them by itself |

## MeshFu 1.0 items

- **Voice notes other apps play.** LXMF's audio modes are Codec2 (0x01 to 0x09) and Opus in OGG (0x10). Recording
  in the browser gives WebM (Chrome, Firefox) or MP4 (Safari). Pick: remux to OGG on the server with
  [PyAV](https://github.com/PyAV-Org/PyAV) (BSD-3; a copy for WebM, a re-encode for Safari's AAC). In the browser,
  [Mediabunny](https://github.com/Vanilagy/mediabunny) (MPL-2.0) can do the same. Reticulum MeshChat labels WebM as
  OGG; do not copy that.
- **Codec2 playback.** Pick: decode on the server in Loom with libcodec2 ([codec2](https://github.com/drowe67/codec2),
  LGPL-2.1) through ctypes or pycodec2 (BSD-3, archived but on PyPI), and send WAV or OGG to the page.
  codec2-emscripten carries GPL-2.0 SoX code, so it is avoided. Check against Sideband whether a mode header byte
  comes before the frames.
- **PyPI.** Trusted Publishing with `pypa/gh-action-pypi-publish` (no token, `id-token: write` on the publish job
  only, a `pypi` environment, attestations on by default, build in a separate job).
- **LXST** (Sideband's voice library) is CC BY-NC-ND: never copied or bundled; installed by the user, as now.

## Stats for geeks

- Charts in the page: [uPlot](https://github.com/leeoniya/uPlot) (MIT, small and fast for long time series) or
  [Apache ECharts](https://github.com/apache/echarts) (Apache-2.0, more chart kinds, larger). Licenses and activity
  to be checked again before choosing.
- Dashboards outside MeshFu: Grafana dashboard JSON as the export format; Prometheus and InfluxDB feeds as Loom's
  Monitoring plugin already provides.
- Process figures: [psutil](https://github.com/giampaolo/psutil) (BSD-3) for processor and memory per process.
- Logs: Python's `logging` with a named logger per subsystem and per-logger levels; packet capture as pcap-style
  files where a format exists (Meshtastic packets as their protobufs, Reticulum packets raw).

## After 1.0: more Reticulum

| Feature | Pick | License | Notes |
|---|---|---|---|
| File sync | [RNS-Filesync](https://github.com/Quad4-Software/RNS-Filesync) | BSD-2 | Changed blocks only, rights per peer, experimental. Archived on GitHub (moved to the authors' own host), so pin a copy |
| Bulletin boards | [RetiBBS](https://github.com/kc1awv/RetiBBS) protocol | MIT | Alpha; Loom speaks its command protocol so RetiBBS clients connect. [mesh-bbs](https://github.com/Colorado-Mesh/mesh-bbs) (GPL-3.0) is a close design reference: boards over LXMF, Nomad Network, Meshtastic and MeshCore |
| Bots | [LXMFy](https://github.com/Quad4-Software/LXMFy) | 0BSD | On PyPI (2.1.1); GitHub archived. Its Home Assistant bot (lxmf-ha-conversations) could not be checked; a small bot calling Home Assistant's API is simple to write |
| Traffic figures | `rnstatus --json` and RNS statistics; [RNMon](https://lavaforge.org/Reticulum-Things/rnmon) | MIT | RNMon writes InfluxDB only; no Reticulum Prometheus exporter exists, and Loom already has both |
| Simulated networks | [Reticulated](https://codeberg.org/rfnxdev/Reticulated) | Unlicense | Real rnsd instances with set speed, MTU and loss, in a web page |
| HF and sound-card modems | [modem73](https://codeberg.org/rfnxdev/modem73) with [modem73interface](https://codeberg.org/rfnxdev/modem73interface); [Dire Wolf](https://github.com/wb2osz/direwolf) for VHF packet; Hamlib `rigctld` for PTT | Unlicense; GPL-2.0 (process); LGPL | Below about 600 bit/s, LXMF retries flood. VARA is closed, ARDOP has no Reticulum interface |
| Bluetooth to Columba | [ble-reticulum](https://github.com/torlando-tech/ble-reticulum) `BLEInterface` | MIT | Linux and BlueZ; Columba uses a port of it. Needs a real Columba phone to confirm |
| Reticulum over HTTP | [RNS-over-HTTP](https://github.com/Quad4-Software/RNS-over-HTTP) `HTTPInterface` | MIT | Archived; pin and maintain a copy |

## Further out

### Meshtastic and MeshCore

| Feature | Pick | Notes |
|---|---|---|
| Repeater power planner | [pvlib](https://github.com/pvlib/pvlib-python) (BSD-3); [PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/getting-started-pvgis/api-non-interactive-service_en) off-grid calculation when online | Our own load model (airtime and duty cycle); cache PVGIS results for offline use |
| Interference watch | The radios' own noise floor and counters (Meshtastic `LocalStats`, MeshCore stats); optional `rtl_power` sweeps (GPL-2.0, process) | Which Meshtastic firmware fills in `noise_floor` is unverified |
| Compression | zstd with a shared, versioned dictionary ([python-zstandard](https://github.com/indygreg/python-zstandard), BSD-3) for server-to-server payloads | Plain text stays with the firmware's own Unishox2 (Apache-2.0) |
| Short forms | Our own small protobuf schemas mapped to ICS-213, [CAP 1.2](https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html) and SALUTE; CAP XML and TAK GeoChat made at the server | Winlink forms through Pat |
| Tiny pictures | [SSDV](https://codeberg.org/fsphil/ssdv) (GPL-3.0, process) for pictures that sharpen as packets arrive, with a WebP thumbnail first | SSDV's 256-byte packets need adapting to about 200 bytes (unverified). [meshcore-open](https://github.com/zjs81/meshcore-open) (MIT) has image sharing to stay compatible with where practical |
| Settings for many nodes | [Meshtastic Python](https://github.com/meshtastic/python) (GPL-3.0) `--configure` / `--export-config` and `--dest`; [meshcore-cli](https://github.com/meshcore-dev/meshcore-cli) (MIT) | No fleet manager exists: our own page with templates, a difference view and a dry run |
| Changing a channel key | Meshtastic remote admin (admin keys, 300 s session) | No tool exists: our own staged change, farthest nodes first, old key kept as a second channel meanwhile |
| Signed announcements | **Meshtastic 2.8 already signs broadcasts** (XEdDSA, `xeddsa_signed`; 2.8.1 still alpha); MeshCore adverts are signed | Show the signed mark; our own Ed25519 signature ([PyNaCl](https://github.com/pyca/pynacl)) only for older Meshtastic and MeshCore channels |

### Reticulum

| Feature | Pick | Notes |
|---|---|---|
| Steganography | [stegpy](https://github.com/izcoser/stegpy) (MIT) for pictures and sound; our own zero-width text following [StegCloak](https://github.com/KuroLabs/stegcloak) (MIT, JavaScript) | [Stegano](https://github.com/cedricbonhomme/Stegano) is GPL-3.0 (an add-on only). Hiding in pictures does not survive recompression and can be detected: described as light deniability, not strong secrecy |
| Disappearing messages | Our own, in LXMF's custom fields (0xFB / 0xFC): a timer that starts when read | LXMF has no expiry field and no client has a convention; only cooperating clients obey it |
| Dead drops | LXMF propagation nodes (hold messages up to 30 days) and a throwaway identity whose key is handed over in person | No separate project; a convention on Loom's own mailbox |
| Checking contacts in person | Our own: the key's fingerprint as number groups and a QR code, marked checked, cleared if the key changes | Signal's safety numbers and Threema's levels as models |
| Cover traffic | Our own, following Loopix: optional, rate-limited filler on IP links only | Nothing for Reticulum exists; never on LoRa or HF |
| Map tiles over Reticulum | Our own tile request handler serving [PMTiles](https://github.com/protomaps/PMTiles) (BSD-3, spec CC0) or MBTiles as Reticulum resources | No server exists; LoRa carries only small areas |
| Shared file library | Our own chunk manifests (SHA-256, as BitTorrent v2 and IPFS do) sent as Reticulum resources | [Reticulum-Decentralized-File-Server](https://github.com/landandair/Reticulum-Decentralized-File-Server) (GPL-3.0) is a proof of concept to read |
| Shared notes and lists | [pycrdt](https://github.com/y-crdt/pycrdt) (MIT, Yjs-compatible) synced when nodes link | automerge-py (MIT) is less mature on PyPI; [meshlogd](https://github.com/meshlogd/meshlogd) (Apache-2.0) is early |
| Group addresses | A hub that fans out, compatible with [reticulum-group-chat](https://github.com/thatSFguy/reticulum-group-chat)'s specification (MIT), which works with stock clients | RNS `GROUP` destinations only for broadcast-only uses |
| Directory of the network | Our own, from Reticulum's own interface discovery announces (RNS 1.6.2) and path table | Link to rmap.world and directory.rns.recipes; no API or terms, so not scraped |

### Both networks

| Feature | Pick | Notes |
|---|---|---|
| Drill mode | Our own exercise flag with CAP `Exercise` / `Test` meaning and a visible EXERCISE prefix | [Meshtasticator](https://github.com/meshtastic/Meshtasticator) (CC BY 4.0) to plan offline; FEMA HSEEP as the doctrine |
| Two servers kept in step | [pycrdt](https://github.com/y-crdt/pycrdt) (MIT) over the existing MQTT or HTTP links; an append-only log for messages | CouchDB replication as the model |
| Join cards | [segno](https://github.com/heuer/segno) (BSD-3) for QR codes, [WeasyPrint](https://github.com/Kozea/WeasyPrint) (BSD-3) for PDF | Formats as under "Sharing a contact" |
| Text to speech, also over radio | [Piper](https://github.com/OHF-Voice/piper1-gpl) (now GPL-3.0; separate process; each voice has its own license) or eSpeak NG (GPL-3.0); PTT through Hamlib or a CM108 cable such as [AIOC](https://github.com/skuep/AIOC) (MIT), or VOX | Prior art: [asl3-tts](https://github.com/AllStarLink/asl3-tts) (MIT, Piper), SkywarnPlus-NG (GPL-3.0). Amateur: call sign as 97.119 requires. GMRS: 95.1733(b) limits one-way transmissions. FRS: none |
| DMR with encryption | [qdmr](https://github.com/hmatuschek/qdmr) (GPL-3.0) `dmrconf` as a separate process | Key types modelled in its code (not tested on hardware): Basic, ARC4 and AES on AnyTone AT-D878UV / D578UV, BTECH DMR-6X2UV, Baofeng DM-32UV; Basic and AES on TyT MD-390 / UV390 / MD-2017 and DM-1701; Basic only on GD-77, RD-5R, GD-73, DR-1801UV, AT-D868UV. dsd-fme (ISC-style) monitors with one's own keys. Keys only on non-amateur licence profiles |

## Permissions for each app

Models and tools, to be checked again before choosing:

- Grants: OAuth 2.0 scopes as the model for limited keys (resource and action, such as `messages:read:channel/3`);
  Android's runtime permissions as the model for asking and showing; MeshFu's own plugin `needs` as the start.
- Keeping apps apart: each in its own container with no extra privileges, read-only files and only the granted
  folders and network; on a plain host, [bubblewrap](https://github.com/containers/bubblewrap) (LGPL-2.0-or-later,
  as a separate program) or systemd's sandboxing options; cgroup limits for processor and memory.
- Network limits: a per-app outbound allow-list enforced by MeshFu's proxy rather than direct internet access.
- Checks of granted rights in one place in MeshFu's API (every route already names the role it needs), extended to
  app keys; [Open Policy Agent](https://github.com/open-policy-agent/opa) (Apache-2.0) only if rules grow complex.

## Post-quantum cryptography

To check again before building:

- [OpenSSL](https://github.com/openssl/openssl) 3.5 and newer: ML-KEM, ML-DSA and SLH-DSA built in, and hybrid
  X25519 + ML-KEM in TLS; Python's `ssl` uses it where the system's OpenSSL is new enough.
- [liboqs](https://github.com/open-quantum-safe/liboqs) and [liboqs-python](https://github.com/open-quantum-safe/liboqs-python)
  (MIT): ML-KEM, ML-DSA and SLH-DSA as a library, for sealing and signing outside TLS.
- [pyca/cryptography](https://github.com/pyca/cryptography): whether its current release offers ML-KEM and ML-DSA is
  unverified.
- [age](https://github.com/FiloSottile/age): whether hybrid post-quantum recipients are in a released version is
  unverified.

## Already on the external apps list

Hamlib, Pat, JS8Call, WSJT-X, rtl_433, multimon-ng, SatDump, OpenWebRX+, satellite passes and Wavelog are
integrations by design; see the roadmap.
