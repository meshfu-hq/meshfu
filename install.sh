#!/bin/bash
# Stands MeshFu up as a container on Linux, or on Windows inside WSL 2.
#
#   ./install.sh                 into ~/meshfu, on port 8200
#   ./install.sh --dir /srv/meshfu --port 8443
#   ./install.sh --listen 127.0.0.1   answer on this machine only (for use behind a web server of your own)
#   ./install.sh --yes           ask nothing (for a script)
#   ./install.sh --super         MeshFu Super: every official plugin (Lite, the default, is the Meshtastic and MeshCore radios)
#   ./install.sh --full          the Full setup: also the voice and video servers and TAK server management
#                                (a privileged container with the Docker socket: full control of this machine)
#   ./install.sh --more-serial   also the computer's own serial ports (ttyS0-3), a Raspberry Pi's serial port (ttyAMA)
#                                and Bluetooth serial ports (rfcomm); USB serial radios need nothing extra
#   ./install.sh --sdr           also SDR receivers on USB, for MeshFu Super to run the Wireless sensors and Weather radio
#                                alerts decoders itself (every USB device of this machine: see docs/CONTAINER.md)
#   ./install.sh --old-docker    go on with a Docker Engine older than 28 (not supported: see docs/CONTAINER.md)
#
# Run it from a copy of the MeshFu source (this folder), or from an offline bundle. From the source it builds the
# image; from an offline bundle (a saved image file meshfu-<version>-<lite|super>-<machine>.tar.gz beside this
# script, and a plugin-store folder) it loads the image and needs no internet. Then it makes the install folder with
# a compose.yaml and an empty data folder, starts MeshFu, and waits until it answers. The install folder is the whole
# install: to move it, stop MeshFu, copy the folder to another machine, and run "docker compose up -d" there
# (or this script again with the same --dir).
#
# What it needs: Docker (or Docker Desktop on Windows, with its WSL integration on). On Debian, Ubuntu and Fedora it
# offers to install Docker from the system's own packages. It changes nothing else on the machine.

DIR="$HOME/meshfu"; PORT=8200; YES=0; LISTEN=0.0.0.0; VARIANT=lite; FULL=0; OLD_DOCKER=0; MORE_SERIAL=0; SDR=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) DIR="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --listen) LISTEN="$2"; shift 2 ;;
    --yes|-y) YES=1; shift ;;
    --super) VARIANT=super; shift ;;
    --full) FULL=1; shift ;;
    --old-docker) OLD_DOCKER=1; shift ;;
    --more-serial) MORE_SERIAL=1; shift ;;
    --sdr) SDR=1; shift ;;
    -h|--help) sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1 (see --help)"; exit 2 ;;
  esac
done
SRC="$(cd "$(dirname "$0")" && pwd)"
say() { printf '\n== %s\n' "$*"; }
fail() { printf '\nNot installed: %s\n' "$*" >&2; exit 1; }
ask() { [ "$YES" = 1 ] && return 0; printf '%s [y/N] ' "$1"; read -r a; [ "$a" = y ] || [ "$a" = Y ]; }

case "$PORT" in ''|*[!0-9]*) fail "--port takes a number." ;; esac
case "$LISTEN" in *[!0-9a-fA-F.:]*|'') fail "--listen takes an address of this machine, for example 127.0.0.1." ;; esac
case "$(uname -m)" in x86_64|amd64) MACHINE=x86_64 ;; aarch64|arm64) MACHINE=arm64 ;; *) MACHINE="$(uname -m)" ;; esac
IMAGE_FILE=""                                  # an offline bundle: the saved image for this machine and variant
for f in "$SRC"/meshfu-*-"${VARIANT}"-"${MACHINE}".tar.gz; do [ -f "$f" ] && IMAGE_FILE="$f"; done
if [ -z "$IMAGE_FILE" ]; then
  ls "$SRC"/meshfu-*.tar.gz >/dev/null 2>&1 && fail "this bundle has no MeshFu ${VARIANT} image for this machine (${MACHINE}). Files here: $(cd "$SRC" && ls meshfu-*.tar.gz | tr '\n' ' ')"
  [ -f "$SRC/Dockerfile" ] && [ -d "$SRC/meshfu" ] || fail "run this from a copy of the MeshFu source or from an offline bundle (no Dockerfile and no image file beside this script)."
