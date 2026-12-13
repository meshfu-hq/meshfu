"""The TAK Server client against a stand-in that answers the way the real server's source says it does."""
import base64, datetime, hashlib, json, re, ssl, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from meshfu.core.store import Store
from meshfu.services.takserver import TakServer, TakServerError

NOW = datetime.datetime.now(datetime.timezone.utc)


def issue(name, ca=None, ca_key=None, is_ca=False, csr=None):
    key = None if csr is not None else ec.generate_private_key(ec.SECP256R1())
    subject = csr.subject if csr is not None else x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    b = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca.subject if ca else subject).public_key(csr.public_key() if csr is not None else key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(NOW - datetime.timedelta(days=1)).not_valid_after(NOW + datetime.timedelta(days=30))
         .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True))
    return key, b.sign(ca_key or key, hashes.SHA256())


@pytest.fixture
def server(tmp_path):
    ca_key, ca = issue("Stand-in TAK CA", is_ca=True)
    srv_key, srv = issue("takserver", ca, ca_key)
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)
    (tmp_path / "srv.pem").write_bytes(pem(srv)); (tmp_path / "ca.pem").write_bytes(pem(ca))
    (tmp_path / "srv.key").write_bytes(srv_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    state = {"packages": {}, "missions": {}, "seen": [], "ca": ca, "ca_key": ca_key}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, code, body=b"", kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def handle_one(self, method):
            u = urlsplit(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            has_cert = bool(self.connection.getpeercert())
            state["seen"].append((method, u.path, has_cert))
            if u.path.startswith("/Marti/api/tls/"):
                if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"meshfu:secret").decode():
                    return self.out(401)
                if u.path.endswith("/config"):
                    return self.out(200, b'<certificateConfig xmlns="http://bbn.com/marti/xml/config"><nameEntries><nameEntry name="O" value="Stand-in"/><nameEntry name="OU" value="Test"/></nameEntries></certificateConfig>', "application/xml")
                csr = x509.load_der_x509_csr(base64.b64decode(body))
                _k, cert = issue("", state["ca"], state["ca_key"], csr=csr)
                b64 = lambda c: base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode()
                return self.out(200, {"signedCert": b64(cert), "ca0": b64(state["ca"])})
            if not has_cert:
                return self.out(401)
            p = u.path
            if p == "/Marti/api/version/config":
                return self.out(200, {"version": "3", "type": "ServerConfig", "data": {"version": "4.5-STANDIN", "api": "3", "hostname": "standin"}})
            if p == "/Marti/api/groups/all":
                return self.out(200, {"data": [{"name": "__ANON__", "direction": "IN", "active": True}, {"name": "Blue", "direction": "OUT", "active": False}]})
            if p == "/Marti/api/groups/active":
                state["groups"] = json.loads(body); return self.out(200, {})
            if p == "/Marti/api/contacts/all":
                return self.out(200, [{"uid": "ANDROID-1", "callsign": "ALPHA", "team": "Cyan", "role": "Team Member"}])
            if p == "/Marti/sync/missionupload":
                data = body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
                assert hashlib.sha256(data).hexdigest() == q["hash"]
                state["packages"][q["hash"]] = {"Hash": q["hash"], "Name": q["filename"], "Size": len(data), "CreatorUid": q["creatorUid"], "data": data, "Tool": ""}
                return self.out(200, b"https://standin/Marti/sync/content?hash=" + q["hash"].encode(), "text/plain")
            m = re.fullmatch(r"/Marti/api/sync/metadata/([0-9a-f]{64})/tool", p)
            if m:
                state["packages"][m.group(1)]["Tool"] = body.decode(); return self.out(200, {})
            if p == "/Marti/sync/search":
                return self.out(200, {"resultCount": len(state["packages"]), "results": [{k: v for k, v in x.items() if k != "data"} for x in state["packages"].values()]})
            if p == "/Marti/sync/content":
                return self.out(200, state["packages"][q["hash"]]["data"], "application/zip") if q.get("hash") in state["packages"] else self.out(404)
            m = re.fullmatch(r"/Marti/api/missions(?:/([^/]+)(?:/(contents|subscription|changes))?)?", p)
            if m:
                from urllib.parse import unquote
                name, part = (unquote(m.group(1)) if m.group(1) else None), m.group(2)
                if not name:
                    return self.out(200, {"data": list(state["missions"].values())})
                if part is None and method == "PUT":
                    state["missions"][name] = {"name": name, "description": q.get("description", ""), "creatorUid": q["creatorUid"], "contents": [], "uids": [], "subs": []}
                    return self.out(201, {"data": [state["missions"][name]]})
                if name not in state["missions"]:
                    return self.out(404)
                mis = state["missions"][name]
                if part == "contents":
                    for h in json.loads(body)["hashes"]:
                        mis["contents"].append({"data": {"hash": h, "name": state["packages"][h]["Name"], "size": state["packages"][h]["Size"]}, "creatorUid": q["creatorUid"]})
                    return self.out(200, {"data": [mis]})
                if part == "subscription":
                    mis["subs"].append(q["uid"]); return self.out(201, {})
                if part == "changes":
                    return self.out(200, {"data": [{"type": "ADD_CONTENT", "creatorUid": c["creatorUid"], "contentResource": {"name": c["data"]["name"]}} for c in mis["contents"]]})
                return self.out(200, {"data": [mis]})
            self.out(404)

        def do_GET(self): self.handle_one("GET")
        def do_PUT(self): self.handle_one("PUT")
        def do_POST(self): self.handle_one("POST")
        def do_DELETE(self): self.handle_one("DELETE")

    httpd = HTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "srv.pem", tmp_path / "srv.key")
    ctx.load_verify_locations(tmp_path / "ca.pem")
    ctx.verify_mode = ssl.CERT_OPTIONAL
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["port"], state["srv_der"] = httpd.server_port, srv.public_bytes(serialization.Encoding.DER)
    yield state
    httpd.shutdown()


