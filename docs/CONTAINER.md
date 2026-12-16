# MeshFu in a container

MeshFu runs as one container. Everything it keeps is in one folder, mounted at `/data`.

## What it needs

- **Docker Engine 28 or newer**, with Docker Compose v2. From 28, a container on more than one network
  can be told which one is its way out (`gw_priority`), which MeshFu relies on to reach other services without losing
  its radios. A system's own packages are often older (Debian 13's `docker.io` is 26): use Docker's own packages,
  https://docs.docker.com/engine/install/. On Windows, Docker Desktop with its WSL integration enabled.
- An x86-64 or 64-bit ARM machine (the images are built for both; on a Raspberry Pi, a 64-bit system).

## The quick way: Docker Compose

In an empty folder, with this repository's `compose.yaml` in it:

    docker compose up -d

Docker fetches the image named in the file (`ghcr.io/meshfu-hq/meshfu:0.99`, MeshFu Lite; change it to `0.99-super`
for MeshFu Super) and starts MeshFu, with its data in `data/` beside the file.

## install.sh

From an offline bundle (the saved images, the plugin files and `install.sh`, for one kind of machine), or from a copy
of the source that has the signed plugin files (see [Building the image](#building-the-image)), on Linux or inside
WSL 2 on Windows:

    ./install.sh                         # into ~/meshfu, on port 8200
    ./install.sh --dir /srv/meshfu --port 8443 --listen 127.0.0.1

It checks for Docker Engine 28 or newer (and where it is missing offers to install it with Docker's own installer),
loads the image from the bundle or builds it from the source, makes the install folder with its `compose.yaml` and
`data/`, starts MeshFu and waits until it answers. A bundle needs no internet. Run again on a folder that already has
a `compose.yaml` (an install that was moved, or an update) it loads or builds the image again and starts what is there.

On Windows it needs Docker Desktop with WSL integration enabled. Docker Desktop keeps containers in a small machine
of its own, so there the script writes a compose file without the host's network and devices: radios on the network,
MQTT and TAK work; USB radios need `usbipd` to be attached to WSL first; Bluetooth radios do not work.

## Images: Lite and Super

MeshFu Lite is MeshFu with the Meshtastic and MeshCore radio plugins; MeshFu Super adds every official plugin (the
Super pack). They are the same MeshFu, with a different number of plugins:

    ghcr.io/meshfu-hq/meshfu:0.99          Lite
    ghcr.io/meshfu-hq/meshfu:0.99-super    Super

for x86-64 and arm64. A Lite install takes more plugins later, one at a time or as the Super pack, under Plugins.

## By hand

Without Compose:

    docker run -d --name meshfu --network host -v "$PWD/data:/data" -e MESHFU_TLS=self ghcr.io/meshfu-hq/meshfu:0.99

(the data folder must be writable by the image's user: see [What is in the image](#what-is-in-the-image)).

Open `https://<this machine>:8200/` and make the first administrator. When another program holds port 8200, MeshFu
answers on its second port, 8201 (`MESHFU_PORT_SECOND`; `0` for none). A command of MeshFu is run inside the container;
with Compose, from the folder that holds `compose.yaml`:

    docker compose exec meshfu meshfu break-glass
    docker compose exec meshfu meshfu places fetch us
    docker compose exec meshfu meshfu places bounds VT
    docker compose exec meshfu meshfu plugins install /data/meshfu-super-pack-<date>-x86_64.tar

and for a container started with `docker run --name meshfu`, the same with `docker exec -it meshfu meshfu ...`.

## Building the image

Building is for developers. The image takes only plugin files signed with the project's key, and refuses any other:
those of the meshfu-plugins release of the same version (folders `x86_64` and `arm64`, as
`.github/workflows/images.yml` fetches them), or made by the project with that repository's `tools/release.py`.
With them in `../meshfu-plugins/dist`:

    docker build --build-context plugins=../meshfu-plugins/dist -t meshfu .                          # Lite
    docker build --build-context plugins=../meshfu-plugins/dist --build-arg VARIANT=super -t meshfu .  # Super

To run that image with Compose, change the `image:` line of `compose.yaml` to `meshfu`. `./install.sh` in a clone
does both (it looks for the plugin files in `../meshfu-plugins/dist`, or in the folder named in `PLUGINS`).

## Standard and Full

`compose.yaml` (and the one `install.sh` writes on Linux) is the **Standard** setup: on the host's network, not
privileged, with no Docker socket. MeshFu gets USB serial radios (also ones plugged in later: the device rules allow
serial adapters and nothing else), Bluetooth and SMS through the machine's message bus, and nothing more of the machine.

The **Full** setup adds what the voice and video servers and TAK server management need: a privileged
container with the Docker socket, which is the same as full control of the machine. Use it where MeshFu's
administrators are people you would give that to:

    docker compose -f compose.yaml -f compose.full.yaml up -d        # or: ./install.sh --full

Nothing in either file is particular to one machine. Everything MeshFu keeps is in `data/`. **To move to another machine: stop it, copy the folder
holding the compose files and `data/`, and start it there the same way.** Images are fetched or built again on the
new machine; the data comes with the folder.

What does not move with the folder: a TAK server (MeshFu installs none: it connects to the one you have), the map tile server, the
route engine and the print worker (each is another service with its own data), and a radio's own settings.

## A narrower setup: what each feature needs from the machine

| For | Give the container | Notes |
|---|---|---|
| Radios on the network, UDP feeds, Reticulum | `--network host` | With a published port instead, only what is reached by TCP from MeshFu works |
| USB radios, a satellite modem | `--device /dev/ttyUSB0` (each device) and group `dialout` | `/dev/serial/by-id` names stay the same across replugging |
| Bluetooth radios | `-v /run/dbus:/run/dbus:ro` | BlueZ runs on the host; the container talks to it |
| SMS, a modem's position | `-v /run/dbus:/run/dbus:ro` and user `0:0` | ModemManager runs on the host and answers only root from a container |
| GPS | on the host's network, nothing; otherwise see [GPS and cellular modems](#gps-and-cellular-modems) | |
| Paper printing | on the host's network, nothing (CUPS at `localhost:631`); otherwise `-v /run/cups:/run/cups:ro` or `CUPS_SERVER` | The folder, not the socket file in it: see [Devices and the computer's services](#devices-and-the-computers-services) |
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

## Devices and the computer's services

Settings, Server, **Devices check** shows what MeshFu reaches of the computer it runs on, and what to do where
something is out of reach. It lists serial ports without opening them (opening a port can restart some radio boards).

| Device or service | How MeshFu reaches it | Standard setup (`compose.yaml`) | A container with a network of its own |
|---|---|---|---|
| USB serial radios, satellite modems, radio programming cables, a USB GPS | `/dev/ttyUSB*`, `/dev/ttyACM*` | Yes: `/dev` and the device rules for ttyUSB (188) and ttyACM (166), also for ones plugged in later | The same rules and `/dev`, or `devices:` for each |
| The computer's own serial ports, a Raspberry Pi's serial port, Bluetooth serial ports | `/dev/ttyS0`..., `/dev/ttyAMA*`, `/dev/rfcomm*` | With `./install.sh --more-serial`, or the commented lines in `compose.yaml` | The same |
| Bluetooth radios | BlueZ on the computer, over its system message bus (D-Bus) | Yes: `/run/dbus` | `/run/dbus:/run/dbus:ro` |
| SMS and a modem's position | ModemManager on the computer, over D-Bus | Yes: `/run/dbus`, and root in the container (ModemManager answers root and people logged in at the computer) | `/run/dbus:/run/dbus:ro` and `user: "0:0"`, or the modem's GPS through gpsd |
| GPS | gpsd, at `127.0.0.1:2947` unless set otherwise, or an NMEA device | Yes: on the host's network, `127.0.0.1` is the computer | gpsd listening on the network's gateway (below) |
| Printers | CUPS: its socket, or `localhost:631` | Yes, through `localhost:631` | `/run/cups:/run/cups:ro`, or `CUPS_SERVER` |
| Docker (the voice and video servers; TAK server management) | its socket | Full setup only | Full setup only |
| SDR receivers, read through a decoder program on the computer or another one (LoRa, aircraft, ships, wireless sensors, weather radio) | the decoder's output (UDP, TCP, ZeroMQ or HTTP) | Yes, as any network service | Yes, as any network service |
| An RTL-SDR that MeshFu Super runs its own decoder with (Wireless sensors, Weather radio alerts) | `/dev/bus/usb`: rtl_433, or rtl_fm and multimon-ng, in the image | With `compose.sdr.yaml` as well (below) | The same rule and `/dev`, or `devices:` for the receiver |

Nothing else of the computer is used: voice is recorded and played by the browser, and radios on the computer's GPIO
pins (a LoRa hat) are reached through the program that drives them, such as meshtasticd, over the network.

**What decides it is the network, not privileges.** A privileged container is let in to the computer's devices (USB,
serial). gpsd, CUPS, ModemManager and BlueZ are not devices but programs on the computer, which answer on its own
`127.0.0.1` or on a socket file; a container reaches those when it is on the computer's network or when the socket's
folder is handed to it, privileged or not. That is why the Standard setup, which is not privileged, reaches all of
them, and a privileged container on a network of its own reaches none of them until they are handed in.

**Hand in the folder, not the socket file.** `/run/cups:/run/cups:ro` and `/run/dbus:/run/dbus:ro`, not
`/run/cups/cups.sock:/run/cups/cups.sock`. A service makes a new socket file each time it starts; a container that
was given the file by itself keeps the old one, which leads nowhere, and loses the printers until the container is
restarted. Devices check says so when it sees it.

**Radios elsewhere on the network** (a radio with Wi-Fi or Ethernet, meshtasticd, a radio head, an MQTT broker, a TAK
server) need nothing but a way there. On the computer's network MeshFu reaches what the computer reaches. From a
network of its own it goes out through the computer, which works unless a firewall on the computer lets only certain
ranges through to the radios' network: then that rule has to name MeshFu's network (pin its range in the compose
file, so that it stays the same). Network check, beside Devices check, tries every radio that has an address and says
from which of MeshFu's addresses it went.

**Radios and decoders that send to MeshFu** (MeshCom, and the UDP output of the decoders for LoRa by SDR, aircraft
and ships, wireless sensors and weather radio alerts) reach it on the computer's network as they are. On a network
of its own, publish the port each one sends to (`ports: ["1799:1799/udp"]` for MeshCom). Reticulum's automatic
interface, which finds other nodes on the local network by itself, works only on the computer's network; its TCP and
radio interfaces work on either.

The `--more-serial` rules are kept narrow: ttyS0 to ttyS3 by number (4:64 to 4:67) rather than all of major 4, which
also holds the computer's text consoles, and the whole of 204 (ttyAMA and other board serial ports) and 216 (rfcomm).

Instead of root, MeshFu's own user can be let in to ModemManager with a polkit rule on the computer. Polkit knows
the user by the computer's name for the same number (60000 in MeshFu's image: `getent passwd 60000`, often no name
at all, then use the number), so keep the rule to the two actions MeshFu needs:

```
// /etc/polkit-1/rules.d/50-meshfu-modem.rules
polkit.addRule(function (action, subject) {
  if (subject.user == "NAME_OR_NUMBER_OF_USER_60000" &&
      (action.id == "org.freedesktop.ModemManager1.Location" || action.id == "org.freedesktop.ModemManager1.Messaging"))
    return polkit.Result.YES;
});
```

## Changing devices from MeshFu: the device helper

A container sees only the devices it was given when it was made, and cannot widen that itself. install.sh (Standard
setup, Linux with systemd) puts a small helper beside the install, `meshfu-devices.py`, and two system units,
`meshfu-devices.path` and `meshfu-devices.service`. It does nothing until an administrator enables it in MeshFu:
Settings, Server, Devices MeshFu may use. There, the kinds of devices are ticked (USB serial radios, which are always
there; the computer's own serial ports; Bluetooth serial ports; every USB device, for SDR receivers) and "Allow these
devices" asks the helper, which writes `compose.devices.yaml` (the device rules, nothing else), names it in `.env`
(COMPOSE_FILE), and restarts MeshFu with `docker compose up -d`. It reports to `host/status.json`, which MeshFu reads
at `/host` without being able to write it. The helper never makes the container privileged, never hands it the Docker
socket and never adds capabilities; anything not on its list is refused, and it makes at most one change a minute.
To remove it: `sudo systemctl disable --now meshfu-devices.path`, then delete the two units in /etc/systemd/system.

## SDR receivers

The LoRa by SDR, Aircraft and ships, Wireless sensors and Weather radio alerts radios read what a decoder program
puts out. The decoder holds the receiver; it can run on the computer itself, outside the container, or on any other
computer, and MeshFu reads its output over the network, which works with every setup:
- Wireless sensors: `rtl_433 -F http:0.0.0.0:8433` (MeshFu reads its event stream), or `-F syslog:ADDRESS:PORT` with
  MeshFu's address (sent to MeshFu by UDP).
- Weather radio alerts: `rtl_fm -f 162.550M -M fm -s 22050 -E dc - | multimon-ng -q -c -a EAS -t raw -`, its lines
  passed on to MeshFu by UDP or TCP (for example through socat).

The Wireless sensors and Weather radio alerts radios can also run the decoder themselves ("Here, with a receiver on
this server"): MeshFu Super's image has rtl_433, rtl_fm and multimon-ng from Debian's packages. The container then
opens the receiver itself, which `compose.sdr.yaml` allows:

```
docker compose -f compose.yaml -f compose.sdr.yaml up -d
```

`./install.sh --super --sdr` writes the same rule into the install's `compose.yaml`. It adds the device rule for USB
devices (189) to the standard setup's; with `/dev` given, receivers plugged in later are reached too. The rule covers every USB device of the computer, not only the receivers: use it where MeshFu's
administrators may have that. Each receiver serves one radio at a time; with two radios, plug in two receivers and give
each radio its own (Receiver: 0, 1, or a receiver's serial number).

The computer's TV driver (dvb_usb_rtl28xxu) takes an RTL-SDR for a TV tuner when it is plugged in. Keep it off: put
the line `blacklist dvb_usb_rtl28xxu` in a file in `/etc/modprobe.d` on the computer, then take the driver off once
with `sudo modprobe -r dvb_usb_rtl28xxu` (or restart the computer).

Without a container, MeshFu's user opens the receiver when it is in the `plugdev` group, which the device rules of
Debian's and Ubuntu's librtlsdr0 package let in; install the `rtl-433`, `rtl-sdr` and `multimon-ng` packages.

Settings, Server, Devices check says for each RTL-SDR whether MeshFu can open it.

## GPS and cellular modems

With `compose.yaml` MeshFu is on the computer's own network and reaches gpsd at `127.0.0.1:2947` as it would without
a container, and ModemManager through the message bus. In a container with a network of its own, it does not see the
computer's services and devices unless they are handed to it:

- **gpsd** on the computer usually listens on `127.0.0.1:2947`, but inside the container `127.0.0.1` is the container
  itself. Have gpsd also listen on the address of MeshFu's container network on the computer (its gateway, for
  example `172.18.0.1`: `docker network inspect <network> -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}'`). The GPS
  address in MeshFu can stay `127.0.0.1:2947`: MeshFu tries the same port on the computer by itself. With gpsd started
  by systemd, a drop-in does it:

  ```
  sudo systemctl edit gpsd.socket
  # add:
  [Socket]
  ListenStream=
  ListenStream=/run/gpsd.sock
  ListenStream=127.0.0.1:2947
  ListenStream=172.18.0.1:2947
  FreeBind=yes
  # then
  sudo systemctl stop gpsd.service gpsd.socket
  sudo systemctl start gpsd.socket gpsd.service
  ```

  The list is written out again (the empty `ListenStream=` clears the packaged one) because gpsd serves only the
  first two network addresses systemd hands it: the packaged list already holds two, `[::1]:2947` and
  `127.0.0.1:2947`, and a third takes connections and never answers. Here the container
  network's address takes the place of `[::1]:2947`; programs on the computer that ask for `localhost` still get
  `127.0.0.1`. `FreeBind` lets gpsd take the address before Docker has created the network at start-up. The local
  network can't reach that address; the computer and its containers can.

  Restarting gpsd makes it forget a USB receiver that was added when it was plugged in. Unplug it and plug it in
  again, or name it: `sudo gpsdctl add /dev/ttyACM0`. Receivers listed in gpsd's own settings (`DEVICES` in
  `/etc/default/gpsd`) come back by themselves.
- **Without changing gpsd**: a small relay beside MeshFu, on the computer's network, passes the gateway address on to
  `127.0.0.1:2947`. It is part of MeshFu's own image (`meshfu.hostrelay`), so nothing more is fetched; add it to the compose file (or an override) and start it with `docker compose up -d host-relay`:

  ```yaml
  services:
    host-relay:                         # passes 172.18.0.1:2947 on to gpsd at 127.0.0.1:2947
      image: ghcr.io/meshfu-hq/meshfu:0.99-super      # the image MeshFu uses
      network_mode: host
      restart: unless-stopped
      user: "60000:60000"
      cap_drop: [ALL]
      security_opt: ["no-new-privileges:true"]
      entrypoint: ["python", "-m", "meshfu.hostrelay"]
      command: ["172.18.0.1", "2947"]   # the container network's address on the computer, then the ports to pass on
  ```

  It listens only on a private address (it refuses any other), reads and changes nothing on the way, and waits for
  the network's address if Docker has not made it yet. More ports can follow the first, for other services that
  listen only on the computer's own `127.0.0.1`: `8001` for Dire Wolf's KISS port, `4403` for meshtasticd, `1883`
  for a local MQTT broker. Those are then entered in MeshFu with the gateway address (`tcp:172.18.0.1:4403`).

  With either way, the GPS address in MeshFu can stay `127.0.0.1:2947`: in a container on a network of its own,
  MeshFu tries the same port on the computer by itself when `127.0.0.1` does not answer, and Settings, Location
  and Devices check say which address it used.

  The gpsd drop-in is simpler and has one part less to keep running; the relay is for where gpsd's settings are not
  yours to change.
- **A cellular modem's GPS**: MeshFu's "cellular modem" source asks ModemManager, which answers over the computer's
  system message bus (D-Bus), and from a container only to root. Without the message bus and root, or where gpsd on
  the computer already reads the modem's GPS (its NMEA port, or NMEA that ModemManager passes on), use the GPS (gpsd)
  source and disable the modem source.
- **A GPS on a serial port** can be passed into the container instead (`devices: ["/dev/ttyACM0:/dev/ttyACM0"]` in a
  compose override) and read with the NMEA source, but only if nothing else on the computer, such as gpsd, has it open.

## What is in the image

The server with its own optional parts (Bluetooth, pictures, time zones, map files) and its plugins in /app/plugins:
the Meshtastic and MeshCore radio plugins in Lite, every official plugin in Super. Each plugin brings what it needs
(the radio libraries, the translation engine...) in its own folder. Plugins added later are kept in data/plugins.
Super also has the SDR decoders its Wireless sensors and Weather radio alerts radios run: rtl_433, rtl_fm and
multimon-ng, from Debian's packages, each under its own license (GPL-2.0). A Lite install that adds those plugins
reads a decoder running outside the container.
The route planner's page (BRouter-Web) is not in the image: the Plan and print plugin fetches it with one press, or a
build of it can be put in the plugin's folder, `data/plugin-data/plan/site`.

The image runs as root inside the container (`user: "0:0"` in `compose.yaml`), for serial devices whatever their
group, for ModemManager, and for plugins: only as root can MeshFu give each plugin that runs in its own process a user
of its own, so that it cannot read MeshFu's database, keys or other plugins' files, signal MeshFu, or use up a user's
process limit on the computer ([PLUGIN-HOST.md](PLUGIN-HOST.md#where-a-plugin-runs)). `compose.yaml` keeps root
narrow:

- `cap_drop: [ALL]` and `cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID, NET_BIND_SERVICE, KILL]` (SETUID and
  SETGID to start a plugin as its own user, KILL to stop it again);
- `security_opt: ["no-new-privileges:true"]`;
- `pids_limit: 1024`, for MeshFu, its radios and its plugins together;
- device rules for USB serial adapters only.

Plugins without a network grant get no network either way. MeshFu can run as its own user without privileges
(number 60000: `user: "60000:60000"`, the data folder owned by it: `chown -R 60000:60000 data`), but then plugins in
their own process run with MeshFu's own rights, and the Plugin manager says so.

### Companion containers

A companion plugin works with a container of its own beside MeshFu, for devices MeshFu does not reach from its own
container. The plugin's entry in the Plugin manager shows the service to add to `compose.yaml` (with
`docker compose up -d` after), the address MeshFu reaches it at and its token, and a **Check** button. MeshFu does not
start or change that container itself; it tells it when MeshFu goes dark. The first is
[MeshFu Escrima](https://github.com/meshfu-hq/meshfu-escrima), for the USB LoRa sticks (Escrima) plugin: it reaches raw
USB devices (major 189) and nothing else of the machine. See [PLUGIN-HOST.md](PLUGIN-HOST.md#companion-plugins).

### Reticulum: Voice and Library

The Reticulum radio plugin carries MeshFu Loom and both of its add-ons, Voice (calls, voice rooms, voicemail) and
Library (ZIM archives served as Nomad Network pages), with Codec2 for voice notes. They are in Super, and in Lite once
the Reticulum plugin is added, with no image change. Each is enabled in the node's own page (the radio's Node
tab, Plugins), disabled at first.

- **Voice** needs LXST, which MeshFu may not ship (its license forbids it): the "Get LXST" button on the Reticulum
  page's Voice rooms tab fetches the version MeshFu supports and checks it, after showing its license.
- **Library** reads the ZIM files in its folder: `data/reticulum/<radio>/loom/plugins/library/zim` by default. To use
  archives kept elsewhere, mount their folder into the container read-only and give that path as the Library's
  folder, for example in `compose.yaml`:

      volumes:
        - /srv/kiwix:/zim:ro

  and `/zim` as the folder in the Library tab.

## Updating

Take a backup first (`docker compose exec meshfu meshfu backup /data/before-update.tar.gz`). Then, with this repository's
`compose.yaml`, change its `image:` line to the new version and run `docker compose pull` and `docker compose up -d`;
for an install made by `install.sh`, run the new version's `install.sh` (from its bundle or source) with the same
`--dir`, which keeps the `compose.yaml` and data there. The database brings itself up to date at start.
