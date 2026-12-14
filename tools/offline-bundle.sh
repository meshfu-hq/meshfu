#!/bin/bash
# Makes an offline bundle of MeshFu for one machine type: everything install.sh needs with no internet.
#
#   tools/offline-bundle.sh VERSION MACHINE PLUGIN_DIST OUT [DOCKER]
#   tools/offline-bundle.sh 0.99.0 x86_64 ../meshfu-plugins/dist dist/offline "sudo -n docker"
#
# The images meshfu:VERSION-lite and meshfu:VERSION-super must exist for that machine (docker build ... -t ...).
# OUT/meshfu-VERSION-offline-MACHINE/ then holds: install.sh, README.txt, the two saved images
# (meshfu-VERSION-lite-MACHINE.tar.gz, meshfu-VERSION-super-MACHINE.tar.gz), plugin-store/ (every official plugin
# file for that machine and its list, so MeshFu can install a plugin when something needs one) and SHA256SUMS.
VERSION="$1"; MACHINE="$2"; DIST="$3"; OUT="$4"; D="${5:-docker}"
[ -n "$OUT" ] || { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
B="$OUT/meshfu-$VERSION-offline-$MACHINE"
rm -rf "$B" && mkdir -p "$B/plugin-store" || exit 1
for v in lite super; do
  echo "saving meshfu:$VERSION-$v"
  $D image inspect "meshfu:$VERSION-$v" >/dev/null 2>&1 || { echo "no image meshfu:$VERSION-$v"; exit 1; }
  ARCH="$($D image inspect --format '{{.Architecture}}' "meshfu:$VERSION-$v")"
  case "$MACHINE:$ARCH" in x86_64:amd64|arm64:arm64) ;; *) echo "meshfu:$VERSION-$v is built for $ARCH, not $MACHINE"; exit 1 ;; esac
  $D save "meshfu:$VERSION-$v" | gzip -1 > "$B/meshfu-$VERSION-$v-$MACHINE.tar.gz" || exit 1
done
cp "$DIST/$MACHINE"/*.mfp "$DIST/$MACHINE/plugins-$MACHINE.json" "$B/plugin-store/" || exit 1
cp "$SRC/install.sh" "$B/" && chmod +x "$B/install.sh"
cp "$SRC/tools/host/meshfu-devices.py" "$B/" || exit 1            # the device helper install.sh offers
cat > "$B/README.txt" <<EOF
MeshFu $VERSION, offline bundle for $MACHINE (no internet needed)

Needs Docker with its Compose plugin already installed.

  ./install.sh                 MeshFu Lite (the Meshtastic and MeshCore radios) in ~/meshfu, port 8200
  ./install.sh --super         MeshFu Super: every official plugin
  ./install.sh --full          also the voice and video servers and TAK server management (privileged, with the Docker socket)
  ./install.sh --help          every option (--dir, --port, --listen, --yes)

It checks the files against SHA256SUMS, loads the image, copies plugin-store/ into the install (so MeshFu can add a
plugin when something needs one, with no internet), starts MeshFu and prints its address.
EOF
( cd "$B" && find . -type f ! -name SHA256SUMS | sed 's|^\./||' | sort | xargs sha256sum > SHA256SUMS )
du -sh "$B"
