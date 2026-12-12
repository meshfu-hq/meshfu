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
