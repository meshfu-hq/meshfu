import asyncio, json, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services.location import distance_m, parse_gpsd, parse_mmcli, parse_nmea

H = {"Authorization": "Bearer tok"}


def test_parsers():
    assert parse_gpsd('{"class":"TPV","mode":3,"lat":47.1,"lon":8.2,"altMSL":410.5,"epx":3,"epy":4}') == {"lat": 47.1, "lon": 8.2, "alt": 410.5, "accuracy": 4, "speed": None}
    assert parse_gpsd('{"class":"TPV","mode":1}') is None and parse_gpsd('{"class":"SKY"}') is None and parse_gpsd("junk") is None
    gga = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
    f = parse_nmea(gga)
    assert round(f["lat"], 4) == 48.1173 and round(f["lon"], 4) == 11.5167 and f["alt"] == 545.4
    assert parse_nmea(gga[:-2] + "00") is None                     # bad checksum
    assert parse_nmea("$GPGGA,123519,,,,,0,00,,,M,,M,,*66") is None  # no fix
    rmc = parse_nmea("$GPRMC,123519,A,4807.038,S,01131.000,W,022.4,084.4,230394,003.1,W*65")
    assert rmc and rmc["lat"] < 0 and rmc["lon"] < 0
    fix, words = parse_mmcli(json.dumps({"modem": {"location": {"gps": {"latitude": "47,5", "longitude": "8.5", "altitude": "400"}}}}))
    assert fix == {"lat": 47.5, "lon": 8.5, "alt": 400.0, "accuracy": None}
    fix, words = parse_mmcli(json.dumps({"modem": {"location": {"gps": {"latitude": "--", "longitude": "--"}, "3gpp": {"mcc": "228", "mnc": "01", "cid": "00AB12"}}}}))
    assert fix is None and "not a position" in words
    assert parse_mmcli("nonsense")[0] is None
    assert 110000 < distance_m((47, 8), (48, 8)) < 112500


