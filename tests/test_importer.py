import sqlite3
import pytest
from meshfu.core.store import Store
from meshfu.importer import import_multimesh

OLD = """
CREATE TABLE radios (id TEXT PRIMARY KEY, protocol TEXT NOT NULL, conn TEXT NOT NULL, label TEXT, enabled INTEGER DEFAULT 1, created REAL, color TEXT);
CREATE TABLE nodes (radio_id TEXT NOT NULL, node_id TEXT NOT NULL, long_name TEXT, short_name TEXT, hw TEXT, role TEXT, public_key TEXT, nickname TEXT, color TEXT,
  owned INTEGER DEFAULT 0, notes TEXT, pin_lat REAL, pin_lon REAL, last_heard REAL, lat REAL, lon REAL, alt REAL, pos_time REAL, precision INTEGER, battery REAL,
  voltage REAL, snr REAL, hops INTEGER, first_seen REAL, person_id INTEGER, PRIMARY KEY (radio_id, node_id));
CREATE TABLE positions (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT, node_id TEXT, t REAL, lat REAL, lon REAL, alt REAL, channel INTEGER, precision INTEGER, source TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT, t REAL, direction TEXT, channel INTEGER, peer TEXT, from_id TEXT, from_name TEXT, text TEXT,
  packet_id TEXT, ack TEXT, snr REAL, hops INTEGER, seen INTEGER DEFAULT 0, relay TEXT);
CREATE TABLE channel_lib (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, key_b64 TEXT NOT NULL, notes TEXT, created REAL, UNIQUE (name, key_b64));
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE people (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, color TEXT, notes TEXT, created REAL);
CREATE TABLE metrics (radio_id TEXT, node_id TEXT, t REAL, battery REAL, voltage REAL, snr REAL);
INSERT INTO radios VALUES ('mt3', 'meshtastic', 'tcp:127.0.0.1', 'Base', 1, 1, '#112233');
INSERT INTO people (name) VALUES ('Sam');
INSERT INTO nodes (radio_id, node_id, long_name, nickname, lat, lon, person_id, last_heard) VALUES ('mt3', '!a', 'Alpha', 'Al', 47, 8, 1, 50);
INSERT INTO positions (radio_id, node_id, t, lat, lon, channel) VALUES ('mt3', '!a', 40, 47, 8, 1);
INSERT INTO messages (radio_id, t, direction, channel, from_id, text, seen) VALUES ('mt3', 45, 'rx', 1, '!a', 'hello', 0);
INSERT INTO channel_lib (name, key_b64) VALUES ('Hikers', 'AAECAwQFBgcICQoLDA0ODw==');
INSERT INTO settings VALUES ('mine_color', '"#abcdef"'), ('unrelated', '1');
INSERT INTO metrics VALUES ('mt3', '!a', 44, 80, NULL, 5.5);
"""


def test_a_multimesh_folder_comes_across(tmp_path):
    old = sqlite3.connect(str(tmp_path / "multimesh.db"))
    old.executescript(OLD)
    old.commit(); old.close()
    s = Store(":memory:")
    done = import_multimesh(s, str(tmp_path))
    assert done["radios"] == 1 and done["nodes"] == 1 and done["messages"] == 1 and done["readings"] == 2 and done["bridges"] == 0
    assert s.radio("mt3")["color"] == "#112233" and s.add_radio("meshtastic", "tcp:x")["id"] == "mt4"       # ids go on from where Multimesh stopped
    n = s.node("mt3", "!a")
    assert (n["nickname"], n["person_id"], n["lat"]) == ("Al", 1, 47) and s.people()[0]["nodes"] == [{"radio": "mt3", "node_id": "!a", "protocol": "meshtastic"}]
    assert s.threads()[0]["unread"] == 1 and s.messages("mt3", channel=1)[0]["text"] == "hello"
    assert s.history("mt3", "!a", hours=1e9) == [{"t": 44, "battery": 80.0, "snr": 5.5}] and s.pref("mine_color") == "#abcdef" and s.pref("unrelated") is None
    assert len(s.tracks("mt3", hours=1e9)) == 1
    with pytest.raises(ValueError):
        import_multimesh(s, str(tmp_path))            # a second time would mix things: refused
    with pytest.raises(ValueError):
        import_multimesh(Store(":memory:"), str(tmp_path / "nowhere"))
