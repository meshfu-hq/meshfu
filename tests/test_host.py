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
