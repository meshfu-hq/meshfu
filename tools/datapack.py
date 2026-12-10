"""Make a data pack (.mfdata): signed data for MeshFu installs without internet (meshfu/services/datapacks.py).

    python3 tools/datapack.py --key KEYFILE --out dist translation --id translation-es --name "Spanish and English" --langs es
    python3 tools/datapack.py --key KEYFILE --out dist images --id images-voice-video --name "Voice and video servers" \
        --image mumblevoip/mumble-server:latest --image bluenviron/mediamtx:latest-ffmpeg [--machine arm64]
    python3 tools/datapack.py --key KEYFILE --out dist images --id images-opentakserver --name OpenTAKServer \
        --image meshfu/opentakserver:1.8.3 --image docker:cli --file opentakserver-project.tar.gz=PATH

Each pack is a folder with pack.json, the files and SIGNATURES (every file's SHA-256, signed with the project's key,
the same form as a plugin's), packed as a tar. The tool also writes data-packs.json beside it, the list MeshFu reads
from a pack store or the project's "data-packs" release. Translation models come from the Argos index (the same
models and fallback the Translate plugin uses; their licenses allow sharing them). The key is never printed.
"""
import argparse, datetime, hashlib, importlib.util, json, os, shutil, subprocess, sys, tarfile, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def translation(a, stage):
    """Fetch the models between English and each language, both ways, with the Translate plugin's own code."""
    src = os.path.join(a.plugins, "translate", "server", "translate.py")
    spec = importlib.util.spec_from_file_location("mf_translate", src)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tmp = tempfile.mkdtemp(prefix="models-")
    try:
        mod.Translate(tmp).fetch(a.langs.split(","), say=lambda m: print("  " + m))
        files = []
        for f in sorted(os.listdir(os.path.join(tmp, "downloads"))):
            if f.endswith(".argosmodel"):
                shutil.copyfile(os.path.join(tmp, "downloads", f), os.path.join(stage, f))
                files.append(f)
        if not files:
            raise SystemExit("No models were fetched.")
        return files, "any"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def images(a, stage):
    files = []
    plat = {"x86_64": "linux/amd64", "arm64": "linux/arm64"}[a.machine]
    for image in a.image or []:
        name = image.replace("/", "_").replace(":", "_") + ".tar"
        print("  saving " + image)
        if a.pull:
            subprocess.run(a.docker + ["pull", "--platform", plat, image], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(a.docker + ["save", "-o", os.path.join(stage, name), image], check=True)
        files.append(name)
    for spec in a.file or []:
        name, _, path = spec.partition("=")
        if not path or "/" in name:
            raise SystemExit("--file takes NAME=PATH")
        shutil.copyfile(path, os.path.join(stage, name))
        files.append(name)
    return files, a.machine


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True, help="the project's signing key (PEM); never printed")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "data-packs"))
    ap.add_argument("--plugins", default=os.path.join(os.path.dirname(ROOT), "meshfu-plugins"))
    sub = ap.add_subparsers(dest="kind", required=True)
    for k in ("translation", "images"):
        p = sub.add_parser(k)
        p.add_argument("--id", required=True)
        p.add_argument("--name", required=True)
        p.add_argument("--version", default=datetime.date.today().strftime("%Y.%m.%d"))
        p.add_argument("--about", default="")
    sub.choices["translation"].add_argument("--langs", required=True, help="languages paired with English, comma-separated (es,fr)")
    im = sub.choices["images"]
    im.add_argument("--image", action="append")
    im.add_argument("--file", action="append", help="NAME=PATH: a file kept for the installer (the OpenTAKServer project archive)")
    im.add_argument("--machine", default="x86_64", choices=("x86_64", "arm64"))
    im.add_argument("--pull", action="store_true", help="pull each image for the machine first")
    im.add_argument("--docker", default="docker", help="the container command (for example 'sudo -n docker')")
    a = ap.parse_args()
    if a.kind == "images":
        a.docker = a.docker.split()
    sys.path.insert(0, ROOT)
    from meshfu.plugin_host import package as P

    stage = tempfile.mkdtemp(prefix="datapack-")
    try:
        files, machine = (translation if a.kind == "translation" else images)(a, stage)
        meta = {"pack": 1, "id": a.id, "name": a.name, "kind": a.kind, "version": a.version, "made": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                "about": a.about, "machine": machine, "files": [{"name": f, "bytes": os.path.getsize(os.path.join(stage, f))} for f in files]}
        with open(os.path.join(stage, "pack.json"), "w") as fh:
            json.dump(meta, fh, indent=1)
        P.sign_folder(stage, open(a.key, "rb").read())
        os.makedirs(a.out, exist_ok=True)
        name = "%s-%s%s.mfdata" % (a.id, a.version, "" if machine == "any" else "-" + machine)
        path = os.path.join(a.out, name)
        with tarfile.open(path, "w") as t:                  # most of it is already compressed (models, image layers)
            for f in sorted(os.listdir(stage)):
                t.add(os.path.join(stage, f), f)
        listing = os.path.join(a.out, "data-packs.json")
        rows = json.load(open(listing)) if os.path.isfile(listing) else []
        rows = [r for r in rows if not (r["id"] == a.id and r.get("machine", "any") == machine)] + [
            {"id": a.id, "name": a.name, "kind": a.kind, "version": a.version, "about": a.about, "machine": machine, "file": name, "bytes": os.path.getsize(path), "sha256": sha(path)}]
        with open(listing, "w") as fh:
            json.dump(rows, fh, indent=1)
        print("%s (%d MB)" % (path, os.path.getsize(path) // 1048576))
    finally:
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    main()
