#!/usr/bin/env python3
"""MeshFu's device helper, on the machine that runs MeshFu's container (installed by install.sh; Linux, Standard setup).

A container cannot widen its own access to the machine's devices: that is set when the container is made. So the
Devices card in MeshFu (Settings, Server) asks this helper, and the helper does it:

  MeshFu writes      <install>/data/host/request.json   {"id": "...", "devices": ["usb-serial", "serial", ...]}
  systemd starts     this program ("apply"), as root, when that file changes (meshfu-devices.path)
  this program       checks the request against the fixed list below, writes <install>/compose.devices.yaml (the
                     container's device rules, nothing else), makes sure .env names that file in COMPOSE_FILE, runs
                     "docker compose up -d" in <install> (MeshFu restarts with the new rules), and writes the outcome
                     to <install>/host/status.json, which MeshFu sees read-only at /host
What it never does, whatever is asked: make the container privileged, hand it the Docker socket, add capabilities, or
touch anything but the two files above and its own status. The device kinds are a fixed list of character-device
rules; anything else in a request is refused. At most one change a minute.

  meshfu-devices.py init  <install> [kinds...]   write the files for the kinds given (the installer, before the first start)
  meshfu-devices.py apply <install>              take the request, if there is a new one
  meshfu-devices.py status <install>             print the status
Standard library only.
"""
import json, os, re, stat, subprocess, sys, tempfile, time

KINDS = {                                        # kind -> character-device rules (docker's device_cgroup_rules)
    "usb-serial": ["c 188:* rmw", "c 166:* rmw"],                        # USB serial radios: ttyUSB, ttyACM
    "serial": ["c 4:64 rmw", "c 4:65 rmw", "c 4:66 rmw", "c 4:67 rmw",   # the computer's own serial ports ttyS0-3 (never 4:*, the consoles)
               "c 204:* rmw"],                                           # a Raspberry Pi's serial port (ttyAMA)
    "bluetooth-serial": ["c 216:* rmw"],                                 # Bluetooth serial ports (rfcomm)
    "usb": ["c 189:* rmw"],                                              # every USB device (/dev/bus/usb): SDR receivers and the like
}
ALWAYS = ("usb-serial",)                         # the Standard setup has these anyway
REQUEST_MOST, EVERY_S = 4096, 60
DOCKER = os.environ.get("MESHFU_HELPER_DOCKER", "docker").split()


