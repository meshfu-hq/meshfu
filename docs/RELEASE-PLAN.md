# Release plan: Lite and Super, plugins on API version 2, Docker first (MeshFu 0.99)

> **Status, 2026-12-12.** The plan of 2026-12-09, kept for the record; it was carried out in 0.99.0 (see "Where it
> stands"), and development continues at 0.99.1.3; 1.0 is not released. The official plugins are in the meshfu-plugins
> repository, and interface version 1 (a plugin as one HTML file) is removed. The present is described in
> [PLUGIN-HOST.md](PLUGIN-HOST.md), [PLUGINS.md](PLUGINS.md), [API.md](API.md) and [CONTAINER.md](CONTAINER.md).

Plan, 2026-12-09. The work for MeshFu 0.99.0 and MeshFu Loom 0.99.0. The permission and API design it rests
on is in [API-PLAN.md](API-PLAN.md).

## The idea

MeshFu and Loom are as slim or as full as each person wants. Every feature beyond the core is a plugin, on interface
version 2, and an install carries only the plugins chosen.

- **MeshFu Lite** and **MeshFu Super** are exactly the same program. Lite ships with only the plugins that are
  absolutely required; Super ships with every official plugin. Super is Lite plus the **Super pack**.
- **Loom Lite** and **Loom Super** are the same in the same way.
- Any plugin can be added to Lite later, from a file, with no internet.
- This also keeps a future Android companion small: it needs only the parts it uses.

## What is a plugin

- **Every kind of radio** is a plugin: Meshtastic, MeshCore, Reticulum, Meshtastic over MQTT, APRS, SMS, Iridium,
  MeshCom, LoRa by SDR, and the rest.
- **The 27 features now built in** (Plan and print, Automation, Telemetry, Translation, TAK, the games and the rest)
  and the six included page plugins.
- **Loom's plugins** (mailbox, rooms, page hosting, network tools, monitoring, bots, remote administration, pages),
  and Voice and Library.
- The core keeps what every install needs: accounts and roles, radios and the inbox, the map, the contact list,
  settings, the plugin host, the API.

**MeshFu Lite ships with:** the core, and the Meshtastic and MeshCore radio plugins.
**Loom Lite ships with:** the Reticulum node, interfaces and LXMF messaging (sending, receiving, using mailboxes); no
plugins.

## Interface version 2 for every plugin

- All official plugins move to interface version 2: the same scopes and grants as third-party plugins.
- Version 1 (a plugin as one HTML file with its permissions in comment lines) was deprecated in 0.99 and is removed:
  MeshFu no longer loads such files, and the Plugin manager names any that a server still holds. A plugin with a
  one-file screen is now a folder with a manifest ([PLUGINS.md](PLUGINS.md)).
- **Where plugins run, chosen at first start:**
  - **standard (the default):** official plugins run inside MeshFu's process, through the version 2 interface,
    keeping memory low; third-party plugins run in their own sandboxed process;
  - **high security:** every plugin, official or not, runs in its own sandboxed process. Uses more memory.
- Plugins keep their files and dependencies under the data folder (`/data/plugins/<id>/<version>/`), so upgrading
  MeshFu never loses them; at start MeshFu checks each against the running version and holds back, with a reason,
  any that do not fit.

## Repositories

- `meshfu-plugins`: every official MeshFu plugin, one folder each, each versioned on its own.
- `meshfu-loom-plugins`: every official Loom plugin, the same way. Loom Voice and Library move in.
- Built files never go into a repository (GitHub blocks files over 100 MiB and repositories should stay small); they
  go into releases.

## Machine types

- **x86-64** and **64-bit ARM** (Raspberry Pi 4 and 5, other 64-bit boards).
- A plugin with no compiled parts is one file for both, marked `any`. A plugin with compiled parts (translation's
  engine, the map tools, libzim, codec2) comes as two files, marked `x86_64` and `arm64` in its name and manifest.
  MeshFu refuses a file built for another machine type, saying so plainly.

## Files and sizes

GitHub's limits (its documentation, 2026-12-09): each release file under 2 GiB, up to 1,000 files per release, no
limit on a release's total size or on download bandwidth; container images free for public packages; the website
under 1 GB with a soft 100 GB a month.

Measured 2026-12-09, compressed: today's all-in-one MeshFu image 288 MB; translation models 80 to 90 MB per language
direction; Mumble's image 76 MB. Nothing comes near 2 GiB. Anything that ever could is split into numbered parts with
checksums.

| Kind | What | Where |
|---|---|---|
| Core images | MeshFu, Loom (Lite), per machine type | ghcr.io and Docker Hub; saved image files in each release |
| Super pack | every official plugin, per machine type | a layer in the `-super` images; a file in each release |
| Plugin files | one per plugin (and machine type where needed), with its own dependencies | releases of the plugin repositories |
| Data packs | translation language pairs; the voice and video servers' images as their makers publish them (Mumble, MediaMTX). No TAK server: each is fetched from its makers, never built or published by us | a release of their own |
| Maps | not ours to ship | fetched from their official sources (OpenStreetMap, Protomaps builds, USGS); for offline machines, a list of links and checksums to fetch elsewhere and carry over |

Every file has a SHA-256 checksum and MeshFu's signature, checked with no internet before use.

## Docker first

- **Images:** `ghcr.io/meshfu-hq/meshfu` and `ghcr.io/meshfu-hq/meshfu-loom`, mirrored to Docker Hub. Each tag holds
  both machine types.
- **Tags:** `0.99.0` (that exact version, never changes); `0.99` (the newest 0.99.x); `latest` (the newest **stable**
  release only, from 1.0); `preview` (testing previews such as 0.98 and 0.99). Each with a `-super` form: the same
  image with the Super pack as one extra layer.
- **Compose:** a published `compose.yaml` that uses the image (no building). Two ready setups:
  - **Standard, the default:** only the radio devices needed; no Docker socket. Plugins that manage other servers
    (TAK, Mumble, video) say they are unavailable.
  - **Full:** privileged with the Docker socket, as today, with its plain warning.
- **Offline:** the same images saved as files (`meshfu-0.99.0-arm64.tar.gz`), loaded with `docker load`; the same
  `compose.yaml` works unchanged. The installer does it from a USB stick.
- **Updating:** `docker compose pull && docker compose up -d`. MeshFu never updates itself; it says when a new version
  exists (when online), and backs up its database before upgrading it, so the previous image can be used again.
- **Proof of origin:** images signed, with a list of what is inside (an SBOM) and how they were built; the offline
  files also carry MeshFu's own signatures.
- **Building:** a version tag starts GitHub Actions: both machine types (GitHub's ARM runners), images pushed to
  both registries, files saved, checksums and signatures, all attached to the release.

## Parts that cannot be bundled

Some components may not be shipped by us: LXST (Loom Voice's voice library, CC BY-NC-ND), the official TAK Server
(behind a tak.gov account), voice models whose license forbids it, closed programs. For each, a plugin shows a
**Get** button:

- It fetches the version the plugin names straight from the project's own release, onto this server, after showing
  the license to accept. MeshFu checks the checksum it expects for that version.
- **If fetching fails** (no internet, a moved file, a site that needs signing in), it shows the project's own
  website, the version to get, and which file to choose by its type for this machine (for example "the `.whl` for
  Linux arm64", "the `.zip`", "the `.tar.gz`"), not a full file name, since names change.
- The file fetched elsewhere is then given to MeshFu with **Install from file**; MeshFu checks it against the expected
  version and checksum and says plainly if it does not match.
- Where a site needs signing in (tak.gov), the button goes straight to the site, with the same instructions.

## Order of work

1. The plugin host for interface version 2: manifests, grants and scopes, app keys, the in-process and sandboxed
   runners, plugin files and their checks, and the first-start choice.
2. Radio kinds as plugins: Meshtastic and MeshCore first (Lite), then the others.
3. The six page plugins, then the built-in features one by one, easiest first (games, weather), hardest last
   (Automation, Telemetry, Plan and print).
4. Loom: the same host, its plugins moved to `meshfu-loom-plugins`, Voice and Library moved in.
4b. The Handheld radios plugin redone so it looks, feels and behaves like the CHIRP program: its memory grid
    (channels as rows, editable in place, with CHIRP's columns), its Radio menu (download from radio, upload to radio),
    its file handling (.img files, import and export CSV), and its keyboard and selection habits.
4c. Every radio plugin offers settings as fine-grained as the Meshtastic one does (about 180 of them, in
    sections), each in its own network's terms: MeshCore (identity, radio, advert and its location policy, contacts
    and auto-add, telemetry modes, path and flood settings, repeater/room-server settings when it is one),
    Reticulum (identity and display name, each interface and its LoRa parameters, announce timing, transport,
    propagation node, LXMF stamps), and the others (MQTT, APRS, MeshCom, SDR, SMS, Iridium, traffic) as far
    as their network has settings. Same shape as today (`settings()` / `set_settings()` fields with a section,
    label, kind and limits), so the Radio settings page draws them all. Position and location settings
    default to off.
4d. The top bar: each radio's name, the words beside it and its color, chosen from its menu (done).
5. Packaging: the plugin repositories' releases, the Super pack, data packs, Get it buttons.
6. Docker: images, tags, both registries, compose setups, offline files, signatures, release workflows.
7. Tests across all of it, then MeshFu 0.99.0 and Loom 0.99.0.

## Where it stands (2026-12-09, evening)

- Steps 1, 2, 4b, 4c, 4d: done.
- Step 3: 19 of the 27 built-ins moved into plugins (Map layers and Reticulum files and pages became core screens).
  The TAK cluster (TAK Server, TAK stress test, the five server managers) and Provisioner wait for
  the decisions in PLUGIN-INVENTORY.md.
- Step 4 (Loom): not started. Loom's plugins are handed the whole Reticulum engine, which cannot cross into a
  sandboxed process: Loom needs its own scope set and a decision on how far to isolate. Loom 0.99 must also carry the
  fix that makes a node stop with MeshFu (commit "Run by MeshFu, Loom stops when MeshFu's driver process is gone"),
  and the Reticulum plugin's requirement must then move to it.
- Step 5 (packaging): meshfu-plugins tools/release.py makes signed plugin files for x86-64 and arm64 and the Super
  pack (46 MB and 19 MB); `meshfu plugins install` checks and installs them. Get it buttons and data packs: not yet.
- Step 6 (Docker): Lite and Super images build (839 MB and 985 MB); Standard and Full compose; image workflow written
  (runs on a version tag; takes the signed plugin files from the meshfu-plugins release of that version, so the private key never goes to GitHub; Docker Hub only when DOCKERHUB_USERNAME and DOCKERHUB_TOKEN are set). The Lite image
  is mostly the map-file libraries (rasterio, fiona, pyproj: about 290 MB) and the Docker command-line tool, which
  only the Full setup needs: either could move out to slim it further.

Decisions later on 2026-12-09:
- TAK is the exception: the TAK cluster and Provisioner stay in the core, and so does Node groups. Step 3 is done (19
  moved, 2 became core screens, the rest stay core).
- Loom: plugins stay inside Loom (Loom is its own process, apart from MeshFu) but get only the permissions they declare
  and an administrator allows. Done (Loom a1eb705); Voice and Library declare theirs.
- Map files: GeoTIFF and files of shapes are read by the Map files plugin. Whenever something needs a plugin that is
  missing or off, the page shows what it may do and its security implications, and installs or turns it on in one
  press, with no restart.
- Get it and data packs: done. A plugin lists parts it may not ship ("components": LXST for Reticulum radios); the
  page shows the license, fetches the version the plugin names and checks it, or installs it from a file; Plugins shows
  "Parts to get" and "Data packs". Data packs (tools/datapack.py: translation models and the voice and video
  servers' images) are signed, installed from a file, this machine's store (`meshfu packs add`) or the project's
  "data-packs" release, which is not published yet. No TAK server is in a pack, and MeshFu installs none (decided 2026-12-12): it
  connects to the TAK server a person has.
