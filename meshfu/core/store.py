"""The one database. Every packet a radio hears or sends is written to the packet log first; nodes, positions,
messages and readings are the facts a driver read out of that packet, written in the same transaction.

Schema changes are numbered steps, each with the way back, so a step can be undone (Store.migrate(to=n))."""
import errno, math, json, os, sqlite3, threading, time

# (up, down). Never edit a step that has shipped: add a new one.
STEPS = [
    ("""
CREATE TABLE radios (id TEXT PRIMARY KEY, protocol TEXT NOT NULL, conn TEXT NOT NULL, label TEXT, color TEXT,
  enabled INTEGER DEFAULT 1, created REAL);
CREATE TABLE packets (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT NOT NULL, t REAL NOT NULL, dir TEXT NOT NULL,
  via TEXT NOT NULL DEFAULT 'radio', src TEXT, dst TEXT, channel INTEGER, kind TEXT, packet_id TEXT, hops INTEGER,
  hop_limit INTEGER, snr REAL, rssi REAL, size INTEGER, raw BLOB, info TEXT);
CREATE INDEX packets_radio ON packets (radio_id, id);
CREATE TABLE nodes (radio_id TEXT NOT NULL, node_id TEXT NOT NULL, long_name TEXT, short_name TEXT, hw TEXT, role TEXT,
  public_key TEXT, nickname TEXT, color TEXT, owned INTEGER DEFAULT 0, notes TEXT, pin_lat REAL, pin_lon REAL,
  person_id INTEGER, last_heard REAL, lat REAL, lon REAL, alt REAL, pos_time REAL, precision INTEGER, battery REAL,
  voltage REAL, snr REAL, rssi REAL, hops INTEGER, via TEXT, first_seen REAL, PRIMARY KEY (radio_id, node_id));
CREATE TABLE positions (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT NOT NULL, node_id TEXT NOT NULL, t REAL,
  lat REAL, lon REAL, alt REAL, channel INTEGER, precision INTEGER, source TEXT, packet INTEGER);
CREATE INDEX positions_node_t ON positions (radio_id, node_id, t);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT NOT NULL, t REAL, direction TEXT,
  channel INTEGER, peer TEXT, from_id TEXT, from_name TEXT, text TEXT, packet_id TEXT, ack TEXT, snr REAL,
  hops INTEGER, seen INTEGER DEFAULT 0, relay TEXT, reply_to TEXT, emoji INTEGER DEFAULT 0, via TEXT, packet INTEGER);
CREATE INDEX messages_radio ON messages (radio_id, id);
CREATE INDEX messages_packet ON messages (radio_id, packet_id);
CREATE TABLE metrics (radio_id TEXT NOT NULL, node_id TEXT NOT NULL, t REAL NOT NULL, key TEXT NOT NULL, value REAL);
CREATE INDEX metrics_node_t ON metrics (radio_id, node_id, key, t);
CREATE TABLE prefs (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, role TEXT NOT NULL,
  pw TEXT NOT NULL, disabled INTEGER DEFAULT 0, created REAL);
CREATE TABLE sessions (token TEXT PRIMARY KEY, account_id INTEGER, role TEXT NOT NULL, kind TEXT NOT NULL,
  who TEXT NOT NULL, created REAL, expires REAL);
CREATE TABLE glass (code TEXT PRIMARY KEY, role TEXT NOT NULL, created REAL, expires REAL, minutes INTEGER, used REAL);
CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, who TEXT, what TEXT, detail TEXT);
""", """
DROP TABLE audit; DROP TABLE glass; DROP TABLE sessions; DROP TABLE accounts; DROP TABLE prefs; DROP TABLE metrics;
DROP TABLE messages; DROP TABLE positions; DROP TABLE nodes; DROP TABLE packets; DROP TABLE radios;
"""),
    ("""
CREATE TABLE channel_lib (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, key_b64 TEXT NOT NULL, notes TEXT,
  created REAL, UNIQUE (name, key_b64));
CREATE TABLE people (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, color TEXT, notes TEXT, created REAL);
CREATE TABLE bridges (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, enabled INTEGER DEFAULT 1, per_minute INTEGER DEFAULT 6,
  created REAL, a_radio TEXT NOT NULL, a_index INTEGER, a_name TEXT, a_fp TEXT NOT NULL, a_tag TEXT, a_send INTEGER DEFAULT 1,
  b_radio TEXT NOT NULL, b_index INTEGER, b_name TEXT, b_fp TEXT NOT NULL, b_tag TEXT, b_send INTEGER DEFAULT 1);
CREATE TABLE hooks (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, kinds TEXT, secret TEXT, enabled INTEGER DEFAULT 1,
  created REAL, last_t REAL, last_result TEXT);
""", """
DROP TABLE hooks; DROP TABLE bridges; DROP TABLE people; DROP TABLE channel_lib;
"""),
    ("""
CREATE TABLE routes (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, profile TEXT, stops TEXT NOT NULL, line TEXT NOT NULL,
  length_m REAL, ascend_m REAL, time_s REAL, created REAL, who TEXT);
""", """
DROP TABLE routes;
"""),
    ("ALTER TABLE radios ADD COLUMN stick TEXT;", "ALTER TABLE radios DROP COLUMN stick;"),      # the USB transceiver a radio lives on, if any
    ("""
CREATE TABLE scheduled (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT NOT NULL, channel INTEGER, peer TEXT, text TEXT NOT NULL,
  at REAL NOT NULL, every_s INTEGER DEFAULT 0, enabled INTEGER DEFAULT 1, last_t REAL, last_result TEXT, who TEXT, created REAL);
""", """
DROP TABLE scheduled;
"""),
    ("ALTER TABLE radios ADD COLUMN options TEXT;", "ALTER TABLE radios DROP COLUMN options;"),    # a driver's own settings, sealed (an MQTT password is among them)
    ("""
CREATE TABLE waypoints (radio_id TEXT NOT NULL, wp_id TEXT NOT NULL, name TEXT, description TEXT, lat REAL, lon REAL, icon TEXT, expire REAL,
  locked_to TEXT, from_id TEXT, channel INTEGER, t REAL, PRIMARY KEY (radio_id, wp_id));
""", """
DROP TABLE waypoints;
"""),
    ("""
CREATE TABLE incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT NOT NULL, channel INTEGER, peer TEXT, from_id TEXT, from_name TEXT, mine INTEGER DEFAULT 0,
  severity INTEGER, codes TEXT, text TEXT, words TEXT, pax INTEGER, lat REAL, lon REAL, drill INTEGER DEFAULT 0, t REAL, state TEXT DEFAULT 'open',
  acks INTEGER DEFAULT 0, seen INTEGER DEFAULT 0, last_t REAL, message_id INTEGER, note TEXT);
""", """
DROP TABLE incidents;
"""),
    ("""
CREATE TABLE plugins (id TEXT PRIMARY KEY, enabled INTEGER DEFAULT 0, granted TEXT);
CREATE TABLE plugin_store (plugin TEXT NOT NULL, account TEXT NOT NULL, key TEXT NOT NULL, value TEXT, PRIMARY KEY (plugin, account, key));
""", """
DROP TABLE plugin_store;
DROP TABLE plugins;
"""),
    ("""
CREATE TABLE wardrive (id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, t REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, alt REAL,
  radio_id TEXT, src TEXT, kind TEXT, snr REAL, rssi REAL, hops INTEGER);
CREATE INDEX wardrive_session ON wardrive (session, t);
""", """
DROP TABLE wardrive;
"""),
    ("""
ALTER TABLE nodes ADD COLUMN icon TEXT;
ALTER TABLE nodes ADD COLUMN picture TEXT;
""", """
ALTER TABLE nodes DROP COLUMN picture;
ALTER TABLE nodes DROP COLUMN icon;
"""),
    ("""
ALTER TABLE nodes ADD COLUMN team INTEGER DEFAULT 0;
ALTER TABLE nodes ADD COLUMN tags TEXT;
""", """
ALTER TABLE nodes DROP COLUMN tags;
ALTER TABLE nodes DROP COLUMN team;
"""),
    ("""
CREATE TABLE drawings (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, color TEXT, geometry TEXT NOT NULL, note TEXT, who TEXT, t REAL, updated REAL);
""", """
DROP TABLE drawings;
"""),
    ("""
CREATE TABLE bulletins (id INTEGER PRIMARY KEY AUTOINCREMENT, board TEXT NOT NULL, text TEXT NOT NULL, who TEXT, via TEXT, radio_id TEXT, node_id TEXT, t REAL NOT NULL);
CREATE INDEX bulletins_board_t ON bulletins (board, t);
""", """
DROP TABLE bulletins;
"""),
    ("""
CREATE TABLE games (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, radio_id TEXT NOT NULL, peer TEXT NOT NULL, status TEXT NOT NULL, side TEXT, state TEXT NOT NULL,
  note TEXT, who TEXT, t REAL NOT NULL, updated REAL NOT NULL);
CREATE INDEX games_kind ON games (kind, updated);
""", """
DROP TABLE games;
"""),
    ("""
ALTER TABLE routes ADD COLUMN planner TEXT;
ALTER TABLE routes ADD COLUMN updated REAL;
""", """
ALTER TABLE routes DROP COLUMN updated;
ALTER TABLE routes DROP COLUMN planner;
"""),       # what brings a route back into the planner for editing, and when it was last changed
    ("""
ALTER TABLE people ADD COLUMN prefer TEXT;
""", """
ALTER TABLE people DROP COLUMN prefer;
"""),       # the way a person prefers to be reached: {"radio", "node_id"}
    ("""
CREATE TABLE plugin_grants (plugin TEXT NOT NULL, scope TEXT NOT NULL, required INTEGER NOT NULL, allowed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (plugin, scope));
CREATE TABLE plugin_choices (plugin TEXT NOT NULL, account TEXT NOT NULL, scope TEXT NOT NULL, used INTEGER NOT NULL, PRIMARY KEY (plugin, account, scope));
CREATE TABLE app_keys (key_hash TEXT PRIMARY KEY, plugin TEXT NOT NULL, digest TEXT NOT NULL, created REAL, revoked REAL);
CREATE TABLE plugin_versions (plugin TEXT PRIMARY KEY, version TEXT, digest TEXT, trust TEXT, newer TEXT, learned REAL, grace_until REAL,
  extended TEXT, withdrawn INTEGER DEFAULT 0, reminded REAL);
""", """
DROP TABLE plugin_versions; DROP TABLE app_keys; DROP TABLE plugin_choices; DROP TABLE plugin_grants;
"""),       # interface version 2: what each plugin was granted, operators' own choices, app keys, versions and updates
    ("ALTER TABLE radios ADD COLUMN bar TEXT;", "ALTER TABLE radios DROP COLUMN bar;"),         # the second words on the top bar: kind, channel, none or own text
    ("""
ALTER TABLE people ADD COLUMN phones TEXT;
ALTER TABLE people ADD COLUMN emails TEXT;
ALTER TABLE people ADD COLUMN calls TEXT;
ALTER TABLE people ADD COLUMN lxmf TEXT;
ALTER TABLE people ADD COLUMN pending TEXT;
""", """
ALTER TABLE people DROP COLUMN pending;
ALTER TABLE people DROP COLUMN lxmf;
ALTER TABLE people DROP COLUMN calls;
ALTER TABLE people DROP COLUMN emails;
ALTER TABLE people DROP COLUMN phones;
"""),       # a contact's phones [{number, label}], emails, call signs, Reticulum addresses, and node ids not heard here yet [{protocol, node_id}]
    ("""
CREATE TABLE history_levels (scope TEXT NOT NULL, radio_id TEXT NOT NULL DEFAULT '', key TEXT NOT NULL, level TEXT NOT NULL, set_at REAL,
  PRIMARY KEY (scope, radio_id, key));
CREATE TABLE contact_days (radio_id TEXT NOT NULL, conv TEXT NOT NULL, day TEXT NOT NULL, first REAL, last REAL, sent INTEGER DEFAULT 0,
  received INTEGER DEFAULT 0, PRIMARY KEY (radio_id, conv, day));
ALTER TABLE messages ADD COLUMN acked REAL;
INSERT INTO history_levels (scope, radio_id, key, level) SELECT 'default', '', 'contacts', 'full' WHERE EXISTS (SELECT 1 FROM messages);
INSERT INTO history_levels (scope, radio_id, key, level) SELECT 'default', '', 'channels', 'full' WHERE EXISTS (SELECT 1 FROM messages);
""", """
ALTER TABLE messages DROP COLUMN acked;
DROP TABLE contact_days;
DROP TABLE history_levels;
"""),       # history levels (services/history.py): none, contact dates or full per contact and channel; an install that already
            # kept messages keeps them in full; the days in touch kept at "dates"; when a sent message was answered
    ("ALTER TABLE people ADD COLUMN gateway TEXT;", "ALTER TABLE people DROP COLUMN gateway;"),     # what the email and SMS gateway may do for a contact (services/gateway.py)
    ("""
ALTER TABLE nodes ADD COLUMN key_from TEXT;
UPDATE nodes SET key_from='mqtt' WHERE public_key IS NOT NULL AND public_key != '' AND radio_id IN (SELECT id FROM radios WHERE protocol='meshtastic-mqtt');
""", "ALTER TABLE nodes DROP COLUMN key_from;"),     # where a node's public key came from when not heard over the air: "code" (a contact code) or "mqtt"
    ("ALTER TABLE nodes ADD COLUMN key_new TEXT; ALTER TABLE nodes ADD COLUMN key_new_t REAL;",
     "ALTER TABLE nodes DROP COLUMN key_new; ALTER TABLE nodes DROP COLUMN key_new_t;"),
            # a node heard announcing another public key than the one kept for it (which is the one its radio here uses):
            # that key and when it was first heard; key_new_t is -1 once someone here chose to keep the old key
    ("ALTER TABLE nodes ADD COLUMN course REAL; ALTER TABLE nodes ADD COLUMN speed REAL; ALTER TABLE nodes ADD COLUMN motion TEXT;",
     "ALTER TABLE nodes DROP COLUMN course; ALTER TABLE nodes DROP COLUMN speed; ALTER TABLE nodes DROP COLUMN motion;"),
            # which way a node is going (degrees from true north) and how fast (metres a second), as its last position
            # told it; motion: "reported" by the source, or "worked out" from where it was last seen (aircraft and ships)
    ("ALTER TABLE nodes ADD COLUMN voyage TEXT;", "ALTER TABLE nodes DROP COLUMN voyage;"),
            # where a craft comes from and is going, as JSON: {from, from_name, to, to_name, via, eta, source: "reported"
            # (a ship says its own destination) | "looked up" (a flight's route, from its call sign), t}
]