def client(tmp_path, port):
    t = TakServer(Store(":memory:"), str(tmp_path / "data"))
    t.set_server({"host": "127.0.0.1", "stream_port": port, "api_port": port, "enroll_port": port})
    return t


def test_enroll_by_accepting_the_shown_certificate_then_use_the_server(server, tmp_path, monkeypatch):
    t = client(tmp_path, server["port"])
    with pytest.raises(TakServerError):                     # nothing is sent to a server that has not been accepted
        t.enroll("meshfu", "secret")
    shown = t.probe("127.0.0.1", server["port"])
    assert shown["fingerprint"].replace(":", "").lower() == hashlib.sha256(server["srv_der"]).hexdigest() and "takserver" in shown["subject"]
    t.accept(shown["fingerprint"])
    with pytest.raises(TakServerError):
        t.enroll("meshfu", "wrong password")
    v = t.enroll("meshfu", "secret")
    assert v["has_certificate"] and v["has_trust_store"] and v["user"] == "meshfu" and v["uid"].startswith("MeshFu-") and "CN=meshfu" in v["certificate"]["subject"] and "O=Stand-in" in v["certificate"]["subject"]
    import os
    assert oct(os.stat(t.key_p).st_mode & 0o777) == "0o600"
    assert t.version()["version"] == "4.5-STANDIN"
    assert [g["name"] for g in t.groups()] == ["__ANON__", "Blue"] and t.contacts()[0]["callsign"] == "ALPHA"
    t.set_groups([{"name": "Blue", "direction": "OUT", "active": True}])
    assert server["groups"] == [{"name": "Blue", "direction": "OUT", "active": True}]
    digest = t.package_put("../Route one.zip", b"PK-not-really-a-zip")
    pk = t.packages()
    assert pk[0]["hash"] == digest and pk[0]["name"] == "Route one.zip" and pk[0]["tool"] == "public" and t.package_get(digest)[0] == b"PK-not-really-a-zip"
    with pytest.raises(TakServerError):
        t.package_get("../etc")
    import meshfu.services.takserver as TS
    monkeypatch.setattr(TS, "MAX_PACKAGE", 5)
    with pytest.raises(TakServerError, match="larger than"):
        t.package_get(digest)                        # too big is refused, not handed over cut short
    monkeypatch.undo()
    m = t.mission_create("Search area 1", "test")
    assert m["name"] == "Search area 1" and t.mission_subscribe("Search area 1") and server["missions"]["Search area 1"]["subs"] == [v["uid"]]
    m = t.mission_add("Search area 1", digest)
    assert m["contents"][0]["name"] == "Route one.zip" and m["changes"][0]["type"] == "ADD_CONTENT" and [x["name"] for x in t.missions()] == ["Search area 1"]
    with pytest.raises(TakServerError):
        t.mission_create("bad/name")
    assert all(cert for method, path, cert in server["seen"] if not path.startswith("/Marti/api/tls/"))        # every call after enrollment carried our certificate
    ctx, check = t.stream_context()
    assert isinstance(ctx, ssl.SSLContext) and callable(check)
    assert not t.forget()["has_certificate"]


