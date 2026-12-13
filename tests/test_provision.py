import base64, os, time

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
KEY = base64.b64encode(bytes(range(32))).decode()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.rid = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
        for _ in range(100):
            if (c.app.state.host.get(c.rid).status or {}).get("state") == "connected":
                break
            time.sleep(0.1)
        lib = c.app.state.provision.library
        lib.add("Team", KEY)
        lib.add("Ops", base64.b64encode(bytes(16)).decode())
        exports = os.path.join(c.app.state.store_dir, "plugin-data", "plan", "exports")      # the Plan and print plugin's exports
        os.makedirs(exports, exist_ok=True)
        open(os.path.join(exports, "valley.mbtiles"), "wb").write(b"map data")
        yield c


def kit(c, **more):
    v = c.get("/api/provision", headers=H).json()
    ids = {r["name"]: r["id"] for r in v["library"]}
    body = dict({"name": "Field team", "channels": [ids["Team"], ids["Ops"]], "mesh_role": "TRACKER", "region": "US", "preset": "LONG_FAST", "maps": ["valley.mbtiles"], "note": "Charge it first"}, **more)
    v = c.post("/api/provision/kits", json=body, headers=H).json()
    return next(k for k in v["kits"] if k["name"] == body["name"])


def test_kit_and_sheet(client):
    from meshtastic.protobuf import apponly_pb2
    k = kit(client)
    assert k["mesh_role"] == "TRACKER" and len(k["channels"]) == 2 and k["maps"] == ["valley.mbtiles"]
    assert client.post("/api/provision/sheet", json={"kit": k["id"], "who": "", "base": "https://mesh.example:8200"}, headers=H).status_code == 400
    assert client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Ann", "base": "javascript:alert(1)"}, headers=H).status_code == 400
    s = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Ann 2", "base": "https://mesh.example:8200"}, headers=H).json()
    assert s["who"] == "Ann 2" and s["mesh"]["role"] == "Tracker" and s["mesh"]["channels"] == ["Team", "Ops"] and s["mesh"]["qr"].lstrip().startswith("<") and s["tak"] is None
    assert len(s["mesh"]["meshcore"]) == 1 and s["page"]["url"] == "https://mesh.example:8200/"                  # only the 16-byte key suits MeshCore
    assert KEY not in str(s) and "note" in s and s["note"] == "Charge it first"                                  # keys are in the QR pictures only
    link = s["maps"][0]["url"]
    assert link.startswith("https://mesh.example:8200/provision/get/")
    path = link.split("mesh.example:8200")[1]
    assert client.get(path).content == b"map data"                                                              # no sign-in: the link is the secret
    assert client.get(path.rsplit("/", 1)[0] + "/5").status_code == 404 and client.get("/provision/get/wrong/0").status_code == 404
    client.app.state.provision.links[path.split("/")[3]]["until"] = time.time() - 1
    assert client.get(path).status_code == 404                                                                  # and it ends
    assert any("sheet made" in a["what"] and "holds channel keys" in a["detail"] for a in client.get("/api/audit", headers=H).json())
    assert client.get("/api/provision").status_code == 401


def test_all_channels_in_one_code():
    from meshtastic.protobuf import apponly_pb2
    from meshfu.services.provision import channel_set_url
    url = channel_set_url([("Team", bytes(range(32))), ("A very long channel name", bytes(16))], "EU_868", "MEDIUM_FAST")
    raw = url.split("#")[1]
    cs = apponly_pb2.ChannelSet()
    cs.ParseFromString(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    assert [c.name for c in cs.settings] == ["Team", "A very long"] and cs.settings[0].psk == bytes(range(32))
    assert cs.lora_config.use_preset and cs.lora_config.region != 0 and "?add=true" not in url                 # a new device: this sets all of them


def test_written_straight_into_a_radio(client):
    k = kit(client)
    out = client.post("/api/provision/write", json={"kit": k["id"], "radio": client.rid, "who": "Relay 7"}, headers=H).json()
    assert "name" in out["done"] and "2 channels" in out["done"] and out["channels"] == ["Team", "Ops"]
    assert set(out["skipped"]) == {"role", "region", "modem preset"}                                            # the pretend radio has none of these; a real one does
    chans = {c["index"]: c for c in client.get("/api/radios/%s/channels" % client.rid, headers=H).json()}
    assert chans[0]["name"] == "Team" and chans[1]["name"] == "Ops"
    assert next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == client.rid)["status"]["me"]["name"] == "Relay 7"
    assert client.post("/api/provision/write", json={"kit": "nope", "radio": client.rid, "who": "x"}, headers=H).status_code == 400


