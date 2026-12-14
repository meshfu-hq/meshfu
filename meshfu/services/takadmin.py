"""The TAK management plugin: running the TAK servers on this machine from MeshFu.

For a server that runs here in containers, an administrator can, without a terminal:
  service      see what is running and what it uses, start, stop and restart it (the database first, the server after)
  onboarding   make a user with a password (for certificate enrollment, with a QR code for the device), make a client
               certificate and hand out its data package, give or take administrator rights, revoke, delete
  maintenance  read the logs, see the version, who is connected, the size of the database and of the logs, and take
               a backup of the certificates and settings

Two kinds of server are known. "official" is the TAK Server from the TAK Product Center, run from its Docker
package: everything above, through its own tools (makeCert.sh, revokeCert.sh, UserManager.jar) inside its container.
"opentakserver" (OpenTAKServer) and "freetakserver" (FreeTAKServer): service controls and logs; their users and
certificates are managed in their own pages for now. Each kind is its own plugin with its own routes.

MeshFu never builds a command line from what a person typed: names are checked against a strict pattern and passed
as separate arguments, and the container tool is one of a fixed list.
"""
import base64, io, json, os, re, ssl, subprocess, tempfile, time, urllib.request, xml.etree.ElementTree as ET, zipfile

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
TOOLS = {"docker": ["docker"], "sudo docker": ["sudo", "-n", "docker"], "podman": ["podman"]}
KINDS = {
    "official": {"name": "TAK Server (TAK Product Center)", "containers": ["tak-database", "takserver"], "main": "takserver", "manage": True, "users": True, "certs": True},
    "opentakserver": {"name": "OpenTAKServer", "containers": ["ots-db", "rabbitmq", "opentakserver", "ots_cot_parser", "ots_eud_handler", "ots_eud_handler_ssl", "mediamtx", "nginx-proxy"],
                      "main": "opentakserver", "manage": False, "users": True, "login": True, "api": "http://127.0.0.1:8081"},
    "freetakserver": {"name": "FreeTAKServer", "containers": ["freetakserver"], "main": "freetakserver", "manage": False, "certs": True, "simple": True, "api": "http://127.0.0.1:19023"},
}
# voice and video beside the TAK servers: MeshFu can also make these two containers itself ("install"), from their makers'
# images as published. The containers carry the programs' own names, not MeshFu's (a server saved before 2026-12-12
# keeps the names it was saved with, meshfu-mumble and meshfu-mediamtx, and its stored data). What tells MeshFu that a
# container is one it made is a label on the container, so that it never starts, stops, removes or replaces another
# program's container that happens to have the same name.
MADE = "com.meshfu.made"
KINDS["mumble"] = {"name": "Mumble voice server", "containers": ["mumble-server"], "main": "mumble-server", "manage": False, "ports": {"stream_port": 64738},
                   "install": {"image": "mumblevoip/mumble-server:latest", "publish": [("stream_port", 64738, "tcp"), ("stream_port", 64738, "udp")], "volume": "/data",
                               "secrets": {"join": "MUMBLE_CONFIG_SERVER_PASSWORD", "superuser": "MUMBLE_SUPERUSER_PASSWORD"}, "env": {"MUMBLE_CONFIG_WELCOMETEXT": "Voice for the team. Served beside MeshFu."}}}
KINDS["mediamtx"] = {"name": "Video relay (MediaMTX)", "containers": ["mediamtx"], "main": "mediamtx", "manage": False, "ports": {"stream_port": 8554, "api_port": 8888, "enroll_port": 8889},
                     "install": {"image": "bluenviron/mediamtx:latest-ffmpeg", "publish": [("stream_port", 8554, "tcp"), ("api_port", 8888, "tcp"), ("enroll_port", 8889, "tcp")],
                                 "secrets": {}, "env": {"MTX_API": "yes", "MTX_APIADDRESS": ":9997"}}}
NOT_CLIENTS = ("ca", "root-ca", "takserver", "truststore", "fed-truststore")
HOME = "/opt/tak"


class TakAdminError(Exception):
    pass


def _is_ours(name, label):
    """A container MeshFu made carries its label; one made before 2026-12-12 has a name that begins with meshfu-."""
    return label == "1" or name.startswith("meshfu-")


def _name(value, what="name"):
    value = str(value or "").strip()
    if not NAME.match(value):
        raise TakAdminError("A %s can contain only letters, digits, dots, dashes and underscores (at most 40), and starts with a letter or digit." % what)
    return value


def strong_password():
    """A password that meets the TAK Server rules: 15 or more characters with upper and lower case, a digit and a special character."""
    import secrets, string
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(18)) + secrets.choice("!@#%^*") + "aZ" + secrets.choice(string.digits)


