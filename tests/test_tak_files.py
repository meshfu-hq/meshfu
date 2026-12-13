"""Files between TAK devices through this server (services/tak_api.py, tak_http.py, tak_files.py): the devices' own web
door beside the stream, with the same certificates; the shelf that keeps what they send; and the page's part. The
devices here are stand-ins that make the requests a TAK app makes."""
import hashlib, http.client, io, json, os, socket, ssl, time, zipfile
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import tak_files as F
from meshfu.services.tak_api import file_part

H = {"Authorization": "Bearer tok"}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def multipart(name, data, field="assetfile", edge="xxEDGExx"):
    body = (("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: application/zip\r\n\r\n" % (edge, field, name)).encode() + data + ("\r\n--%s--\r\n" % edge).encode())
    return body, "multipart/form-data; boundary=" + edge


def test_the_shelf(tmp_path):
    f = F.Files(str(tmp_path / "shelf"), most_total=250, keep_days=30)
    def up(name, data):
        (tmp_path / name).write_bytes(data)
        return str(tmp_path / name)
    a = f.take(up("a.zip", b"A" * 100), "../../etc/a.zip", creator_uid="ANDROID-a", creator="Alpha", device="Pixel", keywords=["missionpackage"])
    assert a["name"] == "a.zip" and a["size"] == 100 and a["hash"] == hashlib.sha256(b"A" * 100).hexdigest() and a["tool"] == "private" and a["mime"] == "application/x-zip-compressed"
    assert f.has(a["hash"]) and f.has(a["hash"].upper()) and not f.has("../" + a["hash"]) and not f.has("") and open(f.get(a["hash"])[0], "rb").read() == b"A" * 100
    assert sorted(os.listdir(tmp_path / "shelf")) == sorted([a["hash"], "index.json"])        # kept under its hash, never under a name a device gave
    with pytest.raises(F.FileError, match="not the one that was announced"):
        f.take(up("b.zip", b"B" * 10), "b.zip", said_hash="0" * 64)
    with pytest.raises(F.FileError, match="empty"):
        f.take(up("e.zip", b""), "e.zip")
    assert f.set_tool(a["hash"], "public")["tool"] == "public" and [r["name"] for r in f.list(public_only=True)] == ["a.zip"]
    assert f.take(up("a2.zip", b"A" * 100), "again.zip")["tool"] == "public" and len(f.list()) == 1       # the same bytes: one file, its newest name
    b = f.take(up("b.jpg", b"B" * 100), "photo.jpg", now=time.time() + 1)
    c = f.take(up("c.bin", b"C" * 100), "c.bin", now=time.time() + 2)                         # over the size of the shelf: the oldest goes
    assert [r["name"] for r in f.list()] == ["c.bin", "photo.jpg"] and not os.path.exists(f._path(a["hash"])) and f.usage()["bytes"] == 200
    assert f.list(now=time.time() + 31 * 86400) == [] and os.listdir(tmp_path / "shelf") == ["index.json"]   # and everything goes when it is old
    with pytest.raises(F.FileError):
        f.remove(b["hash"])
    assert F.clean_name("..\\..\\x<y>.zip") == "xy.zip" and F.clean_name("") == "file" and F.clean_name("a/b/c.kml") == "c.kml"


def test_the_file_inside_an_upload(tmp_path):
    data = os.urandom(300000) + b"\r\n--xxEDGExx-not-the-end" + os.urandom(1000)
    body, kind = multipart("pkg.zip", data)
    p = tmp_path / "body"
    p.write_bytes(b"--xxEDGExx\r\nContent-Disposition: form-data; name=\"other\"\r\n\r\nwords\r\n" + body)
    out, name = file_part(str(p), kind)
    assert name == "pkg.zip" and open(out, "rb").read() == data
    assert file_part(str(p), "multipart/form-data") is None and file_part(str(p), "multipart/form-data; boundary=nothere") is None
    (tmp_path / "cut").write_bytes(body[:200])
    assert file_part(str(tmp_path / "cut"), kind) is None