def test_tak_on_the_sheet(client):
    ta = client.app.state.takadmin
    ta.save_server({"id": "tak1", "kind": "official", "name": "Team server", "host": "tak.example.org", "containers": ["a", "b"], "main": "b"})
    made = []
    ta.user_set = lambda sid, name, password=None, admin=False, group=None: made.append(name) or {"name": name, "password": "generated-secret"}
    k = kit(client, tak={"server": "tak1", "team": "Blue", "role": "Medic"})
    s = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Ann-2", "base": "https://mesh.example:8200"}, headers=H).json()
    assert made == ["Ann_2"] and s["tak"]["team"] == "Blue" and s["tak"]["role"] == "Medic" and s["tak"]["host"] == "tak.example.org"
    assert s["tak"]["enroll"]["qr"].startswith("data:image/svg+xml") and "generated-secret" not in str(s) and "link" not in s["tak"]["enroll"]   # the password rides in the code only
    s2 = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Bob", "base": "https://mesh.example:8200", "tak": False}, headers=H).json()
    assert s2["tak"] is None and made == ["Ann_2"]


def test_tak_packages_are_deleted_when_their_link_ends(tmp_path):
    import types
    from meshfu.services import provision as P
    old = tmp_path / "provision-0123456789ab.zip"
    old.write_bytes(b"creds")
    os.utime(old, (time.time() - P.LINK_S - 60,) * 2)
    fresh = tmp_path / "provision-aaaaaaaaaaaa.zip"
    fresh.write_bytes(b"creds")
    mapfile = tmp_path / "valley.mbtiles"
    mapfile.write_bytes(b"map")
    p = P.Provision(None, None, types.SimpleNamespace(data_dir=str(tmp_path)), None, None)
    assert not old.exists() and fresh.exists()                                     # left over from before a restart: gone
    p.links["t"] = {"files": [("a-tak.zip", str(fresh), "application/zip"), ("valley.mbtiles", str(mapfile), "application/octet-stream")], "until": time.time() - 1}
    assert p.fetch("t", 0) is None
    assert not fresh.exists() and mapfile.exists() and p.links == {}               # the package goes, a map file never


def test_meshcore_channel_link_quotes_the_name(client, monkeypatch):
    from meshfu.services import provision as P
    monkeypatch.setattr(P, "qr_svg", lambda text: text)
    lib = client.app.state.provision.library
    lib.add("Fire & EMS", base64.b64encode(bytes(16)).decode())
    ids = {r["name"]: r["id"] for r in client.get("/api/provision", headers=H).json()["library"]}
    k = kit(client, name="Fire", channels=[ids["Fire & EMS"]], maps=[])
    s = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Ann", "base": "https://mesh.example:8200"}, headers=H).json()
    assert s["mesh"]["meshcore"][0]["qr"] == "meshcore://channel/add?name=Fire%20%26%20EMS&secret=" + "00" * 16


def test_this_server_as_the_tak_server_of_a_kit(client):
    """SifuTAK itself can be a kit's TAK server: the sheet then carries a code that fetches the person's own connection
    package. It is offered only while TAK devices lets devices in with certificates."""
    import io, socket, zipfile
    assert not [s for s in client.get("/api/provision", headers=H).json()["servers"] if s["id"] == "sifutak"]       # not offered: TAK devices is disabled
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    client.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
    client.put("/api/tak", json={"files": {"on": False}, "serve": {"on": True, "port": port, "tls": True}}, headers=H)
    offered = client.get("/api/provision", headers=H).json()["servers"]
    assert offered[0] == {"id": "sifutak", "name": "This server (SifuTAK)", "kind": "sifutak"}
    k = kit(client, tak={"server": "sifutak", "team": "Green", "role": "Team Lead"})
    sheet = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Ann 2", "base": "https://192.0.2.10:8200"}, headers=H).json()
    t = sheet["tak"]
    assert t["server"] == "SifuTAK" and t["team"] == "Green" and t["user"] == "Ann_2" and t["enroll"] is None and "<svg" in t["package"]["qr"] and t["package"]["name"] == "Ann_2-tak.zip"
    got = client.get(t["package"]["url"].replace("https://192.0.2.10:8200", ""))                                  # the link on the sheet, no sign-in
    z = zipfile.ZipFile(io.BytesIO(got.content))
    assert got.status_code == 200 and "cert/Ann_2.p12" in z.namelist() and ":%d:ssl" % port in z.read("cert/config.pref").decode()      # this server's own address when it listens on one
    assert [c["name"] for c in client.get("/api/tak/enroll", headers=H).json()["issued"]] == ["Ann_2"]             # and it is among the certificates that can be revoked
    # without TLS there is no certificate to hand out: said in words, nothing made
    client.put("/api/tak", json={"serve": {"tls": False}}, headers=H)
    r = client.post("/api/provision/sheet", json={"kit": k["id"], "who": "Bob", "base": "https://192.0.2.10:8200"}, headers=H)
    assert r.status_code == 400 and "TAK devices" in r.json()["detail"]
    client.put("/api/tak", json={"serve": {"on": False}}, headers=H)
