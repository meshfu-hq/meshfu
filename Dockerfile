# MeshFu in a container. Build:  docker build -t meshfu .      Run: see compose.yaml and docs/CONTAINER.md
# EXTRAS chooses the optional parts built in (pyproject.toml). The translation engine is large and left out unless asked for:
#   docker build --build-arg EXTRAS="meshtastic,mqtt,meshcore,bluetooth,reticulum,ais,pictures,timezone,maps,games,notify,handhelds,translate" -t meshfu .
# Every kind of radio is built in. Only Meshtastic is switched on to begin with; an administrator switches on the others.

# ---- MeshFu Loom (Reticulum), which the reticulum extra installs from its release on GitHub. To build in a local copy instead, make its
# wheel and name the folder it is in:   docker build --build-context loom=../meshfu-loom/dist ...
FROM scratch AS loom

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
ARG EXTRAS="meshtastic,mqtt,meshcore,bluetooth,reticulum,ais,pictures,timezone,maps,games,notify,handhelds"
# what MeshFu calls on the host's behalf, each optional at run time: lp (paper printing), mmcli (SMS through the host's
# ModemManager), bluetoothctl (pairing through the host's BlueZ), docker (TAK server management through a socket you choose to share)
RUN apt-get update && apt-get install -y --no-install-recommends cups-client modemmanager bluez docker-cli ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd -g 1000 meshfu && useradd -u 1000 -g 1000 -G dialout -m -d /home/meshfu meshfu
WORKDIR /app
COPY pyproject.toml ./
COPY meshfu ./meshfu
COPY --from=page /src/meshfu/static ./meshfu/static
COPY --from=page /src/meshfu/page_licenses.json ./meshfu/page_licenses.json
COPY LICENSE ./LICENSE
COPY LICENSE ./meshfu/LICENSE
COPY LICENSE-EXCEPTION ./LICENSE-EXCEPTION
COPY LICENSE-EXCEPTION ./meshfu/LICENSE-EXCEPTION
COPY --from=loom / /tmp/loom/
RUN if ls /tmp/loom/*.whl >/dev/null 2>&1; then pip install --no-cache-dir /tmp/loom/*.whl; fi \
    && pip install --no-cache-dir ".[${EXTRAS}]" && rm -rf /tmp/loom && mkdir /data && chown meshfu:meshfu /data
USER meshfu
ENV MESHFU_DATA=/data MESHFU_HOST=0.0.0.0 MESHFU_PORT=8200 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8200
# asks the server where it actually listens: the address in MESHFU_HOST when one is named, this machine otherwise
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,ssl,urllib.request as u; h=os.environ.get('MESHFU_HOST','0.0.0.0'); h='127.0.0.1' if h in ('0.0.0.0','','::') else ('['+h+']' if ':' in h else h); p=os.environ.get('MESHFU_PORT','8200'); s='https' if os.environ.get('MESHFU_TLS') or os.environ.get('MESHFU_TLS_CERT') else 'http'; u.urlopen(s+'://'+h+':'+p+'/api/config', timeout=4, context=ssl._create_unverified_context() if s=='https' else None)" || exit 1
CMD ["meshfu"]
