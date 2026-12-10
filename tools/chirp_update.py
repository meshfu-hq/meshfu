#!/usr/bin/env python3
"""Weekly CHIRP update for the Handheld radios plugin: check CHIRP, pack its radio drivers, test, publish.

    python3 tools/chirp_update.py [--force] [--no-push]

1. Asks CHIRP's official repository (github.com/kk7ds/chirp) for its newest commit. Nothing new: stops.
2. Downloads that commit and packs CHIRP's `chirp/` package (drivers, radio definitions and the core they need,
   without the desktop interface, its translations and icons) with a manifest (commit, date, sha256, models).
3. Runs the Handheld radios plugin's tests against the pack (handhelds/tests/test_handhelds.py in the plugin
   repository, with MESHFU_CHIRP_PACK set), which read and write CHIRP's sample radio images. Any failure stops here:
   nothing is published.
4. Publishes the pack and manifest as the release "chirp-pack" of the MeshFu repository (its files are replaced
   each time, so the repository's history does not grow), and commits the new pin to the plugin repository
   (handhelds/server/handhelds_pin.json) and to the release copy of MeshFu (meshfu/handhelds_pin.json, which MeshFu
   0.98 reads), pushing the release copy.

Everything it does is logged to stdout; run it from cron. Exit status: 0 published or nothing new, 1 failed.
Settings (environment): MESHFU_SRC (default: this repository), MESHFU_RELEASE (the copy that is pushed),
MESHFU_REPO (owner/name on GitHub), MESHFU_PYTHON (the Python with MeshFu's test dependencies), MESHFU_PLUGINS_SRC
(the plugin repository; default: meshfu-plugins beside this repository).
"""
import hashlib, io, json, os, shutil, subprocess, sys, tarfile, tempfile, time, urllib.request

