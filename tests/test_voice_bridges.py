"""Voice bridges (services/voice_bridges.py), with stand-in radios: Meshtastic push-to-talk, an analog radio under a
license, a Loom voice room and a text-only channel. Nothing here sends or keys anything real."""
import array, asyncio, base64, math, time

import pytest

from meshfu.core.hub import Hub
from meshfu.core.radios import Radios
from meshfu.core.store import Store
from meshfu.drivers.base import RadioError
from meshfu.services import voice_bridges as V

TONE = array.array("h", (int(8000 * math.sin(2 * math.pi * 440 * i / 8000)) for i in range(2560))).tobytes()   # 320 ms, loud
QUIET = b"\x00\x00" * 2560


class Proc:
    def __init__(self, about, channels=(), room=None):
        self.about, self.status, self.calls, self.room, self.chans = about, {"state": "connected"}, [], room, list(channels)
        self.check = {"ok": True, "why": ""}

    async def call(self, method, timeout=None, **kw):
        self.calls.append((method, kw))
        if method == "channels":
            return self.chans
        if method == "ptt_check":
            return self.check
        if method == "ptt_begin":
            return {"session": "s%d" % len(self.calls)}
        if method == "rooms_status":
            return self.room
        if method == "send_text":
            return {"packet_id": "p1", "from_id": "!me", "ack": "sent"}
        return {}

    def did(self, method):
        return [kw for m, kw in self.calls if m == method]


MT = {"protocol": "meshtastic", "capabilities": ["channels"], "extras": ["ptt_check", "ptt_begin", "ptt_audio", "ptt_end"]}
FM = {"protocol": "analog", "capabilities": ["channels", "voice", "licensed"], "extras": ["ptt_check", "ptt_begin", "ptt_audio", "ptt_end"]}
MC = {"protocol": "meshcore", "capabilities": ["channels"], "extras": []}
RN = {"protocol": "reticulum", "capabilities": ["direct"], "extras": ["loom_endpoint", "rooms_status", "rooms_talk"]}
PRIVATE = {"index": 1, "used": True, "name": "Family", "title": "Family", "private": True, "fp": "fp-family"}
OPEN = {"index": 0, "used": True, "name": "LongFast", "title": "LongFast", "private": False, "fp": "fp-open"}
ANALOG = {"index": 0, "used": True, "name": "146.520 MHz", "title": "146.520 MHz", "private": False, "fp": "analog"}
ROOM = {"available": True, "server": "ab" * 16, "room": 2, "rooms": [{"id": 1, "name": "Lobby", "locked": False}, {"id": 2, "name": "Team", "locked": True}]}


class Host:
    def __init__(self, procs):
        self.procs = procs

    def get(self, rid):
        return self.procs.get(rid)


class Link:
    def __init__(self):
        self.ws, self.error, self.sent = object(), "", []

    async def send(self, pcm):
        self.sent.append(pcm)

    async def stop(self):
        pass


@pytest.fixture
def world(tmp_path):
    procs = {"mt1": Proc(MT, [OPEN, PRIVATE]), "fm1": Proc(FM, [ANALOG]), "mc1": Proc(MC, [dict(PRIVATE, fp="fp-mc")]), "mc2": Proc(MC, [dict(PRIVATE, fp="fp-mc2")]),
             "rn1": Proc(RN, room=ROOM)}
    store = Store(str(tmp_path / "m.db"))
    radios = Radios(store, Host(procs), Hub())
    for rid, p in procs.items():
        radios.learned(rid, p.chans)
    lic = {"fm1": True}
    radios.licensed = lambda rid: lic.get(rid, False)
    vb = V.VoiceBridges(store, radios, licensed=radios.licensed, loom=None)
    vb._links["rn1"] = Link()
    return type("W", (), {"procs": procs, "store": store, "radios": radios, "vb": vb, "lic": lic})


def run(coro):
    return asyncio.run(coro)


