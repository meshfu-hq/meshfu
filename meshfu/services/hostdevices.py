"""Which devices of the machine MeshFu's container may use, changed from the Devices card (Settings, Server) through the
device helper on the machine (tools/host/meshfu-devices.py, installed by install.sh).

A container cannot widen its own access to devices, so MeshFu only asks: it writes <data>/host/request.json, and the
helper, a system service on the machine, does the change and restarts MeshFu. The helper reports in a folder MeshFu
can read but not write (/host/status.json). The device kinds are a fixed list; the helper itself refuses anything else.

Nothing is asked until an administrator enables it here: the setting starts off, even where the helper is installed.
"""
import json, os, secrets, time

KINDS = (("usb-serial", "USB serial radios", "Radios and GPS receivers on a USB cable (ttyUSB, ttyACM)."),
         ("serial", "The computer's own serial ports", "Serial ports built into the computer (ttyS0 to ttyS3) and a Raspberry Pi's serial port (ttyAMA)."),
         ("bluetooth-serial", "Bluetooth serial ports", "Radios paired as Bluetooth serial ports (rfcomm)."),
         ("usb", "Every USB device", "SDR receivers and any other USB device, for the decoders MeshFu runs itself. This is every USB device of the machine."))
ALWAYS = ("usb-serial",)
STATUS = "/host/status.json"                     # where the helper reports (MESHFU_HOST_STATUS for tests)


class HostDevices:
    def __init__(self, data_dir, store, status_path=None):
        self.dir, self.store = os.path.join(data_dir, "host"), store
        self.status_path = status_path or os.environ.get("MESHFU_HOST_STATUS") or STATUS

    def enabled(self):
        return bool((self.store.pref("host_devices") or {}).get("on"))

    def set_enabled(self, on):
        self.store.set_pref("host_devices", dict(self.store.pref("host_devices") or {}, on=bool(on)))

    def status(self):
        try:
            with open(self.status_path) as fh:
                s = json.load(fh)
            return s if isinstance(s, dict) else {}
        except (OSError, ValueError):
            return {}

    def asked(self):
        try:
            with open(os.path.join(self.dir, "request.json")) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def view(self):
        s, req = self.status(), self.asked()
        last = s.get("last") if isinstance(s.get("last"), dict) else None
        pending = bool(req.get("id")) and (last or {}).get("id") != req.get("id")
        return {"enabled": self.enabled(), "helper": bool(s), "setup": s.get("setup") or "", "current": [k for k in s.get("current") or [] if k in dict((k, 1) for k, _, _ in KINDS)],
                "kinds": [{"id": k, "name": n, "about": a, "always": k in ALWAYS} for k, n, a in KINDS], "last": last, "pending": pending,
                "asked": req.get("devices") if pending else None,
                "rules": {"usb-serial": ["c 188:* rmw", "c 166:* rmw"], "serial": ["c 4:64 rmw", "c 4:65 rmw", "c 4:66 rmw", "c 4:67 rmw", "c 204:* rmw"],
                          "bluetooth-serial": ["c 216:* rmw"], "usb": ["c 189:* rmw"]}}

    def ask(self, devices):
        """Ask the helper for these kinds of devices (the ones always there are added). Refused while disabled here."""
        if not self.enabled():
            raise ValueError("Changing devices from here is disabled. Enable it first.")
        known = [k for k, _, _ in KINDS]
        if not isinstance(devices, list) or any(d not in known for d in devices):
            raise ValueError("Choose devices from the list.")
        if not self.status():
            raise ValueError("The device helper is not installed on this machine. Run MeshFu's install.sh again to install it, or set the devices in compose.yaml.")
        want = [k for k in known if k in devices or k in ALWAYS]
        os.makedirs(self.dir, mode=0o755, exist_ok=True)
        path, tmp = os.path.join(self.dir, "request.json"), os.path.join(self.dir, ".request.new")
        with open(tmp, "w") as fh:
            json.dump({"id": secrets.token_hex(8), "devices": want, "t": time.time()}, fh)
        os.replace(tmp, path)
        return self.view()
