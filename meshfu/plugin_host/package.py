"""Plugin files (.mfp) and signatures.

A .mfp file is a zip of a plugin folder. Beside the manifest it holds SIGNATURES: the SHA-256 of every other file
and one or more signatures over that list. Each signature names its algorithm and key, so algorithms can change
(docs/API-PLAN.md, "Cryptography that can change"). Ed25519 now; a post-quantum signature can be added beside it.

Trust:
  official   signed with one of the project's keys (meshfu/plugin_host/keys/*.pub)
  approved   its file list's digest is in the signed approvals list
  unchecked  anything else; only administrators add these, with the stronger warning
"""
import base64, hashlib, io, json, os, shutil, zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization

from . import manifest as M

SIGFILE = "SIGNATURES"
MANIFEST = "meshfu-plugin.json"
MAX_FILE = 512 * 1024 * 1024
KEYS_DIR = os.path.join(os.path.dirname(__file__), "keys")


class PackageError(ValueError):
    pass


def file_hashes(root):
    out = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in ("__pycache__",))
        for f in sorted(files):
            if f == SIGFILE or f.endswith(".pyc"):
                continue
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def canonical(files):
    return json.dumps(files, sort_keys=True, separators=(",", ":")).encode()


def digest(files):
    """The plugin's identity: one SHA-256 over its file list. App keys and approvals are bound to it."""
    return hashlib.sha256(canonical(files)).hexdigest()


def key_id(pub):
    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:16]


def official_keys():
    keys = {}
    if os.path.isdir(KEYS_DIR):
        for f in sorted(os.listdir(KEYS_DIR)):
            if f.endswith(".pub"):
                with open(os.path.join(KEYS_DIR, f), "rb") as fh:
                    pub = serialization.load_pem_public_key(fh.read())
                if isinstance(pub, Ed25519PublicKey):
                    keys[key_id(pub)] = pub
    return keys


def sign_folder(root, private_key_pem):
    """Write SIGNATURES for a plugin folder (used by the build, never by a running server)."""
    priv = serialization.load_pem_private_key(private_key_pem, password=None)
    files = file_hashes(root)
    sig = priv.sign(canonical(files))
    doc = {"files": files, "signatures": [{"alg": "ed25519", "key": key_id(priv.public_key()), "sig": base64.b64encode(sig).decode()}]}
    with open(os.path.join(root, SIGFILE), "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    return digest(files)


def verify_folder(root, keys=None, approvals=None):
    """Check a plugin folder. Returns {"manifest", "digest", "trust", "signed_by"}; raises PackageError if its files
    do not match what it says."""
    keys = official_keys() if keys is None else keys
    mpath = os.path.join(root, MANIFEST)
    if not os.path.isfile(mpath):
        raise PackageError("No %s in the plugin." % MANIFEST)
    with open(mpath) as fh:
        try:
            man = M.load(fh.read())
        except M.ManifestError as e:
            raise PackageError(str(e))
    files = file_hashes(root)
    trust, signed_by = "unchecked", None
    spath = os.path.join(root, SIGFILE)
    if os.path.isfile(spath):
        try:
            with open(spath) as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            raise PackageError("The plugin's signature list (%s) cannot be read." % SIGFILE)
        if not isinstance(doc, dict) or not isinstance(doc.get("signatures", []), list) or any(not isinstance(x, dict) for x in doc.get("signatures", [])):
            raise PackageError("The plugin's signature list (%s) is not in the expected form." % SIGFILE)
        if doc.get("files") != files:
            raise PackageError("The plugin's files do not match its signature list: something was changed after it was signed.")
        for s in doc.get("signatures", []):
            if s.get("alg") == "ed25519" and s.get("key") in keys:
                try:
                    keys[s["key"]].verify(base64.b64decode(s["sig"]), canonical(files))
                except (InvalidSignature, ValueError):
                    raise PackageError("The plugin's signature does not check out.")
                trust, signed_by = "official", s["key"]
                break
    d = digest(files)
    if trust == "unchecked" and approvals and d in approvals:
        trust = "approved"
    return {"manifest": man, "digest": d, "trust": trust, "signed_by": signed_by}


def pack(root, out_path):
    """Zip a plugin folder into a .mfp file."""
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for f in sorted(files):
                if f.endswith(".pyc"):
                    continue
                p = os.path.join(dirpath, f)
                z.write(p, os.path.relpath(p, root).replace(os.sep, "/"))
    return out_path


RANK = {"unchecked": 0, "approved": 1, "official": 2}


def unpack(data, dest_parent, keys=None, approvals=None, official_only=False, installed=None):
    """Unpack .mfp bytes into dest_parent/<id>/<version>/ after checking them. Returns verify_folder's answer plus
    the folder. official_only: a file not signed by the project is refused before anything installed is replaced.
    installed(id, version): the trust of a copy of that id and version already installed (anywhere), or None; a file
    less trusted than it is refused, so an unsigned file can never take the place of a signed one."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError("This is not a MeshFu plugin file.")
    total = 0
    for info in z.infolist():
        name = info.filename
        if name.startswith("/") or ".." in name.split("/") or "\\" in name:
            raise PackageError("The plugin file holds an unsafe path: %s" % name)
        if name.endswith(".pyc") or "__pycache__" in name.split("/"):      # compiled code is outside the signed list: never accepted
            raise PackageError("The plugin file holds compiled Python (%s), which its signature doesn't cover." % name)
        total += info.file_size
        if total > MAX_FILE:
            raise PackageError("The plugin file is too large when unpacked.")
    try:
        man = M.load(z.read(MANIFEST).decode())
    except KeyError:
        raise PackageError("No %s in the plugin file." % MANIFEST)
    except M.ManifestError as e:
        raise PackageError(str(e))
    dest = os.path.join(dest_parent, man["id"], str(man["version"]))
    tmp = dest + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    z.extractall(tmp)
    try:
        info = verify_folder(tmp, keys, approvals)
    except PackageError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    if official_only and info["trust"] != "official":
        shutil.rmtree(tmp, ignore_errors=True)
        raise PackageError("It is not signed by the MeshFu project.")
    have = installed(man["id"], str(man["version"])) if installed else None
    if have is None and os.path.isdir(dest):
        try:
            have = verify_folder(dest, keys, approvals)["trust"]
        except PackageError:
            have = None
    if have and RANK.get(info["trust"], 0) < RANK.get(have, 0):
        shutil.rmtree(tmp, ignore_errors=True)
        raise PackageError("A %s copy of %s %s is already installed and this file is %s: nothing was changed. "
                           "A file from someone else needs a version number of its own." % (have, man["id"], man["version"], info["trust"]))
    shutil.rmtree(dest, ignore_errors=True)
    os.replace(tmp, dest)
    info["folder"] = dest
    return info


def new_key():
    """A fresh Ed25519 key pair as (private PEM, public PEM), for the project's signing key or tests."""
    k = Ed25519PrivateKey.generate()
    priv = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return priv, pub
