"""Certificates for the TAK gateway: this server's own small authority, its server certificate, and a certificate
for each TAK device, wrapped as the data package a TAK client imports to connect.

Everything is made here and kept in the data folder (tak/), private to the account that runs the program. The
packages use the password TAK clients expect by default for imported stores; the files are what must be kept safe."""
import datetime, io, ipaddress, os, re, zipfile

P12_PASSWORD = "atakatak"
NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,40}$")


def _crypto():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    return x509, hashes, serialization, rsa, pkcs12, ExtendedKeyUsageOID, NameOID


def _write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


class Certs:
    def __init__(self, folder):
        self.dir = folder
        self.ca_key, self.ca_pem = os.path.join(folder, "ca.key"), os.path.join(folder, "ca.pem")
        self.srv_key, self.srv_pem = os.path.join(folder, "server.key"), os.path.join(folder, "server.pem")

    def _name(self, cn):
        x509, *_, NameOID = _crypto()
        return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MeshFu"), x509.NameAttribute(NameOID.COMMON_NAME, cn)])

    def _cert(self, subject, key, issuer_name, issuer_key, days, ca=False, server=None, client=False):
        x509, hashes, _, _, _, EKU, _ = _crypto()
        now = datetime.datetime.now(datetime.timezone.utc)
        b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=days))
             .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False))
        if ca:
            b = b.add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False, key_encipherment=False,
                                              data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        else:
            b = b.add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, key_cert_sign=False, crl_sign=False, content_commitment=False,
                                              data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        if server:
            names = []
            for h in server:
                try:
                    names.append(x509.IPAddress(ipaddress.ip_address(h)))
                except ValueError:
                    names.append(x509.DNSName(h))
            b = b.add_extension(x509.SubjectAlternativeName(names), critical=False).add_extension(x509.ExtendedKeyUsage([EKU.SERVER_AUTH]), critical=False)
        if client:
            b = b.add_extension(x509.ExtendedKeyUsage([EKU.CLIENT_AUTH]), critical=False)
        return b.sign(issuer_key, hashes.SHA256())

    def _load(self):
        x509, _, ser, *_ = _crypto()
        return ser.load_pem_private_key(open(self.ca_key, "rb").read(), None), x509.load_pem_x509_certificate(open(self.ca_pem, "rb").read())

    def ensure(self, hosts):
        """Make the authority and the server certificate if they are not there, or if the server's names changed."""
        x509, _, ser, rsa, *_ = _crypto()
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        pem = lambda k: k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
        if not os.path.isfile(self.ca_key):
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            cert = self._cert(self._name("MeshFu TAK authority"), key, self._name("MeshFu TAK authority"), key, 3650, ca=True)
            _write(self.ca_key, pem(key))
            _write(self.ca_pem, cert.public_bytes(ser.Encoding.PEM))
        hosts = sorted({h for h in hosts if h and h != "0.0.0.0"} | {"127.0.0.1", "localhost"})
        mark = os.path.join(self.dir, "server.names")
        if not os.path.isfile(self.srv_key) or (open(mark).read() if os.path.isfile(mark) else "") != ",".join(hosts):
            ca_key, ca_cert = self._load()
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            cert = self._cert(self._name(hosts[0]), key, ca_cert.subject, ca_key, 825, server=hosts)
            _write(self.srv_key, pem(key))
            _write(self.srv_pem, cert.public_bytes(ser.Encoding.PEM))
            _write(mark, ",".join(hosts).encode())

    def server_context(self):
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.srv_pem, self.srv_key)
        ctx.load_verify_locations(self.ca_pem)
        ctx.verify_mode = ssl.CERT_REQUIRED      # only devices holding a certificate made here get in
        return ctx

    # ---- the certificates made here, and the ones no longer let in
    def _book(self):
        import json
        try:
            with open(os.path.join(self.dir, "issued.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return []

    def note_issued(self, name, cert, how):
        """Remember a device certificate made here: who for, how, until when, and the number that names it."""
        import json, time
        rows = self._book()[-4999:]
        rows.append({"name": name, "serial": format(cert.serial_number, "x"), "made": time.time(), "until": cert.not_valid_after_utc.timestamp(), "how": how, "revoked": None})
        _write(os.path.join(self.dir, "issued.json"), json.dumps(rows).encode("utf-8"))
        self.__dict__.pop("_revoked", None)

    def issued(self):
        return sorted(self._book(), key=lambda r: -r["made"])

    def revoke(self, serial):
        """That certificate is no longer let in: on the stream, at the files door. Returns its row."""
        import json, time
        rows, hit = self._book(), None
        for r in rows:
            if r["serial"] == str(serial).lower() and not r.get("revoked"):
                r["revoked"], hit = time.time(), r
        if hit is None:
            raise ValueError("There is no such certificate to revoke.")
        _write(os.path.join(self.dir, "issued.json"), json.dumps(rows).encode("utf-8"))
        self.__dict__.pop("_revoked", None)
        return hit

    def is_revoked(self, peercert):
        """Is the certificate a device showed (as the TLS layer gives it) one that was revoked here?"""
        if "_revoked" not in self.__dict__:
            self._revoked = {r["serial"] for r in self._book() if r.get("revoked")}
        try:
            return format(int(str((peercert or {}).get("serialNumber") or "0"), 16), "x") in self._revoked
        except ValueError:
            return False

    # ---- enrollment: a device makes its own key and asks for a certificate (services/tak_enroll.py is the door)
    def enroll_context(self):
        """TLS for the enrollment door: this server shows its certificate; the device has none yet."""
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.srv_pem, self.srv_key)
        return ctx

    def sign_request(self, request_b64, name):
        """A certificate for the key in a device's signing request (PKCS#10, base64 with or without its BEGIN and END
        lines). Only the key is taken from the request: the name on the certificate is the one the device signed in
        with, whatever the request asks for. Returns (certificate, authority), both as cryptography objects."""
        import base64, binascii
        x509, hashes, ser, rsa, *_ = _crypto()
        from cryptography.hazmat.primitives.asymmetric import ec
        if not NAME_OK.match(name or ""):
            raise ValueError("That name cannot be put on a certificate.")
        text = "".join(l for l in str(request_b64 or "").splitlines() if "-----" not in l).strip()
        try:
            csr = x509.load_der_x509_csr(base64.b64decode(text, validate=False))
        except (ValueError, binascii.Error, TypeError):
            raise ValueError("That is not a certificate signing request.")
        if not csr.is_signature_valid:
            raise ValueError("The signing request is not signed by its own key.")
        pub = csr.public_key()
        if isinstance(pub, rsa.RSAPublicKey):
            if pub.key_size < 2048:
                raise ValueError("The key in the signing request is too short.")
        elif not isinstance(pub, ec.EllipticCurvePublicKey):
            raise ValueError("The key in the signing request is of a kind this server does not sign.")
        ca_key, ca_cert = self._load()

        class _Holder:                               # _cert asks a key for its public half: here only that half exists
            def __init__(self, p): self._p = p
            def public_key(self): return self._p
        return self._cert(self._name(name), _Holder(pub), ca_cert.subject, ca_key, 825, client=True), ca_cert

    @staticmethod
    def _b64(cert):
        """A certificate as TAK's enrollment answers carry it: base64 of its DER, in lines of 64, without BEGIN and END lines."""
        import base64
        _, _, ser, *_ = _crypto()
        raw = base64.b64encode(cert.public_bytes(ser.Encoding.DER)).decode()
        return "\n".join(raw[i:i + 64] for i in range(0, len(raw), 64))

    def enrollment_xml(self, cert, ca):
        """The answer the current TAK app asks for. No white space between the child elements: the app reads each child as a certificate."""
        return '<?xml version="1.0" encoding="UTF-8"?><enrollment><signedCert>%s</signedCert><ca>%s</ca></enrollment>' % (self._b64(cert), self._b64(ca))

    def enrollment_json(self, cert, ca):
        import json
        return json.dumps({"signedCert": self._b64(cert), "ca0": self._b64(ca)})

    def enrollment_p12(self, cert, ca):
        """The answer the older TAK app expects: a store with the certificate under the name signedCert and the authority beside it."""
        *_, ser, _, pkcs12, _, _ = _crypto()
        enc = ser.BestAvailableEncryption(P12_PASSWORD.encode())
        try:
            from cryptography.hazmat.primitives import hashes
            enc = (ser.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(50000).key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
                   .hmac_hash(hashes.SHA1()).build(P12_PASSWORD.encode()))
        except Exception:
            pass
        return pkcs12.serialize_key_and_certificates(None, None, None, [pkcs12.PKCS12Certificate(cert, b"signedCert"), pkcs12.PKCS12Certificate(ca, b"ca0")], enc)

    def trust_package(self, host, port, enroll_port=8446, api_port=None):
        """A data package that is the same for every device and holds no secret: the authority to trust and the
        connection, with enrollment asked for. Imported, the TAK app asks for a name and a password and then gets its
        own certificate from this server; its key never leaves the device."""
        *_, ser, _, pkcs12, _, _ = _crypto()
        _, ca_cert = self._load()
        enc = ser.BestAvailableEncryption(P12_PASSWORD.encode())
        try:
            from cryptography.hazmat.primitives import hashes
            enc = (ser.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(50000).key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
                   .hmac_hash(hashes.SHA1()).build(P12_PASSWORD.encode()))
        except Exception:
            pass
        trust_p12 = pkcs12.serialize_key_and_certificates(b"meshfu-ca", None, None, [ca_cert], enc)
        ports = ""
        if enroll_port != 8446 or (api_port and api_port != 8443):
            # the app takes up a changed enrollment port only together with a change of the files port: both are written
            ports = ('<entry key="apiCertEnrollmentPort" class="class java.lang.String">%d</entry><entry key="apiSecureServerPort" class="class java.lang.String">%d</entry>'
                     % (enroll_port, api_port or 8443))
        pref = ('<?xml version="1.0" standalone="yes"?><preferences><preference version="1" name="cot_streams"><entry key="count" class="class java.lang.Integer">1</entry>'
                '<entry key="description0" class="class java.lang.String">MeshFu</entry><entry key="enabled0" class="class java.lang.Boolean">true</entry>'
                '<entry key="connectString0" class="class java.lang.String">%s:%d:ssl</entry><entry key="useAuth0" class="class java.lang.Boolean">false</entry>'
                '<entry key="caLocation0" class="class java.lang.String">cert/truststore.p12</entry><entry key="caPassword0" class="class java.lang.String">%s</entry>'
                '<entry key="enrollForCertificateWithTrust0" class="class java.lang.Boolean">true</entry></preference>'
                '<preference version="1" name="com.atakmap.app_preferences">%s</preference></preferences>' % (host, port, P12_PASSWORD, ports))
        manifest = ('<MissionPackageManifest version="2"><Configuration><Parameter name="uid" value="meshfu-enroll"/><Parameter name="name" value="MeshFu enrollment"/>'
                    '<Parameter name="onReceiveDelete" value="true"/></Configuration><Contents><Content ignore="false" zipEntry="cert/config.pref"/>'
                    '<Content ignore="false" zipEntry="cert/truststore.p12"/></Contents></MissionPackageManifest>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("MANIFEST/manifest.xml", manifest)
            z.writestr("cert/config.pref", pref)
            z.writestr("cert/truststore.p12", trust_p12)
        return buf.getvalue()

    def client_package(self, name, host, port, api_port=None):
        """The data package for one TAK device: its own certificate, the authority to trust, and the connection settings.
        The certificate stores are named both ways a TAK app reads them: for the one connection (caLocation0 and so on,
        which the current app needs, with the password given), and as the device's default (the older app). api_port:
        the port of this server's files door when it is not the 8443 every TAK app assumes; that setting is the
        device's own and so applies to every server it talks to."""
        x509, _, ser, rsa, pkcs12, *_ = _crypto()
        if not NAME_OK.match(name or ""):
            raise ValueError("A device name can contain only letters, digits, spaces, dots, dashes and underscores.")
        ca_key, ca_cert = self._load()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cert = self._cert(self._name(name), key, ca_cert.subject, ca_key, 825, client=True)
        self.note_issued(name, cert, "package")
        # the older store format, which every TAK client still reads
        enc = ser.BestAvailableEncryption(P12_PASSWORD.encode())
        try:
            from cryptography.hazmat.primitives import hashes
            enc = (ser.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(50000).key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
                   .hmac_hash(hashes.SHA1()).build(P12_PASSWORD.encode()))
        except Exception:
            pass
        client_p12 = pkcs12.serialize_key_and_certificates(name.encode(), key, cert, None, enc)
        trust_p12 = pkcs12.serialize_key_and_certificates(b"meshfu-ca", None, None, [ca_cert], enc)
        safe = name.replace(" ", "_")
        pref = ('<?xml version="1.0" standalone="yes"?><preferences><preference version="1" name="cot_streams"><entry key="count" class="class java.lang.Integer">1</entry>'
                '<entry key="description0" class="class java.lang.String">MeshFu</entry><entry key="enabled0" class="class java.lang.Boolean">true</entry>'
                '<entry key="connectString0" class="class java.lang.String">%s:%d:ssl</entry><entry key="useAuth0" class="class java.lang.Boolean">false</entry>'
                '<entry key="caLocation0" class="class java.lang.String">cert/truststore.p12</entry><entry key="caPassword0" class="class java.lang.String">%s</entry>'
                '<entry key="certificateLocation0" class="class java.lang.String">cert/%s.p12</entry><entry key="clientPassword0" class="class java.lang.String">%s</entry>'
                '</preference><preference version="1" name="com.atakmap.app_preferences">'
                '<entry key="caLocation" class="class java.lang.String">cert/truststore.p12</entry><entry key="caPassword" class="class java.lang.String">%s</entry>'
                '<entry key="certificateLocation" class="class java.lang.String">cert/%s.p12</entry><entry key="clientPassword" class="class java.lang.String">%s</entry>%s'
                '</preference></preferences>' % (host, port, P12_PASSWORD, safe, P12_PASSWORD, P12_PASSWORD, safe, P12_PASSWORD,
                                                 '<entry key="apiSecureServerPort" class="class java.lang.String">%d</entry>' % api_port if api_port and api_port != 8443 else ""))
        manifest = ('<MissionPackageManifest version="2"><Configuration><Parameter name="uid" value="meshfu-%s"/><Parameter name="name" value="MeshFu %s"/>'
                    '<Parameter name="onReceiveDelete" value="true"/></Configuration><Contents><Content ignore="false" zipEntry="cert/config.pref"/>'
                    '<Content ignore="false" zipEntry="cert/truststore.p12"/><Content ignore="false" zipEntry="cert/%s.p12"/></Contents></MissionPackageManifest>' % (safe, name, safe))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("MANIFEST/manifest.xml", manifest)
            z.writestr("cert/config.pref", pref)
            z.writestr("cert/truststore.p12", trust_p12)
            z.writestr("cert/%s.p12" % safe, client_p12)
        return buf.getvalue()