UPSTREAM = "kk7ds/chirp"
AGENT = "MeshFu-chirp-update/1.0 (+https://meshfu.com)"
SRC = os.environ.get("MESHFU_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE = os.environ.get("MESHFU_RELEASE", "")
REPO = os.environ.get("MESHFU_REPO", "meshfu-hq/meshfu")
PYTHON = os.environ.get("MESHFU_PYTHON") or os.path.join(SRC, ".venv", "bin", "python")
PIN = os.path.join("meshfu", "handhelds_pin.json")                          # in MeshFu 0.98's release copy
PLUGINS = os.environ.get("MESHFU_PLUGINS_SRC") or os.path.join(os.path.dirname(SRC), "meshfu-plugins")
PLUGIN_PIN = os.path.join("handhelds", "server", "handhelds_pin.json")          # in the plugin repository
LEAVE_OUT = ("wxui", "locale", "share")              # the desktop program only
GIT = ["git", "-c", "user.name=arugulax", "-c", "user.email=arugulax@users.noreply.github.com"]


def log(msg):
    print("%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    return data if binary else json.loads(data)


def current_pin():
    try:
        return json.load(open(os.path.join(PLUGINS, PLUGIN_PIN)))
    except (OSError, ValueError):
        return {}


def make_pack(commit, date, work):
    """Download the commit, pack chirp/ without the desktop parts. Returns (pack path, manifest)."""
    raw = get("https://github.com/%s/archive/%s.tar.gz" % (UPSTREAM, commit), binary=True)
    upstream_sha = hashlib.sha256(raw).hexdigest()
    src = tarfile.open(fileobj=io.BytesIO(raw))
    top = "%s-%s/chirp/" % (UPSTREAM.split("/")[1], commit)
    name = "chirp-%s.tar.gz" % commit[:7]
    path = os.path.join(work, name)
    files = 0
    with tarfile.open(path, "w:gz") as out:
        for m in src.getmembers():
            if not m.name.startswith(top) or not (m.isfile() or m.isdir()):
                continue
            rel = m.name[len(top):]
            if rel.split("/")[0] in LEAVE_OUT or "/__pycache__" in "/" + rel or ".." in rel.split("/"):
                continue
            m.name, m.uid, m.gid, m.uname, m.gname, m.mtime = "chirp/" + rel if rel else "chirp", 0, 0, "", "", 0
            out.addfile(m, src.extractfile(m) if m.isfile() else None)
            files += m.isfile()
    data = open(path, "rb").read()
    return path, {"commit": commit, "date": date, "pack": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                  "files": files, "upstream": "https://github.com/%s/commit/%s" % (UPSTREAM, commit), "upstream_sha256": upstream_sha,
                  "license": "GPL-3.0 (CHIRP)"}


def test(pack_path, manifest, work):
    """MeshFu's handheld tests against the pack. Returns the number of radio models, or raises."""
    unpack = os.path.join(work, "unpacked")
    os.makedirs(unpack)
    with tarfile.open(pack_path) as t:
        t.extractall(unpack, filter="data")
    env = dict(os.environ, MESHFU_CHIRP_PACK=unpack)
    r = subprocess.run([PYTHON, "-m", "pytest", "-q", os.path.join("handhelds", "tests", "test_handhelds.py")], cwd=PLUGINS, env=env, capture_output=True, text=True, timeout=900)
    tail = (r.stdout or "").strip().splitlines()[-1:] or ["(no output)"]
    log("tests: " + tail[0])
    if r.returncode != 0 or " skipped" in tail[0]:
        raise RuntimeError("the handheld tests did not all pass against this CHIRP; nothing published:\n" + (r.stdout or "")[-3000:])
    out = subprocess.run([PYTHON, "-I", os.path.join(PLUGINS, "handhelds", "server", "handhelds_worker.py")], input=json.dumps({"job": "models", "chirp_path": unpack}),
                         capture_output=True, text=True, timeout=300)
    models = json.loads(out.stdout.strip().splitlines()[-1])["done"]["models"]
    return len(models)


def publish(pack_path, manifest, work):
    man_path = os.path.join(work, "manifest.json")
    json.dump(manifest, open(man_path, "w"), indent=1)
    notes = "CHIRP radio drivers for MeshFu's Handheld radios plugin, from %s (%s), %d radio models. Tested by tools/chirp_update.py." % (
        manifest["commit"][:7], manifest["date"][:10], manifest["models"])
    have = subprocess.run(["gh", "release", "view", "chirp-pack", "-R", REPO], capture_output=True, text=True).returncode == 0
    if not have:
        subprocess.run(["gh", "release", "create", "chirp-pack", "-R", REPO, "--title", "CHIRP radio drivers", "--notes", notes, "--latest=false"], check=True, capture_output=True)
    else:
        subprocess.run(["gh", "release", "edit", "chirp-pack", "-R", REPO, "--notes", notes], check=True, capture_output=True)
        for a in json.loads(subprocess.run(["gh", "release", "view", "chirp-pack", "-R", REPO, "--json", "assets"], capture_output=True, text=True, check=True).stdout)["assets"]:
            if a["name"] != manifest["pack"] and a["name"] != "manifest.json":
                subprocess.run(["gh", "release", "delete-asset", "chirp-pack", a["name"], "-R", REPO, "-y"], capture_output=True)
    subprocess.run(["gh", "release", "upload", "chirp-pack", pack_path, man_path, "-R", REPO, "--clobber"], check=True, capture_output=True)
    log("published release chirp-pack: %s and manifest.json" % manifest["pack"])


def commit_pin(manifest, push):
    pin = {k: manifest[k] for k in ("commit", "date", "pack", "sha256", "models", "upstream_sha256", "tested")}
    for repo, where in [(PLUGINS, PLUGIN_PIN)] + ([(RELEASE, PIN)] if RELEASE else []):
        with open(os.path.join(repo, where), "w") as f:
            json.dump(pin, f, indent=1)
            f.write("\n")
        subprocess.run(GIT + ["-C", repo, "add", where], check=True)
        if subprocess.run(["git", "-C", repo, "diff", "--cached", "--quiet"]).returncode != 0:
            subprocess.run(GIT + ["-C", repo, "commit", "-q", "-m", "Handheld radios: CHIRP radio drivers from %s (%s), %d models" % (
                manifest["commit"][:7], manifest["date"][:10], manifest["models"]), "--", where], check=True)
    if RELEASE and push:
        subprocess.run(["git", "-C", RELEASE, "push", "-q", "origin", "HEAD"], check=True)
        log("pushed the pin to %s" % REPO)


def main():
    force, push = "--force" in sys.argv, "--no-push" not in sys.argv
    head = get("https://api.github.com/repos/%s/commits/master" % UPSTREAM)
    commit, date = head["sha"], head["commit"]["committer"]["date"]
    if current_pin().get("commit") == commit and not force:
        log("CHIRP has nothing new (%s, %s)" % (commit[:7], date))
        return 0
    log("CHIRP %s (%s): packing" % (commit[:7], date))
    work = tempfile.mkdtemp(prefix="chirp-update-")
    try:
        pack_path, manifest = make_pack(commit, date, work)
        manifest["models"] = test(pack_path, manifest, work)
        manifest["tested"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if push:
            publish(pack_path, manifest, work)
        commit_pin(manifest, push)
        log("done: %s, %d models, %d bytes" % (manifest["pack"], manifest["models"], manifest["bytes"]))
        return 0
    except Exception as e:
        log("FAILED: %s" % e)
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