def _write(path, text, mode=0o644):
    """Write a file whole or not at all: a new file beside it, then renamed over it (a link planted there is replaced,
    never followed)."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".new-", dir=folder)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _setup(install):
    """standard, or full (the container is privileged already: every device is there)."""
    try:
        text = open(os.path.join(install, "compose.yaml")).read()
    except OSError:
        return "unknown"
    return "full" if re.search(r"^\s*privileged:\s*true", text, re.M) else "standard"


def status(install):
    try:
        with open(os.path.join(install, "host", "status.json")) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _save_status(install, current, last=None):
    s = {"version": 1, "kinds": list(KINDS), "always": list(ALWAYS), "current": current, "setup": _setup(install), "t": time.time(),
         "last": last if last is not None else status(install).get("last")}
    _write(os.path.join(install, "host", "status.json"), json.dumps(s, indent=1) + "\n")
    return s


def _devices_file(install, kinds):
    rules = [r for k in KINDS if k in kinds for r in KINDS[k]]
    text = ("# Written by meshfu-devices.py (MeshFu's device helper): the devices MeshFu's container may use, as chosen\n"
            "# on MeshFu's Devices card. Kept with compose.yaml through COMPOSE_FILE in .env. Edit with care.\n"
            "services:\n  meshfu:\n    device_cgroup_rules:\n" + "".join('      - "%s"\n' % r for r in rules) +
            "    volumes:\n      - ./host:/host:ro                         # what this helper reports, read-only for MeshFu\n")
    _write(os.path.join(install, "compose.devices.yaml"), text)
    env = os.path.join(install, ".env")
    lines = open(env).read().splitlines() if os.path.isfile(env) else []
    found = False
    for i, line in enumerate(lines):
        if line.startswith("COMPOSE_FILE="):
            files = [f for f in line.split("=", 1)[1].split(":") if f]
            if "compose.devices.yaml" not in files:
                files.append("compose.devices.yaml")
            lines[i], found = "COMPOSE_FILE=" + ":".join(files), True
    if not found:
        lines.append("COMPOSE_FILE=compose.yaml:compose.devices.yaml")
    _write(env, "\n".join(lines) + "\n")


def _clean(kinds):
    if not isinstance(kinds, list) or len(kinds) > len(KINDS) or any(k not in KINDS for k in kinds):
        raise ValueError("Only these kinds of devices can be asked for: %s." % ", ".join(KINDS))
    return [k for k in KINDS if k in kinds or k in ALWAYS]


def init(install, kinds):
    kinds = _clean(kinds)
    _devices_file(install, kinds)
    return _save_status(install, kinds)


def _read_request(install):
    """The request MeshFu wrote, read without following a link and only when it is a small plain file."""
    path = os.path.join(install, "data", "host", "request.json")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > REQUEST_MOST:
            raise ValueError("The request is not a small plain file.")
        data = os.read(fd, REQUEST_MOST + 1)
    finally:
        os.close(fd)
    req = json.loads(data.decode("utf-8"))
    if not isinstance(req, dict) or not re.fullmatch(r"[A-Za-z0-9-]{1,64}", str(req.get("id") or "")):
        raise ValueError("The request has no proper id.")
    return req


def apply(install):
    s = status(install)
    try:
        req = _read_request(install)
    except (ValueError, UnicodeDecodeError) as e:
        return _save_status(install, s.get("current") or list(ALWAYS), {"id": "", "ok": False, "message": str(e), "t": time.time()})
    if req is None or req["id"] == (s.get("last") or {}).get("id"):
        return s                                 # nothing new
    last = s.get("last") or {}
    if time.time() - float(last.get("t") or 0) < EVERY_S:
        return _save_status(install, s.get("current") or list(ALWAYS), {"id": req["id"], "ok": False, "t": time.time(),
                            "message": "Only one change a minute: ask again in a minute."})
    if _setup(install) == "full":
        return _save_status(install, list(KINDS), {"id": req["id"], "ok": True, "t": time.time(),
                            "message": "This is the Full setup: MeshFu's container already has every device."})
    try:
        kinds = _clean(req.get("devices"))
    except ValueError as e:
        return _save_status(install, s.get("current") or list(ALWAYS), {"id": req["id"], "ok": False, "message": str(e), "t": time.time()})
    _devices_file(install, kinds)
    _save_status(install, s.get("current") or list(ALWAYS), {"id": req["id"], "ok": None, "message": "MeshFu is being restarted with the new devices.", "t": time.time()})
    try:
        r = subprocess.run(DOCKER + ["compose", "up", "-d"], cwd=install, capture_output=True, text=True, timeout=300)
        ok, why = r.returncode == 0, (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
    except (OSError, subprocess.TimeoutExpired) as e:
        ok, why = False, [str(e)]
    if ok:
        return _save_status(install, kinds, {"id": req["id"], "ok": True, "message": "Done: MeshFu was restarted with the new devices.", "t": time.time()})
    return _save_status(install, s.get("current") or list(ALWAYS), {"id": req["id"], "ok": False, "t": time.time(),
                        "message": "MeshFu could not be restarted with the new devices: %s" % why[0][:200]})


def main(argv):
    if len(argv) < 3 or argv[1] not in ("init", "apply", "status"):
        sys.exit("Usage: meshfu-devices.py init|apply|status <install folder> [kinds...]")
    install = os.path.abspath(argv[2])
    if not os.path.isfile(os.path.join(install, "compose.yaml")):
        sys.exit("%s is not a MeshFu install folder (no compose.yaml)." % install)
    if argv[1] == "init":
        out = init(install, argv[3:] or list(ALWAYS))
    elif argv[1] == "apply":
        out = apply(install)
    else:
        out = status(install)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv)