VOYAGE_KEYS = ("from", "from_name", "from_place", "from_country", "from_at", "to", "to_name", "to_place", "to_country", "to_at", "via", "via_names", "eta", "source", "t")
NODE_HEARD = ("long_name", "short_name", "hw", "role", "public_key", "battery", "voltage", "snr", "rssi", "hops", "via")
NODE_USER = ("nickname", "color", "owned", "notes", "pin_lat", "pin_lon", "person_id", "icon", "picture", "team", "tags")
PREFIX = {"meshtastic": "mt", "meshcore": "mc", "meshtastic-mqtt": "mq", "reticulum": "rn", "meshcom": "mx", "lora-sdr": "sd", "aprs": "ap", "sms": "sm", "iridium": "ir", "adsb": "ac", "ais": "sh", "demo": "dm"}
PIN_WINDOW_S = 3600          # the pin is the most precise position of the last hour


DISK_FULL = "The disk is full: nothing more can be saved until space is made. Reading still works."


def disk_full(exc):
    """Whether an error means the disk (or the database's room on it) is full: SQLite's "database or disk is full"
    (SQLITE_FULL) or a file write refused for want of space (ENOSPC, or a quota: EDQUOT)."""
    if isinstance(exc, sqlite3.OperationalError):
        return "database or disk is full" in str(exc) or getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
    return isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT)


