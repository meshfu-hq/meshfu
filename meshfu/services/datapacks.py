"""Data packs: large data the project prepares and signs, kept apart from MeshFu and its plugins, for installs that
are offline or slow (docs/RELEASE-PLAN.md).

A data pack is a tar file (.mfdata) of a folder with
  pack.json    {"pack": 1, "id", "name", "kind", "version", "made", "about", "machine", "files": [{"name", "bytes", "meta"}]}
  SIGNATURES   the signed list of every file's SHA-256, in the same form as a plugin's (plugin_host/package.py)
  the files
Kinds:
  translation  translation models (.argosmodel), handed to the Translate plugin (which must be on: if it is not, the
               page offers to install it)
  images       container images (docker save .tar files) for the TAK, voice and video servers, loaded with the container
               tool, and the OpenTAKServer project archive the TAK installer uses instead of downloading it
Only packs signed with the project's key are installed.

Where packs come from: a file given to MeshFu (Install from file, or `meshfu packs install`), a folder on this machine
(MESHFU_PLUGIN_STORE, <data>/plugin-store, /app/plugin-store holding data-packs.json and the files), or the project's
"data-packs" release on GitHub (data-packs.json), when MeshFu is not dark.
"""
import base64, hashlib, json, os, shutil, tarfile, tempfile, time, urllib.request

from cryptography.exceptions import InvalidSignature

from ..plugin_host import package as P

RELEASE = "https://github.com/meshfu-hq/meshfu/releases/download/data-packs/"
KINDS = {"translation": "Translation models", "images": "Server images (TAK, voice, video)"}
MAX_BYTES = 8 * 1024 ** 3


class PackError(Exception):
    pass


def verify(root, keys=None):
    """Check an unpacked pack: its list of files matches, and the project signed it. Returns pack.json."""
    keys = P.official_keys() if keys is None else keys
    try:
        meta = json.load(open(os.path.join(root, "pack.json")))
        doc = json.load(open(os.path.join(root, P.SIGFILE)))
    except (OSError, ValueError):
        raise PackError("This is not a MeshFu data pack.")
    if meta.get("pack") != 1 or meta.get("kind") not in KINDS:
        raise PackError("This data pack is of a kind this MeshFu does not know.")
    files = P.file_hashes(root)
    if doc.get("files") != files:
        raise PackError("The pack's files don't match its signed list: it was changed or damaged after it was made.")
    for s in doc.get("signatures", []):
        if s.get("alg") == "ed25519" and s.get("key") in keys:
            try:
                keys[s["key"]].verify(base64.b64decode(s["sig"]), P.canonical(files))
            except (InvalidSignature, ValueError):
                raise PackError("The pack's signature doesn't check out.")
            return meta
    raise PackError("This pack is not signed by the MeshFu project, so it was not installed.")


