"""A radio's own alerts (a weather radio's warning) reach MeshFu's list of alerts, through the Weather radio alerts
plugin (from MESHFU_PLUGINS, or the sibling meshfu-plugins repository); skipped without it."""
import os, socket, time

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
PLUGINS = os.path.join(os.environ.get("MESHFU_PLUGINS") or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "meshfu-plugins"), "radio-same")


@pytest.mark.skipif(not os.path.isdir(PLUGINS), reason="the meshfu-plugins repository is not beside this one")
def test_a_weather_radio_warning_is_a_meshfu_alert(tmp_path):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.post("/api/kinds/same", json={}, headers=H).status_code == 200
        r = c.post("/api/radios", json={"protocol": "same", "conn": "same:udp:%d" % port, "label": "Weather radio"}, headers=H)
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        rows = {x["id"]: x for x in c.get("/api/radios", headers=H).json()}
        assert rows[rid]["link"]["how"] == "feed from a receiver or decoder"
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        got, end = [], time.time() + 20
        while time.time() < end and not got:
            out.sendto(b"EAS: ZCZC-WXR-TOR-029095+0030-3441600-KEAX/NWS-\nEAS: ZCZC-WXR-RWT-029095+0015-3451700-KEAX/NWS-\n", ("127.0.0.1", port))
            time.sleep(0.5)
            got = [a for a in c.get("/api/upkeep/alerts", headers=H).json() if a.get("radio") == rid]
        assert len(got) == 1, got                                   # the weekly test is a message only
        a = got[0]
        assert a["kind"] == "same" and a["level"] == "urgent" and a["title"] == "Tornado Warning" and a["node_id"] == "KEAX/NWS"
        assert a["text"].startswith("Tornado Warning for Jackson County, MO until ")
        time.sleep(1)                                               # said again by the station: still one alert
        assert len([a for a in c.get("/api/upkeep/alerts", headers=H).json() if a.get("radio") == rid]) == 1
        texts = [m["text"] for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()]
        # each a message, once, where messages are kept (a new install may keep no message history at first)
        assert sorted(t.split(" for ")[0] for t in texts) in ([], ["Required Weekly Test", "Tornado Warning"])
        c.delete("/api/radios/%s" % rid, headers=H)
