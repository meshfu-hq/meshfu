import asyncio
import pytest
from meshfu.drivers.base import RadioError
from meshfu.drivers.host import DriverHost


def run(coro):
    return asyncio.run(coro)


async def until(cond, seconds=10):
    for _ in range(int(seconds * 20)):
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


def test_demo_driver_runs_in_its_own_process_and_sends():
    async def go():
        packets, events = [], []
        host = DriverHost(lambda rid, p: packets.append(p), lambda rid, k, d: events.append((k, d)))
        r = host.add("dm1", "demo", "x", {"period": 0.05})
        r.start()
        assert await until(lambda: r.status["state"] == "connected" and len(packets) > 12)
        assert r.about["capabilities"] and r.status["me"]["id"] == "!demo0000"
        assert isinstance(packets[0]["raw"], bytes)
        sent = await r.call("send_text", text="hi", peer="!demo0001")
        assert await until(lambda: any(f.get("fact") == "ack" and f["packet_id"] == sent["packet_id"] for p in packets for f in p.get("facts", [])))
        with pytest.raises(RadioError):
            await r.call("send_text", text="x" * 500)
        with pytest.raises(RadioError):
            await r.call("os_system")
        pid = r.proc.pid
        await host.close()
        assert r.proc.returncode is not None and r.status["state"] == "disconnected" and pid
    run(go())


def test_a_leaking_driver_is_killed_and_started_again():
    async def go():
        host = DriverHost(lambda *a: None, lambda *a: None, limits={"threads": 12}, watch_every=0.1, backoff_scale=0.01)
        r = host.add("dm1", "demo", "x", {"period": 0.01, "leak": True})
        r.start()
        assert await until(lambda: r.restarts >= 2, 20)
        assert await until(lambda: "threads" in r.status["error"] or r.status["state"] in ("connecting", "connected"))
        await host.close()
    run(go())


def test_an_unknown_protocol_is_an_error_not_a_crash():
    async def go():
        host = DriverHost(lambda *a: None, lambda *a: None, backoff_scale=0.01)
        r = host.add("zz1", "nonsense", "x")
        r.start()
        assert await until(lambda: "No driver" in r.status["error"])
        with pytest.raises(RadioError):
            await r.call("send_text", text="hi")
        await host.close()
    run(go())


def test_the_restart_pause_is_short_after_a_long_run_and_grows_with_quick_failures():
    from meshfu.drivers.host import pause_for
    assert [pause_for(n) for n in (0, 1, 2, 3, 4, 5, 9)] == [2, 2, 5, 15, 30, 60, 60]


def test_a_line_over_the_limit_fails_only_its_own_request():
    """A driver's answer longer than the host's line limit is read past and dropped: the request it answers fails, the
    next lines are read as before, and the driver is not ended."""
    import types
    from meshfu.drivers import host as H

    async def go():
        events = []
        h = DriverHost(lambda rid, p: None, lambda rid, k, d: events.append(k))
        r = h.add("dm1", "demo", "x")
        out = asyncio.StreamReader(limit=100)
        r.proc = types.SimpleNamespace(stdout=out)
        loop = asyncio.get_running_loop()
        big, small = loop.create_future(), loop.create_future()
        r._waiting = {1: big, 2: small}
        out.feed_data(b'{"re":1,"ok":true,"result":"' + b"x" * 1000 + b'"}\n')
        out.feed_data(b'{"ev":"x' + b"y" * 300 + b'"}\n')                      # a long event: dropped too
        out.feed_data(b'{"re":2,"ok":true,"result":5}\n{"ev":"note","data":1}\n')
        out.feed_eof()
        await r._read()
        with pytest.raises(RadioError, match="too large"):
            big.result()
        assert small.result() == 5 and events == ["note"]
    run(go())


