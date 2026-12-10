"""Themes offered to everyone and the default theme (Settings, Themes): checked, kept, refused when malformed."""
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
COLORS = {"bg": "#101010", "panel": "#202020", "ink": "#EEEEEE", "soft": "#aaaaaa", "line": "#333333", "accent": "#3388ff",
          "bad": "#ff4444", "ok": "#44cc44", "head": "#000000", "head-ink": "#ffffff"}


def test_offered_themes_and_default(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        r = c.put("/api/prefs", json={"themes": [{"id": "camp", "name": "Camp", "base": "dark", "colors": COLORS, "extra": 1}], "default_theme": "srv:camp"}, headers=H)
        assert r.status_code == 200, r.text
        p = c.get("/api/prefs", headers=H).json()
        assert p["default_theme"] == "srv:camp" and p["themes"] == [{"id": "camp", "name": "Camp", "base": "dark", "colors": {**COLORS, "ink": "#eeeeee"}}]
        bad = dict(COLORS, ink="red")
        assert c.put("/api/prefs", json={"themes": [{"id": "x", "colors": bad}]}, headers=H).status_code == 400
        assert c.put("/api/prefs", json={"themes": [{"id": "x", "colors": {"bg": "#000000"}}]}, headers=H).status_code == 400
        assert c.put("/api/prefs", json={"themes": [{"id": "Bad Id", "colors": COLORS}]}, headers=H).status_code == 400
        assert c.put("/api/prefs", json={"default_theme": "srv:../x"}, headers=H).status_code == 400
        assert c.put("/api/prefs", json={"default_theme": "dark:midnight"}, headers=H).json()["default_theme"] == "dark:midnight"


def test_node_groups(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        g = c.get("/api/prefs", headers=H).json()["node_groups"]
        assert g["personal"]["on"] and g["personal"]["name"] == "Personal" and g["team"]["name"] == "Team" and g["labels"] == []
        r = c.put("/api/prefs", json={"node_groups": {"personal": {"on": False, "name": "Mine", "color": "#AA0000"}, "team": {"on": True, "name": "Crew", "color": "#00aa00"},
                                                      "labels": [{"tag": "Repeater", "color": "#0000aa"}, {"tag": "repeater", "color": "#111111"}]}}, headers=H)
        assert r.status_code == 200, r.text
        g = r.json()["node_groups"]
        assert g["personal"] == {"on": False, "name": "Mine", "color": "#aa0000"} and g["team"] == {"on": True, "name": "Crew", "color": "#00aa00"}
        assert g["labels"] == [{"tag": "Repeater", "color": "#0000aa"}] and r.json()["mine_color"] == "#aa0000"
        assert c.put("/api/prefs", json={"node_groups": {"labels": [{"tag": "X", "color": "blue"}]}}, headers=H).status_code == 400
        assert c.put("/api/prefs", json={"node_groups": {"team": {"color": "green"}}}, headers=H).status_code == 400
