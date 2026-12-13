"""Devices check: what MeshFu can reach of the computer it runs on, read without disturbing anything.

Rows of {kind, name, state, detail, fix}: kind is serial, bluetooth, modem, gps, printer, docker or sdr;
state is "ok" (reachable), "no" (should be reachable and is not, with what to do) or "info" (nothing to fix, or not
tried). Serial ports are listed, not opened: opening one can restart some radio boards, so a port a radio here uses
shows that radio's own state, and a free one is left for when a radio is added on it.

How MeshFu reaches each: serial radios, satellite modems and programming cables through /dev (USB serial ttyUSB and
ttyACM, Bluetooth serial rfcomm, a Raspberry Pi's ttyAMA); Bluetooth radios through BlueZ, and the SMS modem and a
modem's position through ModemManager, both over the computer's system message bus (D-Bus); GPS through gpsd at the
address set under Settings, Location, or an NMEA device; printers through CUPS (its socket, or CUPS_SERVER); Docker
through its socket (the Full setup only); SDR receivers through a decoder program: one MeshFu runs itself with an
RTL-SDR it may open (Wireless sensors, Weather radio alerts), or one on the network.
In a container each needs something given to it (docs/CONTAINER.md); the fixes say what.
"""
import asyncio, grp, json, os, re, shutil, time

from .location import in_container, not_allowed, own_network, parse_mmcli, the_computer

BUS = "/run/dbus/system_bus_socket"
CUPS_SOCK = "/run/cups/cups.sock"
SERIAL_PREFIXES = ("ttyUSB", "ttyACM", "ttyAMA", "rfcomm")
SDR_IDS = {"0bda:2838": "RTL-SDR (RTL2832U)", "0bda:2832": "RTL-SDR (RTL2832U)", "1d50:60a1": "Airspy", "1d50:6089": "HackRF One",
           "1df7:3000": "SDRplay", "1df7:3010": "SDRplay", "2500:0020": "Ettus USRP B200"}
LOOPBACK = ("127.0.0.1", "localhost", "::1")