@pytest.fixture
def server(tmp_path):
    port, files = free_port(), free_port()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        v = c.put("/api/tak", json={"files": {"plain_port": files, "port": free_port()}, "serve": {"on": True, "port": port}}, headers=H).json()
        assert "Listening" in v["note"]["serve"] and v["note"]["files"] == "Files on port %d" % files and v["files"]["port_now"] == files
        c.port, c.files = port, files
        yield c
        c.put("/api/tak", json={"serve": {"on": False, "tls": False}}, headers=H)


def ask(conn, method, path, body=None, headers=None):
    conn.request(method, path, body=body, headers=headers or {})
    r = conn.getresponse()
    return r.status, r.read(), dict((k.lower(), v) for k, v in r.getheaders())


def test_one_device_hands_another_a_file(server):
    """What a TAK app does to send a data package to a contact through its server, step by step."""
    data = os.urandom(200000)
    digest = hashlib.sha256(data).hexdigest()
    dev = http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)
    # what an app asks by itself each time it connects, each in the form the app checks for
    st, body, _ = ask(dev, "GET", "/Marti/api/version")
    assert st == 200 and b"TAK Server" in body
    st, body, _ = ask(dev, "GET", "/Marti/api/version/config")
    cfg = json.loads(body)
    assert st == 200 and cfg["type"] == "ServerConfig" and int(cfg["version"]) == 3 and cfg["data"]["api"] == "3" and cfg["data"]["hostname"] == "127.0.0.1" and isinstance(cfg["data"]["version"], str)
    ends = json.loads(ask(dev, "GET", "/Marti/api/clientEndPoints")[1])
    assert ends["type"] == "com.bbn.marti.remote.ClientEndpoint" and ends["data"] == []
    groups = json.loads(ask(dev, "GET", "/Marti/api/groups/all?useCache=true")[1])
    assert groups["type"] == "com.bbn.marti.remote.groups.Group" and all(set(("name", "direction", "created", "type")) <= set(g) for g in groups["data"]) and len(groups["data"]) == 2
    for quiet in ("/Marti/api/device/profile/connection?syncSecago=0&clientUid=ANDROID-a", "/Marti/api/device/profile/tool/x?clientUid=ANDROID-a", "/Marti/api/tls/profile/enrollment?clientUid=ANDROID-a"):
        assert ask(dev, "GET", quiet)[:2] == (204, b"")
    assert ask(dev, "GET", "/Marti/sync/missionquery?hash=" + digest)[0] == 404        # the server does not have it yet
    mp, kind = multipart("route pack.zip", data)
    st, body, _ = ask(dev, "POST", "/Marti/sync/missionupload?hash=%s&filename=route%%20pack.zip&creatorUid=ANDROID-a" % digest, mp, {"Content-Type": kind})
    url = body.decode()
    assert st == 200 and url == "http://127.0.0.1:%d/Marti/sync/content?hash=%s" % (server.files, digest)
    assert ask(dev, "GET", "/Marti/sync/missionquery?hash=" + digest) == (200, url.encode(), ask(dev, "GET", "/Marti/sync/missionquery?hash=" + digest)[2])
    assert ask(dev, "PUT", "/Marti/api/sync/metadata/%s/tool" % digest, b"private")[0] == 200
    # the other device fetches it from the address it was sent
    other = http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)
    st, body, head = ask(other, "GET", url.split(str(server.files), 1)[1] + "&receiver=BRAVO")       # as the app does: the address it was sent, with its own name added
    assert st == 200 and body == data and head["content-type"] == "application/x-zip-compressed" and 'filename="route pack.zip"' in head["content-disposition"] and "content-encoding" not in head
    assert ask(other, "GET", "/Marti/sync/content?hash=%s&offset=150000" % digest)[1] == data[150000:]     # taken up again where it stopped
    st, body, head = ask(other, "HEAD", "/Marti/sync/content?hash=" + digest)
    assert st == 200 and body == b"" and head["content-length"] == str(len(data))
    # private: not in the list every device can ask for; made public, it is
    assert json.loads(ask(other, "GET", "/Marti/sync/search?keywords=missionpackage&tool=public")[1]) == {"resultCount": 0, "results": []}
    assert ask(dev, "PUT", "/Marti/api/sync/metadata/%s/tool" % digest, b"public")[0] == 200
    found = json.loads(ask(other, "GET", "/Marti/sync/search?keywords=missionpackage&tool=public")[1])
    assert found["resultCount"] == 1 and found["results"][0]["Hash"] == digest and found["results"][0]["Name"] == "route pack.zip" and found["results"][0]["Size"] == len(data)
    assert found["results"][0]["CreatorUid"] == "ANDROID-a" and found["results"][0]["Tool"] == "public" and found["results"][0]["UID"] == digest
    assert isinstance(found["results"][0]["PrimaryKey"], int) and found["results"][0]["Keywords"] == ["missionpackage"]
    import re as _re
    assert _re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", found["results"][0]["SubmissionDateTime"])
    # the other upload path (a raw body, a name without its ending): answers what was stored
    raw = os.urandom(3000)
    st, body, _ = ask(dev, "POST", "/Marti/sync/upload?name=fromphone&creatorUid=ANDROID-a", raw, {"Content-Type": "application/zip"})
    stored = json.loads(body)
    assert st == 200 and stored["Name"] == "fromphone.zip" and stored["Hash"] == hashlib.sha256(raw).hexdigest() and stored["CreatorUid"] == "ANDROID-a"
    server.delete("/api/tak/files/" + stored["Hash"], headers=H)
    # what is refused
    assert ask(dev, "POST", "/Marti/sync/missionupload?hash=%s&filename=x.zip" % ("0" * 64), *[multipart("x.zip", b"other bytes")[0], {"Content-Type": kind}])[0] == 400       # not the file it said
    assert ask(dev, "POST", "/Marti/sync/missionupload?hash=nothex&filename=x.zip", mp, {"Content-Type": kind})[0] == 400
    assert ask(dev, "GET", "/Marti/sync/content?hash=../../index.json")[0] == 404 and ask(dev, "GET", "/Marti/sync/content?hash=" + "f" * 64)[0] == 404
    assert ask(dev, "GET", "/api/me")[0] == 404 and ask(dev, "GET", "/")[0] == 404 and ask(dev, "DELETE", "/Marti/sync/content?hash=" + digest)[0] == 404   # it is not MeshFu's own web server
    dev.close(); other.close()
    # the page's part: listed with who sent it, downloadable, removable by an administrator
    listing = server.get("/api/tak/files", headers=H).json()
    assert [f["name"] for f in listing["files"]] == ["route pack.zip"] and listing["files"][0]["creator_uid"] == "ANDROID-a" and listing["usage"]["bytes"] == len(data)
    assert server.get("/api/tak/files/" + digest, headers=H).content == data and server.get("/api/tak/files").status_code == 401
    put = server.post("/api/tak/files?name=area%20map.zip", content=b"M" * 5000, headers=H).json()
    assert put["name"] == "area map.zip" and put["tool"] == "public" and put["creator"] == "api"
    dev = http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)
    assert sorted(r["Name"] for r in json.loads(ask(dev, "GET", "/Marti/sync/search?keywords=missionpackage")[1])["results"]) == ["area map.zip", "route pack.zip"]
    dev.close()
    assert server.delete("/api/tak/files/" + digest, headers=H).status_code == 200 and server.delete("/api/tak/files/" + digest, headers=H).status_code == 404
    assert [f["name"] for f in server.get("/api/tak/files", headers=H).json()["files"]] == ["area map.zip"]