def ptt(world, rid, pcm, who="!a1b2c3d4", channel=1):
    world.radios.hub.publish(rid, "ptt", {"from": who, "channel": channel, "pcm": base64.b64encode(pcm).decode()})


async def settle(world):
    for _ in range(20):
        await asyncio.sleep(0)
    for q in world.vb._queues.values():
        while not q.empty():
            await asyncio.sleep(0.01)
    for _ in range(20):
        await asyncio.sleep(0)


def test_ends_are_checked_and_a_new_bridge_starts_off(world):
    async def go():
        vb = world.vb
        with pytest.raises(RadioError, match="open channel"):
            await vb.add({"radio": "mt1", "channel": 0}, {"radio": "fm1"})
        world.lic["fm1"] = False
        with pytest.raises(RadioError, match="station identification"):
            await vb.add({"radio": "mt1", "channel": 1}, {"radio": "fm1"})
        world.lic["fm1"] = True
        world.procs["fm1"].check = {"ok": False, "why": "This radio has not been confirmed as yours to transmit with."}
        with pytest.raises(RadioError, match="confirmed as yours"):
            await vb.add({"radio": "mt1", "channel": 1}, {"radio": "fm1"})
        world.procs["fm1"].check = {"ok": True, "why": ""}
        with pytest.raises(RadioError, match="Neither end carries voice"):
            await vb.add({"radio": "mc1", "channel": 1}, {"radio": "mc2", "channel": 1})
        with pytest.raises(RadioError, match="only be joined to an analog radio"):
            await vb.add({"radio": "mc1", "channel": 1}, {"radio": "mt1", "channel": 1})
        world.procs["rn1"].room = dict(ROOM, room=1)
        with pytest.raises(RadioError, match="no password"):
            await vb.add({"radio": "rn1"}, {"radio": "mt1", "channel": 1})
        world.procs["rn1"].room = ROOM
        b = await vb.add({"radio": "mt1", "channel": 1}, {"radio": "fm1"}, speak=True)
        assert not b["enabled"] and [e["kind"] for e in b["ends"]] == ["ptt", "analog"] and b["speak"]
        with pytest.raises(RadioError, match="already joined"):
            await vb.add({"radio": "fm1"}, {"radio": "mt1", "channel": 1})
        t = await vb.add({"radio": "mc1", "channel": 1}, {"radio": "fm1", "send": False})
        assert [e["send"] for e in t["ends"]] == [False, True]          # text one way only: spoken on the analog radio
        with pytest.raises(RadioError, match="no speech-to-text"):
            await vb.update(t["id"], {"a_send": True})
        r = await vb.add({"radio": "rn1"}, {"radio": "mt1", "channel": 1})
        assert r["ends"][0]["kind"] == "room" and r["ends"][0]["name"] == "Team"
        world.lic["fm1"] = False                                         # identification switched off: it cannot be switched on
        with pytest.raises(RadioError, match="station identification is off"):
            await vb.update(b["id"], {"enabled": True})
    run(go())


async def bridge(world, a, b, **kw):
    br = await world.vb.add(a, b, **kw)
    await world.vb.update(br["id"], {"enabled": True})
    return br


