"""Certificate enrollment for TAK devices and revoking a certificate (services/tak_enroll.py, tak_certs.py): a device
makes its own key and gets its certificate with a name and a one-time password; every certificate made here is
remembered and can be revoked. The device here is a stand-in that makes the requests a TAK app makes."""
import base64, http.client, io, json, socket, ssl, time, zipfile
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services.tak_certs import Certs
from meshfu.services.tak_enroll import Enrollment, EnrollError, TRIES

H = {"Authorization": "Bearer tok"}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def request_for(name="whatever the device says"):
    """A device's own key and its signing request, as the app sends it: base64 without the BEGIN and END lines."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])).sign(key, hashes.SHA256())
    pem = csr.public_bytes(serialization.Encoding.PEM).decode()
    return key, "\n".join(l for l in pem.splitlines() if "-----" not in l)


def basic(name, password):
    return {"Authorization": "Basic " + base64.b64encode(("%s:%s" % (name, password)).encode()).decode()}


def test_people_and_their_one_time_passwords(tmp_path):
    rows = []
    c = Certs(str(tmp_path)); c.ensure(["127.0.0.1"])
    e = Enrollment(c, lambda: [dict(r) for r in rows], lambda new: (rows.clear(), rows.extend(new)))
    out = e.add("alpha", days=2)
    assert out["name"] == "alpha" and len(out["password"]) == 14 and out["password"].count("-") == 2 and out["until"] > time.time() + 86400
    assert out["password"] not in json.dumps(rows) and e.people()[0]["state"] == "waiting"              # never kept in the clear
    for bad in ("", "two words", "x" * 41, "a/b", "-lead"):
        with pytest.raises(EnrollError):
            e.add(bad)
    assert e.check("alpha", out["password"]) and e.check("alpha", "wrong") is None and e.check("nobody", out["password"]) is None
    again = e.add("alpha")                                                          # a new password for the same name: the old one is gone
    assert e.check("alpha", out["password"]) is None and e.check("alpha", again["password"]) and len(e.people()) == 1
    # used: good for ten more minutes (an answer lost on the way), then never
    e._used("alpha", "ANDROID-a")
    assert e.check("alpha", again["password"]) and e.people()[0]["state"] == "enrolled" and e.people()[0]["uid"] == "ANDROID-a"
    rows[0]["used"] = time.time() - 700
    assert e.check("alpha", again["password"]) is None
    # run out
    late = e.add("bravo")
    rows[1]["until"] = time.time() - 1
    assert e.check("bravo", late["password"]) is None and e.people()[1]["state"] == "expired"
    # wrong passwords are counted for an address and a name: after a few, even the right one waits
    good = e.add("charlie")
    for _ in range(TRIES):
        assert e.check("charlie", "guess", "192.0.2.7") is None
    assert e.check("charlie", good["password"], "192.0.2.7") is None and e.check("charlie", good["password"], "192.0.2.8")
    e.remove("charlie")
    with pytest.raises(EnrollError):
        e.remove("charlie")


@pytest.fixture
def server(tmp_path):
    stream, files, door = free_port(), free_port(), free_port()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        v = c.put("/api/tak", json={"files": {"port": files, "plain_port": free_port()}, "enroll": {"on": True, "port": door}, "serve": {"on": True, "port": stream, "tls": True}}, headers=H).json()
        assert v["note"]["enroll"] == "Enrollment on port %d" % door and v["enroll"] == {"on": True, "port": door}
        c.stream, c.files, c.door, c.tmp = stream, files, door, tmp_path
        yield c
        c.put("/api/tak", json={"serve": {"on": False, "tls": False}, "enroll": {"on": False}}, headers=H)


def ask(conn, method, path, body=None, headers=None):
    conn.request(method, path, body=body, headers=headers or {})
    r = conn.getresponse()
    return r.status, r.read(), dict((k.lower(), v) for k, v in r.getheaders())


def test_a_device_enrolls_and_its_certificate_lets_it_in(server):
    tmp = server.tmp
    # the package every device can have: the authority and the connection, enrollment asked for, no key and no password in it
    pkg = server.get("/api/tak/enroll/package", headers=H)
    z = zipfile.ZipFile(io.BytesIO(pkg.content))
    pref = z.read("cert/config.pref").decode()
    assert sorted(z.namelist()) == ["MANIFEST/manifest.xml", "cert/config.pref", "cert/truststore.p12"]
    for key in ('key="enrollForCertificateWithTrust0" class="class java.lang.Boolean">true', 'key="caLocation0"', 'key="caPassword0"', 'key="enabled0"', ":%d:ssl</entry>" % server.stream,
                'key="apiCertEnrollmentPort" class="class java.lang.String">%d' % server.door, 'key="apiSecureServerPort" class="class java.lang.String">%d' % server.files):
        assert key in pref, key
    assert "certificateLocation" not in pref
    _, _, cas = pkcs12.load_key_and_certificates(z.read("cert/truststore.p12"), b"atakatak")
    (tmp / "ca.pem").write_bytes(cas[0].public_bytes(serialization.Encoding.PEM))
    link = server.post("/api/tak/enroll/package-link", headers=H).json()
    assert zipfile.ZipFile(io.BytesIO(server.get(link["url"].split("testserver", 1)[1]).content)).namelist() == z.namelist() and "<svg" in link["qr"]
    person = server.post("/api/tak/enroll/people", json={"name": "alpha", "days": 3}, headers=H).json()
    assert server.post("/api/tak/enroll/people", json={"name": "not a name"}, headers=H).status_code == 400 and server.get("/api/tak/enroll").status_code == 401
    # the device trusts the authority from the package and has no certificate of its own yet
    trust = ssl.create_default_context(cafile=str(tmp / "ca.pem"))
    dev = http.client.HTTPSConnection("127.0.0.1", server.door, timeout=5, context=trust)
    assert ask(dev, "GET", "/Marti/api/tls/config")[0] == 401 and ask(dev, "GET", "/Marti/api/tls/config", headers=basic("alpha", "wrong-pass-word"))[0] == 401
    st, body, head = ask(dev, "GET", "/Marti/api/tls/config", headers=basic("alpha", person["password"]))
    assert st == 200 and b"<nameEntries>" in body and b"certificateConfig" in body and "xml" in head["content-type"]
    key, req = request_for()
    st, body, head = ask(dev, "POST", "/Marti/api/tls/signClient/v2?clientUid=ANDROID-a&version=5.5.1.10", req, dict(basic("alpha", person["password"]), Accept="application/xml", **{"Content-Type": "application/octet-stream"}))
    assert st == 200 and "xml" in head["content-type"]
    import xml.etree.ElementTree as ET
    root = ET.fromstring(body)
    assert root.tag == "enrollment" and [c.tag for c in root] == ["signedCert", "ca"] and b"> <" not in body and b">\n<" not in body       # no white space between the children
    cert = x509.load_der_x509_certificate(base64.b64decode(root.find("signedCert").text))
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == "alpha"               # the name it signed in with, not the one it asked for
    assert cert.public_key().public_numbers() == key.public_key().public_numbers()
    cert.verify_directly_issued_by(x509.load_der_x509_certificate(base64.b64decode(root.find("ca").text)))
    assert ask(dev, "GET", "/Marti/api/tls/profile/enrollment?clientUid=ANDROID-a", headers=basic("alpha", person["password"]))[:2] == (204, b"")
    assert ask(dev, "GET", "/Marti/api/missions")[0] == 404 and ask(dev, "GET", "/api/me")[0] == 404          # this door is for enrollment and nothing else
    dev.close()
    view = server.get("/api/tak/enroll", headers=H).json()
    assert view["people"][0]["state"] == "enrolled" and view["people"][0]["uid"] == "ANDROID-a" and view["issued"][0]["name"] == "alpha" and view["issued"][0]["how"] == "enrollment"
    # with that certificate the device is let in: on the stream and at the files door
    (tmp / "dev.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    mine = ssl.create_default_context(cafile=str(tmp / "ca.pem"))
    mine.load_cert_chain(str(tmp / "dev.pem"))
    s = mine.wrap_socket(socket.create_connection(("127.0.0.1", server.stream), timeout=5), server_hostname="127.0.0.1")
    s.settimeout(2)
    assert b"meshfu-server-" in s.recv(65536)
    time.sleep(0.3)
    assert [c["cert"] for c in server.get("/api/tak", headers=H).json()["clients"]] == ["alpha"]
    f = http.client.HTTPSConnection("127.0.0.1", server.files, timeout=5, context=mine)
    assert ask(f, "GET", "/Marti/api/version/config")[0] == 200
    f.close()
    # revoked: let go at once, and not let in again, at either door
    serial = view["issued"][0]["serial"]
    assert server.post("/api/tak/certificates/%s/revoke" % serial, headers=H).json()["revoked"] and server.post("/api/tak/certificates/%s/revoke" % serial, headers=H).status_code == 404
    time.sleep(0.4)
    assert server.get("/api/tak", headers=H).json()["clients"] == []
    s.close()
    with pytest.raises((ssl.SSLError, OSError, ConnectionError)):
        s2 = mine.wrap_socket(socket.create_connection(("127.0.0.1", server.stream), timeout=5), server_hostname="127.0.0.1")
        s2.settimeout(2)
        if not s2.recv(65536):
            raise ConnectionError("closed")
    with pytest.raises((ssl.SSLError, OSError, http.client.HTTPException)):
        f = http.client.HTTPSConnection("127.0.0.1", server.files, timeout=5, context=mine)
        ask(f, "GET", "/Marti/api/version/config")
    assert server.get("/api/tak/enroll", headers=H).json()["issued"][0]["revoked"]


def test_the_other_answers_and_what_is_refused(server):
    tmp = server.tmp
    z = zipfile.ZipFile(io.BytesIO(server.get("/api/tak/enroll/package", headers=H).content))
    _, _, cas = pkcs12.load_key_and_certificates(z.read("cert/truststore.p12"), b"atakatak")
    (tmp / "ca.pem").write_bytes(cas[0].public_bytes(serialization.Encoding.PEM))
    trust = ssl.create_default_context(cafile=str(tmp / "ca.pem"))
    older = server.post("/api/tak/enroll/people", json={"name": "older"}, headers=H).json()
    other = server.post("/api/tak/enroll/people", json={"name": "other"}, headers=H).json()
    dev = http.client.HTTPSConnection("127.0.0.1", server.door, timeout=5, context=trust)
    # the older app: one path lower, answered with a store that holds the certificate as "signedCert" and the authority
    key, req = request_for()
    st, body, _ = ask(dev, "POST", "/Marti/api/tls/signClient?clientUid=ANDROID-o&version=4.6.0.5", req, basic("older", older["password"]))
    store = pkcs12.load_pkcs12(body, b"atakatak")
    assert st == 200 and sorted(c.friendly_name for c in store.additional_certs) == [b"ca0", b"signedCert"] and store.key is None
    # an app that asks for no particular form gets JSON
    key, req = request_for()
    st, body, head = ask(dev, "POST", "/Marti/api/tls/signClient/v2?clientUid=ANDROID-x", req, basic("other", other["password"]))
    got = json.loads(body)
    assert st == 200 and set(got) == {"signedCert", "ca0"} and "BEGIN" not in got["signedCert"] and all(len(l) <= 64 for l in got["signedCert"].splitlines())
    x509.load_der_x509_certificate(base64.b64decode(got["signedCert"]))
    # what is not a signing request, and a password after its ten minutes
    again = server.post("/api/tak/enroll/people", json={"name": "other"}, headers=H).json()
    assert ask(dev, "POST", "/Marti/api/tls/signClient/v2", "not a request", basic("other", again["password"]))[0] == 400
    assert ask(dev, "POST", "/Marti/api/tls/signClient/v2", "x" * 70000, basic("other", again["password"]))[0] == 413
    assert ask(http.client.HTTPSConnection("127.0.0.1", server.door, timeout=5, context=trust), "POST", "/Marti/api/tls/signClient/v2", req, basic("older", "aaaa-bbbb-cccc"))[0] == 401
    dev.close()
    assert server.delete("/api/tak/enroll/people/other", headers=H).status_code == 200 and server.delete("/api/tak/enroll/people/other", headers=H).status_code == 404
    # the door is there only with TLS and only while enrollment is enabled
    server.put("/api/tak", json={"enroll": {"on": False}}, headers=H)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", server.door), timeout=1)
    assert server.put("/api/tak", json={"enroll": {"port": server.stream}}, headers=H).status_code == 400