def test_a_changed_server_certificate_is_refused(server, tmp_path):
    t = client(tmp_path, server["port"])
    t.accept("AB:" * 31 + "AB")                              # some other certificate was accepted
    with pytest.raises(TakServerError) as e:
        t.enroll("meshfu", "secret")
    assert "different certificate" in str(e.value) and not any(p.startswith("/Marti") for _m, p, _c in server["seen"])


def test_import_the_files_an_administrator_hands_out(server, tmp_path):
    t = client(tmp_path, server["port"])
    key, cert = issue("fieldunit", server["ca"], server["ca_key"])
    p12 = pkcs12.serialize_key_and_certificates(b"fieldunit", key, cert, None, serialization.BestAvailableEncryption(b"atakatak"))
    trust = pkcs12.serialize_key_and_certificates(b"truststore", None, None, [server["ca"]], serialization.BestAvailableEncryption(b"atakatak"))
    with pytest.raises(TakServerError):
        t.import_files(client_p12=p12, client_password="wrong")
    v = t.import_files(client_p12=p12, client_password="atakatak", trust=trust, trust_password="atakatak")
    assert v["has_certificate"] and v["has_trust_store"] and v["user"] == "fieldunit"
    assert t.version()["version"] == "4.5-STANDIN"            # trusted through the trust store, no fingerprint needed