def test_voice_goes_across_one_talker_at_a_time_and_ends_after_quiet(world):
    async def go():
        br = await bridge(world, {"radio": "mt1", "channel": 1}, {"radio": "fm1"})
        fm, mt = world.procs["fm1"], world.procs["mt1"]
        ptt(world, "mt1", TONE)
        ptt(world, "mt1", TONE)
        await settle(world)
        assert len(fm.did("ptt_begin")) == 1 and len(fm.did("ptt_audio")) == 2 and fm.did("ptt_audio")[0]["session"].startswith("s")
        assert base64.b64decode(fm.did("ptt_audio")[0]["pcm"]) == TONE
        ptt(world, "mt1", TONE, who="!other")                            # someone else on the mesh, while Alice holds the floor
        ptt(world, "mt1", TONE, who="!other")
        ptt(world, "fm1", TONE, who="analog", channel=0)                 # and the analog radio itself: its own transmission (echo)
        await settle(world)
        assert len(fm.did("ptt_audio")) == 2 and not mt.did("ptt_begin")
        assert world.vb.one(br["id"])["dropped"] == 1 and "same time" in world.vb.one(br["id"])["note"]     # said once, not per piece
        assert world.vb.one(br["id"])["talking"] == {"side": "a", "who": "!a1b2c3d4"}
        await world.vb.tick(time.time() + V.GAP + 0.1)                   # quiet: the transmission ends, the radio is let go
        assert len(fm.did("ptt_end")) == 1 and world.vb.one(br["id"])["carried"] == 1
        world.vb._tx_until["fm1"] = 0                                    # after the echo time: the analog radio is heard again
        ptt(world, "fm1", TONE, who="analog", channel=0)
        await settle(world)
        assert len(mt.did("ptt_begin")) == 1 and mt.did("ptt_begin")[0]["channel"] == 1 and len(mt.did("ptt_audio")) == 1
    run(go())


def test_limits_dark_and_one_way(world):
    async def go():
        br = await bridge(world, {"radio": "mt1", "channel": 1}, {"radio": "fm1"}, max_s=5, per_minute_s=10)
        fm = world.procs["fm1"]
        for _ in range(20):                                              # 6.4 s of speech: cut at 5
            ptt(world, "mt1", TONE)
        await settle(world)
        assert len(fm.did("ptt_audio")) == 16 and len(fm.did("ptt_end")) == 1 and "cut at 5" in world.vb.one(br["id"])["note"]
        await world.vb.tick(time.time() + V.GAP + 0.1)
        for _ in range(16):                                              # the next: up to 10 s in a minute
            ptt(world, "mt1", TONE)
        await settle(world)
        await world.vb.tick(time.time() + V.GAP + 0.1)
        ptt(world, "mt1", TONE)
        await settle(world)
        assert "seconds of voice in a minute" in world.vb.one(br["id"])["note"]
        n = len(fm.did("ptt_begin"))
        world.vb._used.clear()
        world.radios.is_dark = lambda: True
        await world.vb.tick(time.time() + V.GAP + 0.1)
        ptt(world, "mt1", TONE)
        await settle(world)
        assert len(fm.did("ptt_begin")) == n and "dark" in world.vb.one(br["id"])["note"]
        world.radios.is_dark = lambda: False
        await world.vb.update(br["id"], {"a_send": False})               # into the mesh no more
        world.vb._tx_until.clear()
        ptt(world, "fm1", TONE, who="analog", channel=0)
        await settle(world)
        assert not world.procs["mt1"].did("ptt_begin")
    run(go())


def test_the_minute_limit_cuts_a_transmission_under_way(world):
    async def go():
        br = await bridge(world, {"radio": "mt1", "channel": 1}, {"radio": "fm1"}, max_s=60, per_minute_s=10)
        fm = world.procs["fm1"]
        for _ in range(40):                                              # 12.8 s in one go: cut once 10 s have gone out
            ptt(world, "mt1", TONE)
        await settle(world)
        assert len(fm.did("ptt_audio")) == 32 and len(fm.did("ptt_end")) == 1
        assert "seconds of voice in a minute" in world.vb.one(br["id"])["note"]
    run(go())


def test_a_channel_that_opens_up_stops_the_bridge(world):
    async def go():
        br = await bridge(world, {"radio": "mt1", "channel": 1}, {"radio": "fm1"})
        world.radios.learned("mt1", [OPEN, dict(PRIVATE, private=False)])
        ptt(world, "mt1", TONE)
        await settle(world)
        assert not world.procs["fm1"].did("ptt_begin") and "now open" in world.vb.one(br["id"])["note"]
        assert world.vb.one(br["id"])["ends"][0]["problem"] == "the channel is now open"
    run(go())