class DataPacks:
    def __init__(self, store, data_dir, is_dark=lambda: False, containers=None, translate=None, fetch=None):
        """containers(*args, timeout): runs the container tool; translate(path): hands a model to the Translate plugin."""
        self.store, self.dir, self.is_dark = store, data_dir, is_dark
        self.containers, self.translate = containers, translate
        self._fetch = fetch or self._http
        self.job = None                                   # the download or install under way: {id, state, done, total, error}

    # ---- what is here and what can be had
    def installed(self):
        return list(self.store.pref("data_packs") or [])

    def folders(self):
        given = [f for f in os.environ.get("MESHFU_PLUGIN_STORE", "").split(os.pathsep) if f]
        return [f for f in given + [os.path.join(self.dir, "plugin-store"), "/app/plugin-store"] if os.path.isdir(f)]

    @staticmethod
    def _http(url, to=None):
        req = urllib.request.Request(url, headers={"User-Agent": "MeshFu (data packs)"})
        with urllib.request.urlopen(req, timeout=300) as r:
            if to is None:
                return r.read(4 * 1024 * 1024)
            with open(to, "wb") as fh:
                shutil.copyfileobj(r, fh, 1024 * 1024)

    LIST_FOR, LIST_AGAIN = 15 * 60, 60       # the project's list is kept this long; after a failure it is asked again sooner

    def _release_list(self):
        """The project's list of data packs. Kept for a quarter of an hour: the page reads the catalog every few seconds
        while a pack is being installed, and each reading used to ask the internet again."""
        import time
        kept = getattr(self, "_listed", None)
        if kept and time.time() < kept[0]:
            return kept[1]
        try:
            rows = [r for r in json.loads(self._fetch(RELEASE + "data-packs.json")) if isinstance(r, dict) and r.get("id") and r.get("file")]
            self._listed = (time.time() + self.LIST_FOR, rows)
        except Exception:
            rows = kept[1] if kept else []           # the last list read, if any, until the project answers again
            self._listed = (time.time() + self.LIST_AGAIN, rows)
        return rows

    def catalog(self):
        """{id: {id, name, kind, version, file, sha256, bytes, about, where}}, nearest source first."""
        from ..plugin_host.getter import machine
        mine = lambda r: r.get("machine", "any") in ("any", machine())
        out = {}
        if not self.is_dark():
            for r in self._release_list():
                if mine(r):
                    out[r["id"]] = dict(r, where=RELEASE + r["file"])
        for folder in reversed(self.folders()):
            path = os.path.join(folder, "data-packs.json")
            if os.path.isfile(path):
                try:
                    for r in json.load(open(path)):
                        if mine(r):
                            out[r["id"]] = dict(r, where=os.path.join(folder, r["file"]))
                except (ValueError, KeyError):
                    pass
        return out

    def view(self):
        have = {p["id"]: p for p in self.installed()}
        return {"installed": self.installed(), "available": [dict({k: v for k, v in r.items() if k != "where"}, installed=r["id"] in have and have[r["id"]]["version"] == r.get("version"))
                                                             for r in sorted(self.catalog().values(), key=lambda x: x["id"])],
                "job": self.job, "dark": self.is_dark(), "kinds": KINDS}

    # ---- installing
    def get(self, pid):
        """Download a pack from the catalog and install it (run in a thread; progress in self.job)."""
        row = self.catalog().get(pid)
        if not row:
            raise PackError("That data pack isn't available here.")
        work = tempfile.mkdtemp(prefix="pack-", dir=self._work())
        try:
            path = os.path.join(work, "pack.mfdata")
            self.job = {"id": pid, "state": "downloading", "error": ""}
            if row["where"].startswith("http"):
                if self.is_dark():
                    raise PackError("MeshFu is dark, so nothing is downloaded.")
                self._fetch(row["where"], to=path)
            else:
                shutil.copyfile(row["where"], path)
            if row.get("sha256") and _sha(path) != row["sha256"]:
                raise PackError("The downloaded pack doesn't match its list (SHA-256).")
            return self.install_file(path)
        except Exception as e:                            # the page shows why, and another pack can be tried
            if (self.job or {}).get("state") != "failed":
                self.job = {"id": pid, "state": "failed", "error": (str(e)[:200] or e.__class__.__name__)}
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _work(self):
        d = os.path.join(self.dir, "data-packs", ".work")
        os.makedirs(d, exist_ok=True)
        return d

    def install_file(self, path):
        """Check and install a pack file. Returns its pack.json."""
        if os.path.getsize(path) > MAX_BYTES:
            raise PackError("That file is too large to be a data pack.")
        work = tempfile.mkdtemp(prefix="unpack-", dir=self._work())
        try:
            self.job = dict(self.job or {}, state="checking", error="")
            try:
                with tarfile.open(path) as t:
                    t.extractall(work, filter="data")
            except (tarfile.TarError, OSError) as e:
                raise PackError("That file isn't a data pack (%s)." % (str(e)[:80] or e.__class__.__name__))
            meta = verify(work)
            self.job = dict(self.job, id=meta["id"], state="installing")
            if meta["kind"] == "translation":
                if self.translate is None:
                    raise PackError("The Translate plugin isn't available.")
                for f in meta["files"]:
                    self.translate(os.path.join(work, f["name"]))
            elif meta["kind"] == "images":
                if self.containers is None:
                    raise PackError("Images need the container tool (the Full setup).")
                keep = os.path.join(self.dir, "data-packs", meta["id"])
                os.makedirs(keep, exist_ok=True)
                for f in meta["files"]:
                    src = os.path.join(work, f["name"])
                    if f["name"].endswith(".tar"):
                        self.containers("load", "-i", src, timeout=3600)
                    else:                                  # the OpenTAKServer project archive and the like: kept for the installer
                        shutil.copyfile(src, os.path.join(keep, f["name"]))
            row = {"id": meta["id"], "name": meta.get("name") or meta["id"], "kind": meta["kind"], "version": meta.get("version", ""), "t": time.time()}
            self.store.set_pref("data_packs", [p for p in self.installed() if p["id"] != meta["id"]] + [row])
            self.job = dict(self.job, state="done")
            return meta
        except Exception as e:
            self.job = dict(self.job or {}, state="failed", error=str(e)[:200])
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def kept(self, name):
        """A file an images pack kept for the installer (the OpenTAKServer project archive), or None."""
        for p in self.installed():
            path = os.path.join(self.dir, "data-packs", p["id"], name)
            if p["kind"] == "images" and os.path.isfile(path):
                return path
        return None


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
