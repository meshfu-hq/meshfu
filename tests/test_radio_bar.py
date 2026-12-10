"""What a radio shows on the top bar: its name, the words beside it and its color, set by an admin for everyone."""
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


def test_name_words_and_color(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "demo:", "label": "Demo"}, headers=H).json()["id"]
        r = c.patch("/api/radios/" + rid, json={"label": "  Home mesh  ", "bar": "Valley net", "color": "#3366cc"}, headers=H).json()
        assert (r["label"], r["bar"], r["color"]) == ("Home mesh", "Valley net", "#3366cc")
        assert c.patch("/api/radios/" + rid, json={"bar": "channel"}, headers=H).json()["bar"] == "channel"
        r = c.patch("/api/radios/" + rid, json={"bar": None, "color": None}, headers=H).json()
        assert r["bar"] is None and r["color"] is None and r["label"] == "Home mesh"     # back to the kind of network, default color
        assert c.patch("/api/radios/" + rid, json={"label": " "}, headers=H).status_code == 400
        assert c.patch("/api/radios/" + rid, json={"color": "red; x"}, headers=H).status_code == 400
