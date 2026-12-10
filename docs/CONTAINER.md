# MeshFu in a container

MeshFu runs as one container. Everything it keeps is in one folder, mounted at `/data`.

## The quick way: install.sh

From a copy of the source, on Linux or inside WSL 2 on Windows:

    ./install.sh                         # into ~/meshfu, on port 8200
    ./install.sh --dir /srv/meshfu --port 8443 --listen 127.0.0.1

It checks for Docker (and on Debian, Ubuntu and Fedora offers to install it from the system's packages), builds the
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
