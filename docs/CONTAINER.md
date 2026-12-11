# MeshFu in a container

MeshFu runs as one container. Everything it keeps is in one folder, mounted at `/data`.

## What it needs

- **Docker Engine 28 or newer** (29 is current), with Docker Compose v2. From 28, a container on more than one network
  can be told which one is its way out (`gw_priority`), which MeshFu relies on to reach other services without losing
  its radios. A system's own packages are often older (Debian 13's `docker.io` is 26): use Docker's own packages,
  https://docs.docker.com/engine/install/. On Windows and macOS, a current Docker Desktop.
- An x86-64 or 64-bit ARM machine (the images are built for both; on a Raspberry Pi, a 64-bit system).

## The quick way: install.sh

From a copy of the source, on Linux or inside WSL 2 on Windows:

    ./install.sh                         # into ~/meshfu, on port 8200
    ./install.sh --dir /srv/meshfu --port 8443 --listen 127.0.0.1

It checks for Docker Engine 28 or newer (and where it is missing offers to install it with Docker's own installer), builds the
image, makes the install folder with its `compose.yaml` and `data/`, starts MeshFu and waits until it answers. Run again
on a folder that already has a `compose.yaml` (an install that was moved, or an update) it rebuilds the image and
starts what is there.

On Windows it needs Docker Desktop with WSL integration switched on. Docker Desktop keeps containers in a small machine
of its own, so there the script writes a compose file without the host's network and devices: radios on the network,
MQTT and the TAK installer work; USB radios need `usbipd` to be attached to WSL first; Bluetooth radios do not work.
**The Windows path is written from Docker's documented behavior and has not been run on a Windows machine.**

## Images: Lite and Super

MeshFu Lite is MeshFu with the Meshtastic and MeshCore radio plugins; MeshFu Super adds every official plugin (the
Super pack). They are the same MeshFu, with a different number of plugins:

    ghcr.io/meshfu-hq/meshfu:0.99          Lite          (also on Docker Hub as arugulax/meshfu)
    ghcr.io/meshfu-hq/meshfu:0.99-super    Super

for x86-64 and arm64. A Lite install takes more plugins later, one at a time or as the Super pack, under Plugins.

## By hand

The image is built with the plugin files made by the meshfu-plugins repository's release tool (tools/release.py):

    docker build --build-context plugins=../meshfu-plugins/dist -t meshfu .                          # Lite
    docker build --build-context plugins=../meshfu-plugins/dist --build-arg VARIANT=super -t meshfu .  # Super
    docker compose up -d            # with compose.yaml from this repository, edited for the machine

or without Compose:

    docker run -d --name meshfu --network host -v "$PWD/data:/data" -e MESHFU_TLS=self meshfu

Open `https://<this machine>:8200/` and make the first administrator. A command of MeshFu is run inside the container:

    docker exec -it meshfu meshfu break-glass
    docker exec -it meshfu meshfu places fetch us
    docker exec -it meshfu meshfu plugins install /data/meshfu-super-pack-<date>-x86_64.tar

## Standard and Full

`compose.yaml` (and the one `install.sh` writes on Linux) is the **Standard** setup: on the host's network, not
privileged, with no Docker socket. MeshFu gets USB serial radios (also ones plugged in later: the device rules allow
serial adapters and nothing else), Bluetooth and SMS through the machine's message bus, and nothing more of the machine.

The **Full** setup adds what the TAK installer and the TAK, voice and video server management need: a privileged
container with the Docker socket, which is the same as full control of the machine. Use it where MeshFu's
administrators are people you would give that to:

    docker compose -f compose.yaml -f compose.full.yaml up -d        # or: ./install.sh --full

Nothing in either file is particular to one machine. Everything MeshFu keeps is in `data/`, and so is the data of a
TAK server installed with the TAK installer (`data/tak/`). **To move to another machine: stop it, copy the folder
holding the compose files and `data/`, and start it there the same way.** Images are fetched or built again on the
new machine; the data comes with the folder.

What does not move with the folder: a TAK server that was installed by hand outside MeshFu, the map tile server, the
route engine and the print worker (each is another service with its own data), and a radio's own settings.

## A narrower setup: what each feature needs from the machine

| For | Give the container | Notes |
|---|---|---|
| Radios on the network, UDP feeds, Reticulum | `--network host` | With a published port instead, only what is reached by TCP from MeshFu works |
| USB radios, a satellite modem | `--device /dev/ttyUSB0` (each device) and group `dialout` | `/dev/serial/by-id` names stay the same across replugging |
| Bluetooth radios | `-v /run/dbus:/run/dbus:ro` | BlueZ runs on the host; the container talks to it |
| SMS | `-v /run/dbus:/run/dbus:ro` | ModemManager runs on the host |
| Paper printing | a CUPS server reachable from the container (`CUPS_SERVER`) | |
| TAK server management, voice, video | `-v /var/run/docker.sock:/var/run/docker.sock` and the socket's group | Whoever can use the socket controls the machine. Share it only with that in mind |
| Maps, routes, print | `MESHFU_TILES`, `MESHFU_ROUTER`, `MESHFU_PRINTER` | Each is another service; MeshFu works without them |

## Reaching other services

MeshFu can use a tile server for its base map, a BRouter route engine and a map print service. Their addresses are
set in the page: Settings, Server, "Other services MeshFu uses". Each starts as `MESHFU_TILES` (with
`MESHFU_TILES_ATTRIBUTION`), `MESHFU_ROUTER` and `MESHFU_PRINTER` say when MeshFu starts; a value set in the page is
used instead, at once, and "Reset to default" goes back to the start-up value. "Test" tries an address from the
server, and "Network check" shows whether each radio with a network address and each service answers, and from which
of the server's addresses.

The Standard setup runs on the host's network, so MeshFu reaches whatever the host reaches. In a container on its own
network, a service in another compose project is reached by joining that project's network, and then which network
is MeshFu's way out matters: the radios may be reachable only from MeshFu's own network (a firewall rule for its
range, a tunnel to a radio head), and with two networks Docker picks one of them as the way out. From Docker Engine 28
the choice is yours, with `gw_priority` (the highest wins):

```yaml
services:
  meshfu:
    networks:
      default:
        gw_priority: 1          # MeshFu's own network stays its way out
      maps: {}                  # the other project's services, by their names
networks:
  maps:
    name: maps_default          # that project's network
    external: true
```

Older Docker Engines choose by network name, which can quietly send the radios' traffic out of the wrong network.

## What is in the image

The server with its own optional parts (Bluetooth, pictures, time zones, map files) and its plugins in /app/plugins:
the Meshtastic and MeshCore radio plugins in Lite, every official plugin in Super. Each plugin brings what it needs
(the radio libraries, the translation engine...) in its own folder. Plugins added later are kept in data/plugins.
The route planner's page (BRouter-Web) is not in the image: put a build of it in the Plan and print plugin's folder,
`data/plugin-data/plan/site`.

The container runs as a user without privileges (number 1000). The data folder must be writable by that user:
`chown -R 1000:1000 data`.

## Updating

Build the new image and start the container again on the same data folder. The database brings itself up to date at
start. Take a backup first (`docker exec meshfu meshfu backup /data/before-update.tar.gz`).
