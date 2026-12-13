"""The TAK stress test plugin: how a TAK server holds up under a number of devices.

Simulated devices connect to the server and each reports a position at a set pace. One more connection only
listens, and every position that comes back through the server is timed. The result says how many connected and
how fast, how many reports were sent and how many arrived, how long they took, and where it broke.

It works with any server that speaks the TAK stream: the official TAK Server and OpenTAKServer over TLS with the
certificate MeshFu holds for that server (TAK Server plugin), FreeTAKServer the same way or over plain TCP.

The simulated devices are real traffic on that server: people connected to it see them on their maps while the
test runs. They are named LT-001..., sit in a small ring around the place given, and expire half a minute after
the last report. One test at a time, for administrators, with fixed upper limits, and never while MeshFu is dark.
"""
import asyncio, math, ssl, time
from xml.sax.saxutils import quoteattr

from .tak import stamp, split_events

import re
TIMED, UID = re.compile(rb"lt:(\d+):(\d+)"), re.compile(rb"""uid=["']([^"']+)["']""")
LIMITS = {"clients": (1, 200), "per_minute": (1, 120), "seconds": (10, 300)}
MARK = "MESHFU-LOADTEST-"


class TakStressError(Exception):
    pass


def report(uid, callsign, lat, lon, seq, now):
    """One simulated device's position. seq 0 is the device saying who it is (a new connection's first packet, kept plain:
    FreeTAKServer drops a connection whose first event has remarks). Later ones carry when they were sent in the
    remarks, so the listener can time them, under a uid of their own beside the device's (FreeTAKServer passes on
    what a device reports about something else, not a device's own repeated position)."""
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid=%s type="a-f-G-U-C" how="m-g" time="%s" start="%s" stale="%s"><point lat="%.6f" lon="%.6f" hae="9999999.0" ce="50.0" le="9999999.0"/>'
            '<detail><contact callsign=%s endpoint="*:-1:stcp"/><takv device="MeshFu load test" platform="meshfu" os="Linux" version="1"/><uid Droid=%s/><__group name="Yellow" role="Team Member"/>'
            '%s</detail></event>' % (quoteattr(uid), stamp(now), stamp(now), stamp(now + 30), lat, lon, quoteattr(callsign), quoteattr(callsign), "<remarks>lt:%d:%d</remarks>" % (seq, int(now * 1000)) if seq else "")).encode()


def pct(values, p):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * p / 100))], 1)


