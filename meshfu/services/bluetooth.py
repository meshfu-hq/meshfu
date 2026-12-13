"""Finding radios over Bluetooth, through this computer's own Bluetooth adapter.

A scan lists the Meshtastic and MeshCore radios in range; each is then added as "ble:ADDRESS" and gets its own
link, so several Bluetooth radios (and USB ones beside them) run at the same time. How many links an adapter holds
at once is up to the adapter, usually five to seven.

A radio that asks for a pairing number must be paired with this computer once, with the system's own Bluetooth
tool or from the page (see Pairing below), before it can be connected here."""
import time, asyncio, threading
from ..drivers.base import RadioError

MESHTASTIC_SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"
_lock = threading.Lock()


def kind_of(name, service_uuids):
    """Which protocol a seen device speaks, from what it announces; None for anything that is not a mesh radio."""
    if MESHTASTIC_SERVICE in [str(u).lower() for u in service_uuids or []]:
        return "meshtastic"
    if (name or "").startswith("MeshCore"):
        return "meshcore"
    return None


async def _discover(timeout):
    from bleak import BleakScanner
    return await BleakScanner.discover(timeout=timeout, return_adv=True)


def scan(timeout=6.0, discover=None):
    """-> [{address, name, protocol, rssi}], strongest first. One scan at a time."""
    if not _lock.acquire(timeout=timeout + 10):
        raise RadioError("Another Bluetooth scan is still running.")
    try:
        try:
            found = asyncio.run((discover or _discover)(timeout))
        except ImportError:
            raise RadioError("Bluetooth support is not installed on this server (the bleak library).")
        except Exception as e:
            if "org.bluez" in str(e):
                raise RadioError("Bluetooth is not available on this server: the Bluetooth service is not running, or there is no Bluetooth adapter.")
            raise RadioError("Bluetooth is not available on this server: %s" % (str(e)[:160] or e.__class__.__name__))
    finally:
        _lock.release()
    out = []
    for address, (device, adv) in (found or {}).items():
        name = getattr(adv, "local_name", None) or getattr(device, "name", None) or ""
        protocol = kind_of(name, getattr(adv, "service_uuids", None))
        if protocol:
            out.append({"address": address, "name": name or address, "protocol": protocol, "rssi": getattr(adv, "rssi", None)})
    out.sort(key=lambda d: d["rssi"] if d["rssi"] is not None else -999, reverse=True)
    return out


# ---------------------------------------------------------------------------------------------------- pairing
# Pairing goes through BlueZ, the Linux Bluetooth service, over the system message bus. While a radio is being
# paired this program is the "agent" BlueZ asks for the pairing number, and the question is passed on to the page.

BLUEZ = "org.bluez"
AGENT_PATH = "/org/meshfu/agent"
BUS_ADDRESS = None                           # the system bus, unless the tests point this at one of their own
PROPS = "org.freedesktop.DBus.Properties"

WORDS = {
    "org.bluez.Error.AuthenticationFailed": "The radio did not accept the pairing PIN.",
    "org.bluez.Error.AuthenticationCanceled": "Pairing was canceled before it finished.",
    "org.bluez.Error.AuthenticationRejected": "The radio refused to pair.",
    "org.bluez.Error.AuthenticationTimeout": "The radio timed out waiting for the pairing PIN.",
    "org.bluez.Error.ConnectionAttemptFailed": "Can't reach the radio. Is it in range, powered on, and not connected to a phone?",
    "org.bluez.Error.NotReady": "The server's Bluetooth adapter is turned off.",
    "org.bluez.Error.InProgress": "Pairing with the radio is already in progress.",
    "org.freedesktop.DBus.Error.AccessDenied": "The account that runs MeshFu does not have permission to use Bluetooth (on Debian and Ubuntu, add it to the bluetooth group).",
}
ABSENT = ("org.freedesktop.DBus.Error.ServiceUnknown", "org.freedesktop.DBus.Error.NameHasNoOwner", "org.freedesktop.DBus.Error.UnknownObject")


class BlueError(Exception):
    def __init__(self, name, text=""):
        super().__init__(text or name)
        self.name = name


def words(e):
    """An error from the bus or from BlueZ, in words for a person."""
    if isinstance(e, RadioError):
        return str(e)
    name = getattr(e, "name", None) or getattr(e, "type", None) or ""
    if name in WORDS:
        return WORDS[name]
    if name in ABSENT or isinstance(e, (OSError, ImportError)):
        return "Bluetooth is not available on this server: the Bluetooth service is not running, or there is no Bluetooth adapter."
    if isinstance(e, asyncio.TimeoutError):
        return "The radio did not respond in time."
    return str(e)[:160] or e.__class__.__name__