# every sentence the check writes, whole, with {0}, {1}... for the values (the page's translations go by these)
T = {
    "port_used_ok": "In use by {0}, connected.",
    "port_used_off": "Used by {0}, which is not connected now.",
    "port_used_off_fix": "See that radio's own message under Radios.",
    "port_denied": "MeshFu may not open it: it belongs to the group {0}.",
    "port_denied_fix_c": "Give the container the serial device rules and /dev, or the group {0} (see the container guide).",
    "port_denied_fix": "Add the user MeshFu runs as to the group {0}.",
    "port_free": "Not opened by this check, because opening a port can restart some radio boards. It is tried when a radio is added on it.",
    "no_ports": "No USB serial devices are visible.",
    "no_ports_fix_c": "If a radio is plugged in, the container may not see it: give the container /dev and the device rules for serial adapters (see the container guide).",
    "no_ports_fix": "Plug in a radio by USB to use it here.",
    "no_bus": "The computer's system message bus is not reachable, and {0} goes through it.",
    "no_bus_fix_c": "Give the container the computer's message bus: /run/dbus:/run/dbus:ro (see the container guide).",
    "no_bus_fix": "Start the system message bus (D-Bus) on the computer.",
    "no_bus_fix_mm_c": "Give the container the computer's message bus (/run/dbus:/run/dbus:ro) and run it as root (user 0:0), or read the modem's GPS through gpsd and use the GPS (gpsd) source (see the container guide).",
    "bt_no_hardware": "This computer has no Bluetooth adapter.",
    "bt_missing": "Bluetooth support is not installed with this MeshFu.",
    "bt_down": "BlueZ, the computer's Bluetooth service, is not running.",
    "bt_down_fix": "Start it on the computer (systemctl start bluetooth).",
    "bt_denied": "BlueZ refused MeshFu.",
    "bt_denied_fix": "Allow MeshFu's user to use BlueZ (its D-Bus policy), or run MeshFu as root as compose.yaml does.",
    "bt_failed": "The Bluetooth service could not be asked: {0}.",
    "bt_none": "BlueZ runs, but the computer has no Bluetooth adapter it can use.",
    "bt_on": "Enabled.",
    "bt_off": "Disabled.",
    "bt_off_fix": "Enable it (bluetoothctl power on, or the computer's settings).",
    "mm_missing": "ModemManager's tool (mmcli) is not installed where MeshFu runs.",
    "mm_down": "ModemManager is not running on the computer.",
    "mm_down_fix": "Start it on the computer (systemctl start ModemManager) if a cellular modem is to be used.",
    "mm_denied": "ModemManager refused MeshFu: it answers root and people logged in at the computer.",
    "mm_denied_fix": "Run MeshFu's container as root, as compose.yaml does, or allow MeshFu's user with a polkit rule (see the container guide).",
    "mm_denied_fix_host": "Allow the user MeshFu runs as with a polkit rule for ModemManager, or run MeshFu as root.",
    "mm_failed": "Could not reach ModemManager: {0}.",
    "mm_none": "ModemManager answers; no modem is plugged in.",
    "mm_modem": "State: {0}.",
    "mm_modem_fix": "State: {0}. Its position comes through: it has a satellite fix.",
    "mm_modem_nofix": "State: {0}. Its position can be read, but it has no satellite fix now.",
    "mm_loc_denied": "ModemManager will not give MeshFu the modem's position: it answers root and people logged in at the computer.",
    "mm_loc_denied_fix": "Run MeshFu's container as root, as compose.yaml does, or read the modem's GPS through gpsd and use the GPS (gpsd) source.",
    "mm_loc_denied_fix_host": "Allow the user MeshFu runs as with a polkit rule for ModemManager, or read the modem's GPS through gpsd and use the GPS (gpsd) source.",
    "gps_off": "Disabled under Settings, Location.",
    "gps_ok": "gpsd {0} answers. It reads: {1}.",
    "gps_ok_none": "gpsd {0} answers, but reads no GPS device now.",
    "gps_ok_none_fix": "Check that the GPS is plugged in and that gpsd is told about it (its DEVICES setting).",
    "gps_ok_via": "gpsd {0} answers at the computer's own address, {2}. It reads: {1}.",
    "gps_ok_none_via": "gpsd {0} answers at the computer's own address, {1}, but reads no GPS device now.",
    "gps_silent": "{0} takes the connection, but gpsd says nothing there.",
    "gps_silent_fix": "gpsd serves only the first two network addresses it is given. Put this address among the first two (see \"GPS and cellular modems\" in the container guide).",
    "gps_no": "Can't reach {0} ({1}).",
    "gps_no_fix_c": "MeshFu runs in a container with a network of its own, where 127.0.0.1 is the container itself. MeshFu also tried the computer's own address, where nothing answered on that port. Have gpsd on the computer also listen on the container network's address (see \"GPS and cellular modems\" in the container guide).",
    "gps_no_fix": "Check that gpsd runs at that address, change the address, or disable the GPS (gpsd) source, under Settings, Location.",
    "nmea_ok": "The NMEA source is reachable.",
    "nmea_no": "{0} is not there.",
    "nmea_no_fix_c": "Pass the device into the container, or read it through gpsd on the computer (see the container guide).",
    "nmea_no_fix": "Check the device under Settings, Location.",
    "lp_missing": "The CUPS printing tools (lpstat) are not installed where MeshFu runs.",
    "lp_ready": "A printer in CUPS.",
    "lp_none": "CUPS answers; no printers are set up in it.",
    "lp_none_fix": "Add a printer in CUPS on the computer (http://localhost:631).",
    "lp_down": "No CUPS print server is reachable.",
    "lp_down_fix_c": "Give the container the computer's CUPS folder (/run/cups:/run/cups:ro), or set CUPS_SERVER to a print server.",
    "lp_down_fix": "Install and start CUPS on the computer.",
    "lp_down_fix_hostnet": "Install and start CUPS on the computer. If it runs, give the container its folder (/run/cups:/run/cups:ro).",
    "lp_stale": "The CUPS socket inside the container leads nowhere now: CUPS on the computer was restarted after MeshFu's container started.",
    "lp_stale_fix": "Restart MeshFu's container. To keep it from happening again, give the container the folder (/run/cups:/run/cups:ro) instead of the socket file (see the container guide).",
    "dk_missing": "Docker's tool is not installed where MeshFu runs.",
    "dk_ok": "Docker {0} answers, for the voice and video servers and TAK server management.",
    "dk_denied": "MeshFu may not use the Docker socket.",
    "dk_denied_fix": "Give MeshFu's user the socket's group, or use the Full setup (see the container guide).",
    "dk_denied_fix_host": "Add the user MeshFu runs as to the docker group, which is the same as full control of the computer.",
    "dk_not_given": "Not given to MeshFu. Only the Full setup holds the Docker socket, for the voice and video servers and TAK server management.",
    "dk_down": "Docker is not running on the computer.",
    "sdr_seen": "Seen on USB. MeshFu reads SDR receivers through a decoder program (for LoRa, aircraft or ships), not directly: add the decoder's output as a radio.",
    "sdr_open": "Seen on USB, and MeshFu can open it: a Wireless sensors or Weather radio alerts radio can run its decoder with it (one radio for each receiver).",
    "sdr_closed": "Seen on USB, but MeshFu cannot open it here. The Wireless sensors and Weather radio alerts radios can still read a decoder's output from the computer or another one.",
    "sdr_closed_fix_c": "For MeshFu to run the decoders itself, start the container with compose.sdr.yaml as well (see the container guide, SDR receivers).",
    "sdr_closed_fix": "For MeshFu to run the decoders itself, add the user MeshFu runs as to the plugdev group, which the librtlsdr0 package's device rules let open the receiver.",
}


