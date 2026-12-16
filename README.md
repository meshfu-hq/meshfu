# MeshFu

A self-hosted web client for mesh radios. One server connects to your Meshtastic, MeshCore and Reticulum radios at
the same time and puts their messages, nodes and maps on one page that any phone, tablet or computer on your network
can open. It works with no internet connection.

**Version 0.99 is a testing preview:** most features work; some bugs remain in less common setups. Site: [meshfu.com](https://meshfu.com/)

## What it does

- **Radios:** Meshtastic, MeshCore, Reticulum (over LoRa, the local network and the internet, through [MeshFu Loom](https://github.com/meshfu-hq/meshfu-loom), which runs as its own program), Meshtastic over MQTT, APRS, MeshCom, SMS through a cellular
  modem, Iridium short burst data, email through an ordinary mailbox, an analog radio on a sound card (spoken messages
  and voice bridges, under your license), and receive-only feeds (LoRa by SDR, aircraft and ships, wireless sensors,
  weather radio alerts). Each kind is a plugin: MeshFu Lite comes with the Meshtastic and MeshCore radios, MeshFu
  Super with every kind, and a Lite install adds others under Plugins. Of the kinds an install has, only Meshtastic
  is enabled at first; an administrator enables the others, so a kind you do not use costs nothing. Each radio runs
  in its own process.
- **Messages:** every channel and direct conversation in one inbox, bridges between private channels of different
  meshes, scheduled messages, quick responses, translation on the server.
- **Maps:** your own tile server, MBTiles, PMTiles, GeoTIFF, GeoPackage and more; tracks, waypoints, drawings,
  coverage estimates; a route planner (BRouter-Web) with saved routes; topographic map sheets on paper.
- **TAK (SifuTAK):** ATAK, iTAK and WinTAK connect straight to MeshFu; or MeshFu connects to a TAK server you have (the official
  TAK Server, OpenTAKServer, FreeTAKServer) as one of its users, and manages its users, certificates and onboarding
  when it runs in containers on the same machine. MeshFu installs no TAK server. Voice (Mumble) and a video relay
  beside it.
- **Emergencies:** MECP reports, an incident list, alarms that repeat until someone answers.
- **Plugins:** bulletin boards, telemetry, automation rules, games, a public read-only page, and your own: a screen
  in one HTML file with a short manifest ([docs/PLUGINS.md](docs/PLUGINS.md)), or a server part, page part, radio
  driver or companion container ([docs/PLUGIN-HOST.md](docs/PLUGIN-HOST.md)). Each plugin is granted its permissions
  one by one; plugins that are not the project's own run in a process of their own.
- **Provisioner:** kits of channels, roles, a TAK server and maps, handed to a device as a printed sheet of QR codes
  or written straight into a connected radio. It does not flash firmware.
- **Report a bug:** anyone signed in can file a report; it is saved on the server with a log dump, scrubbed of what
  looks like a key, password or position, for the administrator to read and pass on. MeshFu sends it nowhere.
- **Resources:** a dashboard of what MeshFu, each radio, each plugin and each managed server costs the machine, and
  the ports and networks it uses.
- **Go dark:** one switch that stops every transmitter MeshFu controls and every request to the outside.

## Documentation

- [Running in a container](docs/CONTAINER.md): install, setups, devices, updating.
- [API guide](docs/API.md) and [API reference](docs/API-REFERENCE.md): talk to MeshFu from scripts and other programs.
- [Plugin guide](docs/PLUGINS.md): write a plugin whose screen is one HTML file.
- [Plugin host](docs/PLUGIN-HOST.md): the plugin interface, permissions, server and page parts, radio drivers,
  companion containers, and how plugins are isolated.
- [Architecture](docs/DESIGN.md): how MeshFu is put together.
- Features: [message history](docs/HISTORY.md), [contacts](docs/CONTACTS.md), [the lock](docs/LOCK.md),
  [the email and SMS gateway](docs/GATEWAY.md), [voice bridges](docs/VOICE-BRIDGES.md),
  [the MeshFu channel](docs/MESHFU-CHANNEL.md), [the simple view and the kids' screen](docs/SIMPLE-VIEW.md),
  [help, Who can hear me? and My mesh](docs/HELP-AND-MY-MESH.md).
- [Official plugins](https://github.com/meshfu-hq/meshfu-plugins).
- [Roadmap](https://meshfu.com/roadmap.html).

Ideas and faults: **💡 Suggest a feature** and **🐞 Report a bug** in MeshFu, or the
[issues](https://github.com/meshfu-hq/meshfu/issues/new/choose) here.

## Install

MeshFu runs as a container on Linux, or inside WSL 2 on Windows, with Docker Engine 28 or newer and Docker Compose v2
(see [docs/CONTAINER.md](docs/CONTAINER.md)).

**With Docker Compose:** download this repository's `compose.yaml` into an empty folder and start it there:

    mkdir meshfu && cd meshfu
    curl -fsSLO https://raw.githubusercontent.com/meshfu-hq/meshfu/main/compose.yaml
    docker compose up -d

Docker fetches the image named in the file, `ghcr.io/meshfu-hq/meshfu:0.99` (MeshFu Lite: the Meshtastic and MeshCore
radios); change it to `ghcr.io/meshfu-hq/meshfu:0.99-super` for MeshFu Super, with every official plugin.

**From an offline bundle** (the saved images, the plugin files and `install.sh`, for one kind of machine): run
`./install.sh` in the bundle's folder, or `./install.sh --super`. It needs no internet, makes the install folder
(`~/meshfu` unless `--dir` says otherwise) and starts MeshFu there.

**Building the image from source** is for developers. The image takes only plugin files signed with the project's
key: those of the meshfu-plugins release of the same version (folders `x86_64` and `arm64`, as
`.github/workflows/images.yml` fetches them). With them in `../meshfu-plugins/dist` (or a folder named in `PLUGINS`),
`./install.sh` in a clone builds the image and sets up the install folder; the Dockerfile has the `docker build` line.

Then open `https://<this machine>:8200/` and make the first administrator. Everything MeshFu keeps is in one folder;
moving to another machine means copying that folder. `docs/CONTAINER.md` has the details, including what the
container is given and a narrower setup.
To carry only the settings (radios, accounts, plugins, hooks and the rest, without the history), use **Export
instance settings** under Settings, Data: one YAML file, with the secrets encrypted by a passphrase you choose.

To run from source without a container: Python 3.11 or later, `pip install .`, build the page
(`cd web && npm ci && npx vite build`), add the radio plugins you need (`meshfu plugins install FILE.mfp`, or a folder
of plugins named in `MESHFU_PLUGINS`), then `meshfu`. Settings are environment variables (`meshfu/config.py`).

## License

MeshFu is free software under the GNU General Public License, version 3 (`LICENSE`), with an additional permission
for combining it with Reticulum and LXMF (`LICENSE-EXCEPTION`). It comes with no warranty.

It is built with other people's software, each part under its own license; the app's About screen lists every part
of the copy in hand and hands out one file with all the license texts. Two things to know:

- **Reticulum and LXMF** are under the Reticulum License, which is not the GPL and adds conditions of use (no use in
  systems that can purposefully harm people; no use for AI training data). They come with the Reticulum radios
  plugin (in MeshFu Super, not in Lite) and stay disabled and unused until an administrator enables Reticulum and
  accepts those conditions.
- **Map data** from OpenStreetMap is © OpenStreetMap contributors, under the Open Database License.

Meshtastic® is a registered trademark of Meshtastic LLC. MeshFu is an independent project and is not affiliated with
or endorsed by Meshtastic LLC, the MeshCore project, the Reticulum project, the TAK Product Center or anyone else
named here.

## Related projects

- [JinxMesh](https://jinxmesh.com/) (associated): unofficial firmware builds for mesh radios, with a web flasher.