def test_text_is_spoken_on_the_analog_radio_only_when_chosen(world):
    async def go():
        br = await bridge(world, {"radio": "mc1", "channel": 1}, {"radio": "fm1", "send": False})
        msg = {"id": 1, "radio_id": "mc1", "direction": "rx", "channel": 1, "peer": None, "from_id": "a1b2", "from_name": "Sam", "text": "on our way"}
        world.radios.hub.publish("mc1", "message", msg)
        await settle(world)
        assert not world.procs["fm1"].did("send_text")
        await world.vb.update(br["id"], {"speak": True})
        world.radios.hub.publish("mc1", "message", msg)
        world.radios.hub.publish("mc1", "message", dict(msg, text="»MT Ann: carried before"))     # a bridged message is not spoken again
        await settle(world)
        await asyncio.sleep(0.05)
        said = world.procs["fm1"].did("send_text")
        assert [s["text"] for s in said] == ["Message from Sam: on our way"]
        world.lic["fm1"] = False
        world.radios.hub.publish("mc1", "message", dict(msg, text="again"))
        await settle(world)
        await asyncio.sleep(0.05)
        assert len(world.procs["fm1"].did("send_text")) == 1 and "station identification is off" in world.vb.one(br["id"])["note"]
    run(go())


def test_a_voice_room_both_ways(world):
    async def go():
        br = await bridge(world, {"radio": "rn1"}, {"radio": "mt1", "channel": 1})
        rn, mt, link = world.procs["rn1"], world.procs["mt1"], world.vb._links["rn1"]
        world.vb.heard("rn1", TONE, who="room")                          # the room talks: into the mesh channel
        await settle(world)
        assert len(mt.did("ptt_begin")) == 1 and len(mt.did("ptt_audio")) == 1
        await world.vb.tick(time.time() + V.GAP + 0.1)
        world.vb._tx_until.clear()
        ptt(world, "mt1", TONE)                                          # the mesh talks: into the room, at 48 kHz
        await settle(world)
        assert rn.did("rooms_talk") == [{"down": True}] and link.sent == [TONE]     # the room's link turns it into 48 kHz
        await world.vb.tick(time.time() + V.GAP + 0.1)
        assert rn.did("rooms_talk")[-1] == {"down": False}
        world.procs["rn1"].room = dict(ROOM, room=1)                     # moved to an open room: nothing more is carried
        world.vb._tx_until.clear()
        ptt(world, "mt1", TONE)
        await settle(world)
        assert len(link.sent) == 1 and "no password" in world.vb.one(br["id"])["note"]
    run(go())


def test_sound_rates_and_the_room_gate():
    assert len(V.down6(b"\x01\x00" * 4800)) == 1600 and len(V.up6(b"\x01\x00" * 800)) == 9600
    assert V.down6(array.array("h", [600] * 12).tobytes()) == array.array("h", [600, 600]).tobytes()
    got = []
    link = V.RoomLink("rn1", None, lambda rid, pcm: got.append(pcm))
    link.take(QUIET)
    assert got == []
    link.take(TONE)
    link.take(QUIET)                                                     # a moment of quiet after speech is still carried
    assert len(got) == 2
    class WS:
        def __init__(self):
            self.out = []

        async def send(self, b):
            self.out.append(b)
    link.ws = WS()
    asyncio.run(link.send(TONE))
    assert len(link.ws.out[0]) == len(TONE) * 6
    assert V.kind_of(MT) == "ptt" and V.kind_of(FM) == "analog" and V.kind_of(RN) == "room" and V.kind_of(MC) == "text"
    assert V.kind_of({"capabilities": ["receive_only"]}) is None


def test_a_licensed_radio_sends_only_with_identification(tmp_path):
    procs = {"fm1": Proc(FM, [ANALOG])}
    store = Store(str(tmp_path / "m.db"))
    radios = Radios(store, Host(procs), Hub())

    async def go():
        with pytest.raises(RadioError, match="station identification"):
            await radios.send_text("fm1", "hello")
        assert not procs["fm1"].did("send_text")
        radios.licensed = lambda rid: True
        await radios.send_text("fm1", "hello")
        assert procs["fm1"].did("send_text")[0]["text"] == "hello"
    run(go())
