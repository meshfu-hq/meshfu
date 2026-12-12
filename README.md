# MeshFu

A self-hosted web client for mesh radios. One server connects to your Meshtastic, MeshCore and Reticulum radios at
the same time and puts their messages, nodes and maps on one page that any phone, tablet or computer on your network
can open. It works with no internet connection.

**Version 0.98 is a testing preview:** most features work; some bugs remain in less common setups. Site: [meshfu.com](https://meshfu.com/)

## What it does

- **Radios:** Meshtastic, MeshCore, Reticulum (over LoRa, the local network and the internet, through [MeshFu Loom](https://github.com/meshfu-hq/meshfu-loom), which runs as its own program), Meshtastic over MQTT, APRS, SMS through a cellular modem, Iridium short
  burst data, and receive-only feeds (MeshCom, LoRa by SDR, aircraft, ships). All are in the program; only Meshtastic
  is switched on to begin with, and an administrator switches on the others with one press each, so a kind you do
  not use costs nothing. Each radio runs in its own process.
- **Messages:** every channel and direct conversation in one inbox, bridges between private channels of different
  meshes, scheduled messages, quick responses, translation on the server.
- **Maps:** your own tile server, MBTiles, PMTiles, GeoTIFF, GeoPackage and more; tracks, waypoints, drawings,
  coverage estimates; a route planner (BRouter-Web) with saved routes; topographic map sheets on paper.
- **TAK:** a gateway to a TAK server, an installer for FreeTAKServer, OpenTAKServer and the official TAK Server, and
  management of users, certificates and onboarding. Voice (Mumble) and a video relay beside it.
- **Emergencies:** MECP reports, an incident list, alarms that repeat until someone answers.
- **Plugins:** bulletin boards, telemetry, automation rules, games, a public read-only page, and your own in one
  HTML file (`docs/PLUGINS.md`).
- **Provisioner:** kits of channels, roles, a TAK server and maps, handed to a device as a printed sheet of QR codes
  or written straight into a connected radio. It does not flash firmware.
- **Report a bug:** anyone signed in can file a report; it is saved on the server with a log dump, scrubbed of what
  looks like a key, password or position, for the administrator to read and pass on. MeshFu sends it nowhere.
- **Resources:** a dashboard of what MeshFu, each radio and each managed server costs the machine.
- **Go dark:** one switch that stops every transmitter MeshFu controls and every request to the outside.

## Documentation

- [Plugin guide](docs/PLUGINS.md): write your own plugin in one HTML file.
- [API guide](docs/API.md) and [API reference](docs/API-REFERENCE.md): talk to MeshFu from scripts and other programs.
- [Running in a container](docs/CONTAINER.md) and the [design](docs/DESIGN.md).
- [Roadmap](https://meshfu.com/roadmap.html): what comes next.

Ideas and faults: **💡 Suggest a feature** and **🐞 Report a bug** in MeshFu, or the
[issues](https://github.com/meshfu-hq/meshfu/issues/new/choose) here.

## Install

On Linux, or inside WSL 2 on Windows, with Docker Engine 28 or newer (see [docs/CONTAINER.md](docs/CONTAINER.md)):

    git clone https://github.com/meshfu-hq/meshfu.git
    cd meshfu
    ./install.sh

Then open `https://<this machine>:8200/` and make the first administrator. Everything MeshFu keeps is in one folder;
moving to another machine means copying that folder. `docs/CONTAINER.md` has the details, including what the
container is given and a narrower setup.
To carry only the settings (radios, accounts, plugins, hooks and the rest, without the history), use **Export
instance settings** under Settings, Data: one YAML file, with the secrets encrypted by a passphrase you choose.

To run from source without a container: Python 3.11 or later, `pip install ".[meshtastic]"`, build the page
(`cd web && npm ci && npx vite build`), then `meshfu`. Settings are environment variables (`meshfu/config.py`).

## What has been proven

Meshtastic, MeshCore and Reticulum have been run against real radios, and the TAK gateway, installer and management
against real installs of all three TAK servers. Much else has so far been tested only against simulated devices and
feeds: APRS, SMS, Iridium, MeshCom, LoRa by SDR, and anything with real ATAK, iTAK or WinTAK devices. The Windows
path through WSL has not been run on a Windows machine. Reports are welcome.

## License

MeshFu is free software under the GNU General Public License, version 3 (`LICENSE`), with an additional permission
for combining it with Reticulum and LXMF (`LICENSE-EXCEPTION`). It comes with no warranty.

It is built with other people's software, each part under its own license; the app's About screen lists every part
of the copy in hand and hands out one file with all the license texts. Two things to know:

- **Reticulum and LXMF** are under the Reticulum License, which is not the GPL and adds conditions of use (no use in
  systems that can purposefully harm people; no use for AI training data). They are in the standard build but stay
  switched off and unused until an administrator switches Reticulum on and accepts those conditions. A build without
  them: `docker build --build-arg EXTRAS=...` leaving out `reticulum`.
- **Map data** from OpenStreetMap is © OpenStreetMap contributors, under the Open Database License.

Meshtastic® is a registered trademark of Meshtastic LLC. MeshFu is an independent project and is not affiliated with
or endorsed by Meshtastic LLC, the MeshCore project, the Reticulum project, the TAK Product Center or anyone else
named here.

## Related projects

- [JinxMesh](https://jinxmesh.com/) (associated): unofficial firmware builds for mesh radios, with a web flasher.
