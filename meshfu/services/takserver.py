"""A client for a standard TAK Server (the tak.gov server): MeshFu signs in as one of its users.

Written against the TAK Server's own source (release 4.5). The server has three doors:
- 8446, sign-in by user name and password, used once to be issued a certificate ("enrollment");
- 8089, the stream of CoT events, with that certificate (services/tak.py sends and reads it);
- 8443, the web interface ("Marti"), with that certificate: groups, contacts, data packages, missions.

A TAK Server's own certificate is nearly always signed by a private authority, so a browser-style check fails.
MeshFu trusts a server in one of two ways: the administrator uploads the server's trust store, or looks at the
fingerprint of the certificate the server shows and accepts exactly that one ("pinning").

Everything is kept in <data folder>/takserver/, private to the account that runs the program. Passwords are used
once and never stored.
"""
import asyncio, base64, hashlib, http.client, json, os, re, ssl, time, urllib.parse, uuid, xml.etree.ElementTree as ET

DEFAULTS = {"host": "", "stream_port": 8089, "api_port": 8443, "enroll_port": 8446, "user": "", "uid": "", "fingerprint": "", "enrolled": 0}
HOST_OK = re.compile(r"^[A-Za-z0-9.-]{1,200}$")
MAX_PACKAGE = 64 * 1024 * 1024


class TakServerError(Exception):
    pass


def _crypto():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    return x509, hashes, serialization, rsa, pkcs12, NameOID


def _pem(b64):
    """The server hands certificates over as bare base64; this puts the PEM frame around one."""
    body = "".join(str(b64).split())
    if "BEGINCERTIFICATE" in body:
        body = body.replace("-----BEGINCERTIFICATE-----", "").replace("-----ENDCERTIFICATE-----", "")
    return "-----BEGIN CERTIFICATE-----\n" + "\n".join(body[i:i + 64] for i in range(0, len(body), 64)) + "\n-----END CERTIFICATE-----\n"


