import time
import pytest
from fastapi.testclient import TestClient
from meshfu import mecp
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


def test_reading_and_writing_reports():
    p = mecp.parse("MECP/0/M01 M02 T04 3pax 48.8566,2.3522 @1430 @en")
    assert (p["severity_name"], p["codes"], p["pax"], p["lat"], p["lon"], p["drill"]) == ("MAYDAY", ["M01", "M02", "T04"], 3, 48.8566, 2.3522, False)
    assert p["labels"][:2] == ["Injury", "Unconscious person"] and mecp.in_words(p).startswith("MAYDAY: Injury · Unconscious person")
    assert mecp.parse("MECP/3/D01 M01 M09 5pax This is a training exercise")["drill"] is True
    assert mecp.parse("MECP/3/R01\n")["answers"] is True and mecp.parse("MECP/2/R07")["ends"] is True
    for bad in ("hello", "MECP/9/M01", "MECP/1/m01", "MECP/1/M01  x", "MECP/1/M01 two\nlines", "MECP/1/"):
        assert mecp.parse(bad) is None
    assert mecp.parse("MECP/1/S01 4.5pax 95.0,200.0")["pax"] is None and mecp.parse("MECP/1/S01 95.5,200.5")["lat"] is None
    assert mecp.encode(1, ["s01"], "  need   water ", pax=4, lat=47.0, lon=8.0) == "MECP/1/S01 4pax 47.00000,8.00000 need water"
    assert mecp.parse(mecp.encode(0, ["M01", "P05"], lat=-41.2865, lon=174.7762))["lat"] == -41.2865
    for bad in (dict(severity=5, codes=["M01"]), dict(severity=1, codes=[]), dict(severity=1, codes=["M1"]), dict(severity=1, codes=["M01"], text="x" * 300)):
        with pytest.raises(ValueError):
            mecp.encode(**bad)


@pytest.fixture
def client(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    with TestClient(app) as c:
        c.app = app
        yield c


def wait(cond, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_reports_become_incidents_and_are_answered_and_closed(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) == 5)
    host = client.app.state.host
    hear = lambda text, name="Alpha": client.portal.call(lambda: host.get(rid).call("hear", text=text, channel=1, name=name))
    assert len(client.get("/api/mecp", headers=H).json()["codes"]) == 120
    hear("MECP/0/M01 M07 2pax fell on the ridge")
    inc = wait(lambda: client.get("/api/incidents", headers=H).json())[0]
    assert (inc["severity"], inc["codes"], inc["pax"], inc["state"], inc["seen"], inc["mine"], inc["from_name"]) == (0, "M01 M07", 2, "open", 0, 0, "Alpha")
    assert abs(inc["lat"] - 47.0) < 0.005 and inc["words"].startswith("MAYDAY: Injury")   # no place in the report: where Alpha was last heard (the demo radio moves it a little)
    hear("MECP/3/R02", name="Bravo")                                                   # someone else answers
    wait(lambda: client.get("/api/incidents", headers=H).json()[0]["acks"] == 1)
    a = client.post("/api/incidents/%d/acknowledge" % inc["id"], headers=H).json()
    assert a["acks"] == 2 and a["seen"] == 1
    assert client.get("/api/radios/%s/messages?channel=1" % rid, headers=H).json()[-1]["text"] == "MECP/3/R01"
    hear("MECP/3/D01 M01 a drill")
    wait(lambda: len(client.get("/api/incidents", headers=H).json()) == 2)
    assert sum(i["drill"] for i in client.get("/api/incidents", headers=H).json()) == 1
    hear("MECP/2/R07")                                                                 # Alpha says all clear: Alpha's incidents close
    wait(lambda: all(i["state"] == "resolved" for i in client.get("/api/incidents", headers=H).json()))
    time.sleep(0.5)                                                                    # our acknowledgement, seen again with its delivery mark:
    rows = client.get("/api/incidents", headers=H).json()                              # counted once, and never an incident of its own
    assert [i["codes"] for i in rows if i["codes"].startswith("R")] == [] and next(i for i in rows if i["id"] == inc["id"])["acks"] == 2
    assert client.post("/api/radios/%s/mecp" % rid, json={"severity": 1, "codes": ["S01"], "pax": 4, "channel": 1, "text": "x" * 300}, headers=H).status_code == 400
    m = client.post("/api/radios/%s/mecp" % rid, json={"severity": 1, "codes": ["S01"], "pax": 4, "channel": 1}, headers=H).json()
    assert m["text"] == "MECP/1/S01 4pax"
    mine = wait(lambda: [i for i in client.get("/api/incidents", headers=H).json() if i["mine"]])[0]
    assert mine["state"] == "open" and mine["seen"] == 1
    assert client.post("/api/incidents/%d/resolve" % mine["id"], headers=H).json()["state"] == "resolved"
    assert client.post("/api/incidents/%d/explode" % mine["id"], headers=H).status_code == 400


def test_an_unanswered_alarm_is_sent_again_until_answered_or_stopped(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    inc = client.app.state.incidents
    client.post("/api/radios/%s/mecp" % rid, json={"severity": 0, "codes": ["M01"], "channel": 1}, headers=H)
    row = wait(lambda: client.get("/api/incidents", headers=H).json())[0]
    sent = lambda: len([m for m in client.get("/api/radios/%s/messages?channel=1" % rid, headers=H).json() if m["text"] == "MECP/0/M01"])
    now = time.time()
    client.portal.call(lambda: inc.retry(now + 10))
    assert sent() == 1
    client.portal.call(lambda: inc.retry(now + 40))
    assert sent() == 2 and len(client.get("/api/incidents", headers=H).json()) == 1       # sent again, still one incident
    client.portal.call(lambda: inc.retry(now + 50))
    assert sent() == 2                                                                    # not before the next step
    client.post("/api/incidents/%d/stop_retrying" % row["id"], headers=H)
    client.portal.call(lambda: inc.retry(now + 5000))
    assert sent() == 2 and "stopped" in client.get("/api/incidents", headers=H).json()[0]["note"]