class TakStress:
    def __init__(self, account, is_dark=lambda: False):
        self.account, self.is_dark = account, is_dark          # account: services/takserver.py, for the certificate and where its server is
        self.run, self.last, self._task = None, None, None

    def view(self):
        a = self.account.conf() if self.account else {}
        return {"limits": LIMITS, "running": self._public(self.run), "last": self.last,
                "account": {"host": a.get("host") or "", "port": a.get("stream_port"), "has_certificate": bool(self.account and self.account.has_cert())}}

    @staticmethod
    def _public(run):
        return None if not run else {k: v for k, v in run.items() if not k.startswith("_")}

    def start(self, body, lat=0.0, lon=0.0):
        if self.is_dark():
            raise TakStressError("MeshFu is dark: no test is run.")
        if self.run and self.run["state"] == "running":
            raise TakStressError("A test is already running.")
        if self.run and self.run["state"] == "stopping":            # two listeners on the same devices would count each other's reports
            raise TakStressError("The last test is still stopping. Try again in a few seconds.")
        want = {}
        for k, (lo, hi) in LIMITS.items():
            try:
                want[k] = max(lo, min(hi, int(body.get(k))))
            except (TypeError, ValueError):
                raise TakStressError("Enter the number of devices, reports per minute and seconds.")
        host, tls = str(body.get("host") or "").strip()[:200], bool(body.get("tls"))
        try:
            port = int(body.get("port"))
            assert 1 <= port <= 65535 and host
        except (TypeError, ValueError, AssertionError):
            raise TakStressError("Enter the server's address and its stream port.")
        if tls and not (self.account and self.account.has_cert() and self.account.conf()["host"] == host):
            raise TakStressError("A test over TLS uses the certificate MeshFu holds for that server: connect the TAK Server plugin to %s first." % host)
        self.run = dict(want, host=host, port=port, tls=tls, lat=float(lat or 0), lon=float(lon or 0), state="running", started=time.time(), connected=0, failed=0, dropped=0, sent=0, received=0, note="",
                        _lat=[], _conn=[], _line={}, _seen=set())
        self._task = asyncio.get_running_loop().create_task(self._go(self.run))
        return self.view()

    def stop(self):
        if self.run and self.run["state"] == "running":
            self.run["state"], self.run["_stop_at"] = "stopping", time.time()
        return self.view()

    # ---- the test
    async def _open(self, r):
        ctx = check = None
        if r["tls"]:
            ctx, check = self.account.stream_context()
        t0 = time.time()
        reader, writer = await asyncio.wait_for(asyncio.open_connection(r["host"], r["port"], ssl=ctx, server_hostname=r["host"] if ctx else None), 15)
        if check:
            check(writer.get_extra_info("ssl_object"))
        return reader, writer, (time.time() - t0) * 1000

    async def _device(self, r, n, end):
        uid, call = "%s%03d" % (MARK, n), "LT-%03d" % n
        ang = 2 * math.pi * n / max(1, r["clients"])
        lat, lon = r["lat"] + 0.004 * math.cos(ang), r["lon"] + 0.006 * math.sin(ang)
        try:
            reader, writer, ms = await self._open(r)
        except Exception as e:
            r["failed"] += 1
            r["note"] = r["note"] or "A device could not connect: %s" % (str(e)[:120] or e.__class__.__name__)
            return
        r["connected"] += 1
        r["_conn"].append(ms)
        drain = asyncio.get_running_loop().create_task(self._swallow(reader))
        gap, seq = 60.0 / r["per_minute"], 0
        try:
            writer.write(report(uid, call, lat, lon, 0, time.time()))        # who this is, alone in its first packet
            await writer.drain()
            await asyncio.sleep(1.5 + gap * (n % 10) / 10)                    # not all at the same instant
            while time.time() < end and r["state"] == "running":
                seq += 1
                writer.write(report(uid + "-T", call, lat, lon, seq, time.time()))
                await asyncio.wait_for(writer.drain(), 10)
                r["sent"] += 1
                sec = int(time.time() - r["started"])
                r["_line"].setdefault(sec, [0, 0])[0] += 1
                await asyncio.sleep(gap)
        except Exception as e:
            r["dropped"] += 1
            r["note"] = r["note"] or "A device lost its connection: %s" % (str(e)[:120] or e.__class__.__name__)
        finally:
            drain.cancel()
            writer.close()

    @staticmethod
    async def _swallow(reader):
        try:
            while await reader.read(65536):
                pass
        except Exception:
            pass

    async def _listen(self, r, end):
        try:
            reader, writer, _ms = await self._open(r)
        except Exception as e:
            r["note"] = "The listening connection could not be made, so nothing can be timed: %s" % (str(e)[:120] or e.__class__.__name__)
            return
        try:
            writer.write(report(MARK + "LISTENER", "LT-listener", r["lat"], r["lon"], 0, time.time()))
            await writer.drain()
            buf = b""
            while time.time() < min(end, r.get("_stop_at") or end) + 3:      # stopped: reports still on their way get 3 s, as at the planned end
                try:
                    data = await asyncio.wait_for(reader.read(65536), 1)
                except asyncio.TimeoutError:
                    continue
                if not data:
                    r["note"] = r["note"] or "The server closed the listening connection."
                    return
                events, buf = split_events(buf + data)
                now = time.time()
                for ev in events:
                    m, u = TIMED.search(ev), UID.search(ev)          # servers rewrite events: FreeTAKServer moves the remarks into an attribute
                    if not m or not u or MARK.encode() not in u.group(1):
                        continue
                    seq, sent_ms = m.group(1), m.group(2)
                    key = (u.group(1), int(seq))
                    if int(seq) == 0 or key in r["_seen"]:
                        continue
                    r["_seen"].add(key)
                    r["received"] += 1
                    r["_lat"].append(max(0.0, now * 1000 - int(sent_ms)))
                    r["_line"].setdefault(int(now - r["started"]), [0, 0])[1] += 1
        finally:
            writer.close()

    async def _go(self, r):
        end = r["started"] + r["seconds"]
        listener = asyncio.get_running_loop().create_task(self._listen(r, end))
        await asyncio.sleep(1.5)
        devices = []
        for n in range(1, r["clients"] + 1):
            devices.append(asyncio.get_running_loop().create_task(self._device(r, n, end)))
            await asyncio.sleep(0.03)                                         # a server is not hit with every connection in the same millisecond
        await asyncio.gather(*devices, return_exceptions=True)
        await asyncio.gather(listener, return_exceptions=True)
        r["state"] = "stopped" if r["state"] == "stopping" else "done"
        r["ended"] = time.time()
        sent, got = r["sent"], r["received"]
        r["delivered_percent"] = round(100.0 * got / sent, 1) if sent else None
        r["latency_ms"] = {"median": pct(r["_lat"], 50), "p95": pct(r["_lat"], 95), "worst": pct(r["_lat"], 100)}
        r["connect_ms"] = {"median": pct(r["_conn"], 50), "p95": pct(r["_conn"], 95), "worst": pct(r["_conn"], 100)}
        r["timeline"] = [[s, v[0], v[1]] for s, v in sorted(r["_line"].items())]
        ok = r["connected"] == r["clients"] and not r["dropped"]
        if not r["connected"]:
            verdict = "No device could connect."
        elif not ok:
            verdict = "The server did not hold every device: %d of %d connected, %d lost their connection." % (r["connected"], r["clients"], r["dropped"])
        elif sent and got >= sent * 0.99 and (r["latency_ms"]["p95"] or 0) < 1000:
            verdict = "The server held this load: every device stayed connected, reports arrived, 95 in 100 within %s ms." % r["latency_ms"]["p95"]
        elif sent and got >= sent * 0.9:
            verdict = "The server held the devices but was slow or lost some reports: %s%% arrived, 95 in 100 within %s ms." % (r["delivered_percent"], r["latency_ms"]["p95"])
        else:
            verdict = "Reports did not come back through the server (%s%% arrived). The server may not pass these devices' reports to each other, or it is overloaded." % r["delivered_percent"]
        r["verdict"] = verdict
        self.last = self._public(r)