class TakServer:
    def __init__(self, store, data_dir):
        self.store, self.dir = store, os.path.join(data_dir, "takserver")
        self.key_p, self.cert_p, self.ca_p = (os.path.join(self.dir, n) for n in ("client.key", "client.pem", "trust.pem"))

    # ---- settings
    def conf(self):
        return dict(DEFAULTS, **(self.store.pref("takserver") or {}))

    def _save(self, **changes):
        c = dict(self.conf(), **changes)
        self.store.set_pref("takserver", c)
        return c

    def has_cert(self):
        return os.path.isfile(self.key_p) and os.path.isfile(self.cert_p)

    def view(self):
        c = self.conf()
        out = {k: c[k] for k in ("host", "stream_port", "api_port", "enroll_port", "user", "uid", "fingerprint", "enrolled")}
        out.update(has_certificate=self.has_cert(), has_trust_store=os.path.isfile(self.ca_p), certificate=None)
        if self.has_cert():
            x509 = _crypto()[0]
            try:
                with open(self.cert_p, "rb") as f:
                    cert = x509.load_pem_x509_certificate(f.read())
                out["certificate"] = {"subject": cert.subject.rfc4514_string(), "issuer": cert.issuer.rfc4514_string(), "expires": cert.not_valid_after_utc.timestamp(),
                                      "days_left": int((cert.not_valid_after_utc.timestamp() - time.time()) // 86400)}
            except Exception:
                out["certificate"] = {"subject": "unreadable", "issuer": "", "expires": 0, "days_left": 0}
        return out

    def set_server(self, body):
        host = str(body.get("host") or "").strip()
        if not HOST_OK.match(host):
            raise TakServerError("Enter the server's host name or address.")
        ports = {}
        for k in ("stream_port", "api_port", "enroll_port"):
            v = int(body.get(k) or DEFAULTS[k])
            if not 1 <= v <= 65535:
                raise TakServerError("A port must be a number from 1 to 65535.")
            ports[k] = v
        c = self.conf()
        if host != c["host"]:
            ports["fingerprint"] = ""                 # a different server: its certificate must be accepted anew
        return self._save(host=host, **ports)

    # ---- trusting the server
    @staticmethod
    def probe(host, port):
        """The certificate a server shows, without trusting it yet: {fingerprint, subject, issuer, expires}."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        import socket
        try:
            with socket.create_connection((host, port), timeout=10) as raw, ctx.wrap_socket(raw, server_hostname=host) as s:
                der = s.getpeercert(True)
        except ssl.SSLError as e:
            # the stream and web doors want our certificate before they answer; the certificate they showed is still read when possible
            raise TakServerError("The server did not complete a TLS connection on port %d: %s" % (port, str(e)[:120]))
        except OSError as e:
            raise TakServerError("The server could not be reached on port %d: %s" % (port, str(e)[:120] or e.__class__.__name__))
        x509 = _crypto()[0]
        cert = x509.load_der_x509_certificate(der)
        fp = hashlib.sha256(der).hexdigest()
        return {"fingerprint": ":".join(fp[i:i + 2] for i in range(0, 64, 2)).upper(), "subject": cert.subject.rfc4514_string(), "issuer": cert.issuer.rfc4514_string(),
                "expires": cert.not_valid_after_utc.timestamp()}

    def accept(self, fingerprint):
        fp = "".join(c for c in str(fingerprint).upper() if c in "0123456789ABCDEF")
        if len(fp) != 64:
            raise TakServerError("That is not a certificate fingerprint.")
        return self._save(fingerprint=":".join(fp[i:i + 2] for i in range(0, 64, 2)))

    def _context(self, with_client=True):
        """TLS for talking to the server: its trust store if we have one, otherwise the one certificate that was accepted."""
        c = self.conf()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False                    # TAK Server certificates rarely carry the name they are reached by
        if os.path.isfile(self.ca_p):
            ctx.load_verify_locations(self.ca_p)
        elif c["fingerprint"]:
            ctx.verify_mode = ssl.CERT_NONE            # checked by hand against the pinned fingerprint in _pinned()
        else:
            raise TakServerError("The server's certificate has not been accepted yet. Check the server first, or upload its trust store.")
        if with_client:
            if not self.has_cert():
                raise TakServerError("MeshFu has no certificate for this server yet. Enroll, or upload a client certificate.")
            ctx.load_cert_chain(self.cert_p, self.key_p)
        return ctx

    def _pinned(self, sock):
        c = self.conf()
        if os.path.isfile(self.ca_p):
            return
        fp = hashlib.sha256(sock.getpeercert(True)).hexdigest().upper()
        if fp != c["fingerprint"].replace(":", ""):
            raise TakServerError("The server showed a different certificate than the one that was accepted. Nothing was sent. Check the server again.")

    def stream_context(self):
        """For services/tak.py: (context, check) for the CoT stream."""
        return self._context(True), self._pinned

    # ---- web calls
    def _call(self, method, path, port=None, body=None, headers=None, basic=None, with_client=True, timeout=30):
        c = self.conf()
        if not c["host"]:
            raise TakServerError("No TAK Server is configured.")
        conn = http.client.HTTPSConnection(c["host"], port or c["api_port"], context=self._context(with_client), timeout=timeout)
        try:
            conn.connect()
            self._pinned(conn.sock)
            h = {"User-Agent": "MeshFu", "Accept": "application/json, */*"}
            h.update(headers or {})
            if basic:
                h["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % basic).encode()).decode()
            conn.request(method, path, body=body, headers=h)
            r = conn.getresponse()
            data = r.read(MAX_PACKAGE + 1)
        except TakServerError:
            raise
        except ssl.SSLError as e:
            raise TakServerError("TLS problem talking to the server: %s" % (str(e)[:140]))
        except OSError as e:
            raise TakServerError("The server could not be reached: %s" % (str(e)[:140] or e.__class__.__name__))
        finally:
            conn.close()
        if r.status == 401:
            raise TakServerError("The server refused the sign-in (wrong user name or password, or the certificate was revoked).")
        if r.status == 403:
            raise TakServerError("The server does not allow this for MeshFu's user.")
        if r.status >= 400:
            raise TakServerError("The server answered %d %s." % (r.status, r.reason or ""))
        if len(data) > MAX_PACKAGE:                     # read stopped at the limit: a cut-off file would download as a broken zip
            raise TakServerError("That file is larger than 64 MB, more than MeshFu passes on. Get it from the TAK Server directly.")
        return data, r.getheader("Content-Type") or ""

    def _json(self, method, path, **kw):
        data, _ = self._call(method, path, **kw)
        if not data.strip():
            return None
        try:
            d = json.loads(data)
        except ValueError:
            raise TakServerError("The server's answer was not readable.")
        return d.get("data", d) if isinstance(d, dict) else d

    # ---- being issued a certificate
    def enroll(self, user, password, version="MeshFu"):
        x509, hashes, serialization, rsa, _p12, NameOID = _crypto()
        user = str(user or "").strip()
        if not user or not password:
            raise TakServerError("Enter the user name and password of a TAK Server account.")
        c = self.conf()
        data, _ = self._call("GET", "/Marti/api/tls/config", port=c["enroll_port"], basic=(user, password), with_client=False)
        names = [x509.NameAttribute(NameOID.COMMON_NAME, user)]
        try:                                           # the server says which organization names its certificates carry
            for el in ET.fromstring(data).iter():
                if el.tag.rsplit("}", 1)[-1] == "nameEntry" and el.get("name") in ("O", "OU") and el.get("value"):
                    names.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME if el.get("name") == "O" else NameOID.ORGANIZATIONAL_UNIT_NAME, el.get("value")))
        except ET.ParseError:
            pass
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name(names)).sign(key, hashes.SHA256())
        body = base64.b64encode(csr.public_bytes(serialization.Encoding.DER)).decode()
        uid = c["uid"] or "MeshFu-" + uuid.uuid4().hex[:12]
        path = "/Marti/api/tls/signClient/v2?clientUid=%s&version=%s" % (urllib.parse.quote(uid), urllib.parse.quote(version))
        raw, _ = self._call("POST", path, port=c["enroll_port"], body=body, headers={"Content-Type": "text/plain", "Accept": "application/json"}, basic=(user, password), with_client=False)
        signed = {}
        try:                                           # the official server answers in JSON; OpenTAKServer answers in XML unless asked, and some versions always
            signed = json.loads(raw)
        except ValueError:
            try:
                for el in ET.fromstring(raw):
                    signed[el.tag.rsplit("}", 1)[-1]] = (el.text or "").strip()
            except ET.ParseError:
                raise TakServerError("The server's answer was not readable.")
        if not isinstance(signed, dict) or not signed.get("signedCert"):
            raise TakServerError("The server did not issue a certificate.")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self._write(self.key_p, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self._write(self.cert_p, _pem(signed["signedCert"]).encode())
        chain = "".join(_pem(signed[k]) for k in sorted(signed) if k.startswith("ca"))
        if chain:
            self._write(self.ca_p, chain.encode())       # the authority that signed us is also the one the server's own certificate comes from
        self._save(user=user, uid=uid, enrolled=time.time())
        return self.view()

    @staticmethod
    def _write(path, data):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def import_files(self, client_p12=None, client_password="", trust=None, trust_password=""):
        """The other way in: the files a TAK Server administrator hands out (user.p12 and truststore-root.p12)."""
        x509, _h, serialization, _r, pkcs12, NameOID = _crypto()
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        if trust:
            if trust.lstrip().startswith(b"-----BEGIN"):
                pem = trust
            else:
                try:
                    _k, cert, more = pkcs12.load_key_and_certificates(trust, (trust_password or "").encode() or None)
                except Exception:
                    raise TakServerError("The trust store could not be opened. Check its password (TAK Server's default is atakatak).")
                pem = b"".join(c.public_bytes(serialization.Encoding.PEM) for c in ([cert] if cert else []) + list(more or []))
            if not pem:
                raise TakServerError("No certificate found in the trust store.")
            self._write(self.ca_p, pem)
        if client_p12:
            try:
                key, cert, _more = pkcs12.load_key_and_certificates(client_p12, (client_password or "").encode() or None)
            except Exception:
                raise TakServerError("The client certificate file could not be opened. Check its password (TAK Server's default is atakatak).")
            if key is None or cert is None:
                raise TakServerError("That file does not hold a certificate with its key.")
            self._write(self.key_p, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            self._write(self.cert_p, cert.public_bytes(serialization.Encoding.PEM))
            cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            c = self.conf()
            self._save(user=cn[0].value if cn else c["user"], uid=c["uid"] or "MeshFu-" + uuid.uuid4().hex[:12], enrolled=time.time())
        return self.view()

    def forget(self):
        for p in (self.key_p, self.cert_p, self.ca_p):
            if os.path.isfile(p):
                os.remove(p)
        self._save(fingerprint="", enrolled=0, user="")
        return self.view()

    # ---- what the server offers, once signed in
    def version(self):
        v = self._json("GET", "/Marti/api/version/config")
        return v if isinstance(v, dict) else {"version": str(v)}

    def groups(self):
        return [{"name": g.get("name"), "direction": g.get("direction"), "active": bool(g.get("active")), "description": g.get("description") or ""} for g in self._json("GET", "/Marti/api/groups/all") or []]

    def set_groups(self, active):
        """Which of our groups are in use: [{name, direction, active}] as the server lists them."""
        body = json.dumps([{"name": g["name"], "direction": g.get("direction") or "IN", "active": bool(g.get("active"))} for g in active])
        c = self.conf()
        self._call("PUT", "/Marti/api/groups/active?clientUid=%s" % urllib.parse.quote(c["uid"]), body=body, headers={"Content-Type": "application/json"})
        return self.groups()

    def contacts(self):
        return [{"uid": x.get("uid"), "callsign": x.get("callsign"), "team": x.get("team"), "role": x.get("role"), "last": x.get("lastReportMilli") or x.get("takv")} for x in self._json("GET", "/Marti/api/contacts/all") or []]

    def packages(self):
        d = self._json("GET", "/Marti/sync/search?keywords=missionpackage")
        rows = d.get("results") if isinstance(d, dict) else d
        return [{"hash": r.get("Hash"), "name": r.get("Name"), "size": int(r.get("Size") or 0), "by": r.get("SubmissionUser") or r.get("CreatorUid"), "time": r.get("SubmissionDateTime"),
                 "keywords": r.get("Keywords"), "tool": r.get("Tool")} for r in rows or [] if r.get("Hash")]

    def package_get(self, digest):
        if not re.fullmatch(r"[0-9a-fA-F]{64}", digest or ""):
            raise TakServerError("That is not a package.")
        data, kind = self._call("GET", "/Marti/sync/content?hash=" + digest, timeout=120)
        return data, kind or "application/zip"

    def package_put(self, name, data):
        """Upload a data package (a .zip) and make it available to everyone in our groups. Returns its hash."""
        if not data or len(data) > MAX_PACKAGE:
            raise TakServerError("A data package can be at most 64 MB.")
        name = re.sub(r"[^A-Za-z0-9._ -]", "_", os.path.basename(name or "package.zip"))[:100] or "package.zip"
        digest, c, edge = hashlib.sha256(data).hexdigest(), self.conf(), "meshfu" + uuid.uuid4().hex
        body = (("--%s\r\nContent-Disposition: form-data; name=\"assetfile\"; filename=\"%s\"\r\nContent-Type: application/zip\r\n\r\n" % (edge, name)).encode() + data + ("\r\n--%s--\r\n" % edge).encode())
        self._call("POST", "/Marti/sync/missionupload?hash=%s&filename=%s&creatorUid=%s" % (digest, urllib.parse.quote(name), urllib.parse.quote(c["uid"])),
                   body=body, headers={"Content-Type": "multipart/form-data; boundary=" + edge}, timeout=120)
        self._call("PUT", "/Marti/api/sync/metadata/%s/tool" % digest, body="public", headers={"Content-Type": "text/plain"})
        return digest

    def missions(self):
        return [self._mission(m) for m in self._json("GET", "/Marti/api/missions") or []]

    @staticmethod
    def _mission(m):
        return {"name": m.get("name"), "description": m.get("description") or "", "creator": m.get("creatorUid"), "created": m.get("createTime"), "groups": m.get("groups") or [],
                "protected": bool(m.get("passwordProtected")), "contents": [{"hash": x.get("data", {}).get("hash"), "name": x.get("data", {}).get("name"), "size": x.get("data", {}).get("size"),
                                                                           "by": x.get("creatorUid"), "time": x.get("timestamp")} for x in m.get("contents") or []],
                "items": len(m.get("uids") or [])}

    def mission(self, name):
        d = self._json("GET", "/Marti/api/missions/" + urllib.parse.quote(name, safe=""))
        row = d[0] if isinstance(d, list) and d else d
        if not row:
            raise TakServerError("Mission not found.")
        out = self._mission(row)
        try:
            out["changes"] = [{"type": ch.get("type"), "time": ch.get("timestamp"), "by": ch.get("creatorUid"), "what": (ch.get("contentResource") or {}).get("name") or ch.get("contentUid") or ""}
                              for ch in (self._json("GET", "/Marti/api/missions/%s/changes" % urllib.parse.quote(name, safe="")) or [])[:100]]
        except TakServerError:
            out["changes"] = []
        return out

    def mission_create(self, name, description=""):
        name = str(name or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,60}", name):
            raise TakServerError("A mission name is letters, digits, spaces, dots, dashes or underscores.")
        c = self.conf()
        q = "?creatorUid=%s&description=%s" % (urllib.parse.quote(c["uid"]), urllib.parse.quote(str(description)[:200]))
        try:
            self._call("PUT", "/Marti/api/missions/" + urllib.parse.quote(name, safe="") + q, body="")
        except TakServerError:
            if not any(m.get("name") == name for m in self.missions()):       # OpenTAKServer makes the mission, then answers with an error
                raise
        return self.mission(name)

    def mission_subscribe(self, name, on=True):
        c = self.conf()
        self._call("PUT" if on else "DELETE", "/Marti/api/missions/%s/subscription?uid=%s" % (urllib.parse.quote(name, safe=""), urllib.parse.quote(c["uid"])), body="")
        return True

    def mission_add(self, name, digest):
        c = self.conf()
        self._call("PUT", "/Marti/api/missions/%s/contents?creatorUid=%s" % (urllib.parse.quote(name, safe=""), urllib.parse.quote(c["uid"])), body=json.dumps({"hashes": [digest]}),
                   headers={"Content-Type": "application/json"})
        return self.mission(name)

    async def run(self, fn, *a, **k):
        """Web calls block; this keeps them off the server's own thread."""
        return await asyncio.to_thread(fn, *a, **k)