def say(key, *values):
    return T[key].format(*values)


def row(kind, name, state, detail="", fix=""):
    return {"kind": kind, "name": name, "state": state, "detail": detail, "fix": fix}


async def run(cmd, timeout=10):
    """(returncode, stdout, stderr) of a command; 127 when it is missing, 124 when it took too long."""
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except (FileNotFoundError, PermissionError) as e:
        return 127, "", str(e)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, "", "it took too long"
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _group(path):
    try:
        return grp.getgrgid(os.stat(path).st_gid).gr_name
    except (KeyError, OSError):
        return str(os.stat(path).st_gid) if os.path.exists(path) else "?"


# ---- serial ports
def host_dev(dev="/dev"):
    """Whether the computer's /dev is visible (compose.yaml mounts it), not only a container's own few devices."""
    return any(os.path.exists(os.path.join(dev, n)) for n in ("bus", "input", "dri", "loop0", "nvme0", "sda", "mmcblk0"))


def _names(conn, path):
    """True when the connection names this whole path: /dev/ttyUSB1 is not named by serial:/dev/ttyUSB10."""
    return bool(path) and re.search(re.escape(path) + r"(?![\w.-])", conn or "") is not None


def serial_rows(radios, dev="/dev", container=False):
    by_id, names = os.path.join(dev, "serial", "by-id"), {}
    if os.path.isdir(by_id):
        for n in sorted(os.listdir(by_id)):
            names[os.path.realpath(os.path.join(by_id, n))] = n
    try:
        listed = [os.path.join(dev, n) for n in os.listdir(dev) if n.startswith(SERIAL_PREFIXES)]
    except OSError:
        listed = []
    ports = sorted(set(os.path.realpath(p) for p in listed) | set(names))
    if not ports:
        return [row("serial", "Serial ports", "info", say("no_ports"), say("no_ports_fix_c") if container and not host_dev(dev) else say("no_ports_fix"))]
    out = []
    for p in ports:
        name = names.get(p) or os.path.basename(p)
        users = [r for r in radios if _names(r.get("conn"), p) or _names(r.get("conn"), names.get(p))]
        on = [r for r in users if r.get("state") == "connected"]
        allowed = os.access(p, os.R_OK | os.W_OK)
        g = _group(p)
        if on:
            out.append(row("serial", name, "ok", say("port_used_ok", ", ".join(r["label"] for r in on))))
        elif users:
            out.append(row("serial", name, "no", say("port_used_off", ", ".join(r["label"] for r in users)),
                           (say("port_denied_fix_c", g) if container else say("port_denied_fix", g)) if not allowed else say("port_used_off_fix")))
        elif not allowed:
            out.append(row("serial", name, "no", say("port_denied", g), say("port_denied_fix_c", g) if container else say("port_denied_fix", g)))
        else:
            out.append(row("serial", name, "info", say("port_free")))
    return out


