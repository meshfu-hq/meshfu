"""The TAK installer: MeshFu, once it is running, can put a TAK server beside itself. Offered once after first-run
setup, never required, and there again whenever it is opened later.

It looks at the machine (processor cores, memory, free disk, whether a container tool answers, which ports are
taken) and says which kind of TAK server suits it:

  FreeTAKServer    the lightest: one container. Installed here with one press.
  OpenTAKServer    a fuller server with its own web page and video: several containers.
  TAK Server       the TAK Product Center's own server: the heaviest, built from the release file its makers hand
                   out to account holders.
  one you have     a TAK server that already runs somewhere (your organization's, a hosted one): nothing is
                   installed; MeshFu is pointed at it under TAK Server.

The sizes asked for are rules of thumb from running each beside MeshFu, not the makers' own figures.

What is installed is then looked after by the matching management plugin (start, stop, people, backups), which
the installer switches on and fills in. An install is a download of other people's software from the internet and
is refused while MeshFu is dark. A server installed here keeps its data in a folder inside MeshFu's data folder (tak/...),
so that one folder holds the whole install and can be carried to another machine.
"""
import os, platform, re, shutil, socket, threading, time

from .takadmin import TakAdminError

NEEDS = {            # cores, GiB of memory free, GiB of disk free
    "freetakserver": {"cores": 1, "memory_gb": 1.0, "disk_gb": 3},
    "opentakserver": {"cores": 2, "memory_gb": 3.0, "disk_gb": 8},
    "official": {"cores": 4, "memory_gb": 6.0, "disk_gb": 25},
}
CHOICES = [
    {"id": "freetakserver", "name": "FreeTAKServer", "auto": True, "plugin": "ftsadmin",
     "about": "The lightest. One container. Positions, chat, data packages and missions for ATAK, iTAK and WinTAK. A good first server and the right one for a small computer."},
    {"id": "opentakserver", "name": "OpenTAKServer", "auto": True, "plugin": "otsadmin",
     "about": "A fuller server with its own web page, accounts, certificate enrollment, missions and video. Eight containers, built on this machine in ten minutes or so."},
    {"id": "official", "name": "TAK Server (TAK Product Center)", "auto": True, "plugin": "takadmin",
     "about": "The official server: federation, groups, the full mission tools. The heaviest by far. Its makers hand the release file only to account holders at tak.gov: you download it there in your browser and give it to MeshFu, which builds and starts the server."},
    {"id": "existing", "name": "A TAK server I already have", "auto": False, "plugin": "takserver",
     "about": "Your organization's server or a hosted one. Nothing is installed: connect MeshFu to it under TAK Server with the address and the sign-in or certificate you were given."},
]
FTS = {"image": "ghcr.io/freetakteam/freetakserver:latest", "container": "meshfu-fts", "volume": "meshfu-fts-data", "uid": 999,
       "ports": {"cot": 8087, "cot_tls": 8089, "packages": 8080, "packages_tls": 8443, "api": 19023}}


# OpenTAKServer: its makers' container project (GPL-3.0) at a fixed point, with the parts added here that it needs to run:
# one image of a released version for its four programs (the published images are far behind the releases), the web
# server's settings actually handed to it, and the device certificate passed on for groups and missions.
OTS = {"repo": "https://codeload.github.com/brian7704/OpenTAKServer-Docker/tar.gz/30aa20b4c9575f338987aa7bd568b0fe9ec258f0", "version": "1.8.3", "project": "meshfu-ots", "uid": 1024,
       "compose_image": "docker:cli",
       "ports": {"web": 443, "api": 8080, "api_tls": 8443, "enroll": 8446, "cot": 8088, "cot_tls": 8089, "mqtt": 8883, "local": 8081},
       "containers": ["meshfu-ots-db", "meshfu-ots-rabbitmq", "meshfu-ots", "meshfu-ots-cot-parser", "meshfu-ots-eud", "meshfu-ots-eud-ssl", "meshfu-ots-mediamtx", "meshfu-ots-nginx"]}