def test_a_file_too_large_is_refused_before_it_is_read(server):
    dev = http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)
    dev.putrequest("POST", "/Marti/sync/missionupload?filename=big.zip"); dev.putheader("Content-Length", str(F.FILE_MOST + 10 * 1024 * 1024)); dev.putheader("Content-Type", "application/zip"); dev.endheaders()
    r = dev.getresponse()
    assert r.status == 413
    dev.close()
    dev = http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)
    assert ask(dev, "PUT", "/Marti/api/sync/metadata/%s/tool" % ("a" * 64), b"x" * 300000)[0] == 413     # a small question may not carry a large body
    dev.close()


def test_with_tls_only_a_device_holding_a_certificate_issued_here_gets_in(server, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    files = free_port()
    v = server.put("/api/tak", json={"files": {"port": files}, "serve": {"tls": True}}, headers=H).json()
    assert v["note"]["files"] == "Files on port %d" % files and v["files"]["port_now"] == files
    z = zipfile.ZipFile(io.BytesIO(server.get("/api/tak/package?name=Pixel", headers=H).content))
    pref = z.read("cert/config.pref").decode()
    # the stores named for the one connection, with their passwords (the current app needs both), and as the device's default (the older app)
    for key in ('key="caLocation0"', 'key="caPassword0"', 'key="certificateLocation0"', 'key="clientPassword0"', 'key="caLocation"', 'key="certificateLocation"', 'key="enabled0"', 'key="count"'):
        assert key in pref, key
    assert ":ssl</entry>" in pref and '<entry key="apiSecureServerPort" class="class java.lang.String">%d</entry>' % files in pref       # the files port, since it is not 8443
    from meshfu.services.tak_certs import Certs
    c = Certs(str(tmp_path / "other")); c.ensure(["127.0.0.1"])
    assert "apiSecureServerPort" not in zipfile.ZipFile(io.BytesIO(c.client_package("Pixel", "192.0.2.1", 8089, api_port=8443))).read("cert/config.pref").decode()
    key, cert, _ = pkcs12.load_key_and_certificates(z.read("cert/Pixel.p12"), b"atakatak")
    _, _, cas = pkcs12.load_key_and_certificates(z.read("cert/truststore.p12"), b"atakatak")
    (tmp_path / "dev.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (tmp_path / "ca.pem").write_bytes(cas[0].public_bytes(serialization.Encoding.PEM))
    ctx = ssl.create_default_context(cafile=str(tmp_path / "ca.pem"))
    ctx.load_cert_chain(str(tmp_path / "dev.pem"))
    dev = http.client.HTTPSConnection("127.0.0.1", files, timeout=5, context=ctx)          # the server's certificate checks out against the authority in the package
    data = b"photo bytes" * 1000
    digest = hashlib.sha256(data).hexdigest()
    mp, kind = multipart("photo.jpg", data)
    st, body, _ = ask(dev, "POST", "/Marti/sync/missionupload?hash=%s&filename=photo.jpg" % digest, mp, {"Content-Type": kind})
    assert st == 200 and body.decode() == "https://127.0.0.1:%d/Marti/sync/content?hash=%s" % (files, digest)
    dev.close()
    assert server.get("/api/tak/files", headers=H).json()["files"][0]["device"] == "Pixel"   # known by the name on its certificate
    bare = ssl.create_default_context(cafile=str(tmp_path / "ca.pem"))                     # no certificate of its own: not let in
    with pytest.raises((ssl.SSLError, OSError, http.client.HTTPException)):
        c = http.client.HTTPSConnection("127.0.0.1", files, timeout=5, context=bare)
        ask(c, "GET", "/Marti/api/version")
    # it stays open while MeshFu is also connected to an outside TAK server (the uplink: both run, decided 2026-12-13)
    server.put("/api/tak", json={"relay": {"on": True, "host": "192.0.2.9", "port": 8087}}, headers=H)
    socket.create_connection(("127.0.0.1", files), timeout=1).close()
    server.put("/api/tak", json={"relay": {"on": False}}, headers=H)
    # and closes with the stream
    server.put("/api/tak", json={"serve": {"on": False}}, headers=H)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", files), timeout=1)