class TakAdmin:
    def __init__(self, store, data_dir, vault=None):
        self.store, self.data_dir, self.vault = store, data_dir, vault

    # ---- what is managed
    def conf(self):
        c = dict({"tool": "docker", "servers": []}, **(self.store.pref("takadmin") or {}))
        return c

    def of_kind(self, sid, kind):
        if self._server(sid)["kind"] != kind:
            raise TakAdminError("That server is not in the list.")

    def view(self, kind=None):
        c = self.conf()
        shown = [dict({k: v for k, v in s.items() if k not in ("admin_sealed", "secrets")}, signed_in=bool(s.get("admin_sealed"))) for s in c["servers"] if kind in (None, s["kind"])]
        return {"tool": c["tool"], "tools": list(TOOLS), "kind": kind, "servers": shown, "kinds": {k: {"name": v["name"], "containers": v["containers"], "manage": v["manage"], "users": bool(v.get("users")), "certs": bool(v.get("certs")), "login": bool(v.get("login")), "simple": bool(v.get("simple")), "install": bool(v.get("install")), "ports": v.get("ports") or {}} for k, v in KINDS.items()}}

    def set_tool(self, tool):
        if tool not in TOOLS:
            raise TakAdminError("Choose the container tool from the list.")
        c = self.conf()
        c["tool"] = tool
        self.store.set_pref("takadmin", c)

    def save_server(self, body):
        kind = body.get("kind")
        if kind not in KINDS:
            raise TakAdminError("Choose a server type.")
        containers = [_name(n, "container name") for n in (body.get("containers") or KINDS[kind]["containers"])][:12]
        main = _name(body.get("main") or (KINDS[kind]["main"] if KINDS[kind]["main"] in containers else containers[-1]), "container name")
        if main not in containers:
            raise TakAdminError("The main container must be one of the server's containers.")
        row = {"id": _name(body.get("id") or kind, "id"), "name": " ".join(str(body.get("name") or KINDS[kind]["name"]).split())[:60], "kind": kind, "containers": containers, "main": main,
               "host": str(body.get("host") or "").strip()[:200]}
        std = KINDS[kind].get("ports") or {}
        for k, default in (("stream_port", std.get("stream_port", 8089)), ("api_port", std.get("api_port", 8443)), ("enroll_port", std.get("enroll_port", 8446)), ("ctl_port", std.get("ctl_port", 0))):
            if k == "ctl_port" and not default:
                continue
            try:
                row[k] = int(body.get(k) or default)
                assert 1 <= row[k] <= 65535
            except (TypeError, ValueError, AssertionError):
                raise TakAdminError("A port is a number from 1 to 65535.")
        c = self.conf()
        old = next((s for s in c["servers"] if s["id"] == row["id"]), {})
        for k in ("admin_user", "admin_sealed", "api", "secrets"):            # a change of address keeps the sign-in
            if old.get(k):
                row[k] = old[k]
        if body.get("api"):                                                   # where MeshFu itself reaches the server's own interface
            api = str(body["api"]).rstrip("/")
            if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+$", api):
                raise TakAdminError("The server's own address looks like http://127.0.0.1:19023.")
            row["api"] = api
        c["servers"] = [s for s in c["servers"] if s["id"] != row["id"]] + [row]
        self.store.set_pref("takadmin", c)
        return row

    def remove_server(self, sid):
        c = self.conf()
        c["servers"] = [s for s in c["servers"] if s["id"] != sid]
        self.store.set_pref("takadmin", c)

    def _server(self, sid, manage=False):
        s = next((s for s in self.conf()["servers"] if s["id"] == sid), None)
        if not s:
            raise TakAdminError("That server is not in the list.")
        if manage and not KINDS[s["kind"]]["manage"]:
            raise TakAdminError("Users and certificates of %s are managed in its own page; MeshFu starts, stops and watches it." % KINDS[s["kind"]]["name"])
        return s

    # ---- the container tool
    def _d(self, *args, timeout=60, binary=False, check=True, feed=None):
        cmd = TOOLS[self.conf()["tool"]] + list(args)
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, input=feed)
        except FileNotFoundError:
            raise TakAdminError("The container tool (%s) is not installed on this machine." % cmd[0])
        except subprocess.TimeoutExpired:
            raise TakAdminError("The container tool did not answer in %d seconds." % timeout)
        if check and p.returncode != 0:
            err = (p.stderr or p.stdout).decode("utf-8", "replace").strip().splitlines()
            why = err[-1][:200] if err else "error %d" % p.returncode
            if "permission denied" in why.lower() or "a password is required" in why.lower():
                why = "MeshFu is not allowed to use the container tool. Choose another tool above, or give the account MeshFu runs as the right to use it."
            raise TakAdminError(why)
        return p.stdout if binary else p.stdout.decode("utf-8", "replace")

    def _exec(self, s, *args, env=None, **kw):
        extra = []
        for k, v in (env or {}).items():
            extra += ["-e", "%s=%s" % (k, v)]
        return self._d("exec", *extra, s["main"], *args, **kw)

    # ---- service
    def status(self, sid):
        s = self._server(sid)
        rows = []
        makes = bool(KINDS[s["kind"]].get("install"))
        for n in s["containers"]:
            out = self._d("ps", "-a", "--filter", "name=^/?%s$" % n, "--format", '{{.State}}|{{.Status}}|{{.Image}}|{{.Label "%s"}}' % MADE, timeout=20).strip().splitlines()
            state, status, image, label = (out[0].split("|") + ["", "", "", ""])[:4] if out else ("missing", "Container not found", "", "")
            row = {"name": n, "state": state, "status": status, "image": image, "cpu": "", "mem": ""}
            if makes and out and not _is_ours(n, label):
                row["other"] = True                         # a container of that name that MeshFu did not make: shown, never touched
            rows.append(row)
        up = [r["name"] for r in rows if r["state"] == "running"]
        if up:
            for line in self._d("stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", *up, timeout=30, check=False).splitlines():
                f = line.split("|")
                for r in rows:
                    if len(f) == 3 and r["name"] == f[0]:
                        r["cpu"], r["mem"] = f[1], f[2].split("/")[0].strip()
        return {"id": sid, "containers": rows, "running": len(up), "of": len(rows), "t": time.time()}

    def _made(self, name):
        """None: there is no such container. True: MeshFu made it. False: it is another program's."""
        out = self._d("ps", "-a", "--filter", "name=^/?%s$" % name, "--format", '{{.Label "%s"}}|{{.State}}' % MADE, timeout=20).strip().splitlines()
        return _is_ours(name, out[0].split("|", 1)[0]) if out else None

    def _leave_alone(self, s, names):
        """Raises when one of these containers exists and MeshFu did not make it. Only for the kinds MeshFu makes itself:
        a TAK server's containers are its owner's, named by them, and managed as they are."""
        if KINDS[s["kind"]].get("install"):
            for n in names:
                if self._made(n) is False:
                    raise TakAdminError("A container named %s is on this machine, and MeshFu did not make it. MeshFu leaves it alone: remove or rename it yourself to use this name." % n)

    def control(self, sid, action, only=None):
        """start (in order), stop (in reverse order) or restart: all of a server's containers, or one."""
        s = self._server(sid)
        if action not in ("start", "stop", "restart"):
            raise TakAdminError("Start, stop or restart.")
        names = [_name(only, "container name")] if only else list(s["containers"])
        if only and only not in s["containers"]:
            raise TakAdminError("That container is not part of this server.")
        self._leave_alone(s, names)
        problems = []
        for step in (["stop", "start"] if action == "restart" else [action]):
            for n in (reversed(names) if step == "stop" else names):
                try:
                    self._d(step, n, timeout=120)
                except TakAdminError as e:
                    problems.append("%s: %s" % (n, e))
                if step == "start" and n != names[-1] and not only:
                    time.sleep(3)                               # a database wants a moment before what depends on it
        if problems:
            raise TakAdminError("; ".join(problems)[:400])
        return self.status(sid)

    def logs(self, sid, container, lines=200):
        s = self._server(sid)
        container, lines = _name(container, "container name"), max(10, min(2000, int(lines or 200)))
        if container not in s["containers"]:
            raise TakAdminError("That container is not part of this server.")
        if s["kind"] == "official" and container == s["main"]:
            text = self._exec(s, "sh", "-c", 'cd %s/logs && tail -n "$1" takserver-messaging.log takserver-api.log 2>/dev/null || tail -n "$1" takserver.log' % HOME, "_", str(lines), timeout=30, check=False)
        else:
            cmd = TOOLS[self.conf()["tool"]] + ["logs", "--tail", str(lines), container]
            try:                                         # not _d: a container writes its log to both outputs, and both are wanted
                p = subprocess.run(cmd, capture_output=True, timeout=30)
            except FileNotFoundError:
                raise TakAdminError("The container tool (%s) is not installed on this machine." % cmd[0])
            except subprocess.TimeoutExpired:
                raise TakAdminError("The container tool did not answer in 30 seconds.")
            text = (p.stdout + p.stderr).decode("utf-8", "replace")
        return {"container": container, "text": text[-200000:]}

    # ---- users and certificates (the official server's own tools, inside its container)
    def _meta(self, s):
        """State, city, unit and the store password the server's certificate scripts use."""
        out = self._exec(s, "bash", "-c", "cd %s/certs && STATE=x CITY=x ORGANIZATIONAL_UNIT=x && . ./cert-metadata.sh >/dev/null 2>&1; printf '%%s' \"$PASS\"" % HOME, timeout=20)
        return out

    def users(self, sid):
        s = self._server(sid, manage=True)
        try:
            root = ET.fromstring(self._exec(s, "cat", HOME + "/UserAuthenticationFile.xml", timeout=20))
        except ET.ParseError:
            raise TakAdminError("The server's user file could not be read.")
        out = []
        for u in root:
            if u.tag.rsplit("}", 1)[-1] != "User":
                continue
            groups = [g.text for g in u if g.tag.rsplit("}", 1)[-1] in ("groupList", "groupListIN", "groupListOUT") and g.text]
            out.append({"name": u.get("identifier"), "admin": u.get("role") == "ROLE_ADMIN", "password": bool(u.get("password")), "certificate": bool(u.get("fingerprint")),
                        "fingerprint": u.get("fingerprint") or "", "groups": sorted(set(groups))})
        return out

    def certs(self, sid):
        s = self._server(sid, manage=True)
        script = ('cd %s/certs/files 2>/dev/null || exit 0; for f in *.pem; do n="${f%%.pem}"; case "$n" in *-trusted|*-revoke) continue;; esac; [ -f "$n.p12" ] || [ -f "$n.jks" ] || continue; '
                  'printf "%%s|" "$n"; openssl x509 -in "$f" -noout -enddate -fingerprint -sha256 2>/dev/null | tr "\\n" "|"; echo; done; echo ---; cat crl_index.txt 2>/dev/null' % HOME)
        listing, _, revoked = self._exec(s, "sh", "-c", script, timeout=30).partition("---")
        gone = {m.group(1) for m in re.finditer(r"^R\t.*?/CN=([^/\n]+)", revoked, re.M)}
        out = []
        for line in listing.splitlines():
            f = line.split("|")
            if len(f) < 3 or f[0].startswith(NOT_CLIENTS) or "ca" in f[0].split("-")[-1:] and f[0].endswith("-ca"):
                continue
            out.append({"name": f[0], "expires": f[1].replace("notAfter=", ""), "fingerprint": f[2].split("=")[-1], "revoked": f[0] in gone})
        return out

    def cert_make(self, sid, name):
        s = self._server(sid, manage=True)
        name = _name(name, "certificate name")
        if any(c["name"] == name for c in self.certs(sid)):
            raise TakAdminError("A certificate named %s already exists." % name)
        subject = self._exec(s, "sh", "-c", "openssl x509 -in %s/certs/files/takserver.pem -noout -subject -nameopt multiline 2>/dev/null" % HOME, timeout=20, check=False)
        part = lambda key: (re.search(r"%s\s*=\s*(.+)" % key, subject) or [None, "NA"])[1].strip()
        env = {"STATE": part("stateOrProvinceName"), "CITY": part("localityName"), "ORGANIZATIONAL_UNIT": part("organizationalUnitName")}
        self._exec(s, "bash", "-c", 'cd %s/certs && ./makeCert.sh client "$1"' % HOME, "_", name, env=env, timeout=120)
        return next((c for c in self.certs(sid) if c["name"] == name), {"name": name})

    def cert_admin(self, sid, name, on=True):
        s = self._server(sid, manage=True)
        name = _name(name, "certificate name")
        if on:
            self._exec(s, "sh", "-c", 'cd %s && java -jar utils/UserManager.jar certmod -A "certs/files/$1.pem"' % HOME, "_", name, timeout=120)
        else:
            self._exec(s, "sh", "-c", 'cd %s && java -jar utils/UserManager.jar certmod "certs/files/$1.pem"' % HOME, "_", name, timeout=120)
        return True

    def cert_revoke(self, sid, name):
        """Puts the certificate on the server's revocation list. The server refuses it once its settings name that list (CoreConfig, <crl>)."""
        s = self._server(sid, manage=True)
        name = _name(name, "certificate name")
        script = 'cd %s/certs && ./revokeCert.sh "$1" ca-do-not-share ca' % HOME        # the script works inside certs/files: the signing key and certificate there
        self._exec(s, "bash", "-c", script, "_", name, env={"STATE": "x", "CITY": "x", "ORGANIZATIONAL_UNIT": "x"}, timeout=120)
        self._exec(s, "sh", "-c", 'cd %s && java -jar utils/UserManager.jar certmod -D "certs/files/$1.pem"' % HOME, "_", name, timeout=120, check=False)
        return True

    def user_set(self, sid, name, password=None, admin=False, group=None):
        """Makes a user, or changes one. Returns the password when MeshFu made it up (shown once, never kept)."""
        s = self._server(sid, manage=True)
        name = _name(name, "user name")
        made = None
        if password is None:
            password = made = strong_password()
        if password and (len(password) < 15 or not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password) or not re.search(r"\d", password) or not re.search(r"[^A-Za-z0-9]", password)):
            raise TakAdminError("A TAK Server password has at least 15 characters, with upper and lower case letters, a digit and a special character.")
        args = ["-A"] if admin else []
        if group:
            args += ["-g", _name(group, "group name")]
        # the password goes in on standard input, so that it is on no command line here or in the container
        script = 'cd %s && IFS= read -r TAKPW; if [ -n "$TAKPW" ]; then java -jar utils/UserManager.jar usermod -p "$TAKPW" "$@"; else java -jar utils/UserManager.jar usermod "$@"; fi' % HOME
        out = self._d("exec", "-i", s["main"], "sh", "-c", script, "_", *args, name, feed=((password or "") + "\n").encode(), timeout=120)
        if "rror" in out and "identifier" not in out.lower() and "Role" not in out:
            raise TakAdminError(out.strip().splitlines()[-1][:200])
        return {"name": name, "password": made}

    def user_delete(self, sid, name):
        s = self._server(sid, manage=True)
        self._exec(s, "sh", "-c", 'cd %s && java -jar utils/UserManager.jar usermod -D "$1"' % HOME, "_", _name(name, "user name"), timeout=120)
        return True

    # ---- OpenTAKServer: its users, through its own web interface, signed in as an administrator of it
    def ots_sign_in(self, sid, user, password, api=None):
        """Keeps the administrator's sign-in for this server (the password encrypted, never handed back) after trying it."""
        s = self._server(sid)
        if not KINDS[s["kind"]].get("login"):
            raise TakAdminError("This kind of server has no sign-in to keep.")
        api = str(api or s.get("api") or KINDS[s["kind"]]["api"]).rstrip("/")
        if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+$", api):
            raise TakAdminError("The server's own address looks like http://127.0.0.1:8081.")
        self._ots(dict(s, api=api, admin_user=str(user or "").strip(), admin_sealed=self.vault.seal(str(password or ""))), "GET", "/api/me")
        c = self.conf()
        for row in c["servers"]:
            if row["id"] == sid:
                row.update(api=api, admin_user=str(user).strip(), admin_sealed=self.vault.seal(str(password)))
        self.store.set_pref("takadmin", c)
        return True

    def _ots(self, s, method, path, body=None):
        import http.cookiejar, urllib.error
        if not s.get("admin_sealed"):
            raise TakAdminError("Sign in as an administrator of this server first (once; MeshFu keeps it encrypted).")
        base = s.get("api") or KINDS[s["kind"]]["api"]
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

        def ask(m, p, b, extra=None):
            req = urllib.request.Request(base + p, data=None if b is None else json.dumps(b).encode(), method=m, headers=dict({"Content-Type": "application/json", "Accept": "application/json"}, **(extra or {})))
            try:
                with op.open(req, timeout=20) as r:
                    return json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                try:
                    why = json.loads(e.read() or b"{}")
                    why = why.get("error") or (why.get("response") or {}).get("errors") or ""
                except ValueError:
                    why = ""
                raise TakAdminError(("The server refused the sign-in." if e.code in (400, 401) and p == "/api/login" else "The server answered: %s" % (str(why)[:200] or e.code)))
            except OSError as e:
                raise TakAdminError("The server's own address (%s) could not be reached: %s" % (base, str(e)[:100]))
        signed = ask("POST", "/api/login", {"username": s["admin_user"], "password": self.vault.open(s["admin_sealed"])})
        token = ((signed or {}).get("response") or {}).get("csrf_token") or ""
        return ask(method, path, body, {"X-CSRFToken": token})

    def ots_users(self, sid):
        s = self._server(sid)
        out = []
        for u in (self._ots(s, "GET", "/api/users?per_page=200") or {}).get("results") or []:
            out.append({"name": u.get("username"), "admin": any(r.get("name") == "administrator" for r in u.get("roles") or []), "password": True, "certificate": False, "fingerprint": "",
                        "active": bool(u.get("active")), "groups": [], "devices": [e.get("callsign") or e.get("uid") for e in u.get("euds") or []]})
        return out

    def ots_user_set(self, sid, name, password=None, admin=False):
        s = self._server(sid)
        name = str(name or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.]{1,40}", name):
            raise TakAdminError("An OpenTAKServer user name can contain only letters, digits, underscores and dots.")
        made = None
        if not password:
            password = made = strong_password()
        if any(u["name"] == name for u in self.ots_users(sid)):
            self._ots(s, "POST", "/api/user/password/reset", {"username": name, "new_password": password})
        else:
            self._ots(s, "POST", "/api/user/add", {"username": name, "password": password, "confirm_password": password, "roles": ["administrator" if admin else "user"]})
        return {"name": name, "password": made}

    def ots_user_delete(self, sid, name):
        s = self._server(sid)
        if name == s.get("admin_user"):
            raise TakAdminError("That is the account MeshFu itself signs in with.")
        self._ots(s, "POST", "/api/user/delete", {"username": str(name)})
        return True

    # ---- voice and video: containers MeshFu makes itself
    def install(self, sid):
        """Makes the server's container from its image, on the ports saved for it. Passwords are made up here, handed to the
        container in a file that is deleted again, and kept encrypted for the joining details."""
        import secrets as rnd
        s = self._server(sid)
        spec = KINDS[s["kind"]].get("install")
        if not spec:
            raise TakAdminError("MeshFu does not install this kind of server.")
        name = s["main"]
        self._leave_alone(s, [name])
        if self._made(name):
            raise TakAdminError("The container %s already exists. Start it, or remove it first." % name)
        made = {key: rnd.token_urlsafe(12) for key in spec["secrets"]}
        args = ["run", "-d", "--name", name, "--label", MADE + "=1", "--restart", "unless-stopped"]
        for field, inside, proto in spec["publish"]:
            host_port = int(s.get(field) or 0)
            if not host_port:
                continue
            args += ["-p", ("127.0.0.1:%d:%d" % (host_port, inside)) if proto == "local" else "%d:%d/%s" % (host_port, inside, proto)]
        if spec.get("volume"):                              # its stored data, named after the container: an older install keeps the volume it has
            args += ["-v", "%s-data:%s" % (name, spec["volume"])]
        fd, path = tempfile.mkstemp(dir=self.data_dir, prefix="env-")
        try:
            with os.fdopen(fd, "w") as fh:
                for k, v in (spec.get("env") or {}).items():
                    fh.write("%s=%s\n" % (k, v))
                for key, var in spec["secrets"].items():
                    fh.write("%s=%s\n" % (var, made[key]))
            try:
                self._d(*args, "--env-file", path, spec["image"], timeout=600)
            except TakAdminError:
                self._d("rm", "-f", name, timeout=60, check=False)      # a container made but not started (port taken) would block the next Install, with passwords nobody kept
                raise
        finally:
            os.remove(path)
        c = self.conf()
        for row in c["servers"]:
            if row["id"] == sid:
                row["secrets"] = {k: self.vault.seal(v) for k, v in made.items()}
        self.store.set_pref("takadmin", c)
        return self.status(sid)

    def uninstall(self, sid):
        """Removes the container (not its stored data). Only for the kinds MeshFu installs."""
        s = self._server(sid)
        if not KINDS[s["kind"]].get("install"):
            raise TakAdminError("MeshFu does not remove this kind of server.")
        self._leave_alone(s, [s["main"]])
        self._d("rm", "-f", s["main"], timeout=60)
        return self.status(sid)

    def joining(self, sid):
        """What a person needs to join the voice server: address, port, password, and the same as a link and a QR code."""
        s = self._server(sid)
        if s["kind"] != "mumble":
            raise TakAdminError("Joining details are for the voice server.")
        if not s.get("host") or not (s.get("secrets") or {}).get("join"):
            raise TakAdminError("Install the voice server from here first, and give the address devices use.")
        from urllib.parse import quote
        pw = self.vault.open(s["secrets"]["join"])
        link = "mumble://:%s@%s:%d/?version=1.2.0" % (quote(pw), s["host"], s["stream_port"])
        import qrcode
        from qrcode.image.svg import SvgPathImage
        buf = io.BytesIO()
        qrcode.make(link, image_factory=SvgPathImage, box_size=8).save(buf)
        return {"host": s["host"], "port": s["stream_port"], "password": pw, "link": link, "qr": "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode(),
                "superuser": self.vault.open(s["secrets"]["superuser"]) if s["secrets"].get("superuser") else ""}

    def streams(self, sid):
        """The video streams the relay holds now, with the addresses that play them."""
        s = self._server(sid)
        if s["kind"] != "mediamtx":
            raise TakAdminError("Streams are for the video relay.")
        try:                                # the relay answers questions about itself only from inside its own container
            items = (json.loads(self._exec(s, "wget", "-qO-", "http://127.0.0.1:9997/v3/paths/list", timeout=15)) or {}).get("items") or []
        except ValueError:
            raise TakAdminError("The video relay's answer was not readable.")
        host = s.get("host") or "127.0.0.1"
        return {"publish": "rtsp://%s:%d/NAME" % (host, s["stream_port"]),
                "streams": [{"name": i.get("name"), "ready": bool(i.get("ready")), "tracks": i.get("tracks") or [], "readers": len(i.get("readers") or []),
                             "rtsp": "rtsp://%s:%d/%s" % (host, s["stream_port"], i.get("name")), "hls": "http://%s:%d/%s/" % (host, s["api_port"], i.get("name")),
                             "webrtc": "http://%s:%d/%s/" % (host, s["enroll_port"], i.get("name"))} for i in items if re.fullmatch(r"[A-Za-z0-9_./-]{1,80}", str(i.get("name") or ""))]}

    def video_event(self, sid, name, lat=0.0, lon=0.0):
        """A CoT event that tells TAK devices about one stream, so that it appears in their video lists."""
        from xml.sax.saxutils import quoteattr
        from .tak import event
        s = self._server(sid)
        if s["kind"] != "mediamtx" or not re.fullmatch(r"[A-Za-z0-9_./-]{1,80}", str(name or "")) or not s.get("host"):
            raise TakAdminError("That stream is not known, or the relay has no address set.")
        now, uid = time.time(), "meshfu-video-%s" % re.sub(r"[^A-Za-z0-9]", "-", name)
        detail = ('<__video><ConnectionEntry networkTimeout="12000" uid=%s path=%s protocol="rtsp" bufferTime="-1" address=%s port="%d" roverPort="-1" rtspReliable="1" ignoreEmbeddedKLV="false" alias=%s/></__video>'
                  '<contact callsign=%s/>' % (quoteattr(uid), quoteattr("/" + name), quoteattr(s["host"]), s["stream_port"], quoteattr(name), quoteattr(name)))
        return event(uid, "b-i-v", lat, lon, now, now + 3600, detail, how="m-g")

    # ---- FreeTAKServer: a user is a certificate with a ready-made data package, made by the server's own interface
    def _fts(self, s, method, path, body=None):
        import urllib.error
        base = s.get("api") or KINDS[s["kind"]]["api"]
        token = self.vault.open(s["admin_sealed"]) if s.get("admin_sealed") and self.vault else "token"       # the server's stock key until another is kept
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            raise TakAdminError("FreeTAKServer answered %d%s" % (e.code, ": its interface key is not the one MeshFu has." if e.code in (401, 403) else "."))
        except OSError as e:
            raise TakAdminError("FreeTAKServer's own interface (%s) could not be reached: %s" % (base, str(e)[:100]))
        try:
            return json.loads(raw or b"null")
        except ValueError:
            return raw.decode("utf-8", "replace")

    def fts_users(self, sid):
        s = self._server(sid)
        rows = (self._fts(s, "GET", "/ManageSystemUser/getAll") or {}).get("SystemUsers") or []
        return [{"name": u.get("Name") or "", "uid": str(u.get("Uid") or ""), "team": u.get("Group") or "", "package": bool(u.get("Certs")), "device": u.get("DeviceType") or "", "expires": "", "revoked": False}
                for u in rows if str(u.get("Uid")) != "1"]                     # 1 is the server's own account

    def fts_user_add(self, sid, name, team="Cyan", device="mobile"):
        s = self._server(sid)
        name = _name(name, "user name")
        if device not in ("mobile", "wintak") or not re.fullmatch(r"[A-Za-z ]{1,20}", str(team or "")):
            raise TakAdminError("Choose a team color and whether the device is a phone or WinTAK.")
        if any(u["name"] == name for u in self.fts_users(sid)):
            raise TakAdminError("A user named %s already exists." % name)
        self._fts(s, "POST", "/ManageSystemUser/postSystemUser", {"systemUsers": [{"Name": name, "Group": team, "Token": "", "Password": "", "Certs": "true", "DeviceType": device}]})
        return next((u for u in self.fts_users(sid) if u["name"] == name), {"name": name})

    def fts_user_delete(self, sid, uid):
        s = self._server(sid)
        if not re.fullmatch(r"[0-9a-fA-F-]{8,40}", str(uid or "")):
            raise TakAdminError("That user is not known.")
        try:
            self._fts(s, "DELETE", "/ManageSystemUser/deleteSystemUser", {"systemUsers": [{"uid": uid}]})
        except TakAdminError:
            if any(u["uid"] == uid for u in self.fts_users(sid)):         # this server version reports an error after it has removed the user and revoked the certificate
                raise
        return True

    def fts_package(self, sid, uid):
        """The data package FreeTAKServer made for a user, with this server's real port put in (it writes its own inside port)."""
        s = self._server(sid)
        rows = (self._fts(s, "GET", "/ManageSystemUser/getAll") or {}).get("SystemUsers") or []
        row = next((u for u in rows if str(u.get("Uid")) == str(uid) and u.get("Certs")), None)
        if not row or not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}\.zip", str(row["Certs"])):
            raise TakAdminError("That user has no data package.")
        data = self._d("exec", s["main"], "cat", "/opt/fts/certs/clientPackages/" + row["Certs"], binary=True, timeout=30)
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                body = src.read(item.filename)
                if item.filename.endswith(".pref"):
                    body = re.sub(rb"(connectString0\" class=\"class java.lang.String\">)[^<:]*:\d+:ssl", lambda m: m.group(1) + ("%s:%d:ssl" % (s.get("host") or "127.0.0.1", s["stream_port"])).encode(), body)
                    body = body.replace(b'enabled0" class="class java.lang.Boolean">false', b'enabled0" class="class java.lang.Boolean">true')
                dst.writestr(item.filename, body)
        return row["Name"], out.getvalue()

    # ---- onboarding a device
    def package(self, sid, name):
        """The data package a TAK device imports: its certificate, the authority to trust and where the server is."""
        s = self._server(sid, manage=True)
        name = _name(name, "certificate name")
        if not s.get("host"):
            raise TakAdminError("Give the server's address (as devices reach it) in its settings first.")
        files = HOME + "/certs/files/"
        client = self._exec(s, "cat", files + name + ".p12", binary=True, timeout=20)
        trust = self._exec(s, "sh", "-c", "cat %struststore-intermediate-ca.p12 2>/dev/null || cat %struststore-root.p12" % (files, files), binary=True, timeout=20)
        pw = self._meta(s)
        esc = lambda v: str(v).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
        pref = ('<?xml version="1.0" standalone="yes"?><preferences><preference version="1" name="cot_streams"><entry key="count" class="class java.lang.Integer">1</entry>'
                '<entry key="description0" class="class java.lang.String">%s</entry><entry key="enabled0" class="class java.lang.Boolean">true</entry>'
                '<entry key="connectString0" class="class java.lang.String">%s:%d:ssl</entry></preference><preference version="1" name="com.atakmap.app_preferences">'
                '<entry key="caLocation" class="class java.lang.String">cert/truststore.p12</entry><entry key="caPassword" class="class java.lang.String">%s</entry>'
                '<entry key="certificateLocation" class="class java.lang.String">cert/%s.p12</entry><entry key="clientPassword" class="class java.lang.String">%s</entry>'
                '</preference></preferences>' % (esc(s["name"]), esc(s["host"]), s["stream_port"], esc(pw), name, esc(pw)))
        manifest = ('<MissionPackageManifest version="2"><Configuration><Parameter name="uid" value="meshfu-tak-%s-%s"/><Parameter name="name" value="%s: %s"/>'
                    '<Parameter name="onReceiveDelete" value="true"/></Configuration><Contents><Content ignore="false" zipEntry="cert/config.pref"/>'
                    '<Content ignore="false" zipEntry="cert/truststore.p12"/><Content ignore="false" zipEntry="cert/%s.p12"/></Contents></MissionPackageManifest>' % (s["id"], name, esc(s["name"]), name, name))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("MANIFEST/manifest.xml", manifest)
            z.writestr("cert/config.pref", pref)
            z.writestr("cert/truststore.p12", trust)
            z.writestr("cert/%s.p12" % name, client)
        return buf.getvalue()

    def enroll_code(self, sid, user, password):
        """What a device needs to enroll with a user name and password: the link ATAK opens, and the same as a QR code."""
        s = self._server(sid)
        if not s.get("host"):
            raise TakAdminError("Give the server's address (as devices reach it) in its settings first.")
        from urllib.parse import quote
        link = "tak://com.atakmap.app/enroll?host=%s&username=%s&token=%s" % (quote(s["host"]), quote(_name(user, "user name")), quote(str(password or "")))
        import qrcode
        from qrcode.image.svg import SvgPathImage
        buf = io.BytesIO()
        qrcode.make(link, image_factory=SvgPathImage, box_size=8).save(buf)
        return {"link": link, "qr": "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode(), "host": s["host"], "enroll_port": s["enroll_port"], "stream_port": s["stream_port"]}

    # ---- maintenance
    def _admin_get(self, s, path):
        """A question to the server's web interface as its "admin" certificate (read from the container for the length of the call)."""
        files, host = HOME + "/certs/files/", s.get("host") or "127.0.0.1"
        with tempfile.TemporaryDirectory(dir=self.data_dir) as tmp:
            os.chmod(tmp, 0o700)
            for n in ("admin.pem", "admin.key"):
                fd = os.open(os.path.join(tmp, n), os.O_WRONLY | os.O_CREAT, 0o600)
                os.write(fd, self._exec(s, "cat", files + n, binary=True, timeout=20))
                os.close(fd)
            ctx = ssl.create_default_context()
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE      # this machine's own server, reached with its own admin certificate
            ctx.load_cert_chain(os.path.join(tmp, "admin.pem"), os.path.join(tmp, "admin.key"), password=self._meta(s))
            with urllib.request.urlopen(urllib.request.Request("https://%s:%d%s" % (host, s["api_port"], path)), timeout=20, context=ctx) as r:
                return json.loads(r.read() or b"null")

    def health(self, sid):
        s = self._server(sid)
        out = {"id": sid, "kind": s["kind"], "notes": []}
        if s["kind"] == "opentakserver" and s.get("admin_sealed"):
            st = self._ots(s, "GET", "/api/status") or {}
            out.update(version=str(st.get("ots_version") or ""), disk_free_kb=int(((st.get("disk_usage") or {}).get("free") or 0) / 1024) or None, uptime=st.get("ots_uptime"))
            devices = (self._ots(s, "GET", "/api/eud?per_page=200") or {}).get("results") or []
            out["clients"] = [{"callsign": e.get("callsign") or "", "user": e.get("username") or "", "uid": e.get("uid") or "", "team": e.get("team") or "", "app": e.get("platform") or "", "last": None,
                               "state": e.get("last_status") or ""} for e in devices if (e.get("last_status") or "") == "Connected"]
            return out
        if s["kind"] != "official":
            return out
        out["version"] = self._exec(s, "sh", "-c", "cat %s/version.txt 2>/dev/null | head -1" % HOME, timeout=20, check=False).strip()
        sizes = self._exec(s, "sh", "-c", "du -sk %s/logs %s/certs 2>/dev/null; df -k %s | tail -1" % (HOME, HOME, HOME), timeout=30, check=False).splitlines()
        try:
            out["logs_kb"], out["certs_kb"] = int(sizes[0].split()[0]), int(sizes[1].split()[0])
            out["disk_free_kb"] = int(sizes[2].split()[3])
        except (IndexError, ValueError):
            pass
        db = next((n for n in s["containers"] if "database" in n or n.endswith("-db")), None)
        if db:
            try:
                out["database_bytes"] = int(self._d("exec", db, "su", "postgres", "-c", "psql -d cot -tAc \"select pg_database_size('cot')\"", timeout=30).strip() or 0)
            except (TakAdminError, ValueError):
                out["notes"].append("The size of the database could not be read.")
        try:
            subs = self._admin_get(s, "/Marti/api/subscriptions/all")
            out["clients"] = [{"callsign": c.get("callsign") or "", "user": c.get("username") or "", "uid": c.get("clientUid") or "", "team": c.get("team") or "", "app": c.get("takClient") or "",
                               "last": c.get("lastReportMilliseconds")} for c in (subs or {}).get("data") or []]
        except Exception as e:
            out["notes"].append("Who is connected could not be read: %s" % (str(e)[:120] or e.__class__.__name__))
        return out

    def backup(self, sid):
        """Certificates, keys, settings and users of the server in one file under this server's backups. It holds secrets: it is never shown, only downloaded by an administrator."""
        s = self._server(sid, manage=True)
        data = self._exec(s, "tar", "czf", "-", "-C", HOME, "certs", "CoreConfig.xml", "UserAuthenticationFile.xml", binary=True, timeout=180)
        folder = os.path.join(self.data_dir, "backups")
        os.makedirs(folder, exist_ok=True)
        name = "tak-%s-%s.tgz" % (sid, time.strftime("%Y-%m-%d-%H%M%S"))
        fd = os.open(os.path.join(folder, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, data)
        os.close(fd)
        return {"file": name, "bytes": len(data)}