# ---- Bluetooth (BlueZ over the system message bus)
async def bluez_objects():
    """(error name or None, BlueZ's managed objects) through dbus_fast."""
    from dbus_fast import BusType, Message, MessageType
    from dbus_fast.aio import MessageBus
    bus = await asyncio.wait_for(MessageBus(bus_type=BusType.SYSTEM).connect(), 5)
    try:
        reply = await asyncio.wait_for(bus.call(Message(destination="org.bluez", path="/", interface="org.freedesktop.DBus.ObjectManager",
                                                        member="GetManagedObjects")), 5)
    finally:
        bus.disconnect()
    if reply.message_type == MessageType.ERROR:
        return reply.error_name, {}
    return None, reply.body[0]


async def bluetooth_rows(bus=BUS, container=False, query=None, sysfs="/sys/class/bluetooth"):
    try:
        hardware = bool(os.listdir(sysfs))
    except OSError:
        hardware = False
    if not hardware:
        return [row("bluetooth", "Bluetooth", "info", say("bt_no_hardware"))]
    if not os.path.exists(bus):
        return [row("bluetooth", "Bluetooth", "no", say("no_bus", "Bluetooth"), say("no_bus_fix_c") if container else say("no_bus_fix"))]
    if query is None:
        try:
            import dbus_fast  # noqa: F401
        except ImportError:
            return [row("bluetooth", "Bluetooth", "no", say("bt_missing"))]
        query = bluez_objects
    try:
        err, objects = await query()
    except Exception as e:
        return [row("bluetooth", "Bluetooth", "no", say("bt_failed", str(e)[:80] or e.__class__.__name__))]
    if err:
        if "ServiceUnknown" in err or "NameHasNoOwner" in err:
            return [row("bluetooth", "Bluetooth", "no", say("bt_down"), say("bt_down_fix"))]
        if "AccessDenied" in err:
            return [row("bluetooth", "Bluetooth", "no", say("bt_denied"), say("bt_denied_fix"))]
        return [row("bluetooth", "Bluetooth", "no", say("bt_failed", err))]
    val = lambda v: getattr(v, "value", v)
    adapters = [(p, i["org.bluez.Adapter1"]) for p, i in sorted(objects.items()) if "org.bluez.Adapter1" in i]
    if not adapters:
        return [row("bluetooth", "Bluetooth", "no", say("bt_none"))]
    out = []
    for path, a in adapters:
        name = "%s (%s)" % (val(a.get("Name")) or os.path.basename(path), val(a.get("Address")) or "?")
        out.append(row("bluetooth", name, "ok", say("bt_on")) if val(a.get("Powered")) else row("bluetooth", name, "no", say("bt_off"), say("bt_off_fix")))
    return out