OTS_DOCKERFILE = """ARG OTS_VERSION=%(version)s
FROM python:3.13-slim AS build
ARG OTS_VERSION
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
RUN python -m venv /app/venv
RUN /app/venv/bin/pip install --no-cache-dir "opentakserver==${OTS_VERSION}"
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl libpq5 && rm -rf /var/lib/apt/lists/*
RUN addgroup --gid 1024 ots && adduser --home /app --disabled-password --gecos "" --force-badname --gid 1024 ots
COPY --from=build --chown=ots:ots /app/venv /app/venv
USER ots
WORKDIR /app/opentakserver
ENV PATH="/app/venv/bin:$PATH"
EXPOSE 8081
ENTRYPOINT ["opentakserver"]
STOPSIGNAL SIGINT
HEALTHCHECK --interval=1m CMD curl --fail http://localhost:8081/api/health || exit 1
"""
OTS_PROXY = """proxy_headers_hash_max_size 2048;
proxy_headers_hash_bucket_size 256;
proxy_set_header Cookie $http_cookie;
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Ssl-Cert $ssl_client_escaped_cert;
"""
OTS_OVERRIDE = """# Written by MeshFu's TAK installer. Names and ports of this install; the makers' own file beside it is unchanged.
services:
  ots:
    image: meshfu/opentakserver:%(version)s
    build: {context: ./local, dockerfile: Dockerfile.ots}
    container_name: meshfu-ots
    ports: !override ["127.0.0.1:%(local)d:8081"]
    depends_on:
      ots-db: {condition: service_healthy}
  ots_cot_parser:
    image: meshfu/opentakserver:%(version)s
    container_name: meshfu-ots-cot-parser
    entrypoint: ["cot_parser"]
    command: !reset []
  ots_eud_handler:
    image: meshfu/opentakserver:%(version)s
    container_name: meshfu-ots-eud
    entrypoint: ["eud_handler", "--no-ssl"]
    command: !reset []
    depends_on:
      ots: {condition: service_healthy}
    ports: !override ["%(cot)d:8088"]
  ots_eud_handler_ssl:
    image: meshfu/opentakserver:%(version)s
    container_name: meshfu-ots-eud-ssl
    entrypoint: ["eud_handler", "--ssl"]
    command: !reset []
    ports: !override ["%(cot_tls)d:8089"]
  ots-webui:
    container_name: meshfu-ots-webui
    profiles: ["unused"]
  nginx-proxy:
    container_name: meshfu-ots-nginx
    env_file: ots_config.env
    environment:
      OTS_WEBUI_ADDRESS: "127.0.0.1"
    volumes: !override
      - "./ots/ca:/app/ots/ca:ro"
      - "./ots/configs/nginx/templates:/etc/nginx/templates:ro"
      - "./local/proxy_params:/etc/nginx/includes.d/proxy_params:ro"
      - "./ots/configs/nginx/letsencrypt/www:/var/www/certbot/:rw"
      - "./ots/configs/nginx/letsencrypt/certs/:/etc/letsencrypt/:rw"
    ports: !override ["%(web)d:443", "%(api)d:8080", "%(api_tls)d:8443", "%(enroll)d:8446", "%(mqtt)d:8883"]
  rabbitmq:
    container_name: meshfu-ots-rabbitmq
  mediamtx:
    container_name: meshfu-ots-mediamtx
    ports: !reset []
  ots-db:
    container_name: meshfu-ots-db
    ports: !reset []
  certbot:
    profiles: ["certbot"]
"""


# The official TAK Server: built from the "takserver-docker-<version>.zip" its makers hand to account holders. MeshFu never
# signs in to tak.gov: the person downloads the file in their own browser and gives it to the installer.
OFFICIAL = {"site": "https://tak.gov/products/tak-server", "name": re.compile(r"^takserver-docker-(\d+(?:\.\d+)+-RELEASE-\d+)$"), "max_bytes": 3 * 1024 ** 3,
            "ports": {"stream": 8089, "api": 8443, "federation": 8444, "enroll": 8446}, "containers": ["meshfu-tak-db", "meshfu-tak"], "network": "meshfu-tak-net"}
OFFICIAL_SIGNING = """<certificateSigning CA="TAKServer">
    <certificateConfig>
        <nameEntries>
            <nameEntry name="O" value="TAK"/>
            <nameEntry name="OU" value="TAK"/>
        </nameEntries>
    </certificateConfig>
    <TAKServerCAConfig keystore="JKS" keystoreFile="certs/files/intermediate-signing.jks" keystorePass="%s" validityDays="30" signatureAlg="SHA256WithRSA" />
</certificateSigning>

"""


def official_config(example, db_password, cert_password):
    """The release's example settings made into this install's own: its database password, its certificate password in
    place of the one every TAK Server ships with, device certificates signed by an intermediate authority, and
    certificate enrollment switched on. Raises when the example is not laid out as expected."""
    text, n = re.subn(r'(<connection url="jdbc:postgresql://tak-database:5432/cot" username="martiuser" password=")[^"]*(")', lambda m: m.group(1) + db_password + m.group(2), example, count=1)
    if n != 1 or "truststore-root.jks" not in text or 'keystorePass="atakatak"' not in text:
        raise InstallerError("This release's settings file is not laid out the way MeshFu expects, so it was not changed. The release may be newer than this MeshFu knows.")
    text = text.replace('"atakatak"', '"%s"' % cert_password).replace("truststore-root.jks", "truststore-intermediate.jks")
    at = text.find('<certificateSigning CA="{TAKServer')
    start = text.rfind("<!--", 0, at) if at > 0 else -1
    if start < 0:
        raise InstallerError("This release's settings file has no place for certificate enrollment where MeshFu expects it, so it was not changed.")
    text = text[:start] + OFFICIAL_SIGNING % cert_password + text[start:]
    text, n = re.subn(r"<auth>", '<auth x509groups="true" x509addAnonymous="false" x509useGroupCache="true" x509checkRevocation="true">', text, count=1)
    if n != 1:
        raise InstallerError("This release's settings file has no plain sign-in section where MeshFu expects it, so it was not changed.")
    return text


class InstallerError(Exception):
    pass


