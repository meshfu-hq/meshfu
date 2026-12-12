"""The MeshFu channel (docs/MESHFU-CHANNEL.md): its key, the phone apps' links, and joining and leaving it on a radio."""
import base64, hashlib, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import meshfu_channel as M

H = {"Authorization": "Bearer tok"}
KEY = bytes.fromhex("177739c11033853a0114f53af3d1e61e")


@pytest.fixture
def client(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    with TestClient(app) as c:
        yield c


def test_the_key_is_meshcores_hashtag_rule():
    # MeshCore's hashtag channels take the first 16 bytes of SHA-256 of their name, so "#meshfu" in any MeshCore app
    # has this key; Meshtastic's "MeshFu" uses the same 16 bytes
    assert M.KEY == hashlib.sha256(b"#meshfu").digest()[:16] == KEY
    assert M.NAMES == {"meshtastic": "MeshFu", "meshcore": "#meshfu"}


def test_the_phone_app_links():
    from meshtastic.protobuf import apponly_pb2
    url = M.meshtastic_url()
    assert url.startswith("https://meshtastic.org/e/?add=true#")        # adds the channel, does not replace the set
    data = url.split("#", 1)[1]
    cs = apponly_pb2.ChannelSet()
    cs.ParseFromString(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
    assert len(cs.settings) == 1 and cs.settings[0].name == "MeshFu" and cs.settings[0].psk == KEY
    assert cs.settings[0].module_settings.position_precision == 0          # no position shared on it
    assert not cs.HasField("lora_config")                                  # the radio's own frequency settings untouched
    assert M.meshcore_url() == "meshcore://channel/add?name=%23meshfu&secret=" + KEY.hex()


def test_the_page_gets_it_and_a_radio_joins_and_leaves(client):
    got = client.get("/api/meshfu-channel", headers=H).json()
    assert (got["key_hex"], got["key_b64"]) == (KEY.hex(), base64.b64encode(KEY).decode())
    assert got["meshtastic"]["name"] == "MeshFu" and got["meshcore"]["name"] == "#meshfu"
    assert got["meshtastic"]["qr"].lstrip().startswith("<") and got["meshcore"]["url"].startswith("meshcore://")
    assert client.get("/api/meshfu-channel").status_code == 401

    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x0", "options": {"period": 3600}}, headers=H).json()["id"]
    end = time.time() + 10
    while time.time() < end and not any(r["id"] == rid and r["status"]["state"] == "connected" and r["channels"] for r in client.get("/api/radios", headers=H).json()):
        time.sleep(0.05)
    chans = client.get("/api/radios/%s/channels" % rid, headers=H).json()
    free = min(c["index"] for c in chans if not c["used"] and c["index"] >= 1)          # what the page picks
    out = client.put("/api/radios/%s/channels/%d" % (rid, free), json={"name": "MeshFu", "key_b64": got["key_b64"], "precision": 0}, headers=H).json()
    here = next(c for c in out if c["index"] == free)
    assert here["used"] and here["name"] == "MeshFu" and here["key_b64"] == got["key_b64"]
    out = client.delete("/api/radios/%s/channels/%d" % (rid, free), headers=H).json()
    assert not any(c["used"] and c["key_b64"] == got["key_b64"] for c in out)
