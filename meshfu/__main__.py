"""meshfu            run the server
meshfu break-glass [--role operator|admin] [--minutes N]   generate a one-time emergency sign-in code (run on the server itself)
meshfu add-admin NAME         create an administrator account (prompts for the password)
meshfu migrate [STEP]         migrate the database to a schema step (default: the latest)
meshfu import-multimesh DIR   import a Multimesh data folder into a new installation (the folder is not modified)
meshfu places fetch us|world  fetch and import place-name files (us: Census Gazetteer; world: GeoNames cities)
meshfu places add FILE        import a place-name file already on this machine (.txt or .zip, either format)
meshfu places bounds XX       fetch the municipal boundaries of one US administrative division (VT, NY...), so a position's municipality is named exactly
meshfu places                 show which place names are stored
meshfu translate fetch LANG...  fetch translation models to and from English (for example: es fr) for the Translation plugin
meshfu translate add FILE     install a translation model file already on this machine (.argosmodel)
meshfu translate              show which translation models are installed
meshfu backup FILE            back up this entire installation to one file (it contains keys: keep it safe)
meshfu restore FILE [--replace]   restore a backup (stop the server first)"""
import argparse, getpass, os, sys

from .config import from_env


def plugin_module(pid, name, cfg):
    """(Translate, TranslateError) from the installed Translation plugin's server part (MeshFu's own plugin folders)."""
    import glob, importlib.util
    roots = [d for d in (cfg.plugins or os.environ.get("MESHFU_PLUGINS", "")).split(":") if d] + [os.path.join(cfg.data_dir, "plugins")]
    for root in roots:
        for f in sorted(glob.glob(os.path.join(root, pid, "server", name + ".py")) + glob.glob(os.path.join(root, pid, "*", "server", name + ".py")), reverse=True):
            spec = importlib.util.spec_from_file_location("meshfu_plugin_%s_%s" % (pid, name), f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.Translate, mod.TranslateError
    sys.exit("The Translation plugin is not installed on this server.")


def hold_folder(cfg):
    """The data folder's server.lock, held (fcntl, released when the process ends), or exit when it cannot be held: one
    server per data folder, and nothing replaces its database while a server has it open."""
    import fcntl
    os.makedirs(cfg.data_dir, exist_ok=True)
    try:
        guard = open(os.path.join(cfg.data_dir, "server.lock"), "a")
    except OSError as e:
        sys.exit("MeshFu cannot write to its data folder (%s): %s. If it was last run as another user (in a container, say), give the folder back to this one." % (cfg.data_dir, e.strerror or e))
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("A MeshFu server is running on this data folder (%s). Stop it first." % cfg.data_dir)
    return guard


def plugin_folder(cfg, pid):
    return os.path.join(cfg.data_dir, "plugin-data", pid)


def main(argv=None):
    try:                                 # kill -USR2: every thread's stack to the log, to see where a slow server waits
        import faulthandler, signal
        faulthandler.register(signal.SIGUSR2, all_threads=True)
    except (AttributeError, ValueError, RuntimeError):
        pass
    ap = argparse.ArgumentParser(prog="meshfu", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    g = sub.add_parser("break-glass")
    g.add_argument("--role", default="operator", choices=("operator", "admin"))
    g.add_argument("--minutes", type=int, default=30)
    a = sub.add_parser("add-admin")
    a.add_argument("name")
    m = sub.add_parser("migrate")
    m.add_argument("step", nargs="?", type=int)
    i = sub.add_parser("import-multimesh")
    i.add_argument("folder")
    pl = sub.add_parser("places")
    pl.add_argument("what", nargs="?", choices=("fetch", "add", "bounds"))
    pl.add_argument("arg", nargs="?")
    tr = sub.add_parser("translate")
    tr.add_argument("what", nargs="?", choices=("fetch", "add"))
    tr.add_argument("args", nargs="*")
    bk = sub.add_parser("backup")
    bk.add_argument("file")
    pg = sub.add_parser("plugins", help="install plugin files (.mfp) or a Super pack (.tar), each checked before it is unpacked")
    pg.add_argument("what", choices=("install",))
    pg.add_argument("files", nargs="+")
    pg.add_argument("--into", default="", help="unpack here (for example the image's own plugins folder) in place of <data folder>/plugins")
    pg.add_argument("--official-only", action="store_true", help="refuse anything not signed with the project's key")
    dp = sub.add_parser("packs", help="check data packs (.mfdata) and add them to this machine's store, ready to install from the page with no internet")
    dp.add_argument("what", choices=("add",))
    dp.add_argument("files", nargs="+")
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.add_argument("--replace", action="store_true")
    args = ap.parse_args(argv)
    cfg = from_env()

    if args.cmd == "places":
        from .services.places import Places, SOURCES
        places = Places(cfg.data_dir)
        try:
            if args.what == "fetch":
                if args.arg not in SOURCES:
                    sys.exit("Specify a source: " + " or ".join(SOURCES))
                print("%d places added (%s)." % (places.fetch(args.arg), SOURCES[args.arg][1]))
            elif args.what == "add":
                if not args.arg:
                    sys.exit("Specify a file.")
                print("%d places added." % places.add_file(args.arg))
            elif args.what == "bounds":
                from .services.places import BOUNDS_CREDIT, DIVISIONS
                code = (args.arg or "").upper()
                if code not in DIVISIONS:
                    sys.exit("Specify an administrative division by its two letters: " + " ".join(sorted(DIVISIONS)))
                print("%d boundaries kept for %s (%s)." % (places.fetch_bounds(code), DIVISIONS[code][1], BOUNDS_CREDIT))
        except (OSError, ValueError, StopIteration) as e:
            sys.exit("Failed: %s" % e)
        st = places.status()
        print("%d places stored%s" % (st["places"], "".join("\n  %s: %d%s" % (x["name"], x["rows"], (" (" + x["credit"] + ")") if x["credit"] else "") for x in st["sources"])))
        if st.get("bounds"):
            print("municipal boundaries: " + ", ".join("%s (%d)" % (b["admin"], b["areas"]) for b in st["bounds"]))
        return

    if args.cmd == "translate":
        Translate, TranslateError = plugin_module("translate", "translate", cfg)
        t = Translate(plugin_folder(cfg, "translate"))                    # the Translation plugin's own folder
        try:
            if args.what == "fetch":
                if not args.args:
                    sys.exit("Give one or more language codes, for example: es fr")
                print("Installed: " + ", ".join("%s to %s" % p for p in t.fetch(args.args)))
            elif args.what == "add":
                if not args.args:
                    sys.exit("Specify a model file.")
                print("Installed: %s to %s" % t.add_file(args.args[0]))
        except (OSError, TranslateError) as e:
            sys.exit("Failed: %s" % e)
        st = t.status()
        print("Engine %s. Models: %s" % ("installed" if st["engine"] else "NOT installed (pip install ctranslate2 sentencepiece py3langid)", ", ".join(p["name"] for p in st["pairs"]) or "none"))
        return

    if args.cmd == "packs":
        import hashlib, json as _json, shutil, tarfile, tempfile
        from .services.datapacks import verify, PackError, _sha
        store_dir = os.path.join(cfg.data_dir, "plugin-store")
        os.makedirs(store_dir, exist_ok=True)
        listing = os.path.join(store_dir, "data-packs.json")
        rows = _json.load(open(listing)) if os.path.isfile(listing) else []
        bad = 0
        for f in args.files:
            work = tempfile.mkdtemp(prefix="pack-check-")
            try:
                with tarfile.open(f) as t:
                    t.extractall(work, filter="data")
                meta = verify(work)
            except (PackError, tarfile.TarError, OSError) as e:
                print("%s: refused (%s)" % (f, e)); bad += 1
                continue
            finally:
                shutil.rmtree(work, ignore_errors=True)
            name = "%s-%s.mfdata" % (meta["id"], meta.get("version", ""))
            shutil.copyfile(f, os.path.join(store_dir, name))
            rows = [r for r in rows if r.get("id") != meta["id"]] + [{"id": meta["id"], "name": meta.get("name") or meta["id"], "kind": meta["kind"],
                    "version": meta.get("version", ""), "about": meta.get("about", ""), "machine": meta.get("machine", "any"), "file": name,
                    "bytes": os.path.getsize(f), "sha256": _sha(f)}]
            print("%s: %s %s added; install it under Plugins, Data packs." % (f, meta.get("name") or meta["id"], meta.get("version", "")))
        with open(listing, "w") as fh:
            _json.dump(rows, fh, indent=1)
        sys.exit(1 if bad else 0)

    if args.cmd == "plugins":
        import io as _io, tarfile
        from .plugin_host import package as P
        into = args.into or os.path.join(cfg.data_dir, "plugins")
        os.makedirs(into, exist_ok=True)
        done, bad = [], []

        def one(name, data):
            try:
                info = P.unpack(data, into)
            except P.PackageError as e:
                bad.append("%s: %s" % (name, e))
                return
            if args.official_only and info.get("trust") != "official":
                import shutil
                shutil.rmtree(info["folder"], ignore_errors=True)
                bad.append("%s: not signed with the project's key" % name)
                return
            done.append("%s %s (%s)" % (info["manifest"]["id"], info["manifest"]["version"], info.get("trust")))
        for f in args.files:
            if f.endswith(".tar"):
                with tarfile.open(f) as t:
                    for m in t.getmembers():
                        if m.isfile() and m.name.endswith(".mfp") and "/" not in m.name:
                            one(m.name, t.extractfile(m).read())
            else:
                one(os.path.basename(f), open(f, "rb").read())
        for d in done:
            print("installed " + d)
        for b in bad:
            print("REFUSED " + b, file=sys.stderr)
        sys.exit(1 if bad else 0)

    if args.cmd in ("backup", "restore"):
        from .core import backup
        try:
            if args.cmd == "backup":
                print("Backup written to %s. It contains keys and password hashes: protect it like a key." % backup.make(cfg, args.file))
            else:
                guard = hold_folder(cfg)  # noqa: F841  (replacing the database under a running server would spoil it)
                print("Restored: " + ", ".join(backup.restore(cfg, args.file, args.replace)))
        except (OSError, ValueError) as e:
            sys.exit(str(e))
        return

    if args.cmd == "import-multimesh":
        from .core.store import Store
        from .importer import import_multimesh
        try:
            done = import_multimesh(Store(cfg.db_path), args.folder)
        except ValueError as e:
            sys.exit(str(e))
        print("Imported: " + ", ".join("%d %s" % (n, k) for k, n in done.items()))
        return

    if args.cmd in ("break-glass", "add-admin", "migrate"):
        from .core.auth import Auth, AuthError
        from .core.store import Store
        store = None
        try:
            if args.cmd != "migrate":
                store = Store(cfg.db_path)
            if args.cmd == "break-glass":
                code = Auth(store).glass_issue(args.role, args.minutes, by="console:" + getpass.getuser())
                print("Emergency sign-in code (works once, within 15 minutes; gives %s for %d minutes):\n\n    %s\n\n"
                      "The creation and use of this code are recorded in the audit log for the administrators." % (args.role, args.minutes, code))
            elif args.cmd == "add-admin":
                pw = getpass.getpass("Password for %s: " % args.name)
                Auth(store).add_account(args.name, "admin", pw, by="console:" + getpass.getuser())
                print("Administrator %s added." % args.name)
            else:
                store = Store(cfg.db_path)
                store.migrate(args.step)
                print("Database at schema step %d." % store.version())
        except AuthError as e:
            sys.exit(str(e))
        return

    import uvicorn
    from .api.app import create_app
    if cfg.tls == "self" and not cfg.tls_cert:
        from .core import webcert
        cfg.tls_cert, cfg.tls_key, _ca = webcert.ensure(cfg.data_dir, cfg.host, cfg.tls_names)
    # one server per data folder: a second one on the same database (the same folder started twice, by hand and by a
    # container, say) would have both writing it and both holding the radios
    guard = hold_folder(cfg)  # noqa: F841  (held while the server runs)
    from .core import ports
    cfg.port = ports.choose(cfg.host, cfg.port, cfg.port_second)
    ports.note(cfg.data_dir, cfg.port)
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, ssl_certfile=cfg.tls_cert or None, ssl_keyfile=cfg.tls_key or None, log_level="info",
                ws_per_message_deflate=False,       # live events are small: compressing each one for every open page cost more than it saved
                timeout_graceful_shutdown=10)       # a stop does not wait for ever on pages that stay open


if __name__ == "__main__":
    main()