def _own_addresses():
    out = ["127.0.0.1"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.connect(("192.0.2.1", 9))             # sends nothing: only asks the system which of its addresses leads outward
            out.append(u.getsockname()[0])
    except OSError:
        pass
    return out


def port_free(port, host="0.0.0.0"):
    """False when something on this machine answers on the port (on the local address or on the one that faces the
    network), or when the port cannot be taken. A port a stopped program left a moment ago counts as free."""
    for addr in _own_addresses():
        try:
            with socket.create_connection((addr, int(port)), timeout=0.5):
                return False
        except OSError:
            pass
    s = socket.socket()
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def memory_gb():
    """(total, available) in GiB, or (None, None) where the system does not say."""
    try:
        rows = dict(line.split(":", 1) for line in open("/proc/meminfo"))
        kb = lambda k: int(rows[k].split()[0])
        return round(kb("MemTotal") / 1024 ** 2, 1), round(kb("MemAvailable") / 1024 ** 2, 1)
    except (OSError, KeyError, ValueError):
        return None, None


class Installer:
    def __init__(self, store, takadmin, data_dir, is_dark=lambda: False, enable=lambda plugin: None, facts=None, data_host="", local_host="127.0.0.1", packs=None):
        self.store, self.takadmin, self.data_dir, self.is_dark, self.enable, self._facts = store, takadmin, data_dir, is_dark, enable, facts
        self.packs = packs                          # data packs: images and the project archive, for an install without internet
        # where the data folder is as the container tool sees it: the same path outside a container, the named one inside
        self.local = local_host or "127.0.0.1"      # not 127.0.0.1 only in a container that does not share the machine's network
        self._data_host = data_host or ("" if os.path.exists("/.dockerenv") else os.path.abspath(data_dir))
        self.job = None                             # the install under way or last run: {kind, state, steps, error, server}
        self._lock = threading.Lock()

    @property
    def data_host(self):
        """The data folder's path on the machine itself. In a container MeshFu asks the container tool where its own
        data folder comes from, so that nothing has to be written into the compose file."""
        if not self._data_host and os.path.exists("/.dockerenv"):
            try:
                me = re.search(r"/containers/([0-9a-f]{64})/", open("/proc/self/mountinfo").read())
                if me:
                    want = os.path.abspath(self.data_dir)
                    out = self.takadmin._d("inspect", me.group(1), "--format", "{{range .Mounts}}{{.Destination}}\t{{.Source}}\n{{end}}", timeout=15)
                    for line in out.splitlines():
                        dest, _, src = line.partition("\t")
                        if dest == want and src.startswith("/"):
                            self._data_host = src
            except (OSError, TakAdminError):
                pass
        return self._data_host

    # ---- the machine
    def facts(self):
        if self._facts:
            return self._facts()
        total, free = memory_gb()
        try:
            disk = round(shutil.disk_usage(self.data_dir).free / 1024 ** 3, 1)
        except OSError:
            disk = None
        tool, tool_error = None, ""
        try:
            tool = self.takadmin._d("version", "--format", "{{.Server.Version}}", timeout=15).strip() or "present"
        except TakAdminError as e:
            tool_error = str(e)
        # in a container without the machine's Docker socket (the Standard setup) the reason is plain, not an error
        boxed = os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")
        return {"cores": os.cpu_count() or 1, "memory_gb": total, "memory_free_gb": free, "disk_free_gb": disk, "machine": platform.machine(), "tool": self.takadmin.conf()["tool"],
                "tool_version": tool, "tool_error": tool_error, "data_inside": bool(self.data_host), "in_container": boxed,
                "no_socket": boxed and not tool and not any(os.path.exists(p) for p in ("/var/run/docker.sock", "/run/podman/podman.sock"))}

    def assess(self):
        f = self.facts()
        out, best = [], None
        for c in CHOICES:
            row = dict(c, fit="fits", why=[])
            need = NEEDS.get(c["id"])
            if need:
                row["needs"] = need
                short = []
                if f["cores"] < need["cores"]:
                    short.append("%d processor cores are wanted, this machine has %d" % (need["cores"], f["cores"]))
                if f["memory_free_gb"] is not None and f["memory_free_gb"] < need["memory_gb"]:
                    short.append("%.0f GB of free memory are wanted, %.1f GB are free" % (need["memory_gb"], f["memory_free_gb"]))
                if f["disk_free_gb"] is not None and f["disk_free_gb"] < need["disk_gb"]:
                    short.append("%d GB of free disk are wanted, %.1f GB are free" % (need["disk_gb"], f["disk_free_gb"]))
                tight = (f["memory_free_gb"] is not None and f["memory_free_gb"] < need["memory_gb"] * 1.5) or (f["disk_free_gb"] is not None and f["disk_free_gb"] < need["disk_gb"] * 1.5)
                row["fit"], row["why"] = ("too small" if short else "tight" if tight else "fits"), short
                if not short:
                    best = c["id"]                  # the fullest server this machine carries
                have = next((s for s in self.takadmin.conf()["servers"] if s["kind"] == c["id"]), None)
                row["installed"] = have["id"] if have else None
            out.append(row)
        if f["machine"] not in ("x86_64", "amd64") and best in ("opentakserver", "official"):
            best = "freetakserver"                  # the heavier two are published for PC processors
        if not f["tool_version"]:
            best = "existing"                       # nothing can be installed without the container tool: point at one
        return {"facts": f, "choices": out, "suggested": best, "job": self.job, "offered": bool(self.store.pref("installer_offered")), "dark": bool(self.is_dark()), "fts": self.store.pref("installer_fts"), "fts_missing": self.fts_missing(),
                "official": self.store.pref("installer_official"), "official_missing": self.official_missing(), "official_file": self.official_file(), "official_site": OFFICIAL["site"],
                "official_ports": {k: self._free_from(v) for k, v in OFFICIAL["ports"].items()},
                "ots": self.store.pref("installer_ots"), "ots_missing": self.ots_missing(), "ots_ports": {k: self._free_from(v) for k, v in OTS["ports"].items()}, "ots_version": OTS["version"],
                "fts_ports": {k: self._free_from(v) for k, v in FTS["ports"].items()}}

    def set_offered(self):
        self.store.set_pref("installer_offered", True)

    def _free(self, port):
        """Whether a port is free on the machine. From inside a container with its own network that cannot be seen, so the
        answer is yes and the container tool refuses the install if it is not."""
        return True if self.local != "127.0.0.1" else port_free(port)

    def _free_from(self, port):
        for p in [port, port + 10000, port + 20000, port + 30000] + [port + 40000 + i for i in range(1, 40)]:
            if p <= 65535 and self._free(p):
                return p
        return port                                 # nothing found: the install will say which port is taken

    # ---- FreeTAKServer, installed here
    def install_fts(self, body):
        if self.is_dark():
            raise InstallerError("MeshFu is dark: nothing is downloaded. Go live to install.")
        with self._lock:
            if self.job and self.job["state"] == "working":
                raise InstallerError("An install is already under way.")
            host = str(body.get("host") or "").strip()
            if not host or not all(ch.isalnum() or ch in ".-:" for ch in host) or len(host) > 200:
                raise InstallerError("Enter the address devices will use to reach this machine (its name or IP address on the network).")
            ports = {}
            for k, default in FTS["ports"].items():
                try:
                    ports[k] = int(body.get("ports", {}).get(k) or default)
                    assert 1 <= ports[k] <= 65535
                except (TypeError, ValueError, AssertionError, AttributeError):
                    raise InstallerError("A port is a number from 1 to 65535.")
            if len(set(ports.values())) != len(ports):
                raise InstallerError("Each port must be a different number.")
            taken = [str(p) for p in ports.values() if not self._free(p)]
            if taken:
                raise InstallerError("Already in use on this machine: port %s. Choose another." % ", ".join(taken))
            return self._begin(host, ports)

    def _begin(self, host, ports):
        self.job = {"kind": "freetakserver", "state": "working", "steps": [], "error": "", "server": None, "t": time.time()}
        threading.Thread(target=self._fts, args=(host, ports), daemon=True).start()
        return self.job

    def fts_missing(self):
        """True when MeshFu holds the record of a FreeTAKServer it installed but the container is not on this machine:
        the install was carried here from another machine, or the container was removed by hand."""
        if not self.store.pref("installer_fts"):
            return False
        try:
            return not self.takadmin._d("ps", "-a", "--filter", "name=^/?%s$" % FTS["container"], "--format", "{{.State}}", timeout=15).strip()
        except TakAdminError:
            return False

    def reinstate_fts(self, host=None):
        """Start the recorded FreeTAKServer again on this machine, on its saved ports and its data (which came with the data folder)."""
        saved = self.store.pref("installer_fts")
        if not saved:
            raise InstallerError("There is no FreeTAKServer install to bring back.")
        if self.is_dark():
            raise InstallerError("MeshFu is dark: nothing is downloaded. Go live first.")
        with self._lock:
            if self.job and self.job["state"] == "working":
                raise InstallerError("An install is already under way.")
            host = str(host or saved["host"]).strip()
            taken = [str(p) for p in saved["ports"].values() if not self._free(p)]
            if taken:
                raise InstallerError("Already in use on this machine: port %s. Remove the install here and install again on other ports; its data is kept." % ", ".join(taken))
            return self._begin(host, {k: int(v) for k, v in saved["ports"].items()})

    def _step(self, text):
        self.job["steps"].append({"t": time.time(), "text": text})

    def _fts(self, host, ports):
        d, name = self.takadmin._d, FTS["container"]
        try:
            if d("ps", "-a", "--filter", "name=^/?%s$" % name, "--format", "{{.State}}", timeout=20).strip():
                raise InstallerError("A container named %s already exists. Remove it first, or manage it under FreeTAKServer management." % name)
            self._step("Downloading FreeTAKServer (about 1.2 GB the first time)")
            d("pull", FTS["image"], timeout=1800)
            self._step("Starting it")
            d("run", "-d", "--name", name, "--restart", "unless-stopped", "-v", "%s:/opt/fts" % self._fts_store(d),
              "-e", "FTS_IP=0.0.0.0", "-e", "FTS_DP_ADDRESS=%s" % host, "-e", "FTS_USER_ADDRESS=%s" % host, "-e", "FTS_API_ADDRESS=0.0.0.0", "-e", "FTS_CONNECTION_MESSAGE=Welcome",
              "-p", "%d:8087" % ports["cot"], "-p", "%d:8089" % ports["cot_tls"], "-p", "%d:8080" % ports["packages"], "-p", "%d:8443" % ports["packages_tls"],
              "-p", "127.0.0.1:%d:19023" % ports["api"], FTS["image"], timeout=120)
            self._step("Waiting for it to answer")
            deadline, up = time.time() + 180, False
            while time.time() < deadline and not up:
                time.sleep(3)
                state = d("inspect", "-f", "{{.State.Status}}", name, timeout=20, check=False).strip()
                if state not in ("running", "created", ""):
                    raise InstallerError("The server stopped right after starting (%s). Its log is under FreeTAKServer management." % state)
                up = self._answers(ports["cot"])
            if not up:
                raise InstallerError("The server did not open its port within three minutes. Its log is under FreeTAKServer management.")
            self._step("Adding it to FreeTAKServer management")
            row = self.takadmin.save_server({"id": "meshfu-fts", "kind": "freetakserver", "name": "FreeTAKServer", "containers": [name], "main": name, "host": host,
                                             "stream_port": ports["cot_tls"], "api_port": ports["packages_tls"], "enroll_port": ports["packages"], "api": "http://%s:%d" % (self.local, ports["api"])})
            self.enable("ftsadmin")
            self.store.set_pref("installer_fts", {"host": host, "ports": ports})
            self.job.update(state="done", server=dict(row, ports=ports))
            self._step("Done")
        except (InstallerError, TakAdminError) as e:
            self.job.update(state="failed", error=str(e))
        except Exception as e:
            self.job.update(state="failed", error=str(e)[:200] or e.__class__.__name__)

    def _answers(self, port):
        """True when something behind the published port really holds the connection open. The container tool's own
        forwarder accepts a connection at once and drops it while the server inside is still starting."""
        try:
            with socket.create_connection((self.local, port), timeout=3) as s:
                s.settimeout(2)
                try:
                    return s.recv(1) != b""          # it spoke first
                except socket.timeout:
                    return True                      # it is waiting for us to speak: a server is there
        except OSError:
            return False

    def _fts_store(self, d):
        """Where the server keeps its data: a folder inside MeshFu's data folder, so that the whole install moves as one
        folder. Where MeshFu cannot tell the tool where that is, a volume of the container tool is used instead."""
        if not self.data_host:
            return FTS["volume"]
        mine = os.path.join(self.data_dir, "tak", "freetakserver")
        os.makedirs(mine, exist_ok=True)
        theirs = os.path.join(self.data_host, "tak", "freetakserver")
        try:
            os.chown(mine, FTS["uid"], FTS["uid"])      # the image runs as its own user
        except OSError:                                  # MeshFu is not root: have the container tool hand the folder over
            d("run", "--rm", "--user", "0", "--entrypoint", "chown", "-v", "%s:/opt/fts" % theirs, FTS["image"], "-R", "%d:%d" % (FTS["uid"], FTS["uid"]), "/opt/fts", timeout=120)
        return theirs

    # ---- OpenTAKServer, installed here
    def _ports(self, body, defaults):
        ports = {}
        for k, default in defaults.items():
            try:
                ports[k] = int(((body.get("ports") or {}).get(k)) or default)
                assert 1 <= ports[k] <= 65535
            except (TypeError, ValueError, AssertionError, AttributeError):
                raise InstallerError("A port is a number from 1 to 65535.")
        if len(set(ports.values())) != len(ports):
            raise InstallerError("Each port must be a different number.")
        taken = [str(p) for p in ports.values() if not self._free(p)]
        if taken:
            raise InstallerError("Already in use on this machine: port %s. Choose another." % ", ".join(taken))
        return ports

    def _host(self, body):
        host = str(body.get("host") or "").strip()
        if not host or not all(ch.isalnum() or ch in ".-:" for ch in host) or len(host) > 200:
            raise InstallerError("Enter the address devices will use to reach this machine (its name or IP address on the network).")
        return host

    def install_ots(self, body, again=False):
        if self.is_dark():
            raise InstallerError("MeshFu is dark: nothing is downloaded. Go live to install.")
        if not self.data_host:
            raise InstallerError("MeshFu could not tell where its data folder is on this machine, which this install needs. Set MESHFU_DATA_HOST to that folder's path.")
        with self._lock:
            if self.job and self.job["state"] == "working":
                raise InstallerError("An install is already under way.")
            saved = self.store.pref("installer_ots") if again else None
            if again and not saved:
                raise InstallerError("There is no OpenTAKServer install to bring back.")
            host = self._host(body) if not saved or body.get("host") else saved["host"]
            ports = self._ports({"ports": saved["ports"]} if saved else body, OTS["ports"])
            self.job = {"kind": "opentakserver", "state": "working", "steps": [], "error": "", "server": None, "t": time.time()}
        threading.Thread(target=self._ots, args=(host, ports), daemon=True).start()
        return self.job

    def _compose(self, theirs, *args, timeout=600, check=True):
        """Docker Compose run from a small helper container that sees the install folder at its real path, so that the
        folders it hands to the containers are right whether MeshFu itself is in a container or not."""
        return self.takadmin._d("run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", "%s:%s" % (theirs, theirs), "-w", theirs, OTS["compose_image"],
                                "compose", "-p", OTS["project"], *args, timeout=timeout, check=check)

    def _ots(self, host, ports):
        import io, secrets as rnd, tarfile, urllib.request
        mine, theirs = os.path.join(self.data_dir, "tak", "opentakserver"), os.path.join(self.data_host, "tak", "opentakserver")
        d = self.takadmin._d
        try:
            first = not os.path.isfile(os.path.join(mine, "docker-compose.yml"))
            if first:
                kept = self.packs.kept("opentakserver-project.tar.gz") if self.packs else None
                if kept:                            # from an images data pack: no internet needed
                    self._step("Unpacking the OpenTAKServer container project (from a data pack)")
                    blob = open(kept, "rb").read()
                else:
                    self._step("Downloading the OpenTAKServer container project")
                    req = urllib.request.Request(OTS["repo"], headers={"User-Agent": "MeshFu"})
                    with urllib.request.urlopen(req, timeout=120) as r:
                        blob = r.read(50 * 1024 ** 2)
                os.makedirs(mine, exist_ok=True)
                with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
                    for m in tar.getmembers():
                        m.name = m.name.split("/", 1)[1] if "/" in m.name else ""
                        if m.name and (m.isfile() or m.isdir()):
                            tar.extract(m, mine, filter="data")
            os.makedirs(os.path.join(mine, "local"), exist_ok=True)
            write = lambda name, text, mode=0o644: (open(os.path.join(mine, name), "w").write(text), os.chmod(os.path.join(mine, name), mode))
            write("local/Dockerfile.ots", OTS_DOCKERFILE % {"version": OTS["version"]})
            write("local/proxy_params", OTS_PROXY)
            write("docker-compose.override.yml", OTS_OVERRIDE % dict(ports, version=OTS["version"]))
            env = os.path.join(mine, "ots_config.env")
            if first or "POSTGRES_PASSWORD=" not in open(env).read() or "meshfu" not in open(env).read():
                pw = rnd.token_hex(16)              # the database is reached only from inside the install's own network
                write("ots_config.env", "# written by MeshFu's TAK installer (meshfu)\nSQLALCHEMY_DATABASE_URI=postgresql+psycopg://ots:%s@ots-db/ots\nOTS_FQDN=_\nOTS_RABBITMQ_SERVER_ADDRESS=rabbitmq\n"
                      "OTS_LISTENER_ADDRESS=0.0.0.0\nOTS_MEDIAMTX_API_ADDRESS=http://mediamtx:9997\nPOSTGRES_PASSWORD=%s\nPOSTGRES_USER=ots\nPOSTGRES_DB=ots\nPGUSER=ots\n" % (pw, pw), 0o600)
            self._step("Fetching the tools and preparing the folders")
            have = lambda image: bool(d("image", "inspect", "--format", "{{.Id}}", image, timeout=60, check=False).strip())
            if not have(OTS["compose_image"]):          # an images data pack may already have it
                d("pull", OTS["compose_image"], timeout=600)
            if first:                               # the server's programs run as their own user and write here; the database folder is left to the database
                d("run", "--rm", "-v", "%s:/w" % theirs, "--entrypoint", "sh", OTS["compose_image"], "-c",
                  "mkdir -p /w/ots/logs /w/ots/ca /w/ots/uploads && for f in /w/ots/*; do [ \"$f\" = /w/ots/pgdata ] || chown -R 1000:%d \"$f\"; done; chown 1000:%d /w/ots" % (OTS["uid"], OTS["uid"]), timeout=300)
            self._step("Building and starting OpenTAKServer %s (this is the long step: ten minutes or more the first time)" % OTS["version"])
            built = have("meshfu/opentakserver:%s" % OTS["version"])          # from an images data pack: not built again
            self._compose(theirs, "up", "-d", *([] if built else ["--build"]), timeout=3000)
            self._step("Waiting for it to answer")
            deadline, up = time.time() + 420, False
            while time.time() < deadline and not up:
                time.sleep(5)
                try:
                    with urllib.request.urlopen("http://%s:%d/api/health" % (self.local, ports["local"]), timeout=5) as r:
                        up = r.status == 200
                except OSError:
                    pass
            if not up:
                raise InstallerError("OpenTAKServer was started but did not answer within seven minutes. Its logs are under OpenTAKServer management.")
            self._step("Adding it to OpenTAKServer management")
            api = "http://%s:%d" % (self.local, ports["local"])
            row = self.takadmin.save_server({"id": "meshfu-ots", "kind": "opentakserver", "name": "OpenTAKServer", "containers": OTS["containers"], "main": "meshfu-ots", "host": host,
                                             "stream_port": ports["cot_tls"], "api_port": ports["api_tls"], "enroll_port": ports["enroll"], "api": api})
            once = None
            if first:                               # a new server comes with a password everyone knows: replace it at once
                self._step("Replacing the well-known first password")
                from .takadmin import strong_password
                new = strong_password()
                self.takadmin.ots_sign_in("meshfu-ots", "administrator", "password", api)
                self.takadmin._ots(self.takadmin._server("meshfu-ots"), "POST", "/api/user/password/reset", {"username": "administrator", "new_password": new})
                self.takadmin.ots_sign_in("meshfu-ots", "administrator", new, api)
                once = {"user": "administrator", "password": new}
            self.enable("otsadmin")
            self.store.set_pref("installer_ots", {"host": host, "ports": ports})
            self.job.update(state="done", server=dict(row, ports=ports), once=once)
            self._step("Done")
        except (InstallerError, TakAdminError) as e:
            self.job.update(state="failed", error=str(e))
        except Exception as e:
            self.job.update(state="failed", error=str(e)[:300] or e.__class__.__name__)

    # ---- the official TAK Server, built here from the release file the person downloaded
    def _official_dir(self):
        return os.path.join(self.data_dir, "tak", "official")

    def official_file(self):
        """The release file waiting to be built, if one was handed over: {name, bytes}."""
        d = self._official_dir()
        try:
            for f in sorted(os.listdir(d)):
                if f.endswith(".zip") and OFFICIAL["name"].match(f[:-4]):
                    return {"name": f, "bytes": os.path.getsize(os.path.join(d, f))}
        except OSError:
            pass
        return None

    def official_take(self, name, chunks):
        """Keep a release file handed over through the page. `chunks` yields its bytes."""
        import zipfile
        name = os.path.basename(str(name or ""))
        if not name.endswith(".zip") or not OFFICIAL["name"].match(name[:-4]):
            raise InstallerError("That is not the file MeshFu builds from. It is named like takserver-docker-5.7-RELEASE-14.zip (the Docker release, not the .deb or .rpm).")
        d = self._official_dir()
        os.makedirs(d, exist_ok=True)
        for old in os.listdir(d):
            if old.endswith((".zip", ".part")):
                os.remove(os.path.join(d, old))
        part, size = os.path.join(d, name + ".part"), 0
        try:
            with open(part, "wb") as fh:
                for chunk in chunks:
                    size += len(chunk)
                    if size > OFFICIAL["max_bytes"]:
                        raise InstallerError("That file is larger than a TAK Server release.")
                    fh.write(chunk)
            with zipfile.ZipFile(part) as z:
                names = z.namelist()
                top = name[:-4] + "/"
                if not all(n.startswith(top) for n in names) or top + "docker/Dockerfile.takserver" not in names or top + "tak/CoreConfig.example.xml" not in names:
                    raise InstallerError("That zip is not a TAK Server Docker release: the files MeshFu builds from are not in it.")
        except zipfile.BadZipFile:
            os.remove(part)
            raise InstallerError("That file is not a complete zip. Download it again.")
        except InstallerError:
            if os.path.exists(part):
                os.remove(part)
            raise
        os.replace(part, os.path.join(d, name))
        return {"name": name, "bytes": size}

    def install_official(self, body, again=False):
        if self.is_dark():
            raise InstallerError("MeshFu is dark: nothing is downloaded. Go live to install.")
        if not self.data_host:
            raise InstallerError("MeshFu could not tell where its data folder is on this machine, which this install needs. Set MESHFU_DATA_HOST to that folder's path.")
        with self._lock:
            if self.job and self.job["state"] == "working":
                raise InstallerError("An install is already under way.")
            saved = self.store.pref("installer_official") if again else None
            if again and not saved:
                raise InstallerError("There is no TAK Server install to bring back.")
            if not saved and not self.official_file():
                raise InstallerError("Hand MeshFu the release file first.")
            host = self._host(body) if not saved or body.get("host") else saved["host"]
            ports = self._ports({"ports": saved["ports"]} if saved else body, OFFICIAL["ports"])
            self.job = {"kind": "official", "state": "working", "steps": [], "error": "", "server": None, "t": time.time()}
        threading.Thread(target=self._official, args=(host, ports, saved), daemon=True).start()
        return self.job

    def _official(self, host, ports, saved):
        import secrets as rnd, zipfile
        d, base = self.takadmin._d, self._official_dir()
        env_path = None
        try:
            if saved:
                release = saved["release"]
            else:
                zname = self.official_file()["name"]
                release = zname[:-4]
            version = OFFICIAL["name"].match(release).group(1)
            mine, theirs = os.path.join(base, release), os.path.join(self.data_host, "tak", "official", release)
            first = not os.path.isfile(os.path.join(mine, "tak", "CoreConfig.xml")) and not os.path.isfile(os.path.join(mine, "tak", "certs", "files", "takserver.jks"))
            if not os.path.isdir(os.path.join(mine, "tak")):
                self._step("Unpacking %s" % release)
                with zipfile.ZipFile(os.path.join(base, release + ".zip")) as z:
                    root = os.path.realpath(base)
                    for m in z.infolist():
                        out = os.path.realpath(os.path.join(base, m.filename))
                        if not out.startswith(root + os.sep):
                            raise InstallerError("That zip holds a file that would land outside its own folder. It was not unpacked further.")
                        z.extract(m, base)
                        mode = (m.external_attr >> 16) & 0o777
                        if mode and not m.is_dir():
                            os.chmod(out, mode | 0o600)
            secret_file = os.path.join(base, "install.sealed")
            if first:
                self._step("Writing this install's own settings and passwords")
                db_pw, cert_pw = rnd.token_hex(16), rnd.token_hex(12)
                example = os.path.join(mine, "tak", "CoreConfig.example.xml")
                with open(example) as fh:
                    made = official_config(fh.read(), db_pw, cert_pw)
                with open(example, "w") as fh:
                    fh.write(made)
                os.chmod(example, 0o600)
                with open(secret_file, "w") as fh:
                    fh.write(self.takadmin.vault.seal(cert_pw))
                os.chmod(secret_file, 0o600)
                dbfile = os.path.join(mine, "docker", "Dockerfile.takserver-db")
                text = open(dbfile).read()
                if text.startswith("FROM postgres:15.1\n"):          # that base image's package lists no longer install
                    open(dbfile, "w").write(text.replace("FROM postgres:15.1\n", "FROM postgres:15-bookworm\n", 1))
            cert_pw = self.takadmin.vault.open(open(secret_file).read())
            img, img_db = "meshfu/takserver:%s" % version, "meshfu/takserver-db:%s" % version
            self._step("Building the two images (the database image is slow the first time)")
            d("build", "-q", "-t", img_db, "-f", os.path.join(mine, "docker", "Dockerfile.takserver-db"), mine, timeout=3000)
            d("build", "-q", "-t", img, "-f", os.path.join(mine, "docker", "Dockerfile.takserver"), mine, timeout=3000)
            fd, env_path = __import__("tempfile").mkstemp(dir=self.data_dir, prefix="env-")
            with os.fdopen(fd, "w") as fh:
                fh.write("STATE=NA\nCITY=NA\nORGANIZATIONAL_UNIT=TAK\nCAPASS=%s\nPASS=%s\n" % (cert_pw, cert_pw))
            if not os.path.isfile(os.path.join(mine, "tak", "certs", "files", "takserver.jks")):
                self._step("Making the certificate authority and the server's and administrator's certificates")
                d("run", "--rm", "-v", "%s/tak:/opt/tak" % theirs, "--env-file", env_path, "--entrypoint", "bash", img, "-c",
                  "mkdir -p /opt/tak/logs && cd /opt/tak/certs && ./makeRootCa.sh --ca-name meshfu-tak-root && echo y | ./makeCert.sh ca intermediate && ./makeCert.sh server takserver && ./makeCert.sh client admin", timeout=600)
            self._step("Starting the database, then the server")
            if not d("network", "ls", "--filter", "name=^%s$" % OFFICIAL["network"], "--format", "{{.Name}}", timeout=20).strip():
                d("network", "create", OFFICIAL["network"], timeout=30)
            d("rm", "-f", "meshfu-tak-db", "meshfu-tak", timeout=60, check=False)
            d("run", "-d", "--name", "meshfu-tak-db", "--network", OFFICIAL["network"], "--network-alias", "tak-database", "--restart", "unless-stopped", "-v", "%s/tak:/opt/tak" % theirs, img_db, timeout=120)
            time.sleep(45)                              # the database sets itself up on first start; the server wants it there
            cores = max(2, min(8, os.cpu_count() or 2))  # sized for every core of a large machine, the server runs out of threads while starting
            d("run", "-d", "--name", "meshfu-tak", "--network", OFFICIAL["network"], "--restart", "unless-stopped", "--cpus", str(cores), "--pids-limit", "-1", "--env-file", env_path,
              "-v", "%s/tak:/opt/tak" % theirs, "-p", "%d:8089" % ports["stream"], "-p", "%d:8443" % ports["api"], "-p", "%d:8444" % ports["federation"], "-p", "%d:8446" % ports["enroll"], img, timeout=120)
            self._step("Waiting for the server to come up (a few minutes)")
            deadline, up = time.time() + 600, False
            while time.time() < deadline and not up:
                time.sleep(8)
                if d("inspect", "-f", "{{.State.Status}}", "meshfu-tak", timeout=20, check=False).strip() not in ("running", "created", ""):
                    raise InstallerError("The server stopped while starting. Its log is under TAK Server management.")
                up = "8089" in d("exec", "meshfu-tak", "sh", "-c", "netstat -ltn 2>/dev/null | grep -c ':8089 ' || true", timeout=30, check=False) or \
                    d("exec", "meshfu-tak", "sh", "-c", "netstat -ltn 2>/dev/null | grep -q ':8089 ' && echo up", timeout=30, check=False).strip() == "up"
            if not up:
                raise InstallerError("The server did not open its port within ten minutes. Its log is under TAK Server management.")
            self._step("Adding it to TAK Server management and making the administrator certificate an administrator")
            row = self.takadmin.save_server({"id": "meshfu-tak", "kind": "official", "name": "TAK Server %s" % version, "containers": OFFICIAL["containers"], "main": "meshfu-tak", "host": host,
                                             "stream_port": ports["stream"], "api_port": ports["api"], "enroll_port": ports["enroll"]})
            for _ in range(12):                         # the user tool needs the server's own parts to be up
                try:
                    self.takadmin.cert_admin("meshfu-tak", "admin", True)
                    break
                except TakAdminError:
                    time.sleep(15)
            else:
                raise InstallerError("The server is running, but its administrator certificate could not be given administrator rights yet. Try that under TAK Server management in a few minutes.")
            self.enable("takadmin")
            self.store.set_pref("installer_official", {"host": host, "ports": ports, "release": release})
            self.job.update(state="done", server=dict(row, ports=ports), once={"user": "admin.p12", "password": cert_pw} if first else None)
            self._step("Done")
        except (InstallerError, TakAdminError) as e:
            self.job.update(state="failed", error=str(e))
        except Exception as e:
            self.job.update(state="failed", error=str(e)[:300] or e.__class__.__name__)
        finally:
            if env_path and os.path.exists(env_path):
                os.remove(env_path)

    def official_missing(self):
        if not self.store.pref("installer_official"):
            return False
        try:
            return not self.takadmin._d("ps", "-a", "--filter", "name=^/?meshfu-tak$", "--format", "{{.State}}", timeout=15).strip()
        except TakAdminError:
            return False

    def remove_official(self, data_too=False):
        d = self.takadmin._d
        d("rm", "-f", "meshfu-tak", "meshfu-tak-db", timeout=120, check=False)
        d("network", "rm", OFFICIAL["network"], timeout=30, check=False)
        if data_too and self.data_host:
            d("run", "--rm", "-v", "%s:/t" % os.path.join(self.data_host, "tak"), "--entrypoint", "sh", OTS["compose_image"], "-c", "rm -rf /t/official", timeout=300, check=False)
        self.takadmin.remove_server("meshfu-tak")
        if data_too:
            self.store.set_pref("installer_official", None)
        self.job = None
        return {"ok": True}

    def noted(self):
        """The first password was shown and written down: forget the copy held for showing (MeshFu keeps its own, sealed)."""
        if self.job:
            self.job.pop("once", None)

    def ots_missing(self):
        if not self.store.pref("installer_ots"):
            return False
        try:
            return not self.takadmin._d("ps", "-a", "--filter", "name=^/?meshfu-ots$", "--format", "{{.State}}", timeout=15).strip()
        except TakAdminError:
            return False

    def remove_ots(self, data_too=False):
        theirs = os.path.join(self.data_host, "tak", "opentakserver") if self.data_host else ""
        if theirs:
            self._compose(theirs, "down", *(["-v"] if data_too else []), timeout=600, check=False)
            if data_too:
                self.takadmin._d("run", "--rm", "-v", "%s:/t" % os.path.dirname(theirs), "--entrypoint", "sh", OTS["compose_image"], "-c", "rm -rf /t/opentakserver", timeout=300, check=False)
        self.takadmin.remove_server("meshfu-ots")
        if data_too:
            self.store.set_pref("installer_ots", None)
        self.job = None
        return {"ok": True}

    def remove_fts(self, data_too=False):
        """Takes the installed FreeTAKServer away again: the container, and what it stored only when asked."""
        name = FTS["container"]
        self.takadmin._d("rm", "-f", name, timeout=60, check=False)
        if data_too and self.data_host:
            self.takadmin._d("run", "--rm", "--user", "0", "--entrypoint", "sh", "-v", "%s:/t" % os.path.join(self.data_host, "tak"), FTS["image"], "-c", "rm -rf /t/freetakserver", timeout=120, check=False)
        elif data_too:
            self.takadmin._d("volume", "rm", FTS["volume"], timeout=60, check=False)
        self.takadmin.remove_server("meshfu-fts")
        self.store.set_pref("installer_fts", None)
        self.job = None
        return {"ok": True}