# ---- ModemManager and its modems
async def modem_rows(mmcli=None, bus=BUS, container=False, runner=run, position=False, root=None):
    root = os.getuid() == 0 if root is None else root
    tool = mmcli or shutil.which("mmcli")
    if not tool:
        return [row("modem", "Cellular modem", "info", say("mm_missing"))]
    if not os.path.exists(bus):
        fix = (say("no_bus_fix_c") if root else say("no_bus_fix_mm_c")) if container else say("no_bus_fix")
        return [row("modem", "Cellular modem", "no", say("no_bus", "ModemManager"), fix)]
    rc, out, err = await runner([tool, "-L", "-J"])
    if rc != 0:
        text = (err or out).lower()
        if not_allowed(text):
            return [row("modem", "Cellular modem", "no", say("mm_denied"), say("mm_denied_fix") if container else say("mm_denied_fix_host"))]
        if "couldn't find the modemmanager process" in text or "serviceunknown" in text or "was not provided" in text:
            return [row("modem", "Cellular modem", "info", say("mm_down"), say("mm_down_fix"))]
        return [row("modem", "Cellular modem", "no", say("mm_failed", (err or out).strip()[:100] or "error %d" % rc))]
    try:
        modems = json.loads(out).get("modem-list") or []
    except ValueError:
        modems = []
    if not modems:
        return [row("modem", "Cellular modem", "info", say("mm_none"))]
    rows = []
    for m in modems:
        rc, out, err = await runner([tool, "-m", str(m).rsplit("/", 1)[-1], "-J"])
        try:
            g = json.loads(out)["modem"]["generic"]
            name = " ".join(x for x in (g.get("manufacturer"), g.get("model")) if x) or str(m)
        except (ValueError, KeyError, TypeError):
            rows.append(row("modem", str(m), "no", say("mm_failed", (err or out).strip()[:100] or "error %d" % rc)))
            continue
        if not position:
            rows.append(row("modem", name, "ok", say("mm_modem", g.get("state") or "?")))
            continue
        rc, out, err = await runner([tool, "-m", str(m).rsplit("/", 1)[-1], "--location-get", "-J"])
        text = (err or out).lower()
        if rc != 0 and not_allowed(text):
            rows.append(row("modem", name, "no", say("mm_loc_denied"), say("mm_loc_denied_fix") if container else say("mm_loc_denied_fix_host")))
        elif rc != 0:
            rows.append(row("modem", name, "no", say("mm_failed", (err or out).strip()[:100] or "error %d" % rc)))
        else:
            fix, _ = parse_mmcli(out)
            rows.append(row("modem", name, "ok", say("mm_modem_fix" if fix else "mm_modem_nofix", g.get("state") or "?")))
    return rows


