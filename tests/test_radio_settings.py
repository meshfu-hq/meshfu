"""A radio's settings: its own, then how MeshFu reaches it (address and the options its plugin describes), which can be
changed while it is disconnected and restart it when saved."""
import time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


def client(tmp_path):
    return TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok")))


def test_address_of_any_radio(tmp_path):
    with client(tmp_path) as c:
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "demo:", "label": "Demo"}, headers=H).json()["id"]
        f = {x["key"]: x for x in c.get("/api/radios/%s/settings" % rid, headers=H).json()}
        assert f["conn"]["value"] == "demo:" and f["conn"]["section"] == "Connection"
        done = c.put("/api/radios/%s/settings" % rid, json={"values": {"conn": "demo:2"}}, headers=H).json()["done"]
        assert done[-1] == "restart of the radio" and c.get("/api/radios", headers=H).json()[0]["conn"] == "demo:2"
        assert c.put("/api/radios/%s/settings" % rid, json={"values": {"conn": " "}}, headers=H).status_code == 400


def test_options_a_plugin_describes(tmp_path):
    with client(tmp_path) as c:
        if c.post("/api/kinds/aprs", json={"accept": True}, headers=H).status_code != 200:
            pytest.skip("the APRS plugin is not here (meshfu-plugins beside this repository)")
        r = c.post("/api/radios", json={"protocol": "aprs", "conn": "aprs-is:127.0.0.1:9", "label": "APRS",
                                         "options": {"call": "", "passcode": "12345", "filter": "r/1/2/3"}}, headers=H).json()
        f = {x["key"]: x for x in c.get("/api/radios/%s/settings" % r["id"], headers=H).json()}
        assert f["opt.passcode"]["value"] == "" and f["opt.passcode"]["kept"]           # a secret is never sent back
        assert f["opt.filter"]["value"] == "r/1/2/3" and f["opt.path"]["value"] == "WIDE1-1,WIDE2-1"
        done = c.put("/api/radios/%s/settings" % r["id"], json={"values": {"opt.filter": "r/4/5/6", "opt.passcode": ""}}, headers=H).json()["done"]
        assert done == ["server filter", "restart of the radio"]                        # the empty passcode kept the old one
        f = {x["key"]: x for x in c.get("/api/radios/%s/settings" % r["id"], headers=H).json()}
        assert f["opt.filter"]["value"] == "r/4/5/6" and f["opt.passcode"]["kept"]


def test_channel_and_number_lists(tmp_path):
    with client(tmp_path) as c:
        if c.post("/api/kinds/meshtastic-mqtt", json={"accept": True}, headers=H).status_code != 200:
            pytest.skip("the MQTT plugin is not here")
        rid = c.post("/api/radios", json={"protocol": "meshtastic-mqtt", "conn": "mqtt:127.0.0.1:9", "label": "MQTT"}, headers=H).json()["id"]
        bad = c.put("/api/radios/%s/settings" % rid, json={"values": {"opt.channels": "LongFast=AQ==; Valley=notbase64!"}}, headers=H)
        assert bad.status_code == 400 and "Valley" in bad.json()["detail"]
        ok = c.put("/api/radios/%s/settings" % rid, json={"values": {"opt.channels": "LongFast=AQ==; Valley=" + "A" * 43 + "=", "opt.listen_only": True}}, headers=H)
        assert ok.status_code == 200 and "restart of the radio" in ok.json()["done"]
        f = {x["key"]: x for x in c.get("/api/radios/%s/settings" % rid, headers=H).json()}
        assert f["opt.channels"]["kept"] and f["opt.channels"]["value"] == "" and f["opt.listen_only"]["value"] is True
        if c.post("/api/kinds/sms", json={"accept": True}, headers=H).status_code == 200:
            sid = c.post("/api/radios", json={"protocol": "sms", "conn": "sms:/dev/null", "label": "SMS"}, headers=H).json()["id"]
            c.put("/api/radios/%s/settings" % sid, json={"values": {"opt.allow": "+1 555 0100, +1 555 0101"}}, headers=H)
            f = {x["key"]: x for x in c.get("/api/radios/%s/settings" % sid, headers=H).json()}
            assert f["opt.allow"]["value"] == "+1 555 0100, +1 555 0101"