@pytest.fixture
def client(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    with TestClient(app) as c:
        c.app = app
        yield c


def test_sources_order_and_following(client):
    loc = client.app.state.location
    assert client.get("/api/location", headers=H).json()["fix"] is None
    assert client.put("/api/location", json={"lat": 95, "lon": 8}, headers=H).status_code == 400
    v = client.put("/api/location", json={"lat": 47.0, "lon": 8.0, "name": "Hut"}, headers=H).json()
    assert v["fix"]["source"] == "fixed" and v["fixed"]["name"] == "Hut"
    assert client.post("/api/location/offer", json={"lat": 47.3, "lon": 8.3, "accuracy": 12}, headers=H).json()["in_use"] is True   # a live source beats the fixed place
    client.portal.call(lambda: loc.offer("gpsd", 47.5, 8.5))
    v = client.get("/api/location", headers=H).json()
    assert v["fix"]["source"] == "gpsd" and [s["kind"] for s in v["sources"] if s["fix"]] == ["gpsd", "browser", "fixed"]
    v = client.put("/api/location", json={"order": ["fixed"]}, headers=H).json()
    assert v["fix"]["source"] == "fixed" and v["order"][0] == "fixed" and len(v["order"]) == 6
    v = client.put("/api/location", json={"order": ["gpsd"], "browser": {"on": False}}, headers=H).json()
    assert v["fix"]["source"] == "gpsd" and not any(s["kind"] == "browser" and s["fix"] for s in v["sources"])
    loc.fixes["gpsd"]["t"] = time.time() - 600                      # a stale fix is not used
    client.portal.call(lambda: loc.choose())
    assert client.get("/api/location", headers=H).json()["fix"]["source"] == "fixed"
    assert client.put("/api/location", json={"fixed": None}, headers=H).json()["fix"] is None

    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    end = time.time() + 10
    while client.get("/api/radios", headers=H).json()[0]["status"]["state"] != "connected" and time.time() < end:
        time.sleep(0.05)
    assert client.post("/api/radios/%s/position" % rid, json={"mode": "once"}, headers=H).status_code == 409    # nowhere known
    client.put("/api/location", json={"lat": 47.0, "lon": 8.0}, headers=H)
    v = client.post("/api/radios/%s/position" % rid, json={"mode": "follow"}, headers=H).json()
    assert v["follow"] == {rid: True}
    time.sleep(0.3)
    assert client.get("/api/location", headers=H).json()["fix"]["source"] == "fixed"     # what we wrote to the radio does not come back as the radio's own GPS
    assert client.post("/api/radios/%s/position" % rid, json={"mode": "off"}, headers=H).json()["follow"] == {}
    assert client.app.state.store.pref("location")["fixed"]["lat"] == 47.0


def test_a_modem_that_refuses_is_not_no_modem():
    """ModemManager answers only root and people logged in at the computer; what it writes then is told from
    "no modem" (seen on a real machine: the modem was listed, and Location said "No modem found")."""
    from meshfu.services import location as L
    assert L.not_allowed("error: couldn't get location from the modem: 'GDBus.Error:org.freedesktop.ModemManager1.Error.Core.Unauthorized: "
                         "PolicyKit authorization failed: not authorized for 'org.freedesktop.ModemManager1.Location''")
    assert not L.not_allowed("error: couldn't find modem") and not L.not_allowed("")
    assert "root" in L.MODEM_NOT_ALLOWED


def test_a_source_that_waits_for_a_position_can_be_given_one_and_gets_it_when_ready(client):
    """Seen on a real install: an online aircraft source said it was waiting for a position and to set it to follow the
    server, but the page offered that only for a connected radio, and it could not connect without the position. The
    server takes "follow" for a radio in any state; one that cannot take the position at that moment is given it when
    it next says it is there (after a restart, too: a server that does not move used to send it once and never again)."""
    from meshfu.drivers.base import RadioError
    loc, radios, hub = client.app.state.location, client.app.state.radios, client.app.state.hub
    state = lambda rid: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]
    client.put("/api/location", json={"lat": 47.0, "lon": 8.0}, headers=H)
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "wp1", "options": {"period": 3600, "needs_position": True}}, headers=H).json()["id"]
    end = time.time() + 5
    while "Waiting" not in (state(rid).get("error") or "") and time.time() < end:
        time.sleep(0.05)
    assert state(rid)["state"] == "connecting" and "Waiting for a position" in state(rid)["error"]
    v = client.post("/api/radios/%s/position" % rid, json={"mode": "follow"}, headers=H)
    assert v.status_code == 200 and v.json()["follow"] == {rid: True}
    end = time.time() + 5
    while state(rid).get("state") != "connected" and time.time() < end:
        time.sleep(0.05)
    assert state(rid)["state"] == "connected"                                  # it had its position and went on
    # a radio that cannot take the position now: following is still set, and the position comes when it is ready
    other = client.post("/api/radios", json={"protocol": "demo", "conn": "wp2", "options": {"period": 3600}}, headers=H).json()["id"]
    end = time.time() + 5
    while state(other).get("state") != "connected" and time.time() < end:
        time.sleep(0.05)
    p, calls, deaf = radios.host.get(other), [], [True]
    real = p.call

    async def call(method, **kw):
        if method == "set_position":
            if deaf[0]:
                raise RadioError("The radio is not connected.")
            calls.append(kw)
        return await real(method, **kw)
    p.call = call
    assert client.post("/api/radios/%s/position" % other, json={"mode": "once"}, headers=H).status_code == 409     # once: said plainly
    v = client.post("/api/radios/%s/position" % other, json={"mode": "follow"}, headers=H)
    assert v.status_code == 200 and v.json()["follow"] == {rid: True, other: True} and calls == []
    deaf[0] = False
    client.portal.call(lambda: hub.publish(other, "status", {"state": "connected", "error": "", "me": {}}))
    end = time.time() + 5
    while not calls and time.time() < end:
        time.sleep(0.05)
    assert len(calls) == 1 and abs(calls[0]["lat"] - 47.0) < 0.01
    client.portal.call(lambda: hub.publish(other, "status", {"state": "connected", "error": "", "me": {}}))
    time.sleep(0.3)
    assert len(calls) == 1                                                     # given once, not at every word from the radio


def test_an_mmcli_that_hangs_is_stopped(tmp_path):
    """ModemManager stuck: the mmcli call that does not answer is stopped, not left running beside the next one."""
    import asyncio, os, types
    from meshfu.core.store import Store
    from meshfu.services.location import Location
    pidfile = tmp_path / "pid"
    script = tmp_path / "mmcli"
    script.write_text("#!/bin/sh\necho $$ > %s\nexec sleep 60\n" % pidfile)
    script.chmod(0o755)
    loc = Location(Store(":memory:"), types.SimpleNamespace(hub=types.SimpleNamespace(listeners=[])), mmcli=str(script))
    loc.modem_timeout = 0.5

    async def go():
        t = asyncio.get_running_loop().create_task(loc._modem())
        await asyncio.sleep(1.5)
        t.cancel()
    asyncio.run(go())
    pid = int(pidfile.read_text())
    gone = False
    for _ in range(20):
        try:
            os.kill(pid, 0)
            with open("/proc/%d/stat" % pid) as f:
                gone = f.read().split()[2] == "Z"          # stopped, not yet reaped by its parent
        except (ProcessLookupError, FileNotFoundError):
            gone = True
        if gone:
            break
        import time
        time.sleep(0.1)
    assert gone and "Could not query the modem" in loc.notes["modem"]