# ---- GPS: gpsd and an NMEA source, as set under Settings, Location
async def _ask_gpsd(host, port):
    """(gpsd's release, the devices it reads) from one short conversation; OSError when it can't be reached, TimeoutError
    when the connection opens and gpsd says nothing."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 4)
    try:
        devices = []
        hello = json.loads((await asyncio.wait_for(reader.readline(), 3)).decode("utf-8", "replace") or "{}")
        writer.write(b"?DEVICES;\n")
        await writer.drain()
        end = time.monotonic() + 3
        while time.monotonic() < end and not devices:
            line = await asyncio.wait_for(reader.readline(), max(0.1, end - time.monotonic()))
            if not line:
                break
            msg = json.loads(line.decode("utf-8", "replace") or "{}")
            if msg.get("class") == "DEVICES":
                devices = [d.get("path") for d in msg.get("devices") or [] if d.get("path")]
                break
        return hello.get("release") or "", devices
    finally:
        writer.close()


async def gps_rows(conf, container=False, own_net=False, computer=None):
    out = []
    g = conf.get("gpsd") or {}
    if not g.get("on") or not g.get("addr"):
        out.append(row("gps", "gpsd", "info", say("gps_off")))
    else:
        addr = g["addr"][4:] if g["addr"].startswith("tcp:") else g["addr"]
        host, _, port = addr.rpartition(":")
        host = host.strip("[]")
        # in a container on a network of its own, 127.0.0.1 is the container: Location then reads the same port on the
        # computer itself, and so does this check
        tries = [(host, "")] + ([(h, "%s:%s" % (h, port)) for h in (the_computer() if computer is None else computer)] if own_net and host in LOOPBACK else [])
        first = None
        for there, via in tries:
            try:
                version, devices = await _ask_gpsd(there, port)
            except asyncio.TimeoutError:
                first = first or row("gps", "gpsd (%s)" % addr, "no", say("gps_silent", via or addr), say("gps_silent_fix"))
                continue
            except (OSError, ValueError) as e:
                why = str(e)[:80] or e.__class__.__name__
                first = first or row("gps", "gpsd (%s)" % addr, "no", say("gps_no", addr, why), say("gps_no_fix_c") if own_net and host in LOOPBACK else say("gps_no_fix"))
                continue
            if devices:
                first = row("gps", "gpsd (%s)" % addr, "ok", say("gps_ok_via", version, ", ".join(devices), via) if via else say("gps_ok", version, ", ".join(devices)))
            else:
                first = row("gps", "gpsd (%s)" % addr, "no", say("gps_ok_none_via", version, via) if via else say("gps_ok_none", version), say("gps_ok_none_fix"))
            break
        out.append(first)
    n = conf.get("nmea") or {}
    if n.get("on") and n.get("addr", "").startswith(("/", "serial:")):
        path = n["addr"].replace("serial:", "", 1)
        out.append(row("gps", "NMEA (%s)" % path, "ok", say("nmea_ok")) if os.path.exists(path)
                   else row("gps", "NMEA (%s)" % path, "no", say("nmea_no", path), say("nmea_no_fix_c") if container else say("nmea_no_fix")))
    return out


# ---- printers (CUPS)
def stale_socket(path):
    """Whether a socket file is there and nothing answers behind it. A socket file handed into a container by itself
    stays the old one when its service restarts on the computer and makes a new one."""
    import socket, stat
    try:
        if not stat.S_ISSOCK(os.stat(path).st_mode):
            return False
    except OSError:
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect(path)
        return False
    except ConnectionRefusedError:
        return True
    except OSError:
        return False
    finally:
        s.close()


async def printer_rows(container=False, runner=run, own_net=True, sock=CUPS_SOCK):
    if not shutil.which("lpstat"):
        return [row("printer", "Printers", "info", say("lp_missing"))]
    rc, out, err = await runner(["lpstat", "-r"])
    if rc != 0 or "is running" not in out or "not running" in out:
        if container and stale_socket(sock):
            return [row("printer", "Printers", "no", say("lp_stale"), say("lp_stale_fix"))]
        fix = (say("lp_down_fix_c") if own_net else say("lp_down_fix_hostnet")) if container else say("lp_down_fix")
        return [row("printer", "Printers", "no", say("lp_down"), fix)]
    rc, out, err = await runner(["lpstat", "-e"])
    names = [x.strip() for x in out.splitlines() if x.strip()]
    if names:
        return [row("printer", n, "ok", say("lp_ready")) for n in names]
    return [row("printer", "Printers", "info", say("lp_none"), say("lp_none_fix"))]


# ---- Docker (the voice and video servers, and management of a TAK server that runs in containers here)
async def docker_rows(runner=run, container=False):
    if not shutil.which("docker"):
        return [row("docker", "Docker", "info", say("dk_missing"))]
    rc, out, err = await runner(["docker", "version", "--format", "{{.Server.Version}}"])
    if rc == 0 and out.strip():
        return [row("docker", "Docker", "ok", say("dk_ok", out.strip()))]
    text = (err or "").lower()
    if "permission denied" in text:
        return [row("docker", "Docker", "no", say("dk_denied"), say("dk_denied_fix") if container else say("dk_denied_fix_host"))]
    if not os.path.exists("/var/run/docker.sock"):
        return [row("docker", "Docker", "info", say("dk_not_given"))]
    return [row("docker", "Docker", "no", say("dk_down"))]


# ---- SDR receivers seen on USB
RTL_IDS = ("0bda:2838", "0bda:2832")             # the receivers rtl_433 and rtl_fm open themselves (Wireless sensors, Weather radio alerts)


def sdr_rows(usb="/sys/bus/usb/devices", dev="/dev/bus/usb", container=False):
    """SDR receivers on USB. An RTL-SDR that MeshFu may open (its /dev/bus/usb node) can be used by the radios that run
    their decoder here; any other is read through a decoder program."""
    out = []
    for d in sorted(os.listdir(usb)) if os.path.isdir(usb) else []:
        try:
            with open(os.path.join(usb, d, "idVendor")) as f:
                v = f.read().strip()
            with open(os.path.join(usb, d, "idProduct")) as f:
                p = f.read().strip()
        except OSError:
            continue
        key = ("%s:%s" % (v, p)).lower()
        if key not in SDR_IDS:
            continue
        if key not in RTL_IDS:
            out.append(row("sdr", SDR_IDS[key], "info", say("sdr_seen")))
            continue
        try:
            with open(os.path.join(usb, d, "busnum")) as f:
                node = os.path.join(dev, "%03d" % int(f.read()))
            with open(os.path.join(usb, d, "devnum")) as f:
                node = os.path.join(node, "%03d" % int(f.read()))
        except (OSError, ValueError):
            node = ""
        if node and os.access(node, os.R_OK | os.W_OK):
            out.append(row("sdr", SDR_IDS[key], "ok", say("sdr_open")))
        else:
            out.append(row("sdr", SDR_IDS[key], "info", say("sdr_closed"), say("sdr_closed_fix_c" if container else "sdr_closed_fix")))
    return out


def about(dev="/dev", bus=BUS):
    """MeshFu itself: in a container or not, the user and groups it runs as, and what the container was given."""
    try:
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        user = str(os.getuid())
    groups = sorted({(grp.getgrgid(g).gr_name if _known(g) else str(g)) for g in os.getgroups()})
    try:
        serial = any(n.startswith(SERIAL_PREFIXES) for n in os.listdir(dev)) or os.path.isdir(os.path.join(dev, "serial"))
    except OSError:
        serial = False
    return {"container": in_container(), "own_network": own_network(), "user": user, "groups": groups, "root": os.getuid() == 0,
            "bus": os.path.exists(bus), "serial": serial}


def _known(g):
    try:
        grp.getgrgid(g)
        return True
    except KeyError:
        return False


def unless_used(rows, used):
    """Something out of reach that nothing here uses is a note, not a fault: it says what to do should it be wanted."""
    return rows if used else [dict(r, state="info") if r["state"] == "no" else r for r in rows]


async def check(radios, location_conf):
    """Every row, gathered at once (each part has its own short time limit). Out of reach ("no") is kept for what is
    in use: Bluetooth by a Bluetooth radio, ModemManager by an SMS radio or the modem location source, GPS by its
    location source; printers, which are used now and then, count as in use, and Docker, wanted only for the voice
    and video servers and TAK server management, does not."""
    c, own = in_container(), own_network()
    conns = [str(r.get("conn") or "").lower() for r in radios]
    modem_on = bool((location_conf.get("modem") or {}).get("on"))
    parts = await asyncio.gather(bluetooth_rows(container=c), modem_rows(container=c, position=modem_on), gps_rows(location_conf, container=c, own_net=own),
                                 printer_rows(container=c, own_net=own), docker_rows(container=c), return_exceptions=True)
    used = [any(x.startswith("ble:") for x in conns), modem_on or any(x.startswith("sms:") for x in conns), True, True, False]
    rows = serial_rows(radios, container=c)
    for p, u in zip(parts, used):
        rows += unless_used(p, u) if isinstance(p, list) else [row("container", "Devices check", "no", str(p)[:120])]
    rows += sdr_rows(container=c)
    return {"container": c, "about": about(), "rows": rows, "t": time.time()}