class Store:
    def __init__(self, path, packet_cap=50000):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.packet_cap = packet_cap
        self._lock = threading.RLock()
        self._pgen, self._pcache = 0, {}     # plugins and their grants, read on every event: kept until they change
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        if path != ":memory:":
            os.chmod(path, 0o600)                # it holds channel keys
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        # MeshFu makes no triggers: any in the file (a restored or imported database) would act on MeshFu's own writes
        for (name,) in self._db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            self._db.execute('DROP TRIGGER IF EXISTS "%s"' % name.replace('"', '""'))
            import logging
            logging.getLogger("meshfu.store").warning("removed a database trigger MeshFu did not make: %s", name)
        self._since_prune = {}
        self._signal_at = {}
        self.migrate()

    # ---- plumbing
    lock = None                                  # core/lock.py while MeshFu runs: the optional lock on contacts and history

    def _opened(self, rows):
        lk = self.lock
        if lk is not None and lk.kr:
            for r in rows:
                lk.open_row(r)
        return rows

    def _sealed(self, column, value):
        lk = self.lock
        return lk.seal(column, value) if lk is not None and lk.kr else value

    def _all(self, sql, args=()):
        with self._lock:
            try:
                rows = self._db.execute(sql, args).fetchall()
            except OverflowError:               # a number beyond SQLite's 64 bits (an id typed or sent by anyone): in no row
                return []
            return self._opened([dict(r) for r in rows])

    def _one(self, sql, args=()):
        with self._lock:
            try:
                r = self._db.execute(sql, args).fetchone()
            except OverflowError:
                return None
            return self._opened([dict(r)])[0] if r else None

    def _run(self, sql, args=()):
        with self._lock:
            if "plugin" in sql:                  # the plugin tables change (an instance file, a migration): read them again
                self._plugins_changed()
            return self._db.execute(sql, args)

    def _plugins_changed(self):
        with self._lock:
            self._pgen += 1
            self._pcache = {}

    def _plugin_cached(self, key, read):
        with self._lock:
            hit = self._pcache.get(key)
            if hit is None:
                hit = self._pcache[key] = read()
            return list(hit)

    class _Tx:
        def __init__(self, store):
            self.s = store

        def __enter__(self):
            self.s._lock.acquire()
            try:
                self.s._db.execute("BEGIN IMMEDIATE")
            except BaseException:
                self.s._lock.release()           # else no other thread could use the database again
                raise
            return self.s._db

        def __exit__(self, kind, exc, tb):
            db = self.s._db
            try:
                if kind is None:
                    try:
                        db.execute("COMMIT")
                    except BaseException:
                        self._undo(db)           # a COMMIT refused (a full disk) may leave the transaction open
                        raise
                else:
                    self._undo(db)
            finally:
                self.s._lock.release()

        @staticmethod
        def _undo(db):
            # SQLite may have rolled the transaction back by itself (a full disk, an I/O error): a ROLLBACK then fails,
            # and must not hide the error that caused it. One left open would swallow every later write uncommitted.
            if db.in_transaction:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass

    def tx(self):
        return Store._Tx(self)

    def version(self):
        with self._lock:                         # every use of the one connection takes its turn
            return self._db.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self, to=None):
        """Bring the schema to step `to` (default: the newest), forwards or backwards."""
        to = len(STEPS) if to is None else to
        if not 0 <= to <= len(STEPS):
            raise ValueError("no schema step %r" % to)
        have = self.version()
        if have > len(STEPS):
            raise RuntimeError("this database is from a newer version of the program (step %d, this one knows %d)" % (have, len(STEPS)))
        while have != to:
            step = STEPS[have][0] if have < to else STEPS[have - 1][1]
            nxt = have + 1 if have < to else have - 1
            with self._lock:
                try:
                    self._db.executescript("BEGIN;" + step + ("PRAGMA user_version=%d;COMMIT;" % nxt))
                except BaseException:
                    if self._db.in_transaction:  # a step that failed half way leaves its BEGIN open
                        self._db.execute("ROLLBACK")
                    raise
            have = nxt

    def close(self):
        with self._lock:
            self._db.close()

    # ---- prefs, audit
    def pref(self, key, default=None):
        r = self._one("SELECT value FROM prefs WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def set_pref(self, key, value):
        self._run("INSERT INTO prefs (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    def audit(self, who, what, detail=""):
        self._run("INSERT INTO audit (t, who, what, detail) VALUES (?,?,?,?)", (time.time(), who, what, detail))

    def audit_list(self, limit=200):
        return self._all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))

    # ---- radios
    def radios(self):
        return self._all("SELECT * FROM radios ORDER BY created, id")

    def radio(self, radio_id):
        return self._one("SELECT * FROM radios WHERE id=?", (radio_id,))

    def add_radio(self, protocol, conn, label=None):
        """Ids are mt1, mc1, ... and are never given to another radio, even after one is removed."""
        with self.tx():
            n = (self.pref("radio_seq." + protocol) or 0) + 1
            self.set_pref("radio_seq." + protocol, n)
            rid = "%s%d" % (PREFIX.get(protocol, protocol[:2]), n)
            self._db.execute("INSERT INTO radios (id, protocol, conn, label, created) VALUES (?,?,?,?,?)", (rid, protocol, conn, label or rid, time.time()))
        return self.radio(rid)

    def update_radio(self, radio_id, **fields):
        for k, v in fields.items():
            if k not in ("label", "color", "enabled", "conn", "bar"):
                raise ValueError(k)
            self._run("UPDATE radios SET %s=? WHERE id=?" % k, (v, radio_id))
        return self.radio(radio_id)

    def remove_radio(self, radio_id):
        with self.tx() as db:
            db.execute("DELETE FROM bridges WHERE a_radio=? OR b_radio=?", (radio_id, radio_id))
            db.execute("DELETE FROM scheduled WHERE radio_id=?", (radio_id,))
            db.execute("DELETE FROM prefs WHERE key=?", ("chans:" + radio_id,))
            for t in ("packets", "nodes", "positions", "messages", "metrics", "waypoints", "incidents", "contact_days", "history_levels"):
                db.execute("DELETE FROM %s WHERE radio_id=?" % t, (radio_id,))
            db.execute("DELETE FROM radios WHERE id=?", (radio_id,))

    # ---- the packet log and what is read out of it
    def record_packet(self, radio_id, pkt):
        """Store one packet and its facts. Returns the events to announce: [(kind, data)]."""
        now = time.time()
        t = pkt.get("t")
        if not isinstance(t, (int, float)) or not 0 < t <= now + 300:     # no time, or a clock far ahead: as it arrives
            t = now
        raw = pkt.get("raw")
        events = []
        with self.tx() as db:
            if pkt.get("nolog"):                # facts with no packet behind them (what a radio already knew on connect)
                for f in pkt.get("facts") or ():
                    events.extend(self._fact(db, radio_id, None, t, pkt, f))
                return events
            cur = db.execute(
                "INSERT INTO packets (radio_id, t, dir, via, src, dst, channel, kind, packet_id, hops, hop_limit, snr, rssi, size, raw, info) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (radio_id, t, pkt.get("dir", "rx"), pkt.get("via", "radio"), pkt.get("src"), pkt.get("dst"), pkt.get("channel"), pkt.get("kind"),
                 _s(pkt.get("packet_id")), pkt.get("hops"), pkt.get("hop_limit"), pkt.get("snr"), pkt.get("rssi"),
                 pkt.get("size", len(raw) if raw else None), raw, json.dumps(pkt["info"]) if pkt.get("info") is not None else None))
            row = cur.lastrowid
            events.append(("packet", self._packet_row(db, row)))
            for f in pkt.get("facts") or ():
                events.extend(self._fact(db, radio_id, row, t, pkt, f))
            n = self._since_prune.get(radio_id, 0) + 1
            if n >= 500:
                n = 0
                db.execute("DELETE FROM packets WHERE radio_id=? AND id <= (SELECT id FROM packets WHERE radio_id=? ORDER BY id DESC LIMIT 1 OFFSET ?)",
                           (radio_id, radio_id, self.packet_cap))
            self._since_prune[radio_id] = n
        return events

    def _packet_row(self, db, row):
        r = dict(db.execute("SELECT id, radio_id, t, dir, via, src, dst, channel, kind, packet_id, hops, hop_limit, snr, rssi, size, info FROM packets WHERE id=?", (row,)).fetchone())
        r["info"] = json.loads(r["info"]) if r["info"] else None
        return r

    def _fact(self, db, radio_id, row, t, pkt, f):
        kind = f.get("fact")
        if kind == "node":
            return [("node", self._upsert_node(db, radio_id, f["node_id"], t, f, pkt))]
        if kind == "position":
            lat, lon = f.get("lat"), f.get("lon")
            if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180):
                return []                       # no place on Earth (NaN fails these too): from any driver, not kept
            ft = f.get("t") or t
            if f.get("once") and db.execute("SELECT 1 FROM positions WHERE radio_id=? AND node_id=? AND t>=?", (radio_id, f["node_id"], ft)).fetchone():
                return []                       # already have this one, or a newer one
            db.execute("INSERT INTO positions (radio_id, node_id, t, lat, lon, alt, channel, precision, source, packet) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (radio_id, f["node_id"], ft, f["lat"], f["lon"], f.get("alt"), f.get("channel", pkt.get("channel")), f.get("precision"), f.get("source", "radio"), row))
            node = self._upsert_node(db, radio_id, f["node_id"], t, {"heard": f.get("source", "radio") == "radio"})
            best = db.execute("SELECT lat, lon, alt, t, precision FROM positions WHERE radio_id=? AND node_id=? AND t>=? "
                              "ORDER BY COALESCE(precision, 32) DESC, t DESC LIMIT 1", (radio_id, f["node_id"], ft - PIN_WINDOW_S)).fetchone()
            if best:
                db.execute("UPDATE nodes SET lat=?, lon=?, alt=?, pos_time=?, precision=? WHERE radio_id=? AND node_id=?",
                           (best["lat"], best["lon"], best["alt"], best["t"], best["precision"], radio_id, f["node_id"]))
            if "course" in f or "speed" in f:   # a position that tells its direction and speed (or that they are not known now)
                course, speed = f.get("course"), f.get("speed")
                course = float(course) % 360 if isinstance(course, (int, float)) and 0 <= course <= 360 else None
                speed = float(speed) if isinstance(speed, (int, float)) and 0 <= speed < 4000 else None
                db.execute("UPDATE nodes SET course=?, speed=?, motion=? WHERE radio_id=? AND node_id=?",
                           (course, speed, (f.get("motion") if f.get("motion") in ("reported", "worked out") else "reported") if course is not None or speed is not None else None,
                            radio_id, f["node_id"]))
            if best or "course" in f or "speed" in f:
                node = dict(db.execute("SELECT * FROM nodes WHERE radio_id=? AND node_id=?", (radio_id, f["node_id"])).fetchone())
            return [("node", node)]
        if kind == "message":
            if not f.get("from_name") and f.get("from_id"):
                n = db.execute("SELECT long_name, short_name FROM nodes WHERE radio_id=? AND node_id=?", (radio_id, f["from_id"])).fetchone()
                f = dict(f, from_name=(n["long_name"] or n["short_name"]) if n else None)
            cur = db.execute(
                "INSERT INTO messages (radio_id, t, direction, channel, peer, from_id, from_name, text, packet_id, ack, snr, hops, seen, relay, reply_to, emoji, via, packet) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (radio_id, t, f.get("direction", "rx"), f.get("channel"), f.get("peer"), f.get("from_id"), f.get("from_name"), self._sealed("text", f.get("text", "")),
                 _s(f.get("packet_id", pkt.get("packet_id"))), f.get("ack"), pkt.get("snr"), pkt.get("hops"), 1 if f.get("direction") == "tx" else 0,
                 f.get("relay"), _s(f.get("reply_to")), 1 if f.get("emoji") else 0, pkt.get("via", "radio"), row))
            m = dict(db.execute("SELECT * FROM messages WHERE id=?", (cur.lastrowid,)).fetchone())
            m["rssi"] = pkt.get("rssi")                  # as lists of messages give it (from the packet it came in)
            if self.lock is not None and self.lock.kr:   # locked on disk; its words go on to MeshFu's own listeners as they came
                m["text"] = f.get("text", "")
                if row:
                    db.execute("UPDATE packets SET raw=NULL WHERE id=?", (row,))
            return [("message", m)]
        if kind == "waypoint":
            if f.get("deleted") or (f.get("expire") and f["expire"] < t):
                db.execute("DELETE FROM waypoints WHERE radio_id=? AND wp_id=?", (radio_id, str(f["wp_id"])))
            else:
                db.execute("INSERT OR REPLACE INTO waypoints (radio_id, wp_id, name, description, lat, lon, icon, expire, locked_to, from_id, channel, t) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (radio_id, str(f["wp_id"]), f.get("name"), f.get("description"), f["lat"], f["lon"], f.get("icon"), f.get("expire") or None,
                            f.get("locked_to"), f.get("from_id") or pkt.get("src"), f.get("channel", pkt.get("channel")), t))
            return [("waypoints", None)]
        if kind == "metric":
            for k, v in (f.get("values") or {}).items():
                if isinstance(v, (int, float)) and math.isfinite(v):          # infinity cannot be shown or sent as JSON
                    db.execute("INSERT INTO metrics (radio_id, node_id, t, key, value) VALUES (?,?,?,?,?)", (radio_id, f["node_id"], f.get("t") or t, k, float(v)))
            return []
        if kind == "ack":
            db.execute("UPDATE messages SET ack=?, acked=? WHERE radio_id=? AND packet_id=? AND direction='tx'", (f["ack"], t, radio_id, _s(f["packet_id"])))
            r = db.execute("SELECT * FROM messages WHERE radio_id=? AND packet_id=? AND direction='tx' ORDER BY id DESC LIMIT 1", (radio_id, _s(f["packet_id"]))).fetchone()
            return [("message", self._opened([dict(r)])[0])] if r else []
        raise ValueError("unknown fact %r" % kind)

    def _upsert_node(self, db, radio_id, node_id, t, f, pkt=None):
        db.execute("INSERT OR IGNORE INTO nodes (radio_id, node_id, first_seen) VALUES (?,?,?)", (radio_id, node_id, t))
        sets, args = [], []
        if f.get("public_key"):
            f = self._key_rule(db, radio_id, node_id, f, pkt or {}, sets, args)
        for k in NODE_HEARD:
            if f.get(k) is not None:
                sets.append(k + "=?")
                args.append(f[k])
        if "voyage" in f:                       # where it comes from and is going (None: not known any more)
            v = f["voyage"] if isinstance(f["voyage"], dict) else None
            v = {k: (x if isinstance(x, (int, float, list)) else str(x)[:120]) for k, x in (v or {}).items() if x not in (None, "") and k in VOYAGE_KEYS}
            sets.append("voyage=?")
            args.append(json.dumps(v, sort_keys=True) if v.get("to") or v.get("from") else None)
        if f.get("heard", True):
            sets.append("last_heard=?")
            args.append(f.get("last_heard") or t)
        if sets:
            db.execute("UPDATE nodes SET %s WHERE radio_id=? AND node_id=?" % ", ".join(sets), args + [radio_id, node_id])
        if f.get("snr") is not None and t - self._signal_at.get((radio_id, node_id), 0) >= 600:      # a signal reading at most every ten minutes
            self._signal_at[(radio_id, node_id)] = t
            for k in ("snr", "rssi"):
                if f.get(k) is not None:
                    db.execute("INSERT INTO metrics (radio_id, node_id, t, key, value) VALUES (?,?,?,?,?)", (radio_id, node_id, t, k, float(f[k])))
        return dict(db.execute("SELECT * FROM nodes WHERE radio_id=? AND node_id=?", (radio_id, node_id)).fetchone())

    def _key_rule(self, db, radio_id, node_id, f, pkt, sets, args):
        """Which public key is kept for a node, and where it came from (key_from). A key from a contact code stays
        until another code replaces it, as in the radio itself. A key that came over MQTT never takes the place of
        one heard over the air; one heard over the air takes the place of one that came over MQTT.

        The key kept is the one the radio here uses. A radio keeps the first key it has for a node and drops details
        that carry another (seen on a real radio), so when a node is heard over the air announcing another key than
        the one kept, the kept one stays and the other is noted beside it (key_new, key_new_t) for a person to decide:
        the node's owner may have reset it, or someone is posing as it."""
        cur = db.execute("SELECT public_key, key_from, key_new, key_new_t FROM nodes WHERE radio_id=? AND node_id=?", (radio_id, node_id)).fetchone()
        have, was = cur["public_key"] or None, cur["key_from"]
        same = have == f["public_key"]
        over_air = bool(pkt.get("src")) and not pkt.get("nolog") and pkt.get("via", "radio") == "radio" and pkt.get("dir") != "tx"
        other = None                                         # another key than the one kept, heard over the air
        if f.get("key_from") in ("code", "mqtt"):            # put there by MeshFu itself (core/radios.py)
            now = f["key_from"]
        elif f.get("key_accepted"):                          # the other key, taken by a person's choice: it is the one in use now
            now = None
        elif was == "code" and have:
            now = was
            if not same:
                other = f["public_key"] if over_air else None
                f = dict(f, public_key=None)
        elif pkt.get("via") == "mqtt":
            now = "mqtt" if not have or was == "mqtt" else was
            if have and was != "mqtt" and not same:
                f = dict(f, public_key=None)
        elif same and (pkt.get("nolog") or not pkt.get("src")):
            now = was                                        # the radio's own list repeats what was put into it
        elif over_air and have and not same and was != "mqtt":
            now = was
            other = f["public_key"]
            f = dict(f, public_key=None)
        else:
            now = None                                       # heard over the air, or the radio's own list says otherwise
        if now != was:
            sets.append("key_from=?")
            args.append(now)
        if other and other != cur["key_new"]:
            sets += ["key_new=?", "key_new_t=?"]
            args += [other, pkt.get("t") or time.time()]
        elif cur["key_new"] and f.get("public_key") and (f["public_key"] == cur["key_new"] or not over_air):
            sets += ["key_new=NULL", "key_new_t=NULL"]       # the kept key is that one now, or the radio's own list settled it
        return f

    def key_change(self, radio_id, node_id, keep=False):
        """A node's other key, decided: keep=True keeps the key in use and stops saying so for that other key; otherwise
        the note is cleared (the new key itself is stored when the radio has taken it, see core/radios.py)."""
        if keep:
            self._run("UPDATE nodes SET key_new_t=-1 WHERE radio_id=? AND node_id=? AND key_new IS NOT NULL", (radio_id, node_id))
        else:
            self._run("UPDATE nodes SET key_new=NULL, key_new_t=NULL WHERE radio_id=? AND node_id=?", (radio_id, node_id))
        return self.node(radio_id, node_id)

    def packets(self, radio_id, before=None, limit=200):
        rows = self._all("SELECT id, radio_id, t, dir, via, src, dst, channel, kind, packet_id, hops, hop_limit, snr, rssi, size, info FROM packets "
                         "WHERE radio_id=? AND id < ? ORDER BY id DESC LIMIT ?", (radio_id, before or 1 << 62, min(int(limit), 1000)))
        for r in rows:
            r["info"] = json.loads(r["info"]) if r["info"] else None
        return rows

    # ---- nodes
    def nodes(self, radio_id=None, since=None):
        """The nodes, newest heard first. since: only those heard at or after that time."""
        where, args = [], []
        if radio_id:
            where.append("radio_id=?"); args.append(radio_id)
        if since is not None:
            where.append("last_heard>=?"); args.append(float(since))
        return self._all("SELECT * FROM nodes%s ORDER BY last_heard DESC" % (" WHERE " + " AND ".join(where) if where else ""), tuple(args))

    def node(self, radio_id, node_id):
        return self._one("SELECT * FROM nodes WHERE radio_id=? AND node_id=?", (radio_id, node_id))

    def edit_node(self, radio_id, node_id, **fields):
        for k, v in fields.items():
            if k not in NODE_USER:
                raise ValueError(k)
            self._run("UPDATE nodes SET %s=? WHERE radio_id=? AND node_id=?" % k, (v, radio_id, node_id))
        return self.node(radio_id, node_id)

    def forget_node(self, radio_id, node_id):
        with self.tx() as db:
            for t in ("nodes", "positions", "metrics"):
                db.execute("DELETE FROM %s WHERE radio_id=? AND node_id=?" % t, (radio_id, node_id))

    # ---- plugins: which are switched on, and what each keeps
    # ---- interface version 2: grants, choices, app keys, versions
    def grants(self, pid):
        return self._plugin_cached(("grants", pid), lambda: self._all("SELECT scope, required, allowed FROM plugin_grants WHERE plugin=? ORDER BY required DESC, scope", (pid,)))

    def set_grants(self, pid, rows):
        """rows: [(scope, required, allowed)]; replaces the plugin's grants."""
        with self._lock:
            self._plugins_changed()
            self._run("DELETE FROM plugin_grants WHERE plugin=?", (pid,))
            for scope, required, allowed in rows:
                self._run("INSERT INTO plugin_grants (plugin, scope, required, allowed) VALUES (?,?,?,?)", (pid, scope, int(bool(required)), int(bool(allowed))))

    def choices(self, pid, account):
        return {r["scope"]: bool(r["used"]) for r in self._all("SELECT scope, used FROM plugin_choices WHERE plugin=? AND account=?", (pid, account))}

    def set_choice(self, pid, account, scope, used):
        self._run("INSERT INTO plugin_choices (plugin, account, scope, used) VALUES (?,?,?,?) ON CONFLICT(plugin, account, scope) DO UPDATE SET used=excluded.used",
                  (pid, account, scope, int(bool(used))))

    def add_app_key(self, key_hash, pid, digest, t):
        self._run("INSERT INTO app_keys (key_hash, plugin, digest, created) VALUES (?,?,?,?)", (key_hash, pid, digest, t))

    def app_key(self, key_hash):
        return self._one("SELECT * FROM app_keys WHERE key_hash=? AND revoked IS NULL", (key_hash,))

    def revoke_app_keys(self, pid, t, except_digest=None):
        if except_digest:
            self._run("UPDATE app_keys SET revoked=? WHERE plugin=? AND revoked IS NULL AND digest<>?", (t, pid, except_digest))
        else:
            self._run("UPDATE app_keys SET revoked=? WHERE plugin=? AND revoked IS NULL", (t, pid))

    def plugin_version(self, pid):
        return self._one("SELECT * FROM plugin_versions WHERE plugin=?", (pid,))

    def plugin_versions(self):
        return self._all("SELECT * FROM plugin_versions")

    def set_plugin_version(self, pid, **cols):
        row = self.plugin_version(pid) or {"plugin": pid}
        row.update(cols)
        keys = [k for k in row if k != "plugin"]
        self._run("INSERT INTO plugin_versions (plugin, %s) VALUES (?, %s) ON CONFLICT(plugin) DO UPDATE SET %s" % (
            ", ".join(keys), ", ".join("?" * len(keys)), ", ".join("%s=excluded.%s" % (k, k) for k in keys)), [pid] + [row[k] for k in keys])

    def plugin_rows(self):
        return self._plugin_cached("rows", lambda: self._all("SELECT * FROM plugins"))

    def plugin_set(self, pid, enabled, granted):
        with self.tx() as db:
            db.execute("INSERT INTO plugins (id, enabled, granted) VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled, granted=excluded.granted",
                       (pid, 1 if enabled else 0, granted))
            self._plugins_changed()              # inside the transaction's hold on the store: no reader caches the old row

    def plugin_kept(self, pid, account):
        return self._all("SELECT key, value FROM plugin_store WHERE plugin=? AND account=?", (pid, account))

    def plugin_keep(self, pid, account, key, value):
        with self.tx() as db:
            if value is None:
                db.execute("DELETE FROM plugin_store WHERE plugin=? AND account=? AND key=?", (pid, account, key))
            else:
                db.execute("INSERT INTO plugin_store (plugin, account, key, value) VALUES (?,?,?,?) ON CONFLICT(plugin, account, key) DO UPDATE SET value=excluded.value",
                           (pid, account, key, value))

    def tracks(self, radio_id, hours=24, node_id=None):
        sql, args = "SELECT node_id, t, lat, lon, alt, channel, precision FROM positions WHERE radio_id=? AND t>=?", [radio_id, time.time() - hours * 3600]
        if node_id:
            sql += " AND node_id=?"
            args.append(node_id)
        return self._all(sql + " ORDER BY t", args)

    def history(self, radio_id, node_id, hours=168):
        """Readings over time, one row per moment: [{t, <key>: value, ...}]."""
        out = {}
        for r in self._all("SELECT t, key, value FROM metrics WHERE radio_id=? AND node_id=? AND t>=? ORDER BY t", (radio_id, node_id, time.time() - hours * 3600)):
            out.setdefault(r["t"], {"t": r["t"]})[r["key"]] = r["value"]
        return list(out.values())

    # ---- messages
    # a message's signal strength is kept with the packet it came in: given with the message (a quick response's {rssi})
    MESSAGE = "SELECT m.*, (SELECT p.rssi FROM packets p WHERE p.id=m.packet) AS rssi FROM messages m"

    def messages(self, radio_id, channel=None, peer=None, before=None, limit=200):
        sql, args = self.MESSAGE + " WHERE m.radio_id=?", [radio_id]
        if peer is not None:
            sql += " AND m.peer=?"
            args.append(peer)
        else:
            sql += " AND m.peer IS NULL AND m.channel=?"
            args.append(channel or 0)
        if before:
            sql += " AND m.id<?"
            args.append(before)
        return list(reversed(self._all(sql + " ORDER BY m.id DESC LIMIT ?", args + [min(int(limit), 1000)])))

    def message(self, message_id):
        return self._one(self.MESSAGE + " WHERE m.id=?", (message_id,))

    # ---- direct messages that wait for the other node's key (see core/radios.py)
    def known_key(self, node_id, protocol, mqtt=()):
        """What MeshFu knows of a node with a public key, from any radio of that kind: {long_name, short_name, hw, role,
        public_key, key_from}, or None. A key from a contact code comes first, then the one most recently heard over
        the air. Keys that came over MQTT count only when mqtt names the kinds of MQTT connection to take them from
        (then also from radios of the same kind), and come last."""
        kinds = (protocol,) + tuple(mqtt or ())
        over_mqtt = "(r.protocol != ? OR COALESCE(n.key_from, '') = 'mqtt')"
        return self._one("SELECT n.long_name, n.short_name, n.hw, n.role, n.public_key, CASE WHEN %s THEN 'mqtt' ELSE n.key_from END AS key_from "
                         "FROM nodes n JOIN radios r ON r.id = n.radio_id "
                         "WHERE n.node_id=? AND r.protocol IN (%s) AND n.public_key IS NOT NULL AND n.public_key != '' %s"
                         "ORDER BY COALESCE(n.key_from, '') = 'code' DESC, %s, COALESCE(n.last_heard, 0) DESC LIMIT 1"
                         % (over_mqtt, ",".join("?" * len(kinds)), "" if mqtt else "AND COALESCE(n.key_from, '') != 'mqtt' ", over_mqtt),
                         (protocol, node_id) + kinds + (protocol,))

    def waiting_messages(self, radio_id=None, peer=None):
        """Direct messages kept back until the other node's key arrives (ack "waiting: …"), oldest first."""
        sql, args = "SELECT * FROM messages WHERE direction='tx' AND ack LIKE 'waiting%'", []
        if radio_id:
            sql, args = sql + " AND radio_id=?", args + [radio_id]
        if peer:
            sql, args = sql + " AND peer=?", args + [peer]
        return self._all(sql + " ORDER BY id", args)

    def unconfirmed_messages(self, radio_id, before, limit=200):
        """Sent messages the radio has said nothing about since they were handed to it before that time, oldest first."""
        return self._all("SELECT * FROM messages WHERE radio_id=? AND direction='tx' AND ack='pending' AND t<? ORDER BY id LIMIT ?", (radio_id, before, limit))

    def give_up_message(self, message_id, ack):
        """Mark one of those; only while the radio has still said nothing (its word, coming at that moment, stands)."""
        self._run("UPDATE messages SET ack=? WHERE id=? AND ack='pending'", (ack, message_id))
        return self.message(message_id)

    def set_message_sent(self, message_id, packet_id=None, ack=None):
        """A kept-back message that has now gone out (or given up): its packet id, so acknowledgements find it."""
        self._run("UPDATE messages SET packet_id=?, ack=? WHERE id=?", (None if packet_id is None else str(packet_id), ack, message_id))
        return self.message(message_id)

    def mark_seen(self, radio_id, channel=None, peer=None):
        if peer is not None:
            self._run("UPDATE messages SET seen=1 WHERE radio_id=? AND peer=? AND seen=0", (radio_id, peer))
        else:
            self._run("UPDATE messages SET seen=1 WHERE radio_id=? AND peer IS NULL AND channel=? AND seen=0", (radio_id, channel or 0))

    def delete_messages(self, radio_id, channel=None, peer=None):
        if peer is not None:
            return self._run("DELETE FROM messages WHERE radio_id=? AND peer=?", (radio_id, peer)).rowcount
        return self._run("DELETE FROM messages WHERE radio_id=? AND peer IS NULL AND channel=?", (radio_id, channel or 0)).rowcount

    def threads(self, radio_id=None):
        """Every conversation with its last message and unread count."""
        where, args = ("WHERE radio_id=?", [radio_id]) if radio_id else ("", [])
        rows = self._all("SELECT radio_id, channel, peer, MAX(id) AS last_id, SUM(seen=0) AS unread FROM "
                         "(SELECT id, radio_id, CASE WHEN peer IS NULL THEN channel END AS channel, peer, seen FROM messages %s) "
                         "GROUP BY radio_id, channel, peer ORDER BY last_id DESC" % where, args)
        for r in rows:
            r["last"] = self.message(r.pop("last_id"))
        return rows

    def waypoints(self, radio_id=None):
        now = time.time()
        self._run("DELETE FROM waypoints WHERE expire IS NOT NULL AND expire>0 AND expire<?", (now,))
        if radio_id:
            return self._all("SELECT * FROM waypoints WHERE radio_id=? ORDER BY t DESC", (radio_id,))
        return self._all("SELECT * FROM waypoints ORDER BY t DESC")

    def channel_members(self, radio_id, channel):
        """Node ids heard on that channel: anyone who spoke or gave a position there."""
        rows = self._all("SELECT DISTINCT from_id AS n FROM messages WHERE radio_id=? AND peer IS NULL AND channel=? AND from_id IS NOT NULL AND direction='rx' "
                         "UNION SELECT DISTINCT node_id FROM positions WHERE radio_id=? AND channel=?", (radio_id, channel, radio_id, channel))
        return [r["n"] for r in rows]

    def channel_positions(self, radio_id, channel):
        """{node_id: {lat, lon, alt, t, precision}}: each node's latest position as it gave it on that channel."""
        rows = self._all("SELECT node_id, lat, lon, alt, t, precision FROM positions WHERE radio_id=? AND channel=? ORDER BY t", (radio_id, channel))
        return {r.pop("node_id"): r for r in rows}

    def node_channel_positions(self, radio_id, node_id):
        """A node's latest position on each channel it gave one (and from the radio's own list or an advert, as
        channel None), newest first: [{channel, lat, lon, alt, t, precision, source}]. Shows what each channel was
        actually told, at the precision it was told."""
        rows = self._all("SELECT channel, lat, lon, alt, t, precision, source FROM positions WHERE radio_id=? AND node_id=? ORDER BY t",
                         (radio_id, node_id))
        latest = {}
        for r in rows:
            latest[(r["channel"], r["source"] if r["channel"] is None else None)] = r
        return sorted(latest.values(), key=lambda r: -(r["t"] or 0))

    def shift_channels(self, radio_id, removed):
        """A removed Meshtastic slot: its messages go, and what was stored for the higher slots moves down with them."""
        with self.tx() as db:
            db.execute("DELETE FROM messages WHERE radio_id=? AND peer IS NULL AND channel=?", (radio_id, removed))
            db.execute("UPDATE messages SET channel=channel-1 WHERE radio_id=? AND peer IS NULL AND channel>?", (radio_id, removed))
            db.execute("UPDATE positions SET channel=channel-1 WHERE radio_id=? AND channel>?", (radio_id, removed))

    def export(self, radio_id=None, days=None):
        sql, args = "SELECT * FROM messages WHERE 1=1", []
        if radio_id:
            sql += " AND radio_id=?"
            args.append(radio_id)
        if days:
            sql += " AND t>=?"
            args.append(time.time() - float(days) * 86400)
        return self._all(sql + " ORDER BY id", args)

    # ---- people (one person, nodes on several radios; contact details in services/contacts.py)
    PERSON_LISTS = ("phones", "emails", "calls", "lxmf", "pending")

    def people(self):
        self.link_pending()
        out = self._all("SELECT * FROM people ORDER BY name")
        if self.lock is not None and self.lock.kr:     # locked names sort as their words, not as what is stored
            out.sort(key=lambda p: (p.get("name") or "").lower())
        for p in out:
            p["prefer"] = json.loads(p["prefer"]) if p.get("prefer") else None
            for k in self.PERSON_LISTS:
                p[k] = json.loads(p[k]) if p.get(k) else []
            p["nodes"] = [{"radio": r["radio_id"], "node_id": r["node_id"], "protocol": r["protocol"]} for r in self._all(
                "SELECT n.radio_id, n.node_id, r.protocol FROM nodes n LEFT JOIN radios r ON r.id=n.radio_id WHERE n.person_id=?", (p["id"],))]
        return out

    def link_pending(self):
        """Nodes named for a contact (in an imported file) that were not heard here then: linked once such a node is
        known, on a radio of that kind, and not already someone else's."""
        for p in self._all("SELECT id, pending FROM people WHERE pending IS NOT NULL AND pending != '[]'"):
            left = []
            for ref in json.loads(p["pending"] or "[]"):
                row = self._one("SELECT n.radio_id, n.node_id, n.person_id FROM nodes n JOIN radios r ON r.id=n.radio_id "
                                "WHERE r.protocol=? AND lower(n.node_id)=lower(?) ORDER BY n.last_heard DESC", (ref.get("protocol"), ref.get("node_id")))
                if row and row["person_id"] in (None, p["id"]):
                    self._run("UPDATE nodes SET person_id=? WHERE radio_id=? AND node_id=?", (p["id"], row["radio_id"], row["node_id"]))
                else:
                    left.append(ref)
            self._run("UPDATE people SET pending=? WHERE id=?", (json.dumps(left) if left else None, p["id"]))

    def add_person(self, name, nodes=(), **details):
        if self.lock is not None:
            self.lock.need("contacts")
        pid = self._run("INSERT INTO people (name, created) VALUES (?,?)", (self._sealed("name", name), time.time())).lastrowid
        self.link_person(pid, add=nodes)
        if details:
            self.edit_person(pid, **details)
        return pid

    def link_person(self, pid, add=(), remove=()):
        for n in add or ():
            self._run("UPDATE nodes SET person_id=? WHERE radio_id=? AND node_id=?", (pid, n["radio"], n["node_id"]))
        for n in remove or ():
            self._run("UPDATE nodes SET person_id=NULL WHERE radio_id=? AND node_id=? AND person_id=?", (n["radio"], n["node_id"], pid))

    def ways(self, pid):
        """Every node of a person, on every radio: the ways to reach them."""
        return self._all("SELECT n.radio_id, n.node_id, n.long_name, n.nickname, n.last_heard, n.hops, r.protocol, r.label "
                         "FROM nodes n LEFT JOIN radios r ON r.id=n.radio_id WHERE n.person_id=?", (pid,))

    def person(self, pid):
        p = self._one("SELECT * FROM people WHERE id=?", (pid,))
        if p:
            for k in self.PERSON_LISTS:
                p[k] = json.loads(p[k]) if p.get(k) else []
        return p

    def edit_person(self, pid, **fields):
        if self.lock is not None and any(k in ("name", "notes") + self.PERSON_LISTS[:-1] for k in fields):
            self.lock.need("contacts")
        for k, v in fields.items():
            if k not in ("name", "color", "notes", "prefer", "gateway") + self.PERSON_LISTS:
                raise ValueError(k)
            if k in self.PERSON_LISTS:
                v = json.dumps(v) if v else None
            self._run("UPDATE people SET %s=? WHERE id=?" % k, (self._sealed(k, v), pid))

    def remove_person(self, pid):
        with self.tx() as db:
            db.execute("UPDATE nodes SET person_id=NULL WHERE person_id=?", (pid,))
            db.execute("DELETE FROM people WHERE id=?", (pid,))

    def search(self, q, radio_id=None, limit=200):
        if self.lock is not None and self.lock.kr:     # the words are locked on disk: looked for once opened
            self.lock.need("search")
            sql, args = "SELECT * FROM messages WHERE 1=1", []
            if radio_id:
                sql, args = sql + " AND radio_id=?", args + [radio_id]
            low = q.lower()
            return [m for m in self._all(sql + " ORDER BY id DESC LIMIT 50000", args) if low in (m["text"] or "").lower()][:limit]
        sql, args = "SELECT * FROM messages WHERE text LIKE ? ESCAPE '\\'", ["%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"]
        if radio_id:
            sql += " AND radio_id=?"
            args.append(radio_id)
        return self._all(sql + " ORDER BY id DESC LIMIT ?", args + [limit])


def _s(v):
    return None if v is None else str(v)
