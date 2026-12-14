"""The files TAK devices hand each other through this server: data packages, photos, whatever a TAK app sends to a
contact or keeps on the server for the others (services/tak_api.py is the door they come through).

A file is kept under the SHA-256 of its bytes, which is how TAK apps ask for it, with what is known about it beside it
in one small index. The store is bounded: one file at most FILE_MOST, all of them together at most `most_total`
(the oldest go first), and a file older than `keep_days` is removed. Nothing here trusts a name a device gives:
names are only shown and offered back, never used as a path.
"""
import hashlib, json, os, re, shutil, threading, time

FILE_MOST = 100 * 1024 * 1024
TOTAL_MOST = 1024 ** 3
KEEP_DAYS = 30
HASH = re.compile(r"^[0-9a-f]{64}$")
MIME = {".zip": "application/x-zip-compressed", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".kml": "application/vnd.google-earth.kml+xml",
        ".kmz": "application/vnd.google-earth.kmz", ".gpx": "application/gpx+xml", ".pdf": "application/pdf", ".txt": "text/plain", ".xml": "application/xml"}


class FileError(Exception):
    def __init__(self, words, status=400):
        super().__init__(words)
        self.status = status


def clean_name(name):
    """A name to show and to offer a download under: no folders, no control characters, not empty."""
    name = os.path.basename(str(name or "").replace("\\", "/")).strip()
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"|?*')[:120].strip(" .")
    return name or "file"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Files:
    def __init__(self, folder, most_total=TOTAL_MOST, keep_days=KEEP_DAYS):
        self.dir, self.most_total, self.keep_days = folder, most_total, keep_days
        self.keep = lambda: set()                    # set by the missions: the hashes a mission holds, which age never takes
        self._mu = threading.Lock()
        self._index = os.path.join(folder, "index.json")

    # ---- the index
    def _load(self):
        try:
            with open(self._index, encoding="utf-8") as fh:
                rows = json.load(fh)
            return {h: r for h, r in rows.items() if HASH.match(h) and os.path.isfile(self._path(h))}
        except (OSError, ValueError, AttributeError):
            return {}

    def _save(self, rows):
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        tmp = self._index + ".new"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        os.replace(tmp, self._index)

    def _path(self, digest):
        return os.path.join(self.dir, digest)

    # ---- what devices and the page ask
    def has(self, digest):
        return bool(HASH.match(str(digest or "").lower())) and str(digest).lower() in self._load()

    def get(self, digest):
        """(path, row) of a kept file, or None."""
        digest = str(digest or "").lower()
        row = self._load().get(digest) if HASH.match(digest) else None
        return (self._path(digest), row) if row else None

    def list(self, public_only=False, now=None):
        self.tidy(now)
        rows = sorted(self._load().values(), key=lambda r: -r["t"])
        return [r for r in rows if not public_only or r.get("tool") == "public"]

    def take(self, upload_path, name, said_hash="", creator_uid="", creator="", device="", keywords=(), now=None):
        """Keep an uploaded file (it is moved). Returns its row. The hash a device names must be the file's own."""
        size = os.path.getsize(upload_path)
        if size <= 0:
            raise FileError("That file is empty.")
        if size > FILE_MOST:
            raise FileError("That file is larger than this server keeps (%d MB at most)." % (FILE_MOST // 1048576), 413)
        digest = sha256_of(upload_path)
        said = str(said_hash or "").lower()
        if said and said != digest:
            raise FileError("The file that arrived is not the one that was announced (its SHA-256 differs).")
        name = clean_name(name)
        kept = self.keep()                           # asked before this shelf's own lock (the missions hold theirs while they read the shelf)
        with self._mu:
            rows = self._load()
            if digest not in rows and sum(r["size"] for h, r in rows.items() if h in kept) + size > self.most_total:
                raise FileError("The files that missions hold fill this server's share for TAK files: remove some from their missions first.", 507)
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            if digest not in rows:
                if shutil.disk_usage(self.dir).free < size + 512 * 1024 ** 2:
                    raise FileError("There is not enough free space on this server for that file.", 507)
                shutil.move(upload_path, self._path(digest))
                os.chmod(self._path(digest), 0o600)
            row = dict(rows.get(digest) or {}, hash=digest, name=name, size=size, t=now or time.time(), creator_uid=str(creator_uid or "")[:200], creator=str(creator or "")[:60],
                       device=str(device or "")[:60], keywords=[str(k)[:40] for k in list(keywords)[:10]], mime=MIME.get(os.path.splitext(name)[1].lower(), "application/octet-stream"))
            row.setdefault("tool", "private")
            rows[digest] = row
            self._prune(rows, now, kept)
            self._save(rows)
            return row

    def set_tool(self, digest, tool):
        """public: offered to every device in the server's list of packages. private: only to those sent its address."""
        digest = str(digest or "").lower()
        with self._mu:
            rows = self._load()
            if digest not in rows:
                raise FileError("There is no such file here.", 404)
            rows[digest]["tool"] = "public" if str(tool).strip().lower() == "public" else "private"
            self._save(rows)
            return rows[digest]

    def remove(self, digest):
        digest = str(digest or "").lower()
        if digest in self.keep():
            raise FileError("A mission holds that file: take it out of the mission first.", 409)
        with self._mu:
            rows = self._load()
            if digest not in rows:
                raise FileError("There is no such file here.", 404)
            del rows[digest]
            try:
                os.remove(self._path(digest))
            except OSError:
                pass
            self._save(rows)

    def tidy(self, now=None):
        kept = self.keep()
        with self._mu:
            rows = self._load()
            before = len(rows)
            self._prune(rows, now, kept)
            if len(rows) != before:
                self._save(rows)

    def _prune(self, rows, now=None, kept=frozenset()):
        """Old files go, then the oldest while the store is over its size; a file a mission holds (kept) goes neither
        way. Files on disk that the index does not know go too."""
        now = now or time.time()
        for h in [h for h, r in rows.items() if self.keep_days and r["t"] < now - self.keep_days * 86400 and h not in kept]:
            self._drop(rows, h)
        while sum(r["size"] for r in rows.values()) > self.most_total:
            loose = [h for h in rows if h not in kept]
            if not loose:
                break
            self._drop(rows, min(loose, key=lambda h: rows[h]["t"]))
        try:
            for f in os.listdir(self.dir):
                if HASH.match(f) and f not in rows:
                    os.remove(os.path.join(self.dir, f))
        except OSError:
            pass

    def _drop(self, rows, digest):
        rows.pop(digest, None)
        try:
            os.remove(self._path(digest))
        except OSError:
            pass

    def usage(self):
        rows = self._load()
        return {"files": len(rows), "bytes": sum(r["size"] for r in rows.values()), "most_bytes": self.most_total, "file_most": FILE_MOST, "keep_days": self.keep_days}