async def _bus():
    from dbus_fast.aio import MessageBus
    from dbus_fast import BusType
    return await (MessageBus(bus_address=BUS_ADDRESS) if BUS_ADDRESS else MessageBus(bus_type=BusType.SYSTEM)).connect()


async def _call(bus, path, iface, member, signature="", body=(), timeout=20):
    from dbus_fast import Message, MessageType
    reply = await asyncio.wait_for(bus.call(Message(destination=BLUEZ, path=path, interface=iface, member=member, signature=signature, body=list(body))), timeout)
    if reply.message_type == MessageType.ERROR:
        raise BlueError(reply.error_name, reply.body[0] if reply.body else "")
    return reply.body


async def _objects(bus):
    """Everything BlueZ knows: {path: {interface: {property: value}}}."""
    body = await _call(bus, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    return {path: {iface: {k: v.value for k, v in props.items()} for iface, props in ifaces.items()} for path, ifaces in body[0].items()}


def _adapter(objs):
    return next(((p, i["org.bluez.Adapter1"]) for p, i in sorted(objs.items()) if "org.bluez.Adapter1" in i), (None, None))


def _device(objs, address):
    return next(((p, i["org.bluez.Device1"]) for p, i in objs.items()
                 if "org.bluez.Device1" in i and str(i["org.bluez.Device1"].get("Address", "")).upper() == address.upper()), (None, None))


def _sync(make):
    """Run one short conversation with BlueZ from an ordinary thread."""
    async def go():
        bus = await _bus()
        try:
            return await make(bus)
        finally:
            bus.disconnect()
    try:
        return asyncio.run(go())
    except RadioError:
        raise
    except Exception as e:
        raise RadioError(words(e))


def check_address(address):
    a = str(address or "").strip().upper()
    parts = a.split(":")
    if len(parts) != 6 or any(len(p) != 2 or any(c not in "0123456789ABCDEF" for c in p) for p in parts):
        raise RadioError("A Bluetooth address must be six pairs of hex digits, for example AA:BB:CC:DD:EE:FF.")
    return a


def check_number(number):
    """A pairing number as typed -> int, or None for none given."""
    s = str(number if number is not None else "").replace(" ", "")
    if not s:
        return None
    if not s.isdigit() or len(s) > 6:
        raise RadioError("A pairing PIN can be up to six digits.")
    return int(s)


def status():
    """-> {available, why, adapter, powered, devices}: the adapter, and the mesh radios BlueZ has paired or connected."""
    async def make(bus):
        objs = await _objects(bus)
        path, ad = _adapter(objs)
        if path is None:
            return {"available": False, "why": "This server has no Bluetooth adapter.", "adapter": "", "powered": False, "devices": []}
        devs = []
        for i in objs.values():
            d = i.get("org.bluez.Device1")
            if d and (d.get("Paired") or d.get("Connected")):
                name = d.get("Name") or d.get("Alias") or ""
                devs.append({"address": d.get("Address", ""), "name": name or d.get("Address", ""), "protocol": kind_of(name, d.get("UUIDs")),
                             "paired": bool(d.get("Paired")), "trusted": bool(d.get("Trusted")), "connected": bool(d.get("Connected"))})
        devs.sort(key=lambda d: d["name"].lower())
        return {"available": True, "why": "", "adapter": ad.get("Alias") or ad.get("Name") or path.rsplit("/", 1)[-1], "powered": bool(ad.get("Powered")), "devices": devs}
    try:
        return _sync(make)
    except RadioError as e:
        return {"available": False, "why": str(e), "adapter": "", "powered": False, "devices": []}


def power(on=True):
    """Switch the server's Bluetooth adapter on or off."""
    async def make(bus):
        from dbus_fast import Variant
        path, _ = _adapter(await _objects(bus))
        if path is None:
            raise RadioError("This server has no Bluetooth adapter.")
        await _call(bus, path, PROPS, "Set", "ssv", ["org.bluez.Adapter1", "Powered", Variant("b", bool(on))])
    _sync(make)


def forget(address):
    """Drop a radio's pairing from the server."""
    address = check_address(address)

    async def make(bus):
        objs = await _objects(bus)
        dev, _ = _device(objs, address)
        if dev is None:
            return
        await _call(bus, dev.rsplit("/", 1)[0], "org.bluez.Adapter1", "RemoveDevice", "o", [dev])
    _sync(make)


def release(address):
    """Before connecting a radio: drop a link to it that BlueZ still holds from an earlier try. A radio with such a
    leftover link does not announce itself, so a fresh connect cannot find it. Does nothing if there is none."""
    async def make(bus):
        dev, props = _device(await _objects(bus), check_address(address))
        if dev is not None and props.get("Connected"):
            await _call(bus, dev, "org.bluez.Device1", "Disconnect", timeout=8)
            await asyncio.sleep(1.0)
    try:
        _sync(make)
    except RadioError:
        pass


class Pairing:
    """Answers BlueZ when a radio wants pairing, by passing the question on to the page.

    Two ways a pairing starts. One is asked for here (start), for a radio not yet in use. The other comes from the
    radio: a radio being connected turns out to want pairing, and BlueZ asks whoever is registered as its agent.
    So this server stays registered as the agent all the time (watch), and either way the page sees one `state`:

    finding    looking for the radio
    pairing    talking to it
    number     the radio wants its pairing number: answer(number=…)
    confirm    both sides show `number`; answer(confirm=True) if they match
    show       type `number` on the radio itself
    done, failed (with `error`)"""
    WAIT = 90                                # seconds a question stays open
    FIND = 15                                # seconds to look for a radio BlueZ has not seen yet
    SETTLE = 30                              # seconds to see whether a pairing the radio started went through
    RETRY = 30                               # seconds between checks that this server is still BlueZ's agent

    def __init__(self, emit=None):
        self._emit = emit or (lambda state: None)
        self._lock = threading.Lock()
        self.state, self._n = None, 0
        self._loop = self._thread = self._bus = self._bus_addr = self._attaching = None
        self._answer = self._stop = self._number = None
        self._asked = False                  # a pairing asked for here is under way
        self._closed = False

    def view(self):
        return dict(self.state) if self.state else None

    @property
    def busy(self):
        return bool(self.state) and self.state["state"] not in ("done", "failed")

    def _set(self, **kw):
        self._n += 1
        self.state = dict(self.state or {}, n=self._n, **kw)     # n: later states have higher numbers
        self._emit(self.view())

    def _begin(self, address, name="", state="finding", number=None):
        self.state = None
        self._set(address=address, name=name, state=state, number=number, error="")

    # ------------------------------------------------------------ called from the web side
    def _work(self):
        """The one thread and event loop everything here runs on."""
        with self._lock:
            if self._loop is None:
                ready = threading.Event()

                def main():
                    self._loop = asyncio.new_event_loop()
                    ready.set()
                    self._loop.run_forever()
                self._thread = threading.Thread(target=main, daemon=True, name="bluetooth-pairing")
                self._thread.start()
                ready.wait()
        return self._loop

    def watch(self):
        """Stay registered as BlueZ's agent, so a radio that wants pairing while it is being connected gets asked."""
        asyncio.run_coroutine_threadsafe(self._keep(), self._work())

    def close(self):
        self._closed = True
        loop = self._loop
        if loop is not None:
            def stop():
                if self._bus is not None:
                    self._bus.disconnect()
                loop.stop()
            loop.call_soon_threadsafe(stop)

    def start(self, address, number=None):
        address, number = check_address(address), check_number(number)
        loop = self._work()
        with self._lock:
            if self.busy:
                raise RadioError("Another radio is being paired. Finish or cancel that first.")
            self._begin(address)
            first = self.view()
        asyncio.run_coroutine_threadsafe(self._run(address, number), loop)
        return first

    def answer(self, number=None, confirm=None):
        st = self.state or {}
        if not self.busy or st["state"] not in ("number", "confirm"):
            raise RadioError("The radio is not waiting for a response right now.")
        value = check_number(number) if st["state"] == "number" else bool(confirm)
        if value is None:
            raise RadioError("Enter the pairing PIN.")
        self._post(lambda: self._answer is not None and not self._answer.done() and self._answer.set_result(value))
        return self.view()

    def cancel(self):
        if self.busy:
            def stop():
                if self._asked and self._stop is not None:
                    self._stop.set()
                elif self._answer is not None and not self._answer.done():
                    self._answer.set_exception(asyncio.TimeoutError())
            self._post(stop)
        return self.view()

    def _post(self, fn):
        loop = self._loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(fn)
            except RuntimeError:
                pass

    # ------------------------------------------------------------ being BlueZ's agent
    async def _keep(self):
        while not self._closed:
            try:
                await self._attach()
            except Exception:
                pass                             # no Bluetooth here, or not yet
            await asyncio.sleep(self.RETRY)

    async def _attach(self):
        """Connect to BlueZ and register as its agent; again if BlueZ was restarted. -> the bus."""
        if self._attaching is None:
            self._attaching = asyncio.Lock()
        async with self._attaching:
            bus = self._bus
            if bus is not None and (not bus.connected or self._bus_addr != BUS_ADDRESS):
                bus.disconnect()
                bus = self._bus = None
            fresh = bus is None
            if fresh:
                bus = await _bus()
                bus.export(AGENT_PATH, _make_agent(self))
            try:
                try:
                    await _call(bus, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", "os", [AGENT_PATH, "KeyboardDisplay"])
                except BlueError as e:
                    if e.name != "org.bluez.Error.AlreadyExists":
                        raise
                else:
                    await _call(bus, "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent", "o", [AGENT_PATH])
            except Exception:
                if fresh:
                    bus.disconnect()
                raise
            self._bus, self._bus_addr = bus, BUS_ADDRESS
            return bus

    async def ask(self, device, state, shown=None):
        """Put the radio's question to the page and wait for the answer. Called by the agent."""
        mine = self._asked and self.busy
        if not mine:                             # the radio started this: say which radio it is
            address, name = device.rsplit("dev_", 1)[-1].replace("_", ":"), ""
            try:
                _, props = _device(await _objects(self._bus), address)
                name = (props or {}).get("Name") or (props or {}).get("Alias") or ""
            except Exception:
                pass
            self._begin(address, name, state, shown)
        else:
            self._set(state=state, number=shown)
        if state == "show":
            return None
        self._answer = asyncio.get_running_loop().create_future()
        try:
            value = await asyncio.wait_for(self._answer, self.WAIT)
        except asyncio.TimeoutError:
            if not mine:
                self._set(state="failed", number=None, error="No response was entered.")
            raise
        except BlueError:                        # BlueZ withdrew the question
            if not mine:
                self._set(state="failed", number=None, error="The radio stopped waiting for the PIN (it waits about 30 seconds). Pair again to retry.")
            raise asyncio.TimeoutError()
        finally:
            self._answer = None
        self._set(state="pairing", number=None)
        if not mine and value is not False:
            asyncio.ensure_future(self._settle(device))
        elif not mine:
            self._set(state="failed", error="The PINs did not match.")
        return value

    def gave_up(self):
        """BlueZ withdrew its question: the radio stopped waiting, or went away."""
        if self._answer is not None and not self._answer.done():
            self._answer.set_exception(BlueError("org.bluez.Error.AuthenticationTimeout"))

    def preset(self):
        """The number given up front for the pairing asked for here, if any."""
        return self._number if self._asked else None

    def pairing_here(self, device):
        """True while a pairing asked for on the page is under way for this device (a BlueZ object path)."""
        st = self.state or {}
        return self._asked and self.busy and bool(st.get("address")) and device.rsplit("dev_", 1)[-1].replace("_", ":").upper() == st["address"].upper()

    async def _settle(self, device):
        """After answering for a pairing the radio started: did it go through?"""
        from dbus_fast import Variant
        end = time.monotonic() + self.SETTLE
        n = self._n
        while time.monotonic() < end and self._n == n:
            await asyncio.sleep(0.5)
            try:
                paired = (await _objects(self._bus)).get(device, {}).get("org.bluez.Device1", {}).get("Paired")
            except Exception:
                break
            if paired and self._n == n:
                try:
                    await _call(self._bus, device, PROPS, "Set", "ssv", ["org.bluez.Device1", "Trusted", Variant("b", True)])
                except Exception:
                    pass
                self._set(state="done")
                return
        if self._n == n:
            self._set(state="failed", error="The radio did not accept the pairing PIN.")

    # ------------------------------------------------------------ a pairing asked for here
    async def _run(self, address, number):
        from dbus_fast import Variant
        self._stop, self._number, self._asked = asyncio.Event(), number, True
        end = None
        try:
            bus = await self._attach()
            objs = await _objects(bus)
            adapter, ad = _adapter(objs)
            if adapter is None:
                raise RadioError("This server has no Bluetooth adapter.")
            if not ad.get("Powered"):
                raise BlueError("org.bluez.Error.NotReady")
            dev, props = _device(objs, address)
            if dev is None:
                dev, props = await self._find(bus, adapter, address)
            self._set(name=props.get("Name") or props.get("Alias") or "")
            if props.get("Paired"):
                await _call(bus, dev, PROPS, "Set", "ssv", ["org.bluez.Device1", "Trusted", Variant("b", True)])
                end = {"state": "done"}
                return
            in_use = bool(props.get("Connected"))            # a radio already being connected keeps its link
            self._set(state="pairing")
            pair = asyncio.ensure_future(_call(bus, dev, "org.bluez.Device1", "Pair", timeout=self.WAIT + 60))
            stop = asyncio.ensure_future(self._stop.wait())
            await asyncio.wait({pair, stop}, return_when=asyncio.FIRST_COMPLETED)
            if not pair.done():
                pair.cancel()
                try:
                    await _call(bus, dev, "org.bluez.Device1", "CancelPairing", timeout=5)
                except Exception:
                    pass
                end = {"state": "failed", "error": "Pairing was canceled."}
                return
            stop.cancel()
            try:
                pair.result()
            except BlueError as e:
                if e.name != "org.bluez.Error.AlreadyExists":       # paired already: that is what was wanted
                    raise
            await _call(bus, dev, PROPS, "Set", "ssv", ["org.bluez.Device1", "Trusted", Variant("b", True)])
            if not in_use:
                try:
                    await _call(bus, dev, "org.bluez.Device1", "Disconnect", timeout=8)     # free the radio until it is added and connected
                except Exception:
                    pass
            end = {"state": "done"}
        except Exception as e:
            end = {"state": "failed", "error": words(e)}
        finally:
            self._asked, self._number = False, None
            self._set(number=None, **(end or {"state": "failed", "error": "Pairing canceled."}))

    async def _find(self, bus, adapter, address):
        """BlueZ forgets radios it is not paired with soon after a scan: look again until this one shows up."""
        await _call(bus, adapter, "org.bluez.Adapter1", "StartDiscovery")
        try:
            end = time.monotonic() + self.FIND
            while time.monotonic() < end and not self._stop.is_set():
                await asyncio.sleep(0.5)
                dev, props = _device(await _objects(bus), address)
                if dev is not None:
                    return dev, props
        finally:
            try:
                await _call(bus, adapter, "org.bluez.Adapter1", "StopDiscovery", timeout=5)
            except Exception:
                pass
        raise RadioError("Radio not found. Is it in range, powered on, and not connected to a phone?")


def _make_agent(pairing):
    """The object BlueZ asks when a radio wants pairing."""
    from dbus_fast import DBusError
    from dbus_fast.service import ServiceInterface, method

    async def wanted(device):
        value = pairing.preset()
        if value is None:
            try:
                value = await pairing.ask(device, "number")
            except asyncio.TimeoutError:
                raise DBusError("org.bluez.Error.Canceled", "No pairing PIN was entered.")
        return value

    class Agent(ServiceInterface):
        def __init__(self):
            super().__init__("org.bluez.Agent1")

        @method()
        async def RequestPasskey(self, device: "o") -> "u":
            return await wanted(device)

        @method()
        async def RequestPinCode(self, device: "o") -> "s":
            return "%06d" % await wanted(device)

        @method()
        async def RequestConfirmation(self, device: "o", passkey: "u"):
            try:
                ok = await pairing.ask(device, "confirm", "%06d" % passkey)
            except asyncio.TimeoutError:
                ok = False
            if not ok:
                raise DBusError("org.bluez.Error.Rejected", "The PINs did not match.")

        @method()
        async def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):
            if (pairing.state or {}).get("state") != "show":
                await pairing.ask(device, "show", "%06d" % passkey)

        @method()
        async def DisplayPinCode(self, device: "o", pincode: "s"):
            await pairing.ask(device, "show", pincode)

        # This agent stays registered (and is the default) so that radios can ask for their PIN. A pairing without a
        # PIN, or a service connection from an untrusted device, is allowed only for the radio being paired from the
        # page right now: anything else nearby is refused, not paired silently. Paired radios are trusted, and BlueZ
        # does not ask about services of trusted devices.
        @method()
        def RequestAuthorization(self, device: "o"):
            if not pairing.pairing_here(device):
                raise DBusError("org.bluez.Error.Rejected", "Pairing is accepted only for the radio being paired in MeshFu.")

        @method()
        def AuthorizeService(self, device: "o", uuid: "s"):
            if not pairing.pairing_here(device):
                raise DBusError("org.bluez.Error.Rejected", "Only radios paired in MeshFu may connect.")

        @method()
        def Cancel(self):
            pairing.gave_up()

        @method()
        def Release(self):
            pass

    return Agent()
