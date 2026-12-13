# Message history: levels, search, packet travel and export

MeshFu keeps as much of each conversation as you choose, and no more. The code is `meshfu/services/history.py`; the
page is Settings → History, and each conversation shows its own level in its header.

## Levels

Each contact (a person, covering all of their nodes on every radio), each direct conversation with a node that belongs
to no contact, and each channel or room has one of three levels:

| Level | What stays once the window has passed |
|---|---|
| No history | Nothing. |
| Contact dates only | The days you were in touch, and on which network, with whether you sent, received or both. Not what was said. |
| Full history | Every message. |

**The window.** Every message is kept in full for a while after it arrives, so it can be read: 24 hours unless an
administrator sets 1 to 168 hours. After that only what the level allows stays. The tidy runs every ten minutes.

**Defaults.** One for contacts and direct messages, one for channels and rooms. A new install starts with no history for
both. An install that already kept messages when levels arrived keeps everything ("Full history" for both defaults)
until an administrator chooses otherwise, so an upgrade loses nothing.

**Which level applies.** A contact's level, if one is set, covers every node of theirs. Otherwise a node's or channel's
own level, if set. Otherwise the default.

**Lowering a level** applies at once to what was already kept. The page first says how many messages go, how many of
them stay as contact dates, and how many contact dates go (going down to "No history" removes those too); nothing
changes until that is accepted. Raising a level never brings anything back. Only an administrator changes levels or the
window; every change is in the audit log.

**What goes with a message.** Its row, and the raw bytes of the packet it came in (they hold its words). The packet's
routing details (signal, hops, the last relay) stay in the packet log, which is capped and rolls over by itself.

## Search

The Inbox search goes through everything kept. Every word typed must be in the message. **Filters** narrows by person
(any of their nodes, sent or received), network (the kind of radio), dates, and route: direct (no hops), through other
nodes, over the internet (MQTT) or bridged from another radio. 🔍 in a conversation's header searches only that
conversation. Through the API (`GET /api/search`) a search can also name a radio, a channel or a node, a direction, and
`relay=` a node that relayed the message (Meshtastic names the last relay by the last byte of its number).

## Packet travel

**Info** under a message shows what is known of how it traveled:

- the network, the radio, the channel and, where the radio reports them, its preset and LoRa settings;
- who sent it and where they were (their position at the time, or their last known one);
- each of this server's radios that heard it (the same packet heard by several radios, Meshtastic over MQTT included),
  with the time, the hops used out of those allowed, SNR and RSSI, the distance from the sender, how long it was on the
  way (when the sender's clock is given), how busy the channel was, the radio's own airtime and the link speed when
  reported;
- the last node that relayed it (Meshtastic: the nodes whose number ends in the byte it gives), or the whole route when
  a radio reports one (`info.path` from the driver: node ids or the start of them, or of a key);
- for a message you sent: its delivery, and how long the answer took.

**Show on the map** draws the sender, the hops known for certain and the radio that heard it, joined by a line.

## Export

Settings → History → Export, for everything kept or a stretch of dates or one radio:

- **History as CSV files (zip)**: one CSV per conversation, channel or room (UTF-8, with the packet travel columns:
  network, radio, heard via, hops, hop limit, SNR, RSSI, last relay, path, bridged from, delivery and when it was
  answered), and `contact dates.csv`. A cell that a spreadsheet would run as a formula starts with `'`.
- **History as JSON**: the same, for other programs (`{"meshfu": "history", "conversations": [...], "contact_dates": [...]}`).
- **Contacts as CSV** and **as vCard**: see [CONTACTS.md](CONTACTS.md).

Exported files are not protected; keep them somewhere safe.

## Import

Settings → History → Import (administrators) restores a channel's or a contact's history from a file made with
**History as JSON**. The file's conversations are listed with how many messages each holds and how many are here
already; tick the ones to bring back. A conversation goes into the radio it came from, or, when that radio is no
longer here, into another radio of the same network that you choose. Messages keep their own times and delivery
marks and count as read. Those already here (the same radio, time, direction and sender) are left as they are, so a
file can be read twice. A conversation whose level here keeps no messages beyond the window is marked: raise its
level first, or the restored messages are removed again. The contact dates in the file are not restored.

## API

- `POST /api/history/import/preview` (the file as the request body): what restoring would do; nothing is changed.
- `POST /api/history/import?picks=KEY:RADIO,KEY:RADIO` (the file as the request body): restore the chosen conversations.

| Route | Who | What |
|---|---|---|
| `GET /api/history` | viewer | defaults, window, every conversation and contact with its level and what is kept |
| `GET /api/history/of?radio=&channel=` or `&peer=` | viewer | one conversation's level, where it comes from, the days in touch |
| `GET /api/history/days` | viewer | days in touch: one conversation, `person=`, or all |
| `POST /api/history/preview` | admin | what a change of level would remove now; changes nothing |
| `PUT /api/history/level` | admin | `{scope: person\|peer\|channel\|default, radio, person\|peer\|channel\|key, level: none\|dates\|full\|null}` |
| `PUT /api/history/settings` | admin | `{keep_hours}` |
| `GET /api/history/export?format=zip\|json&radio=&since=&until=` | viewer | the export |
| `GET /api/messages/{id}/travel` | viewer | packet travel of one message |
| `GET /api/search?q=&radio=&channel=&peer=&person=&network=&since=&until=&route=&relay=&direction=` | viewer | search |

Contacts and the history kept can also be locked with a passphrase: see [LOCK.md](LOCK.md).