fi
[ "$(uname -s)" = Linux ] || fail "this script is for Linux and for WSL 2 on Windows. On Windows, open your WSL distribution and run it there."

WSL=0
if grep -qi microsoft /proc/version 2>/dev/null; then
  WSL=1
  grep -qi 'wsl2' /proc/sys/kernel/osrelease 2>/dev/null || fail "this is WSL 1, which cannot run containers. Convert the distribution to WSL 2 (in PowerShell: wsl --set-version <name> 2)."
  case "$DIR" in /mnt/*) fail "choose a folder inside WSL (for example ~/meshfu), not one on a Windows drive: the database does not work reliably there." ;; esac
fi

# ---- Docker
if ! command -v docker >/dev/null 2>&1; then
  if [ "$WSL" = 1 ]; then
    fail "Docker was not found. Install Docker Desktop on Windows and switch on its WSL integration for this distribution (Settings > Resources > WSL integration), then run this again."
  fi
  [ -n "$IMAGE_FILE" ] && echo "Docker is needed first. With no internet, install it from this system's own packages on a USB stick or DVD."
  say "Docker is not installed."
  # MeshFu needs Docker Engine 28 or newer. Systems' own packages are often older (Debian 13's docker.io is 26), so the
  # offer is Docker's own installer, which adds Docker's package source and installs Engine and Compose from it.
  command -v curl >/dev/null 2>&1 || fail "curl is needed to fetch Docker's installer. Install curl, or install Docker Engine 28 or newer yourself (https://docs.docker.com/engine/install/), then run this again."
  PKG="curl -fsSL https://get.docker.com -o /tmp/get-docker.sh && sudo sh /tmp/get-docker.sh"
  echo "MeshFu needs Docker Engine 28 or newer. Docker's own installer sets it up from Docker's package source:"; echo "  $PKG"
  echo "(Or install it yourself following https://docs.docker.com/engine/install/ and run this again.)"
  ask "Install Docker now with Docker's installer?" || fail "Docker is needed."
  sh -c "$PKG" || fail "Docker could not be installed."
  sudo systemctl enable --now docker 2>/dev/null
fi
D="docker"
if ! docker info >/dev/null 2>&1; then
  if sudo -n docker info >/dev/null 2>&1 || { [ "$YES" = 0 ] && sudo docker info >/dev/null 2>&1; }; then D="sudo docker"
  else fail "Docker is installed but does not answer. Start it (sudo systemctl start docker; on Windows, start Docker Desktop), or add this account to the docker group."; fi
fi
$D compose version >/dev/null 2>&1 || fail "Docker Compose is missing. Install the package docker-compose-plugin (or docker-compose-v2), then run this again."
# Docker Engine 28 or newer: from 28 a container's default route can be chosen when it is on more than one network,
# which MeshFu relies on to reach other services without losing its radios
DV="$($D version --format '{{.Server.Version}}' 2>/dev/null)"; DMAJ="${DV%%.*}"
case "$DMAJ" in ''|*[!0-9]*) DMAJ=0 ;; esac
if [ "$DMAJ" -lt 28 ]; then
  echo "This Docker Engine is ${DV:-of an unknown version}. MeshFu needs Docker Engine 28 or newer (29 is current)."
  echo "A system's own packages are often older (Debian 13's docker.io is 26). Docker's own packages are newer:"
  echo "  https://docs.docker.com/engine/install/"
  [ "$OLD_DOCKER" = 1 ] || fail "upgrade Docker Engine, then run this again (or run with --old-docker to go on anyway, unsupported)."
  echo "Going on anyway (--old-docker)."
fi
DESKTOP=0
$D info --format '{{.OperatingSystem}}' 2>/dev/null | grep -qi 'docker desktop' && DESKTOP=1

# ---- the install folder
say "Installing into $DIR (port $PORT)"
mkdir -p "$DIR/data" || fail "the folder $DIR could not be made."
DIR="$(cd "$DIR" && pwd)"
if [ -f "$DIR/compose.yaml" ]; then
  echo "A compose.yaml is already there: it is kept as it is (this looks like an install that was moved here, or an update)."
else
  if [ "$DESKTOP" = 1 ]; then
    # Docker Desktop runs containers in its own small machine: there is no host network or host devices to hand in,
    # so MeshFu's port is published and the machine is reached by the name Docker Desktop gives it.
    cat > "$DIR/compose.yaml" <<YAML
# MeshFu under Docker Desktop (written by install.sh). The whole install is this folder: this file and data/.
services:
  meshfu:
    image: meshfu
    restart: unless-stopped
    user: "0:0"
    ports: ["${PORT}:${PORT}"]
    extra_hosts: ["host.docker.internal:host-gateway"]
    environment:
      MESHFU_PORT: "${PORT}"
      MESHFU_TLS: "self"
    volumes:
      - ./data:/data
      - /var/run/docker.sock:/var/run/docker.sock
YAML
  else
    if [ "$FULL" = 1 ]; then
      ACCESS='    privileged: true
'; SOCKET='      - /var/run/docker.sock:/var/run/docker.sock
'; NOTE="# The Full setup: the container is privileged and holds the Docker socket, full control of this machine (docs/CONTAINER.md)."
    else
      # USB serial radios (ttyUSB 188, ttyACM 166); with --more-serial also the computer's own serial ports ttyS0-3
      # (4:64-67, not 4:*, which is also the text consoles), ttyAMA (204) and Bluetooth serial ports (rfcomm, 216)
      RULES='"c 188:* rmw", "c 166:* rmw"'
      [ "$MORE_SERIAL" = 1 ] && RULES="$RULES"', "c 4:64 rmw", "c 4:65 rmw", "c 4:66 rmw", "c 4:67 rmw", "c 204:* rmw", "c 216:* rmw"'
      [ "$SDR" = 1 ] && RULES="$RULES"', "c 189:* rmw"'          # USB devices (/dev/bus/usb): SDR receivers, and every other USB device
      ACCESS='    cap_drop: [ALL]
    cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID, NET_BIND_SERVICE]
    security_opt: ["no-new-privileges:true"]
    device_cgroup_rules: ['"$RULES"']
'; SOCKET=''; NOTE="# The Standard setup: not privileged, no Docker socket; serial radios, Bluetooth and SMS only (docs/CONTAINER.md)."
    fi
    cat > "$DIR/compose.yaml" <<YAML
# MeshFu (written by install.sh). The whole install is this folder: this file and data/.
${NOTE}
services:
  meshfu:
    image: meshfu
    restart: unless-stopped
    init: true
    stop_grace_period: 30s
${ACCESS}    user: "0:0"
    network_mode: host
    environment:
      MESHFU_HOST: "${LISTEN}"
      MESHFU_PORT: "${PORT}"
      MESHFU_TLS: "self"
    volumes:
      - ./data:/data
      - /dev:/dev
      - /run/dbus:/run/dbus:ro
${SOCKET}      - /etc/localtime:/etc/localtime:ro
    logging:
      options: {max-size: "10m", max-file: "3"}
YAML
  fi
fi

# ---- the image: loaded from the bundle, or built from the source
if [ -n "$IMAGE_FILE" ]; then
  if [ -f "$SRC/SHA256SUMS" ]; then
    say "Checking the bundle's files"
    ( cd "$SRC" && sha256sum --quiet -c SHA256SUMS ) || fail "a file in the bundle is damaged or changed (SHA256SUMS does not match)."
  fi
  say "Loading the MeshFu image from $(basename "$IMAGE_FILE") (a minute or two)"
  LOADED="$(gunzip -c "$IMAGE_FILE" | $D load | sed -n 's/^Loaded image: //p' | tail -1)"
  [ -n "$LOADED" ] || fail "the image file could not be loaded."
  $D tag "$LOADED" meshfu || fail "the loaded image could not be named."
  if [ -d "$SRC/plugin-store" ]; then           # plugins MeshFu offers to install when something needs one, with no internet
    mkdir -p "$DIR/data/plugin-store" && cp -a "$SRC/plugin-store/." "$DIR/data/plugin-store/" || fail "the plugin store could not be copied."
  fi
else
  say "Building the MeshFu image (a few minutes the first time)"
  PLUGINS="${PLUGINS:-$SRC/../meshfu-plugins/dist}"        # the plugin files, from the meshfu-plugins repository's tools/release.py
  [ -d "$PLUGINS" ] || fail "no plugin files in $PLUGINS: run  python3 tools/release.py --key ...  in meshfu-plugins, or set PLUGINS."
  $D build -q --build-context plugins="$PLUGINS" --build-arg VARIANT="${VARIANT:-lite}" -t meshfu "$SRC" >/dev/null \
    || fail "the image could not be built. Run:  $D build --build-context plugins=$PLUGINS -t meshfu $SRC   to see why."
fi
# ---- the device helper: lets MeshFu's Devices card (Settings, Server) change which devices the container may use,
# once an administrator enables it there. Standard setup on Linux with systemd only (tools/host/meshfu-devices.py).
HELPER=""
for h in "$SRC/tools/host/meshfu-devices.py" "$SRC/meshfu-devices.py"; do [ -f "$h" ] && HELPER="$h" && break; done
if [ "$DESKTOP" = 0 ] && [ "$FULL" = 0 ] && [ -n "$HELPER" ] && command -v python3 >/dev/null && command -v systemctl >/dev/null && [ -d /run/systemd/system ]; then
  cp "$HELPER" "$DIR/meshfu-devices.py" && chmod 755 "$DIR/meshfu-devices.py"
  KINDS="usb-serial"; [ "$MORE_SERIAL" = 1 ] && KINDS="$KINDS serial bluetooth-serial"; [ "$SDR" = 1 ] && KINDS="$KINDS usb"
  if [ -f "$DIR/compose.devices.yaml" ] || python3 "$DIR/meshfu-devices.py" init "$DIR" $KINDS >/dev/null; then
    say "Installing the device helper (a small system service; it does nothing until enabled in MeshFu's settings)"
    UNIT=/etc/systemd/system
    if printf '[Unit]\nDescription=MeshFu device helper: watches %s\n\n[Path]\nPathChanged=%s/data/host/request.json\nUnit=meshfu-devices.service\n\n[Install]\nWantedBy=multi-user.target\n' "$DIR" "$DIR" | sudo tee "$UNIT/meshfu-devices.path" >/dev/null \
       && printf '[Unit]\nDescription=MeshFu device helper: applies a change asked for on MeshFu'"'"'s Devices card\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/env python3 %s/meshfu-devices.py apply %s\n' "$DIR" "$DIR" | sudo tee "$UNIT/meshfu-devices.service" >/dev/null \
       && sudo systemctl daemon-reload && sudo systemctl enable --now meshfu-devices.path >/dev/null 2>&1; then
      echo "  Installed: meshfu-devices.path and .service. Enable it under Settings, Server, Devices in MeshFu."
    else
      echo "  The device helper could not be installed (it needs sudo). MeshFu works without it; devices are then set in compose.yaml."
    fi
  fi
fi

say "Starting MeshFu"
( cd "$DIR" && $D compose up -d ) || fail "the container could not be started."
printf 'Waiting for it to answer'
ok=0
for _ in $(seq 1 40); do
  if curl -ksf -m 3 -o /dev/null "https://127.0.0.1:${PORT}/api/config" 2>/dev/null; then ok=1; break; fi
  printf '.'; sleep 3
done
echo
[ "$ok" = 1 ] || fail "MeshFu was started but does not answer on port ${PORT} yet. Look at:  cd $DIR && $D compose logs --tail 50"

ADDR="$(hostname -I 2>/dev/null | awk '{print $1}')"
say "MeshFu is running."
echo "  On this machine:    https://localhost:${PORT}/"
[ "$WSL" = 1 ] && echo "  From Windows:       https://localhost:${PORT}/   (the same address, in a Windows browser)"
[ "$WSL" = 0 ] && [ -n "$ADDR" ] && [ "$LISTEN" = 0.0.0.0 ] && echo "  From the network:   https://${ADDR}:${PORT}/"
echo "  The browser will warn about the certificate the first time: MeshFu made it for itself."
echo "  The first visit makes the administrator account."
echo
echo "  Everything is in:   $DIR"
echo "  Stop:               cd $DIR && $D compose down"
echo "  Start again:        cd $DIR && $D compose up -d"
echo "  Move:               stop it, copy $DIR to the other machine, start it there."
if [ "$WSL" = 1 ]; then
  echo
  echo "  On Windows: USB radios are not seen inside WSL until they are attached with usbipd (usbipd-win). Radios on"
  echo "  the network, MQTT and the TAK servers work without that. Bluetooth radios are not available under WSL."
fi
