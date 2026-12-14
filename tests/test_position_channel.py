"""Asking a node for its position: on the channel where it shares its position most precisely (a node answers only on a
channel where it shares its position: a handheld that shares it only on channel 1 stays silent when asked on
channel 0), the latest when two are as precise; passed only to radios that take it (node_tool_channel)."""
import json, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def pos(c, rid, node, ch, bits, ago):
    c.app.state.store._run("INSERT INTO packets (radio_id, t, dir, via, src, dst, channel, kind, info) VALUES (?,?,?,?,?,?,?,?,?)",
                           (rid, time.time() - ago, "rx", "radio", node, "^all", ch, "position", json.dumps({"decoded": {"precisionBits": bits}})))


def test_most_precise_channel_is_asked(client, monkeypatch):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "pc"}, headers=H).json()["id"]
    time.sleep(1.5)
    proc = client.app.state.radios.proc(rid)
    calls = []

    async def call(method, **kw):
        calls.append((method, kw)); return "asked"
    monkeypatch.setattr(proc, "call", call)
    pos(client, rid, "!n1", 0, 13, 10); pos(client, rid, "!n1", 1, 32, 3000); pos(client, rid, "!n1", 2, 32, 600)
    client.post(f"/api/radios/{rid}/nodes/!n1/tool", json={"name": "position"}, headers=H)
    assert calls[-1][1].get("channel") is None                          # the demo radio does not take a channel
    monkeypatch.setattr(proc, "about", dict(proc.about, capabilities=list(proc.about.get("capabilities") or []) + ["node_tool_channel"]))
    client.post(f"/api/radios/{rid}/nodes/!n1/tool", json={"name": "position"}, headers=H)
    assert calls[-1][1]["channel"] == 2                                 # most precise (32 bits on 1 and 2), the latest of those
    client.post(f"/api/radios/{rid}/nodes/!n2/tool", json={"name": "position"}, headers=H)
    assert "channel" not in calls[-1][1]                                # never heard: the radio decides
    client.post(f"/api/radios/{rid}/nodes/!n1/tool", json={"name": "nodeinfo"}, headers=H)
    assert "channel" not in calls[-1][1]                                # only for position requests
