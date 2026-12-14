"""A copy of everything that makes this install what it is, in one file, and putting it back.

In it: the database (accounts, radios, messages, nodes, routes, settings), the key that seals stored secrets, added
plugins, the radios' own backups and the transceiver settings file. Not in it: what can be made or fetched again
(place-name files, printed maps, map segments). THE FILE HOLDS KEYS AND PASSWORD HASHES: keep it like a key.
"""
import io, os, shutil, sqlite3, tarfile, tempfile, time

PARTS = ("secret.key", "sticks.json")
FOLDERS = ("plugins", "backups", "pictures", "lang")


def make(cfg, out_path):
    """Write the backup to out_path (a .tar.gz, readable by its owner only). The server may be running."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False, dir=cfg.data_dir)
    tmp.close()
    try:
        src, dst = sqlite3.connect(cfg.db_path), sqlite3.connect(tmp.name)
        with dst:
            src.backup(dst)                      # a clean copy even while the server writes
        src.close(); dst.close()
        fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh, tarfile.open(fileobj=fh, mode="w:gz") as tar:
            note = ("MeshFu backup created %s\n" % time.strftime("%Y-%m-%d %H:%M:%S")).encode()
            info = tarfile.TarInfo("BACKUP.txt"); info.size = len(note); info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(note))
            tar.add(tmp.name, "meshfu.db")
            for name in PARTS:
                if os.path.isfile(os.path.join(cfg.data_dir, name)):
                    tar.add(os.path.join(cfg.data_dir, name), name)
            for folder in FOLDERS:
                base = os.path.join(cfg.data_dir, folder)
                for root, _dirs, files in os.walk(base):
                    for f in sorted(files):
                        full = os.path.join(root, f)
                        tar.add(full, os.path.relpath(full, cfg.data_dir))
    finally:
        os.remove(tmp.name)
    return out_path


def restore(cfg, in_path, replace=False):
    """Put a backup back into the data folder. The server must not be running. Returns the names written."""
    if os.path.exists(cfg.db_path) and not replace:
        raise ValueError("This data folder already contains an installation. Use --replace to overwrite it (stop the server first).")
    os.makedirs(cfg.data_dir, exist_ok=True)
    done = []
    with tarfile.open(in_path, "r:gz") as tar:
        names = tar.getnames()
        if "meshfu.db" not in names:
            raise ValueError("This is not a MeshFu backup file.")
        for m in tar.getmembers():
            n = m.name
            ok = m.isfile() and (n == "meshfu.db" or n in PARTS or any(n.startswith(f + "/") for f in FOLDERS)) and ".." not in n.split("/") and not n.startswith("/")
            if not ok:
                continue
            dest = os.path.join(cfg.data_dir, n)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            fd = os.open(dest + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh, tar.extractfile(m) as src:
                shutil.copyfileobj(src, fh, 1 << 20)                # in pieces: a large database need not fit in memory
            os.replace(dest + ".new", dest)
            done.append(n)
    for extra in ("meshfu.db-wal", "meshfu.db-shm"):          # leftovers of the old database would spoil the new one
        if os.path.exists(os.path.join(cfg.data_dir, extra)):
            os.remove(os.path.join(cfg.data_dir, extra))
    return done
