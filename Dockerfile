# MeshFu in a container. Build (the plugin files come from the meshfu-plugins repository's release tool, tools/release.py):
#   docker build --build-context plugins=../meshfu-plugins/dist -t meshfu .                          MeshFu Lite
#   docker build --build-context plugins=../meshfu-plugins/dist --build-arg VARIANT=super -t meshfu:super .     MeshFu Super
# Run: see compose.yaml and docs/CONTAINER.md.
# Lite is MeshFu with the Meshtastic and MeshCore radio plugins; Super adds every official plugin (the Super pack).
# Each plugin file is checked against the project's key before it is unpacked; anything else is refused.

# ---- the plugin files (dist/x86_64 and dist/arm64 from tools/release.py)
FROM scratch AS plugins

# ---- the page
FROM node:22-slim AS page
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
COPY meshfu/lang /src/meshfu/lang
RUN node tools/page-licenses.mjs && npx vite build

# ---- the server
FROM python:3.13-slim
ARG TARGETARCH
ARG VARIANT=lite
# MeshFu's own optional parts; radios and features come as plugins, each with what it needs
ARG EXTRAS="bluetooth,pictures,timezone,maps"
# what MeshFu calls on the host's behalf, each optional at run time: lp (paper printing), mmcli (SMS through the host's
# ModemManager), bluetoothctl (pairing through the host's BlueZ), docker (TAK server management through a socket you choose to share).
# Super also has the decoders its SDR plugins run, from Debian's own packages: rtl_433 (Wireless sensors), rtl_fm and
# multimon-ng (Weather radio alerts), each a program of its own under its own license (GPL-2.0); they reach an SDR
# receiver only where the container is set up for it (compose.sdr.yaml)
RUN apt-get update && apt-get install -y --no-install-recommends cups-client modemmanager bluez docker-cli ca-certificates tzdata \
    && if [ "$VARIANT" = "super" ]; then apt-get install -y --no-install-recommends rtl-433 rtl-sdr multimon-ng; fi \
    && rm -rf /var/lib/apt/lists/*
# MeshFu's own user, for anyone who runs it without root: number 60000, never the computer's first user (1000), whose
# process limit and files a plugin would otherwise share
RUN groupadd -g 60000 meshfu && useradd -u 60000 -g 60000 -G dialout -m -d /home/meshfu meshfu
WORKDIR /app
COPY pyproject.toml ./
COPY meshfu ./meshfu
COPY --from=page /src/meshfu/static ./meshfu/static
COPY --from=page /src/meshfu/page_licenses.json ./meshfu/page_licenses.json
COPY LICENSE ./LICENSE
COPY LICENSE ./meshfu/LICENSE
COPY LICENSE-EXCEPTION ./LICENSE-EXCEPTION
COPY LICENSE-EXCEPTION ./meshfu/LICENSE-EXCEPTION
# Super also carries the offline translation engine (for the Translation plugin; its language models are fetched from
# the plugin's page or come in data packs)
RUN X="${EXTRAS}" && if [ "$VARIANT" = "super" ]; then X="${X},translate"; fi \
    && pip install --no-cache-dir ".[${X}]" && mkdir /data && chown meshfu:meshfu /data
# the plugin files are mounted for this one step only, so they take no room in the image
RUN --mount=type=bind,from=plugins,source=/,target=/tmp/plugins \
    M=$([ "$TARGETARCH" = "arm64" ] && echo arm64 || echo x86_64) \
    && ls /tmp/plugins/$M/radio-meshtastic-[0-9]*.mfp >/dev/null 2>&1 || { echo "No plugin files for $M: build with --build-context plugins=../meshfu-plugins/dist" >&2; exit 1; } \
    && meshfu plugins install --official-only --into /app/plugins /tmp/plugins/$M/radio-meshtastic-[0-9]*.mfp /tmp/plugins/$M/radio-meshcore-[0-9]*.mfp \
    && if [ "$VARIANT" = "super" ]; then meshfu plugins install --official-only --into /app/plugins /tmp/plugins/$M/meshfu-super-pack-*-$M.tar; fi \
    && chown -R root:root /app/plugins && chmod -R a+rX,go-w /app/plugins
# root inside the container by default (as compose.yaml runs it): only then does each third-party plugin get a user of
# its own, so it cannot read MeshFu's files or other plugins', signal MeshFu, or use up anyone's process limit
ENV MESHFU_DATA=/data MESHFU_HOST=0.0.0.0 MESHFU_PORT=8200 MESHFU_PLUGINS=/app/plugins PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8200 8201
# asks the server where it actually listens: the address in MESHFU_HOST when one is named, this machine otherwise
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,ssl,urllib.request as u; h=os.environ.get('MESHFU_HOST','0.0.0.0'); h='127.0.0.1' if h in ('0.0.0.0','','::') else ('['+h+']' if ':' in h else h); f=os.path.join(os.environ.get('MESHFU_DATA','/data'),'listening-port'); p=open(f).read().strip() if os.path.exists(f) else os.environ.get('MESHFU_PORT','8200'); s='https' if os.environ.get('MESHFU_TLS') or os.environ.get('MESHFU_TLS_CERT') else 'http'; u.urlopen(s+'://'+h+':'+p+'/api/config', timeout=4, context=ssl._create_unverified_context() if s=='https' else None)" || exit 1
CMD ["meshfu"]