CRASHING = '''
import sys, threading, time
from meshfu.drivers.base import Driver


class Crashing(Driver):
    protocol, title = "crashing", "Crashing"

    def start(self):
        for i in range(%(chatter)d):
            sys.stderr.write("chatter %%d %%s\\n" %% (i, "x" * 200))
        sys.stderr.write("ERROR:somelib:the library is unhappy\\n")
        sys.stderr.flush()
        self.set_state("connected")
        def boom():
            time.sleep(0.2)
            {}["missing key"]
        threading.Thread(target=boom, name="reader").start()

    def stop(self):
        pass
'''


def _crashing_host(tmp_path, chatter, events):
    (tmp_path / "crashing_drv.py").write_text(CRASHING % {"chatter": chatter})
    host = DriverHost(lambda rid, p: None, lambda rid, k, d: events.append((k, d)), backoff_scale=0.01)
    host.resolve = lambda protocol: {"paths": [str(tmp_path)], "module": "crashing_drv", "class": "Crashing", "plugin": "test"}
    return host


def test_a_crash_in_a_driver_reaches_the_log_and_its_last_lines_are_kept(tmp_path, caplog):
    """A driver's error output went to /dev/null, so a traceback in a driver was seen nowhere. Now it is read all the
    time (a driver that writes megabytes of it is not held up), its last 200 lines are kept for the radio, and the
    traceback and the error line go into MeshFu's log with the radio's id."""
    import logging
    caplog.set_level(logging.INFO, logger="meshfu.drivers")

    async def go():
        events = []
        host = _crashing_host(tmp_path, 10000, events)                 # about 2 MB before it says it is connected
        r = host.add("cr1", "crashing", "x")
        r.start()
        assert await until(lambda: r.status["state"] == "connected", 20)
        assert await until(lambda: any("KeyError" in x["line"] for x in r.driver_log()), 10)
        await host.close()
        return r
    r = run(go())
    kept = r.driver_log()
    assert len(kept) == 200 and all(set(x) == {"t", "line"} for x in kept)
    assert any(x["line"].startswith("Traceback (most recent call last):") for x in kept) and kept[-1]["line"].startswith("KeyError")
    said = [rec.getMessage() for rec in caplog.records if rec.name == "meshfu.drivers" and rec.levelno >= logging.ERROR]
    assert any("radio cr1" in m and "the library is unhappy" in m for m in said)
    tb = next(m for m in said if "Traceback" in m)
    assert "radio cr1" in tb and "Exception in thread reader" in tb and "KeyError: 'missing key'" in tb
    assert not any("chatter" in m for m in said)                          # ordinary output is kept, not logged


def test_a_chatty_driver_cannot_flood_the_log(caplog):
    """At most 20 lines a minute of one radio's error output go into MeshFu's log; how many more were left out is said
    once; a long traceback keeps its start and its end (the exception)."""
    import logging
    from meshfu.drivers import host as H
    caplog.set_level(logging.INFO, logger="meshfu.drivers")
    r = DriverHost(lambda *a: None, lambda *a: None).add("ch1", "demo", "x")
    for i in range(500):
        r._stderr_line(b"ERROR: trouble %d" % i)
    logged = [rec.getMessage() for rec in caplog.records if rec.name == "meshfu.drivers" and rec.levelno >= logging.ERROR]
    assert len(logged) == H.LOG_PER_MIN and len(r.driver_log()) == H.STDERR_KEEP and r.driver_log()[-1]["line"] == "ERROR: trouble 499"
    r._budget[0] -= 61                                                    # a minute later
    caplog.clear()
    tb = [b"Traceback (most recent call last):"] + [b'  File "x.py", line %d, in f' % i for i in range(40)] + [b"ValueError: the end"]
    for line in tb:
        r._stderr_line(line)
    msgs = [(rec.levelno, rec.getMessage()) for rec in caplog.records if rec.name == "meshfu.drivers"]
    assert msgs[0][0] == logging.WARNING and "480 more lines" in msgs[0][1]
    lines = msgs[1][1].split("\n")[1:]
    assert len(lines) == H.LOG_PER_MIN and lines[0].startswith("Traceback") and lines[-1] == "ValueError: the end" and "left out" in lines[1]
    r._stderr_line(b"x" * 100000)
    assert len(r.driver_log()[-1]["line"]) < 2100