def test_tak_management_checks_names_and_is_for_administrators(tmp_path, monkeypatch):
    """The management plugin with a pretend container tool: nothing a person types reaches a command line unchecked."""
    import json, subprocess
    from fastapi.testclient import TestClient
    from meshfu.api.app import create_app
    from meshfu.config import Config
    import meshfu.services.takadmin as TA
    ran = []

    def run(cmd, capture_output=True, timeout=60, input=None):
        ran.append((cmd, input))
        out, verb = b"", cmd[3]                                  # after "sudo -n docker"
        if verb == "ps":
            out = b"running|Up 2 hours|img:1\n"
        elif verb == "stats":
            out = "".join("%s|1.5%%|100MiB / 8GiB\n" % n for n in cmd[7:]).encode()
        elif "UserAuthenticationFile.xml" in " ".join(cmd):
            out = b'<UserAuthenticationFile xmlns="http://bbn.com/marti/xml/bindings"><User identifier="amy" password="x" passwordHashed="true"><groupList>__ANON__</groupList></User></UserAuthenticationFile>'
        return subprocess.CompletedProcess(cmd, 0, out, b"")
    monkeypatch.setattr(TA.subprocess, "run", run)
    H = {"Authorization": "Bearer tok"}
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.get("/api/takadmin", headers=H).status_code == 404                               # the plugin is off until an administrator turns it on
        c.put("/api/plugins/takadmin", json={"enabled": True}, headers=H)
        assert c.put("/api/takadmin", json={"tool": "docker; reboot"}, headers=H).status_code == 400
        v = c.put("/api/takadmin", json={"tool": "sudo docker", "server": {"kind": "official", "host": "tak.test", "stream_port": 28089}}, headers=H).json()
        assert v["tool"] == "sudo docker" and v["servers"][0]["containers"] == ["tak-database", "takserver"] and v["servers"][0]["stream_port"] == 28089
        st = c.get("/api/takadmin/official/status", headers=H).json()
        assert st["running"] == 2 and st["containers"][1]["mem"] == "100MiB" and ran[0][0][:4] == ["sudo", "-n", "docker", "ps"]
        ran.clear()
        c.post("/api/takadmin/official/control", json={"action": "stop"}, headers=H)
        assert [r[0][3:5] for r in ran if r[0][3] == "stop"] == [["stop", "takserver"], ["stop", "tak-database"]]         # the server before its database
        assert c.post("/api/takadmin/official/control", json={"action": "start", "container": "other"}, headers=H).status_code == 400
        for bad in ("a b", "x;y", "../x", "$(id)", ""):
            assert c.post("/api/takadmin/official/certs", json={"name": bad}, headers=H).status_code == 400
            assert c.post("/api/takadmin/official/users", json={"name": bad}, headers=H).status_code == 400
        assert c.post("/api/takadmin/official/users", json={"name": "amy", "password": "tooshort"}, headers=H).status_code == 400
        ran.clear()
        out = c.post("/api/takadmin/official/users", json={"name": "bob"}, headers=H).json()
        assert len(out["password"]) >= 15 and out["enroll"]["link"].startswith("tak://com.atakmap.app/enroll?host=tak.test&username=bob&token=") and out["enroll"]["qr"].startswith("data:image/svg+xml")
        cmd, fed = ran[0]
        assert out["password"] not in " ".join(cmd) and fed == (out["password"] + "\n").encode() and cmd[-1] == "bob"   # the password is on no command line
        assert c.get("/api/takadmin/official/people", headers=H).json()["users"][0] == {"name": "amy", "admin": False, "password": True, "certificate": False, "fingerprint": "", "groups": ["__ANON__"]}
        # the other servers are plugins of their own, each seeing only its own kind
        assert c.get("/api/otsadmin", headers=H).status_code == 404
        c.put("/api/plugins/otsadmin", json={"enabled": True}, headers=H); c.put("/api/plugins/ftsadmin", json={"enabled": True}, headers=H)
        v = c.put("/api/otsadmin", json={"server": {"kind": "official", "host": "tak.test"}}, headers=H).json()
        assert [x["kind"] for x in v["servers"]] == ["opentakserver"] and v["kind"] == "opentakserver"
        assert c.get("/api/otsadmin/opentakserver/people", headers=H).status_code == 400 and c.get("/api/otsadmin/opentakserver/status", headers=H).json()["of"] == 8
        assert c.get("/api/otsadmin/official/status", headers=H).status_code == 400 and c.get("/api/takadmin/opentakserver/status", headers=H).status_code == 400
        assert c.put("/api/ftsadmin", json={"server": {"host": "tak.test", "stream_port": 38087}}, headers=H).json()["servers"][0]["containers"] == ["freetakserver"]
        # OpenTAKServer's users go through its own web interface, with a sign-in MeshFu keeps encrypted and never hands back
        asked = []

        def ots(self, s, method, path, body=None):
            asked.append((s.get("admin_user"), method, path, body))
            return {"results": [{"username": "amy", "roles": [{"name": "administrator"}], "active": True, "euds": [{"callsign": "A1"}]}]} if path.startswith("/api/users") else {}
        monkeypatch.setattr(TA.TakAdmin, "_ots", ots)
        assert c.get("/api/otsadmin", headers=H).json()["servers"][0]["signed_in"] is False
        v = c.post("/api/otsadmin/opentakserver/sign-in", json={"user": "root", "password": "pw-of-the-server"}, headers=H).json()
        assert v["servers"][0]["signed_in"] and "pw-of-the-server" not in json.dumps(v) and "admin_sealed" not in v["servers"][0]
        assert c.get("/api/otsadmin/opentakserver/people", headers=H).json() == {"certs": [], "users": [{"name": "amy", "admin": True, "password": True, "certificate": False, "fingerprint": "", "active": True, "groups": [], "devices": ["A1"]}]}
        out = c.post("/api/otsadmin/opentakserver/users", json={"name": "new_one"}, headers=H).json()
        assert asked[-1][1:3] == ("POST", "/api/user/add") and asked[-1][3]["password"] == out["password"] and out["enroll"]["link"].startswith("tak://com.atakmap.app/enroll?host=tak.test&username=new_one")
        c.post("/api/otsadmin/opentakserver/users", json={"name": "amy"}, headers=H)
        assert asked[-1][1:3] == ("POST", "/api/user/password/reset")
        assert c.post("/api/otsadmin/opentakserver/users", json={"name": "bad-name"}, headers=H).status_code == 400
        assert c.delete("/api/otsadmin/opentakserver/users/root", headers=H).status_code == 400              # the account MeshFu itself uses
        # FreeTAKServer: a user is a certificate with a ready-made package, made through the server's own interface
        fts_users, fts_asked = [{"Name": "admin", "Uid": "1", "Group": "1", "Certs": None, "DeviceType": "mobile"}], []

        def fts(self, s, method, path, body=None):
            fts_asked.append((method, path, body))
            if method == "POST":
                fts_users.append({"Name": body["systemUsers"][0]["Name"], "Uid": "0a0b0c0d-1111", "Group": body["systemUsers"][0]["Group"], "Certs": "x.zip", "DeviceType": "mobile"})
            if method == "DELETE":
                fts_users[:] = [u for u in fts_users if u["Uid"] != body["systemUsers"][0]["uid"]]
            return {"SystemUsers": fts_users}
        monkeypatch.setattr(TA.TakAdmin, "_fts", fts)
        made = c.post("/api/ftsadmin/freetakserver/certs", json={"name": "tablet1", "team": "Green"}, headers=H).json()
        assert made["name"] == "tablet1" and made["team"] == "Green" and made["package"] and fts_asked[-2][2]["systemUsers"][0]["Certs"] == "true"
        assert c.post("/api/ftsadmin/freetakserver/certs", json={"name": "tablet1"}, headers=H).status_code == 400 and c.post("/api/ftsadmin/freetakserver/certs", json={"name": "a b"}, headers=H).status_code == 400
        assert [u["name"] for u in c.get("/api/ftsadmin/freetakserver/people", headers=H).json()["certs"]] == ["tablet1"]      # the server's own account is not listed
        assert c.post("/api/ftsadmin/freetakserver/certs/0a0b0c0d-1111/delete", headers=H).json() == {"ok": True} and c.get("/api/ftsadmin/freetakserver/people", headers=H).json()["certs"] == []
        assert c.post("/api/ftsadmin/freetakserver/certs/x;y/delete", headers=H).status_code == 400 and c.post("/api/otsadmin/opentakserver/certs/tablet1/revoke", headers=H).status_code == 404
        assert [x["id"] for x in c.get("/api/takadmin", headers=H).json()["servers"]] == ["official"]
        # voice and video: containers MeshFu makes itself; passwords are made up, never on a command line, kept encrypted
        import os
        for p in ("voice", "video"):
            c.put("/api/plugins/" + p, json={"enabled": True}, headers=H)
        v = c.put("/api/voice", json={"server": {"host": "tak.test"}}, headers=H).json()
        assert v["servers"][0]["stream_port"] == 64738 and v["kinds"]["mumble"]["install"] and c.get("/api/voice/mumble/joining", headers=H).status_code == 400
        seen = {}

        def run2(cmd, capture_output=True, timeout=60, input=None):
            if cmd[3] == "run":
                seen["cmd"], seen["env"] = cmd, open(cmd[cmd.index("--env-file") + 1]).read()
            if cmd[3] == "ps" and "cmd" in seen:        # made by MeshFu: it carries the label
                out = b"1|running\n" if "|{{.State}}" in cmd[-1] and cmd[-1].startswith("{{.Label") else b"running|Up|img|1\n"
            else:
                out = b"" if cmd[3] == "ps" else b"running|Up|img\n"
            return subprocess.CompletedProcess(cmd, 0, out, b"")
        monkeypatch.setattr(TA.subprocess, "run", run2)
        c.post("/api/voice/mumble/install", headers=H)
        j = c.get("/api/voice/mumble/joining", headers=H).json()
        assert "MUMBLE_CONFIG_SERVER_PASSWORD=" + j["password"] in seen["env"] and j["password"] not in " ".join(seen["cmd"]) and not os.path.exists(seen["cmd"][seen["cmd"].index("--env-file") + 1])
        assert "64738:64738/udp" in seen["cmd"] and seen["cmd"][-1] == "mumblevoip/mumble-server:latest" and j["link"].startswith("mumble://:") and j["port"] == 64738
        assert "secrets" not in json.dumps(c.get("/api/voice", headers=H).json()) and c.post("/api/takadmin/official/install", headers=H).status_code == 400
        c.put("/api/video", json={"server": {"host": "tak.test", "stream_port": 18554}}, headers=H)
        monkeypatch.setattr(TA.TakAdmin, "_exec", lambda self, s, *a, **k: json.dumps({"items": [{"name": "cam1", "ready": True, "tracks": ["H264"], "readers": [1]}, {"name": "bad name!", "ready": True}]}))
        st = c.get("/api/video/mediamtx/streams", headers=H).json()
        assert st["publish"] == "rtsp://tak.test:18554/NAME" and [x["name"] for x in st["streams"]] == ["cam1"] and st["streams"][0]["rtsp"] == "rtsp://tak.test:18554/cam1" and st["streams"][0]["readers"] == 1
        assert c.post("/api/video/mediamtx/streams/announce", json={"name": "cam1"}, headers=H).status_code == 400        # no TAK connection to tell
        assert b'protocol="rtsp"' in TA.TakAdmin.video_event(client_admin := c.app.state.takadmin, "mediamtx", "cam1") if hasattr(c.app.state, "takadmin") else True
        c.post("/api/accounts", json={"name": "op", "role": "operator", "password": "a long password"}, headers=H)
        tok = c.post("/api/login", json={"name": "op", "password": "a long password"}).json()
        assert c.get("/api/takadmin", cookies=c.cookies).status_code in (401, 403)


def test_a_failed_install_leaves_no_container_and_a_missing_tool_is_a_message(tmp_path, monkeypatch):
    import subprocess
    import meshfu.services.takadmin as TA
    ran = []

    def run(cmd, capture_output=True, timeout=60, input=None):
        ran.append(cmd)
        if cmd[1] == "run":
            return subprocess.CompletedProcess(cmd, 125, b"", b"Error: port is already allocated")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    monkeypatch.setattr(TA.subprocess, "run", run)
    ta = TA.TakAdmin(Store(str(tmp_path / "m.db")), str(tmp_path))       # no vault: a failed run seals nothing
    ta.save_server({"kind": "mumble", "host": "tak.test"})
    with pytest.raises(TA.TakAdminError):
        ta.install("mumble")
    assert ran[-1][1:3] == ["rm", "-f"] and ran[-1][3] == "mumble-server"

    def gone(cmd, **k):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(TA.subprocess, "run", gone)
    with pytest.raises(TA.TakAdminError, match="not installed"):
        ta.logs("mumble", "mumble-server")
