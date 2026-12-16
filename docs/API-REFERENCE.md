# MeshFu API reference

Generated from the code by `tools/api_reference.py`; do not edit by hand. How to use the API (signing in,
tokens, roles, live events, examples) is in [API.md](API.md).

**Role** is the least an account needs: `viewer` < `operator` < `admin`; `simple`: only accounts of the simple view's
and the kids' screen's levels (adult, kid); `none` means no sign-in. **Plugin**: the route answers 404 while that
plugin is disabled. A description in italics is the handler's name: that route
has no written description yet. 466 routes.

## accounts

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/accounts` | admin |  | Every account and its role. |
| POST | `/api/accounts` | admin |  | Make an account: {name, role, password}. |
| PATCH | `/api/accounts/{account_id}` | admin |  | Change an account's role or password, or disable it. |

## answers

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/answers` | viewer |  | What nodes answered when asked, newest first (kept until the server restarts). |
| DELETE | `/api/answers` | operator |  | Clear the list of answers. |

## audit

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/audit` | admin |  | The activity log: who did what, newest first. |
| POST | `/api/audit/glass-reviewed` | admin |  | Mark the break-glass sign-ins as reviewed. |

## backup

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backup` | admin |  | Everything that makes this install, in one file. It holds keys and password hashes. |

## backup-schedule

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backup-schedule` | admin |  | The schedule, where backups go, how the last one went and the backups other servers left here. |
| PUT | `/api/backup-schedule` | admin |  | Change the backup schedule: when, how many are kept, and where copies go. |
| POST | `/api/backup-schedule/fingerprint` | admin |  | The fingerprint of the certificate another server shows, to compare with what that server says it is. |
| POST | `/api/backup-schedule/receive-key` | admin |  | A new key for other servers to leave backups here (the old one stops working). Shown once. |
| POST | `/api/backup-schedule/run` | admin |  | Make a backup now, test it and put it where the schedule says. |

## backups

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backups` | admin |  | The radio backups kept on this server. |
| POST | `/api/backups/receive` | none |  | Another MeshFu server leaves a backup here, with this server's receiving key (nothing else is allowed with it). |
| GET | `/api/backups/{fname}` | admin |  | Download a radio backup. |
| DELETE | `/api/backups/{fname}` | admin |  | Remove a radio backup. |

## bluetooth

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bluetooth` | admin |  | Scan for mesh radios in Bluetooth range of the server. Takes as long as `seconds`. |
| DELETE | `/api/bluetooth/devices/{address}` | admin |  | Forget a paired Bluetooth device (not one a radio here uses). |
| POST | `/api/bluetooth/pair` | admin |  | Pair a Bluetooth device: {address, number (its PIN, when it has one)}. |
| DELETE | `/api/bluetooth/pair` | admin |  | Stop the pairing under way. |
| POST | `/api/bluetooth/pair/answer` | admin |  | Answer the pairing's question: {number} or {confirm}. |
| POST | `/api/bluetooth/power` | admin |  | Switch the Bluetooth adapter on or off: {on}. |
| GET | `/api/bluetooth/status` | viewer |  | The Bluetooth adapter, the devices near and the paired ones. |

## bridges

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bridges` | viewer |  | The message bridges between radios and channels. |
| POST | `/api/bridges` | admin |  | Bridge two channels: {a, b, name, per_minute}. |
| PATCH | `/api/bridges/{bridge_id}` | admin |  | Change a bridge's settings. |
| DELETE | `/api/bridges/{bridge_id}` | admin |  | Remove a bridge. |

## bugs

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bugs` | viewer |  | The problem reports (an administrator sees all; others their own). |
| POST | `/api/bugs` | viewer |  | Report a problem; the server's state is added to the report. |
| DELETE | `/api/bugs/{rid}` | admin |  | Remove a problem report. |
| GET | `/api/bugs/{rid}.md` | viewer |  | Download a problem report written up as an issue (Markdown). |
| GET | `/api/bugs/{rid}.zip` | viewer |  | Download a problem report. |
| GET | `/api/bugs/{rid}/issue` | viewer |  | A problem report written up as an issue, to copy. |

## config

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/config` | none |  | The server's version, API level, page build and the radio kinds on offer. No sign-in. |

## contact-code

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/contact-code/add` | operator |  | Add the contact a code names ({"text", "radios": [ids] (all of its kind when left out), "name"}): its key goes into those radios, so a private message to it can go at once, and the node goes into Contacts. |
| POST | `/api/contact-code/read` | operator |  | What a contact code says ({"text": the link, or the text of a QR code}): {kind, title, node_id, long_name, short_name, public_key, radios: [{id, label, connected, own, has: none \| same \| other}], person}. Nothing is changed. |

## dark

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/dark` | viewer |  | Whether the server has gone dark (everything that transmits stopped). |
| POST | `/api/dark` | operator |  | Go dark, or come back: {on: true\|false}. |

## datapacks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/datapacks` | admin |  | Data packs installed here and those that can be had (this machine's store, or the project's release). |
| PUT | `/api/datapacks/file` | admin |  | Install a data pack from a file sent as the body of the request (it may be gigabytes: it is written to disk as it comes). |
| POST | `/api/datapacks/get` | admin |  | Fetch a data pack and install it, in the background: {"id"}. Its progress is in GET /api/datapacks. |

## devices-check

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/devices-check` | admin |  | What MeshFu can reach of the computer it runs on: serial ports, Bluetooth, the cellular modem, GPS, printers, Docker and SDR receivers, each with what to do where it is out of reach (services/devices.py). Opens no port. |

## diagnostics

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/diagnostics` | viewer |  | This server's state: version, machine, memory, radios, database and disk. |

## districts

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/districts` | viewer |  | Areas a map can be downloaded for. No division given: every administrative district MeshFu knows (US states, DC, Puerto Rico), each with its bounds (from its boundary files when they are here, else from the outline box MeshFu carries, district_bounds.json), and every country with its box (country_bounds.json). A division (VT, NH...): its towns and places from the boundary files kept here (Settings, Place names), each with its bounds. |

## drawings

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/drawings` | viewer |  | The shapes drawn on the map. |
| POST | `/api/drawings` | operator |  | Draw a shape on the map: {kind, name, color, geometry, note}. |
| PATCH | `/api/drawings/{drawing_id}` | operator |  | Change a drawn shape. |
| DELETE | `/api/drawings/{drawing_id}` | operator |  | Remove a drawn shape. |

## export

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/export` | viewer |  | The kept messages as a file (?format=csv or json), for one radio (?radio=) and the last days (?days=). |

## ftsadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/ftsadmin` | admin | ftsadmin | The servers of this kind that MeshFu manages, and the container tool it uses. |
| PUT | `/api/ftsadmin` | admin | ftsadmin | Change the management settings: {tool} (the container tool) or {server} (add or change a server). |
| DELETE | `/api/ftsadmin/{sid}` | admin | ftsadmin | Stop managing a server (it keeps running). |
| POST | `/api/ftsadmin/{sid}/backup` | admin | ftsadmin | Take a backup of a managed server. |
| POST | `/api/ftsadmin/{sid}/certs` | admin | ftsadmin | Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}. |
| GET | `/api/ftsadmin/{sid}/certs/{name}/package` | admin | ftsadmin | Download the data package one TAK device imports to connect to a managed server. |
| POST | `/api/ftsadmin/{sid}/certs/{name}/{action}` | admin | ftsadmin | Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete). |
| POST | `/api/ftsadmin/{sid}/control` | admin | ftsadmin | Start, stop or restart a managed server or one of its containers: {action, container}. |
| GET | `/api/ftsadmin/{sid}/health` | admin | ftsadmin | Whether a managed server answers. |
| POST | `/api/ftsadmin/{sid}/install` | admin | ftsadmin | Create a managed server's containers. |
| DELETE | `/api/ftsadmin/{sid}/install` | admin | ftsadmin | Remove a managed server's containers. |
| GET | `/api/ftsadmin/{sid}/joining` | admin | ftsadmin | The details people need to join a managed server. |
| GET | `/api/ftsadmin/{sid}/logs` | admin | ftsadmin | The last lines of a container's log (?container=, ?lines=). |
| GET | `/api/ftsadmin/{sid}/people` | admin | ftsadmin | The users of a managed server. |
| POST | `/api/ftsadmin/{sid}/sign-in` | admin | ftsadmin | Sign in to a managed OpenTAKServer's administration: {user, password, api}. |
| GET | `/api/ftsadmin/{sid}/status` | admin | ftsadmin | A managed server's state: its containers and whether they run. |
| GET | `/api/ftsadmin/{sid}/streams` | admin | ftsadmin | The streams a managed video server carries. |
| POST | `/api/ftsadmin/{sid}/streams/announce` | admin | ftsadmin | Announce a video stream to the TAK devices and server MeshFu is connected to: {name}. |
| POST | `/api/ftsadmin/{sid}/users` | admin | ftsadmin | Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu makes one up and returns it once; "" leaves the password as it is. |
| DELETE | `/api/ftsadmin/{sid}/users/{name}` | admin | ftsadmin | Remove a user from a managed server. |

## gateway

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/gateway` | viewer |  | The gateway's settings, its recent log, which kinds of gateway radio this server has, and each contact's allowance. |
| PUT | `/api/gateway` | admin |  | {on, confirm, inbox: {radio, channel} \| null}: switch the gateway, its confirmations, and the private channel where allowed contacts' messages go when no exchange is open. |

## hearme

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/hearme` | operator |  | Send a test: {radio, how: "direct" (each friend, or nodes: [...]) or "channel" (channel: slot), open_ok}. An open channel answers 409 with code "open_channel" until open_ok is true. |
| GET | `/api/hearme/friends` | viewer |  | The radios of contacts on this network, with how far each was last known to be: [{person, name, node_id, km, ...}]. |
| GET | `/api/hearme/tests` | viewer |  | The last tests, newest first, each with who heard it so far. |
| GET | `/api/hearme/tests/{test_id}` | viewer |  | One test: each friend heard, waiting, not heard or not sent; how many heard it, the furthest. |

## history

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/history` | viewer |  | The defaults for contacts and channels, the window, and every conversation and person with its level. |
| GET | `/api/history/days` | viewer |  | When you were in touch, newest first: one conversation (radio and channel or peer), a person's, or all. |
| GET | `/api/history/export` | viewer |  | The kept history: a zip with one CSV per conversation, channel or room and the contact dates (format=zip), or JSON. |
| POST | `/api/history/import` | admin |  | Restore conversations from a history file (the request body): picks is a list "key:radio,key:radio" of the rows chosen in the preview and the radio each goes into. Messages keep their times and count as read; those already here are skipped, so a file can be read twice. |
| POST | `/api/history/import/preview` | admin |  | What a history file holds (the JSON that "History as JSON" makes, sent as the request body) and what restoring each conversation would do: its messages, how many are here already, and the radios it can be restored into. Nothing is changed. |
| PUT | `/api/history/level` | admin |  | Set a level: {scope: person\|peer\|channel\|default, radio, person\|peer\|channel\|key, level: none\|dates\|full\|null}. A lower level removes at once what it no longer keeps; null takes a person's, node's or channel's own level back. |
| GET | `/api/history/of` | viewer |  | One conversation: its level, where the level comes from (the person, its own, the default), and the days in touch. |
| POST | `/api/history/preview` | admin |  | What a change of level would remove now, for the warning: {messages, dated, days, lowered}. Changes nothing. |
| PUT | `/api/history/settings` | admin |  | {keep_hours}: how long every message is kept in full after it arrives (1 to 168 hours). |

## home

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/home/picture` | admin |  | Set the home base's picture: the image as the body of the request (20 MB at most). |

## hooks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/hooks` | admin |  | The web hooks: URLs this server calls on events. |
| POST | `/api/hooks` | admin |  | Add a web hook: {url, kinds, secret}; with a secret each call carries an HMAC signature. |
| PATCH | `/api/hooks/{hook_id}` | admin |  | Change a web hook. |
| DELETE | `/api/hooks/{hook_id}` | admin |  | Remove a web hook. |
| POST | `/api/hooks/{hook_id}/test` | admin |  | Call a web hook once with a test event. |

## host-devices

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/host-devices` | admin |  | Whether the device helper is installed and enabled here, the kinds of devices, which the container has now, and the last change asked for. |
| PUT | `/api/host-devices` | admin |  | {enabled: bool} switches asking the helper on or off (off at first); {devices: [kinds]} asks for those kinds (MeshFu then restarts with them). |

## incidents

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/incidents` | viewer |  | The emergency reports received and sent (incidents), newest first. |
| POST | `/api/incidents/{incident_id}/{action}` | operator |  | Act on an incident: seen, resolve, stop_retrying or reopen. |

## incidents.csv

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/incidents.csv` | viewer |  | Download the incidents as a CSV file. |

## instance

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/instance/export` | admin |  | This server's settings as one YAML file (no messages, history or binary files). With a passphrase the secrets are in it, encrypted with that passphrase; without one there are none. |
| POST | `/api/instance/import` | admin |  | Replace this server's settings with an instance file's, then restart: {yaml, passphrase, confirm: "IMPORT"}. A full backup of this install is taken first (data/instance-backups/). |
| POST | `/api/instance/preview` | admin |  | What an instance file holds, without changing anything: {yaml, passphrase}. |

## kinds

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/kinds` | viewer |  | The kinds of radio and feed, and which are switched on. |
| POST | `/api/kinds/{kind}` | admin |  | Enable a kind of radio. A kind with conditions of use needs {"accept": true}. |
| DELETE | `/api/kinds/{kind}` | admin |  | Disable a kind of radio. |

## lang

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/lang` | none |  | The languages on offer. No sign-in: the sign-in page is in a language too. |
| GET | `/api/lang/{code}` | none |  | The sentences of one language for the page. |

## layers

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/layers` | viewer |  | The map layers (with the catalog and the cache for administrators). |
| POST | `/api/layers` | admin |  | Add a map layer from a tile server or map service. "auth" (optional) signs in to a secured one: {kind: none, basic (user, password), bearer (token), header (name, value) or query (name, value: a key added to the address)}. Its secret is kept sealed on this server and never returned; the answer says only which kind is set. |
| POST | `/api/layers/file` | admin |  | Add a map layer from a file sent as the body of the request (?name= the file's name, with its extension). |
| GET | `/api/layers/jobs/{job_id}` | viewer |  | How far fetching tiles ahead has got. |
| DELETE | `/api/layers/jobs/{job_id}` | admin |  | Stop fetching tiles ahead. |
| PATCH | `/api/layers/{layer_id}` | admin |  | Change a map layer's settings. "auth" sets, changes or removes its sign-in (as when adding; {"kind": "none"} removes it). A secret left out or empty keeps the one stored, when the kind stays the same. |
| DELETE | `/api/layers/{layer_id}` | admin |  | Remove a map layer. |
| POST | `/api/layers/{layer_id}/ahead` | admin |  | Fetch a layer's tiles for an area ahead of time: {bounds, minzoom, maxzoom, label}. {refetch: true} fetches again what is kept already, however fresh. With {dry: true} nothing is fetched: the answer counts what the download would be, and says the source's limits. |
| DELETE | `/api/layers/{layer_id}/cache` | admin |  | Empty a map layer's tile cache. |
| GET | `/api/layers/{layer_id}/glyphs/{stack}/{span}.pbf` | viewer |  | Letters for a vector layer's labels. |
| GET | `/api/layers/{layer_id}/shapes` | viewer |  | A layer's shapes as GeoJSON. For a live layer a plugin offers, give the view: w, s, e, n. |
| GET | `/api/layers/{layer_id}/sprite{suffix}` | viewer |  | The symbols of a vector layer's style. |
| GET | `/api/layers/{layer_id}/style` | viewer |  | A vector layer's map style. |
| GET | `/api/layers/{layer_id}/vt/{n}/{z}/{x}/{y}` | viewer |  | A tile of a vector layer's style. |
| GET | `/api/layers/{layer_id}/{z}/{x}/{y}` | viewer |  | A map tile of a layer. |

## library

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/library` | admin |  | The channel keys kept in the key library. |
| POST | `/api/library` | admin |  | Keep a channel key in the library: {name, key_b64, notes}. |
| DELETE | `/api/library/{lib_id}` | admin |  | Remove a key from the library. |
| GET | `/api/library/{lib_id}/share` | admin |  | One kept key as a link and QR code to share. |

## location

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/location` | viewer |  | This server's position and where it comes from (GPS, a radio, or set by hand). |
| PUT | `/api/location` | admin |  | Set a fixed place ({lat, lon, alt, name}, or {fixed: null} to clear it), the order of the sources, or a source's settings. |
| POST | `/api/location/offer` | operator |  | A signed-in device offers its own position (used while fresh, if the browser source is on). |

## lock

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/lock` | viewer |  | Whether the lock is on and locked, the idle time, how many messages wait sealed, and the methods used. |
| PUT | `/api/lock` | admin |  | {"idle_min"}: minutes without anyone using MeshFu's page before it locks again; 0 locks only by hand. |
| POST | `/api/lock/lock` | admin |  | Lock now: what is kept can be read again only after an unlock. |
| POST | `/api/lock/off` | admin |  | {"passphrase"} or {"recovery_key"}: disable the lock; everything is written back as plain text. |
| POST | `/api/lock/passphrase` | admin |  | {"new", and "passphrase" (the current one) or "recovery_key"}. |
| POST | `/api/lock/recovery` | admin |  | {"passphrase"}: a new recovery key; the old one stops working. Shown once. |
| POST | `/api/lock/recovery-file` | admin |  | A page to print or keep with the recovery key just shown ({"recovery_key"}); nothing is stored. |
| POST | `/api/lock/setup` | admin |  | Enable the lock: {"passphrase", "idle_min", "understood": true}. Everything kept is locked at once. Returns the recovery key, shown once: with neither it nor the passphrase, what is locked is gone. |
| POST | `/api/lock/unlock` | admin |  | {"passphrase"} or {"recovery_key"}. Messages that arrived sealed are opened and kept with the data key. |

## login

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/login` | none |  | Sign in with {name, password} (or a one-time emergency code as {code}); sets the session cookie. |

## logout

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/logout` | none |  | End this session. |

## macros

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/macros` | viewer |  | The shared quick responses for the chat box, the same for everyone. A server that never saved its own has the default set. |
| PUT | `/api/macros` | operator |  | Save the shared quick responses: {macros: [up to 12 lines]}. |
| GET | `/api/macros/mine` | viewer |  | This account's own quick responses. |
| PUT | `/api/macros/mine` | viewer |  | Save this account's own quick responses: {macros: [up to 30 lines]}. |

## me

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/me` | viewer |  | The signed-in account: name, role, how the session ends, and its view (full, simple or the kids' screen). |

## mecp

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/mecp` | viewer |  | The words of an emergency report (MECP): severities, categories, codes and the length limit. |

## meshfu-channel

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/meshfu-channel` | viewer |  | The public MeshFu channel: its key (hex and base64), and for Meshtastic ("MeshFu", slots 1 to 7) and MeshCore ("#meshfu") the name, the app's add-channel link and its QR code. |

## messages

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/messages/{message_id}/travel` | viewer |  | How one message traveled, as far as it is known: sender and where it was, which radios heard it and how well, the nodes on the way, how busy the channel was, and for a sent message its delivery. |

## mymesh

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/mymesh` | viewer |  | My mesh: messages sent and received, nodes heard, the friend heard most, the busiest day and the furthest message, from what is kept (since days ago, or all of it). |

## network-check

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/network-check` | admin |  | This server's addresses and default route, and whether each radio with a network address and each service answers, from which address, and why not. While dark nothing outside is probed. |

## nodes

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/nodes` | viewer |  | The nodes of every radio together. |

## offline-maps

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/offline-maps` | viewer |  | The regions kept offline, with how far fetching each has got. |
| POST | `/api/offline-maps` | admin |  | Keep an area's map offline: fetched once, in the background, and kept. |
| POST | `/api/offline-maps/estimate` | admin |  | What keeping an area offline would take: tiles and bytes, for each level of detail. |
| DELETE | `/api/offline-maps/{rid}` | admin |  | Forget a region; with tiles=true its tiles go too, except those another region needs. |
| POST | `/api/offline-maps/{rid}/resume` | admin |  | Go on fetching an area kept offline. |
| POST | `/api/offline-maps/{rid}/stop` | admin |  | Stop fetching an area kept offline. |

## otsadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/otsadmin` | admin | otsadmin | The servers of this kind that MeshFu manages, and the container tool it uses. |
| PUT | `/api/otsadmin` | admin | otsadmin | Change the management settings: {tool} (the container tool) or {server} (add or change a server). |
| DELETE | `/api/otsadmin/{sid}` | admin | otsadmin | Stop managing a server (it keeps running). |
| POST | `/api/otsadmin/{sid}/backup` | admin | otsadmin | Take a backup of a managed server. |
| POST | `/api/otsadmin/{sid}/certs` | admin | otsadmin | Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}. |
| GET | `/api/otsadmin/{sid}/certs/{name}/package` | admin | otsadmin | Download the data package one TAK device imports to connect to a managed server. |
| POST | `/api/otsadmin/{sid}/certs/{name}/{action}` | admin | otsadmin | Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete). |
| POST | `/api/otsadmin/{sid}/control` | admin | otsadmin | Start, stop or restart a managed server or one of its containers: {action, container}. |
| GET | `/api/otsadmin/{sid}/health` | admin | otsadmin | Whether a managed server answers. |
| POST | `/api/otsadmin/{sid}/install` | admin | otsadmin | Create a managed server's containers. |
| DELETE | `/api/otsadmin/{sid}/install` | admin | otsadmin | Remove a managed server's containers. |
| GET | `/api/otsadmin/{sid}/joining` | admin | otsadmin | The details people need to join a managed server. |
| GET | `/api/otsadmin/{sid}/logs` | admin | otsadmin | The last lines of a container's log (?container=, ?lines=). |
| GET | `/api/otsadmin/{sid}/people` | admin | otsadmin | The users of a managed server. |
| POST | `/api/otsadmin/{sid}/sign-in` | admin | otsadmin | Sign in to a managed OpenTAKServer's administration: {user, password, api}. |
| GET | `/api/otsadmin/{sid}/status` | admin | otsadmin | A managed server's state: its containers and whether they run. |
| GET | `/api/otsadmin/{sid}/streams` | admin | otsadmin | The streams a managed video server carries. |
| POST | `/api/otsadmin/{sid}/streams/announce` | admin | otsadmin | Announce a video stream to the TAK devices and server MeshFu is connected to: {name}. |
| POST | `/api/otsadmin/{sid}/users` | admin | otsadmin | Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu makes one up and returns it once; "" leaves the password as it is. |
| DELETE | `/api/otsadmin/{sid}/users/{name}` | admin | otsadmin | Remove a user from a managed server. |

## people

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/people` | viewer |  | The people, with their nodes and ways to reach them. |
| POST | `/api/people` | operator |  | Add a person: {name, nodes, notes and the other details}. |
| POST | `/api/people/card/read` | viewer |  | A card received ({text}: the message), read: {card, vcard} to look at and, if wanted, to add through the contacts import with its preview. Nothing is added here. |
| GET | `/api/people/export` | operator |  | All contacts, or those in ids (1,2,3), as vCards (.vcf) or CSV in MeshFu's columns. |
| POST | `/api/people/import` | operator |  | {format: "vcf" \| "csv", text, apply, skip: [row, ...]}. Without apply: what would happen, row by row (new, update with what it adds, skip with the reason). With apply: done, except the rows in skip; only adds. |
| GET | `/api/people/template` | viewer |  | The CSV columns MeshFu reads, with one example row: a starting point for a list made in a spreadsheet. |
| PATCH | `/api/people/{person_id}` | operator |  | Change a person's details or nodes. |
| DELETE | `/api/people/{person_id}` | operator |  | Remove a person; their nodes stay. |
| POST | `/api/people/{person_id}/card` | viewer |  | A contact's card with only the chosen fields ({fields: [nodes, phones, emails, calls, lxmf, notes, position]}; the name always): the card, its mesh line and length, its vCard, plain lines and a QR code. |
| PUT | `/api/people/{person_id}/gateway` | admin |  | What the gateway may do for one contact: {sms, email, send, limit}. |
| POST | `/api/people/{person_id}/send` | operator |  | Send to a person by the best way, or by the one given ({"radio", "node_id"}); says which way it used. |
| POST | `/api/people/{person_id}/share` | operator |  | Send a contact's card ({fields}) to one of another contact's ways ({to: person id, radio, node_id}): the mesh line to a node, plain lines by SMS or email. Says what was sent and how. |
| GET | `/api/people/{person_id}/ways` | viewer |  | How a person can be reached, best first (see "reach a person"), and the ways this server cannot use itself (email, a phone number with no SMS modem here) to show. |

## pictures

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/pictures/{name}` | viewer |  | A picture kept on this server. |

## pins

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/pins` | viewer |  | The pinned sites: id, name, lat, lon, icon, color, note, tak (shown to TAK devices), by, t, changed. |
| POST | `/api/pins` | operator |  | Pin a site: {name, lat, lon, icon, color, note, tak}. |
| PUT | `/api/pins/{pid}` | operator |  | Change a pinned site (any of name, lat, lon, icon, color, note, tak). |
| DELETE | `/api/pins/{pid}` | operator |  | Remove a pinned site (from TAK devices too). |

## places

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/places` | viewer |  | The place lists installed and what they hold. |
| GET | `/api/places/at` | viewer |  | Where a point is, as well as this server can say: {name, kind, admin, country, by}. by is "boundary" when the municipality was found by its line (boundaries for that division are here), "nearest" when it is the nearest place by the distance to its center (then km says how far), which can be the wrong one near a boundary. {} when nothing is known there. |
| GET | `/api/places/divisions` | viewer |  | The administrative divisions whose municipal boundaries can be fetched: [{code, name, here: areas kept}]. |
| POST | `/api/places/fetch` | admin |  | Fetch a list of place names to keep on this server, in the background: {"which": "us"} (the United States, from the US Census Bureau) or {"which": "world"} (cities worldwide, from GeoNames); or the municipal boundaries of one division, {"which": "bounds:VT"} (from the US Census Bureau), by which a position's municipality is named exactly. Its progress is in GET /api/places ("job"). Not while dark. |
| GET | `/api/places/near` | viewer |  | The places nearest a point (?lat=, ?lon=, ?limit=, ?km= up to 2000). |
| GET | `/api/places/search` | viewer |  | Find places by name (?q=, near ?lat= and ?lon= when given). |

## plugins

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/plugins` | viewer |  | What the page's left bar and Plugin manager list: the built-in features and the plugins that have a screen. Everyone gets those that are enabled; an administrator gets every one. |
| GET | `/api/plugins/v2` | viewer |  | The plugins on this server: everyone gets those enabled; an administrator gets every one, with what each was granted, its countdown if superseded, why one cannot run here, and any single-file (interface version 1) plugins still in the data folder (old_files). |
| GET | `/api/plugins/v2-available` | admin |  | The official plugins that can be fetched and are not here: from this machine's plugin store or the project's release for this version (a Lite install gets the rest this way). {dark, reached, plugins: [{id, name, about, version, bytes, kind, requires, optional: [{scope, why}], source: "here"\|"project"}]}. |
| GET | `/api/plugins/v2-components` | admin |  | Parts that plugins need but MeshFu may not ship, with their license, site, version and whether they are here. |
| POST | `/api/plugins/v2-components/{pid}/{cid}/file` | admin |  | Install a part from a file fetched elsewhere: {"data": base64, "accept_license": true}; it must be the version the plugin names. |
| POST | `/api/plugins/v2-components/{pid}/{cid}/get` | admin |  | Fetch a part from its own project and install it: {"accept_license": true} (its license was shown). |
| POST | `/api/plugins/v2-get` | admin |  | Install an official plugin something needs, from this machine's plugin store or the project's release, and enable it (with what it requires; its optional abilities stay off). {"id"}. No restart is needed. |
| PUT | `/api/plugins/v2-glass` | admin |  | Break glass: superseded plugins keep running with no end date, for a widespread emergency. |
| POST | `/api/plugins/v2-restart` | admin |  | Restart MeshFu so plugins enabled or installed start (radios keep their own processes). |
| GET | `/api/plugins/v2-routes/{pid}` | viewer |  | The API routes a plugin owns: its screen may call these and nothing else. |
| POST | `/api/plugins/v2/file` | admin |  | Install a plugin from a .mfp file: {"name", "data": base64}. Only administrators add plugins. |
| PUT | `/api/plugins/v2/mode` | admin |  | Where plugins run: standard (official plugins inside MeshFu) or high (every plugin in its own process). Takes effect after a restart. |
| PUT | `/api/plugins/v2/{pid}` | admin |  | Enable a plugin (with the optional permissions allowed) or disable it. |
| GET | `/api/plugins/v2/{pid}/companion` | admin |  | Whether this plugin's companion container answers: {ok, version or detail}. |
| PUT | `/api/plugins/v2/{pid}/companion` | admin |  | Where this plugin's companion container is and its token: {url, token} (either; an empty token removes it). |
| GET | `/api/plugins/v2/{pid}/data/{what}` | viewer |  | Data for a plugin's page part, exactly as its grants allow (positions blurred to its grant). |
| POST | `/api/plugins/v2/{pid}/extend` | admin |  | Give a superseded plugin more days before it stops: {"days", "reason"} (a reason is required). |
| PUT | `/api/plugins/v2/{pid}/mine` | operator |  | An operator enables or disables an optional permission the administrator allowed, for themselves only. |
| PUT | `/api/plugins/v2/{pid}/options` | admin |  | Change a plugin's options (only those its manifest declares, each brought to its type). |
| PUT | `/api/plugins/v2/{pid}/permissions` | admin |  | An administrator changes which optional permissions a plugin that is on may use: {optional: [scope, ...]}, the whole list of those allowed. In force at once; the plugin's page is told. |
| POST | `/api/plugins/v2/{pid}/reminded` | admin |  | An administrator saw the reminder about an unchecked plugin: the next one comes in six months. |
| POST | `/api/plugins/v2/{pid}/send` | operator |  | Send a message for a plugin's page part, within its grants and rates. |
| PUT | `/api/plugins/{pid}` | admin |  | Enable or disable a built-in feature. (A plugin: PUT /api/plugins/v2/{id}.) |
| GET | `/api/plugins/{pid}/store` | viewer |  | What the page of a plugin keeps for this account: small values by key. |
| PUT | `/api/plugins/{pid}/store/{key}` | viewer |  | Keep a small value for this account in a plugin's page: {value}. |

## ports

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/ports` | admin |  | Serial devices on the server, by their stable names where there are any. |

## prefs

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/prefs` | viewer |  | The server's shared preferences, such as the home base and the color of its own nodes. |
| PUT | `/api/prefs` | admin |  | Change the server's shared preferences. |

## provision

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/provision` | admin | provision | The Provisioner's kits and what they can set up. |
| POST | `/api/provision/kits` | admin | provision | Save a provisioning kit. |
| DELETE | `/api/provision/kits/{kit_id}` | admin | provision | Remove a provisioning kit. |
| POST | `/api/provision/sheet` | admin | provision | Make a printable sheet with a kit's QR codes and links: {kit, who, tak}. |
| POST | `/api/provision/write` | admin | provision | Write a kit into a radio: {kit, radio, who}. |

## radios

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/radios` | viewer |  | Every radio: its kind, connection, state, how it is linked, when it last heard anything, and what it can do. |
| POST | `/api/radios` | admin |  | Add a radio: {protocol, conn, label, options}. |
| PATCH | `/api/radios/{radio_id}` | admin |  | Change how a radio shows: its name (label), its color, and the second words beside the name on the top bar (bar: "kind" for the kind of network, "channel" for its first channel's name, "none", or words of your own). |
| DELETE | `/api/radios/{radio_id}` | admin |  | Remove a radio and everything stored for it (nodes, messages, positions). The radio itself is not changed. |
| POST | `/api/radios/{radio_id}/action` | admin |  | Run one of the radio's own actions (reboot and the like): {name}. |
| POST | `/api/radios/{radio_id}/backups` | admin |  | Take a backup of the radio's settings (with its private key if asked: {private_key: true}). |
| POST | `/api/radios/{radio_id}/call` | operator |  | One of the driver's further abilities, as listed in the radio's `about.extras` (a repeater's sign-in, state and command line, a store-and-forward catch-up...). |
| GET | `/api/radios/{radio_id}/card` | viewer |  | This radio's own contact card, for others to add. |
| GET | `/api/radios/{radio_id}/channels` | admin |  | Every slot, WITH keys. |
| PUT | `/api/radios/{radio_id}/channels/{slot}` | admin |  | Write a channel into a radio: name, key, role. |
| DELETE | `/api/radios/{radio_id}/channels/{slot}` | admin |  | Remove a channel from a radio. |
| GET | `/api/radios/{radio_id}/channels/{slot}/members` | viewer |  | The nodes heard on one of a radio's channels. |
| GET | `/api/radios/{radio_id}/channels/{slot}/positions` | viewer |  | The last known positions of the nodes on one of a radio's channels. |
| PUT | `/api/radios/{radio_id}/channels/{slot}/precision` | admin |  | How exactly this radio shares its position on one channel (0 = not at all, 32 = exact). The channel's name and key stay as they are. |
| POST | `/api/radios/{radio_id}/connect` | operator |  | Connect a radio that was disconnected. |
| GET | `/api/radios/{radio_id}/contact-code` | viewer |  | This radio's own contact code: {link, qr (an SVG picture), node_id, name}. Someone who reads it has this radio's key without any radio traffic. |
| POST | `/api/radios/{radio_id}/contacts` | operator |  | Add a contact to the radio from a contact card: {card}. |
| POST | `/api/radios/{radio_id}/disconnect` | operator |  | Disconnect a radio for everyone until it is connected again. |
| GET | `/api/radios/{radio_id}/driver-log` | admin |  | The last 200 lines the radio's driver wrote to its error output (a crash's traceback, its libraries' own messages), oldest first: [{t, line}]. Kept since MeshFu started, across the driver's restarts. Tracebacks and error lines also go into MeshFu's own log, a limited number a minute. |
| GET | `/api/radios/{radio_id}/files` | viewer |  | The files received on this radio. |
| POST | `/api/radios/{radio_id}/files` | operator |  | Send a file to a node: {peer, name, data_b64, text}. |
| GET | `/api/radios/{radio_id}/files/{file_id}` | viewer |  | A received file, as a download. |
| DELETE | `/api/radios/{radio_id}/files/{file_id}` | operator |  | Forget a received file. |
| GET | `/api/radios/{radio_id}/findings` | viewer |  | What the packet log says about this radio's mesh: problems found over the last hours (?hours=, up to 168). |
| GET | `/api/radios/{radio_id}/graph` | viewer |  | Who hears whom on this radio's mesh over the last hours (?hours=, up to 168). |
| GET | `/api/radios/{radio_id}/keys` | viewer |  | How this radio gets other nodes' keys: {"mode": "off" \| "contacts" \| "direct" (fetched ahead of time), "mqtt": keys that came over MQTT are used too, "mqtt_sources": how many MQTT connections here hear keys for it, "applies": the radio uses keys for direct messages, "code": it has a contact code of its own, "keep": contacts' nodes are marked as favorites in the radio so it does not drop them when its list is full, "keep_applies": the radio can be told so, "keep_note": why it cannot be done on this radio, if so}. |
| PUT | `/api/radios/{radio_id}/keys` | admin |  | {"mode"}: fetch keys ahead of time for "off" (only when a conversation is opened), "contacts" (the nodes of people in Contacts) or "direct" (every node heard directly); one node at most every 5 minutes, each once a day. {"mqtt": true}: also use keys that came over MQTT (less sure: anyone who can send to the broker can send a false key; a key heard over the air takes its place). {"keep": true}: mark the nodes of people in Contacts as favorites in the radio, which it then does not drop when its list is full (within a minute, a few at a time; switching it off sets no more marks and takes none away). Any of them. |
| POST | `/api/radios/{radio_id}/keys/ready` | operator |  | A conversation with one node ({"peer"}) was opened: MeshFu sees that the radio has that node's key before the first message is written, putting in a key it already holds or asking the node for it (once in 12 hours: a node on current firmware answers one asker once in that time, and asking again starts it over). {needed, ready, asked, asked_at, ask_again_at, from, changed, changed_at}; needed is false on radios that use no keys for direct messages; from says where a key not heard over the air came from ("code" or "mqtt"); changed says the node has been heard announcing another key than the one the radio uses for it. |
| POST | `/api/radios/{radio_id}/mecp` | operator |  | Send an emergency report (MECP) on a radio: severity, codes, words, and the position if asked. |
| GET | `/api/radios/{radio_id}/messages` | viewer |  | The messages of one conversation: ?channel=N for a channel, ?peer=ID for a direct conversation. |
| POST | `/api/radios/{radio_id}/messages` | operator |  | Send a text: {text, channel} to a channel or {text, peer} to one node; optional reply_to. |
| DELETE | `/api/radios/{radio_id}/messages` | operator |  | Delete the stored messages of one conversation (?channel= or ?peer=) on this server. |
| POST | `/api/radios/{radio_id}/messages/{message_id}/ask-again` | operator |  | A direct message that waited in vain for the other node's key (or was refused for want of it): sent now if the key is there, otherwise the node is asked again and the message waits another while. |
| GET | `/api/radios/{radio_id}/nodes` | viewer |  | The nodes a radio knows, with position, signal, battery and when each was last heard. |
| POST | `/api/radios/{radio_id}/nodes/cleanup` | operator |  | Forget nodes not heard for that many days, except any the user marked (a name, a note, a color, a pin, one of mine, a person). |
| PATCH | `/api/radios/{radio_id}/nodes/{node_id}` | operator |  | Change what this server keeps about a node: nickname, notes, color, team, tags, the person it belongs to, and whether it is one of ours. |
| DELETE | `/api/radios/{radio_id}/nodes/{node_id}` | operator |  | Forget a node; with radio=1 also drop it from the radio's own list. |
| GET | `/api/radios/{radio_id}/nodes/{node_id}/history` | viewer |  | A node's readings and positions over time. |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/key` | operator |  | A node was heard announcing another key than the one this radio uses for it (the radio keeps the first key it has for a node). {"use": "new"} puts the new key into the radio in place of the old one; {"use": "old"} keeps the old one and ends the notice for that other key. Returns the node. |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | Set a node's picture: the image as the body of the request (20 MB at most). |
| DELETE | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | Remove a node's picture. |
| GET | `/api/radios/{radio_id}/nodes/{node_id}/positions/by-channel` | viewer |  | A node's latest position on each channel it gave one, newest first, each with the precision it was given at (bits: 32 exact, fewer is rounded to a grid cell; none when not said), so the map can say where each came from. |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/tool` | operator |  | Ask a node something with one of the radio's node tools: {name}. |
| GET | `/api/radios/{radio_id}/packets` | viewer |  | The packet log, newest first. |
| POST | `/api/radios/{radio_id}/position` | admin |  | Mode "once" writes the server's position to the radio now; "follow" keeps it set (a radio that cannot take it now, not connected or still starting, is given it as soon as it can); "off" stops following. |
| GET | `/api/radios/{radio_id}/regions` | admin |  | The regional defaults the radio's kind offers (from its plugin): [{id, name, values, note, source}]. Choosing one in the page fills the settings form; nothing is sent to the radio until the settings are saved. |
| POST | `/api/radios/{radio_id}/restore` | admin |  | Write a kept backup back into the radio: {file}. |
| GET | `/api/radios/{radio_id}/rf` | viewer |  | Signal and noise over the last hours on this radio (?hours=, up to 168). |
| POST | `/api/radios/{radio_id}/seen` | viewer |  | Mark a conversation as read: {channel} or {peer}. |
| GET | `/api/radios/{radio_id}/settings` | admin |  | A radio's settings: its own (while connected), then its address and connection options. |
| PUT | `/api/radios/{radio_id}/settings` | admin |  | Change a radio's settings (administrators). Its own go to the radio; its address and connection options are kept by MeshFu, and changing them restarts the radio. |
| GET | `/api/radios/{radio_id}/station-id` | viewer |  | Station identification for a radio used under an amateur license: on, call sign, how (each message or a short identification of its own), and the time of the last identification. |
| PUT | `/api/radios/{radio_id}/station-id` | admin |  | Enable or disable station identification for a radio: {on, call, how: "each" \| "timer"}. |
| GET | `/api/radios/{radio_id}/station-log` | operator |  | What MeshFu sent on a radio with identification on, newest first (kept 400 days). |
| GET | `/api/radios/{radio_id}/station-log.csv` | operator |  | The same log as CSV, times in UTC. |
| GET | `/api/radios/{radio_id}/stats` | viewer |  | A radio's traffic statistics. |
| GET | `/api/radios/{radio_id}/tracks` | viewer |  | Positions over time, oldest first (?node_id= one node, ?hours= up to 720). |
| GET | `/api/radios/{radio_id}/voice-note` | viewer |  | A voice note received on a Reticulum radio, as sound for the page: WAV (Codec2, turned into sound on this server) or Ogg (Opus, as received). Named by its file id, or by the message it came with (packet) and its place among that message's files (i). X-Voice-Note-Guessed: 1 when the note's Codec2 mode was not kept with it. |
| GET | `/api/radios/{radio_id}/voicemail/{mid}` | operator |  | A voicemail message's sound (WAV), from the Reticulum radio's Voice plugin. |
| POST | `/api/radios/{radio_id}/waypoints` | operator |  | Send a waypoint to the mesh. |
| DELETE | `/api/radios/{radio_id}/waypoints/{wp_id}` | operator |  | Delete a waypoint on the mesh (?channel= where it was sent). |

## regions

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/regions` | viewer |  | The regions downloaded (name, bounds, detail, build, size, their styles) and the download under way. |
| POST | `/api/regions` | admin |  | Download an area's base map: {name, bounds, maxzoom, label}; progress in GET /api/regions. |
| POST | `/api/regions/plan` | admin |  | How large an area would be: {bounds: [w, s, e, n], maxzoom} -> {build, tiles, bytes}. Reads only the planet's directories. |
| DELETE | `/api/regions/{rid}` | admin |  | Remove a region: its map file and its light and dark styles. |

## scheduled

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/scheduled` | viewer |  | The scheduled messages. |
| POST | `/api/scheduled` | operator |  | Schedule a message: when, how often, which radio and channel, the text. |
| PATCH | `/api/scheduled/{sid}` | operator |  | Change a scheduled message. |
| DELETE | `/api/scheduled/{sid}` | operator |  | Remove a scheduled message. |

## search

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/search` | viewer |  | Kept messages, newest first: every word of q in the text, narrowed by radio, channel or peer, person, network (the kind of radio), since and until (seconds), route (direct, relayed, mqtt, bridged), relay (a node id) and direction. |

## sensors

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/sensors` | viewer |  | Every sensor reading heard in the last hours (?hours=, up to 720): radio_id, node_id, key, value, t, lo, hi, n. |
| GET | `/api/sensors/history` | viewer |  | One reading's values over the last hours: [[t, value], ...]. |
| GET | `/api/sensors/rules` | viewer |  | The limits: id, key, op (below or above), value, radio and node (empty: every node), name. |
| POST | `/api/sensors/rules` | operator |  | Add a limit: {key, op: below\|above, value, radio, node (both empty: every node), name}. |
| DELETE | `/api/sensors/rules/{rid}` | operator |  | Remove a limit. |

## services

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/services` | admin |  | The map tiles, route engine and map print service in use: each with its start-up value and where the one in force comes from (startup, here, none). |
| DELETE | `/api/services` | admin |  | Every service back to its start-up value (or none). |
| PUT | `/api/services/{name}` | admin |  | Set a service's address here, in force at once: {value, attribution?}. An empty value means none. |
| DELETE | `/api/services/{name}` | admin |  | Back to the start-up value (or none) for one service. |
| POST | `/api/services/{name}/test` | admin |  | Whether a service answers, at the address given ({value}) or the one in force: {ok, ms, status, why}. |

## setup

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/setup` | none |  | Make the first administrator. Works once, while there is no account. |

## sifutak

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/sifutak` | admin |  | The parts that make SifuTAK (built-in features and official plugins) and the plugins they work with: what each is, and whether it is here and enabled. |
| POST | `/api/sifutak/install` | admin |  | Install (from this machine's plugin store or the project's release) and enable the parts ticked: {parts: [ids], permissions: "required" (each part's own requirements only) \| "all" (also the optional permissions each asks for), setup: {callsign, serve: {on, tls, port}, enroll: {on}} from the guided setup}. Each part's own settings stay as they start (off). Answers what happened to each part, and the parts as they are now. |

## simple

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/simple/access` | admin |  | Every adult account with the people and channels an administrator added for it. |
| PUT | `/api/simple/access/{name}` | admin |  | {people: [contact ids], channels: [[radio id, channel index], ...]}: what this adult account may also see and talk in, besides its Safety circles. |
| GET | `/api/simple/messages` | simple |  | One of this account's conversations: ?radio=&channel= or ?radio=&peer=. |
| POST | `/api/simple/messages` | simple |  | Send in one of this account's conversations: {radio, text, channel} or {radio, text, peer}. |
| POST | `/api/simple/seen` | simple |  | Mark one of this account's conversations as read: {radio, channel} or {radio, peer}. |
| GET | `/api/simple/state` | simple |  | What the simple view (adult) or the kids' screen (kid) shows: base maps for both; for an adult also its conversations, the radios and channels they are on (names only), the people it may see with their radios' positions, and home. |
| POST | `/api/simple/status` | simple |  | The kids' screen: {state: ok \| pickup, lat, lon, where: true when it is "send where I am"}. Goes to the account's Safety circle, as Safety's own buttons do. |

## sticks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/sticks` | viewer |  | The USB transceivers on this machine and what each is used as. |
| POST | `/api/sticks/{serial}` | admin |  | Use a USB transceiver as another kind of radio: {protocol, label}. |

## tak

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/tak` | viewer |  | The TAK gateway's settings and the devices connected to it. |
| PUT | `/api/tak` | admin |  | Change the TAK gateway's settings: the call sign, serving devices and the relay to a server. |
| POST | `/api/tak/certificates/{serial}/revoke` | admin |  | Revoke a device certificate made here: it is no longer let in, and a device connected with it is let go. |
| GET | `/api/tak/enroll` | admin |  | The people who may enroll a TAK device, and every device certificate made here. |
| GET | `/api/tak/enroll/package` | admin |  | The package every device can have: the authority to trust and the connection, with enrollment asked for. It holds no secret. |
| POST | `/api/tak/enroll/package-link` | admin |  | A link, with its QR code, to that package. It works for 15 minutes. |
| POST | `/api/tak/enroll/people` | admin |  | Let a person enroll: {name, days}. Answers the one-time password, which is shown once and not kept. |
| DELETE | `/api/tak/enroll/people/{name}` | admin |  | Take a person off the enrollment list (a certificate they already have stays until it is revoked). |
| GET | `/api/tak/files` | operator |  | The files TAK devices sent through this server or that are kept here for them, and how full the shelf is. |
| POST | `/api/tak/files` | operator |  | Put a file on the shelf for every TAK device (the body is the file; ?name= its name). Devices find it under their app's list of the server's data packages. |
| GET | `/api/tak/files/{digest}` | operator |  | Download one of those files. |
| DELETE | `/api/tak/files/{digest}` | admin |  | Remove one of those files from this server. |
| GET | `/api/tak/groups` | admin |  | The groups, roles and memberships, the devices connected now (with what they are in), and the names that can be given a membership (enrollment people, certificates made here). |
| POST | `/api/tak/groups` | admin |  | _tak group add_ |
| PUT | `/api/tak/groups-settings` | admin |  | unlisted: devices no membership names are in Everyone (true) or in no group (false); own: the groups MeshFu's own events (mesh nodes, drawings, this server) go to. |
| PATCH | `/api/tak/groups/{gid}` | admin |  | _tak group edit_ |
| DELETE | `/api/tak/groups/{gid}` | admin |  | _tak group remove_ |
| PUT | `/api/tak/groups/{gid}/members` | admin |  | Put an identity (cert:NAME, uid:UID or callsign:NAME) in a group, with a direction and a role. A role of MeshFu's own (not one of the TAK apps' eight) is given only with confirm true: the answer otherwise asks. |
| DELETE | `/api/tak/groups/{gid}/members` | admin |  | _tak group member remove_ |
| GET | `/api/tak/missions` | operator |  | Every mission with its counts, subscribers and last change. |
| POST | `/api/tak/missions` | operator |  | Make a mission, with a password to subscribe if one is given. |
| GET | `/api/tak/missions/{name}` | operator |  | What one mission holds: its map items and its files. |
| DELETE | `/api/tak/missions/{name}` | admin |  | Delete a mission: its items and the list of its files (the files stay on the shelf). Subscribers are told. |
| DELETE | `/api/tak/missions/{name}/content/{what}` | operator |  | Take a map item (its uid) or a file (its SHA-256) out of a mission. |
| POST | `/api/tak/missions/{name}/files` | operator |  | Put a file from the shelf into a mission (by its SHA-256). |
| DELETE | `/api/tak/missions/{name}/subscribers/{uid}` | operator |  | End a device's subscription to a mission; the device is told. |
| GET | `/api/tak/package` | admin |  | The data package one TAK device imports to connect over TLS: its own certificate and the settings. |
| POST | `/api/tak/package-link` | admin |  | A link, with its QR code, that hands one TAK device its connection package: {name}. It works for 15 minutes. |
| POST | `/api/tak/roles` | admin |  | _tak role add_ |
| PATCH | `/api/tak/roles/{rid}` | admin |  | _tak role edit_ |
| DELETE | `/api/tak/roles/{rid}` | admin |  | _tak role remove_ |

## takadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takadmin` | admin | takadmin | The servers of this kind that MeshFu manages, and the container tool it uses. |
| PUT | `/api/takadmin` | admin | takadmin | Change the management settings: {tool} (the container tool) or {server} (add or change a server). |
| DELETE | `/api/takadmin/{sid}` | admin | takadmin | Stop managing a server (it keeps running). |
| POST | `/api/takadmin/{sid}/backup` | admin | takadmin | Take a backup of a managed server. |
| POST | `/api/takadmin/{sid}/certs` | admin | takadmin | Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}. |
| GET | `/api/takadmin/{sid}/certs/{name}/package` | admin | takadmin | Download the data package one TAK device imports to connect to a managed server. |
| POST | `/api/takadmin/{sid}/certs/{name}/{action}` | admin | takadmin | Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete). |
| POST | `/api/takadmin/{sid}/control` | admin | takadmin | Start, stop or restart a managed server or one of its containers: {action, container}. |
| GET | `/api/takadmin/{sid}/health` | admin | takadmin | Whether a managed server answers. |
| POST | `/api/takadmin/{sid}/install` | admin | takadmin | Create a managed server's containers. |
| DELETE | `/api/takadmin/{sid}/install` | admin | takadmin | Remove a managed server's containers. |
| GET | `/api/takadmin/{sid}/joining` | admin | takadmin | The details people need to join a managed server. |
| GET | `/api/takadmin/{sid}/logs` | admin | takadmin | The last lines of a container's log (?container=, ?lines=). |
| GET | `/api/takadmin/{sid}/people` | admin | takadmin | The users of a managed server. |
| POST | `/api/takadmin/{sid}/sign-in` | admin | takadmin | Sign in to a managed OpenTAKServer's administration: {user, password, api}. |
| GET | `/api/takadmin/{sid}/status` | admin | takadmin | A managed server's state: its containers and whether they run. |
| GET | `/api/takadmin/{sid}/streams` | admin | takadmin | The streams a managed video server carries. |
| POST | `/api/takadmin/{sid}/streams/announce` | admin | takadmin | Announce a video stream to the TAK devices and server MeshFu is connected to: {name}. |
| POST | `/api/takadmin/{sid}/users` | admin | takadmin | Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu makes one up and returns it once; "" leaves the password as it is. |
| DELETE | `/api/takadmin/{sid}/users/{name}` | admin | takadmin | Remove a user from a managed server. |

## takserver

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takserver` | viewer | takserver | The connection to a TAK Server: settings, certificate and the CoT stream. |
| PUT | `/api/takserver` | admin | takserver | Set the TAK Server to connect to: {host, ports}. |
| DELETE | `/api/takserver` | admin | takserver | Remove MeshFu's certificate for the TAK Server and stop the stream. |
| POST | `/api/takserver/accept` | admin | takserver | Trust the TAK Server's certificate: {fingerprint}. |
| POST | `/api/takserver/enroll` | admin | takserver | Get a certificate from the TAK Server with a user name and password: {user, password}. |
| POST | `/api/takserver/files` | admin | takserver | Upload a client certificate (kind=client, .p12) or a trust store (kind=trust); its password in the X-Password header, percent-encoded (never in the address, which access logs keep). |
| PUT | `/api/takserver/groups` | admin | takserver | Choose MeshFu's groups on the TAK Server: {groups}. |
| GET | `/api/takserver/info` | viewer | takserver | What the TAK Server says about itself: version, groups and contacts. |
| GET | `/api/takserver/missions` | viewer | takserver | The missions on the TAK Server. |
| POST | `/api/takserver/missions` | operator | takserver | Create a mission on the TAK Server: {name, description}. |
| GET | `/api/takserver/missions/{name}` | viewer | takserver | One mission on the TAK Server, with its contents. |
| PUT | `/api/takserver/missions/{name}/contents` | operator | takserver | Add a data package to a mission: {hash}. |
| PUT | `/api/takserver/missions/{name}/subscription` | operator | takserver | Subscribe to a mission or stop: {on}. |
| GET | `/api/takserver/packages` | viewer | takserver | The data packages on the TAK Server. |
| POST | `/api/takserver/packages` | operator | takserver | Upload a data package: a .zip sent in the request, or (with route=ID) a saved route packed for TAK. |
| GET | `/api/takserver/packages/{digest}` | viewer | takserver | Download a data package from the TAK Server (?name= the file name). |
| POST | `/api/takserver/probe` | admin | takserver | Check that the TAK Server answers and read its certificate: {port}. |
| POST | `/api/takserver/stream` | admin | takserver | Start or stop the CoT stream to the server (it is the gateway's relay, pointed at the server with our certificate). |

## takstress

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takstress` | admin | takstress | The TAK load test: its settings and how it goes. |
| POST | `/api/takstress` | admin | takstress | Start the TAK load test: {host, port, clients, seconds}. |
| DELETE | `/api/takstress` | admin | takstress | Stop the TAK load test. |

## threads

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/threads` | viewer |  | Every conversation with its last message and unread count (?radio= one radio). |

## timezone

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/timezone` | viewer |  | The time zone at the server's position, looked up in a table kept on this machine (nothing is asked online). |

## tls

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/tls/authority` | none |  | The certificate of this server's own authority, for a device to install once so that it trusts the page. No sign-in: it is public by nature. |

## upkeep

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/upkeep` | viewer |  | Upkeep settings, what is kept and the radio kinds (counts and settings for administrators). |
| PUT | `/api/upkeep` | admin |  | Change the server's settings: what is kept and for how long, and which radio kinds are enabled. |
| GET | `/api/upkeep/about` | viewer |  | About this server: version, plugins and the parts it is built from. |
| GET | `/api/upkeep/alerts` | viewer |  | The current alerts. |
| GET | `/api/upkeep/bundle` | admin |  | Download a support bundle: the log, the snapshot and the diagnostics in one file. |
| POST | `/api/upkeep/clear` | admin |  | Clear stored data: {what, radio (optional), confirm: "DELETE"}. |
| GET | `/api/upkeep/export` | admin |  | Download the nodes, people and messages as one JSON file (?days= the last days only). |
| GET | `/api/upkeep/licenses` | viewer |  | The licenses of the parts MeshFu is built from. |
| GET | `/api/upkeep/licenses.txt` | viewer |  | Download the licenses and notices as a text file. |
| GET | `/api/upkeep/log` | admin |  | The server log (?after= the last line read, ?level=). |
| GET | `/api/upkeep/log.txt` | admin |  | Download the server log as a text file. |
| POST | `/api/upkeep/merge` | admin |  | Merge a data file exported from another MeshFu server into this one. |
| GET | `/api/upkeep/snapshot` | admin |  | Download a snapshot of the settings and state, for a support request. |
| POST | `/api/upkeep/tidy` | admin |  | Remove what is past its keeping time now ({dry_run: true}: only count it). |

## variables

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/variables` | viewer |  | The variables that can be written in braces in a message MeshFu fills in before it is sent (quick responses, the rules of Automation): [{name, group, about, also}]. group is them (the node a message is from), message, here (this server and the radio the message goes out on), now or event (what set off a rule); also lists earlier names that still work. |
| POST | `/api/variables/fill` | viewer |  | Fill the variables in a text: {text, radio_id, message_id (the message being answered), node_id, units ("metric" or "imperial"), given ({time, date, day} as the page writes them)} -> {text, missing}. A name that is not a variable is left as written; a variable with no value here becomes "?" and is named in missing. |

## video

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/video` | admin | video | The servers of this kind that MeshFu manages, and the container tool it uses. |
| PUT | `/api/video` | admin | video | Change the management settings: {tool} (the container tool) or {server} (add or change a server). |
| DELETE | `/api/video/{sid}` | admin | video | Stop managing a server (it keeps running). |
| POST | `/api/video/{sid}/backup` | admin | video | Take a backup of a managed server. |
| POST | `/api/video/{sid}/certs` | admin | video | Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}. |
| GET | `/api/video/{sid}/certs/{name}/package` | admin | video | Download the data package one TAK device imports to connect to a managed server. |
| POST | `/api/video/{sid}/certs/{name}/{action}` | admin | video | Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete). |
| POST | `/api/video/{sid}/control` | admin | video | Start, stop or restart a managed server or one of its containers: {action, container}. |
| GET | `/api/video/{sid}/health` | admin | video | Whether a managed server answers. |
| POST | `/api/video/{sid}/install` | admin | video | Create a managed server's containers. |
| DELETE | `/api/video/{sid}/install` | admin | video | Remove a managed server's containers. |
| GET | `/api/video/{sid}/joining` | admin | video | The details people need to join a managed server. |
| GET | `/api/video/{sid}/logs` | admin | video | The last lines of a container's log (?container=, ?lines=). |
| GET | `/api/video/{sid}/people` | admin | video | The users of a managed server. |
| POST | `/api/video/{sid}/sign-in` | admin | video | Sign in to a managed OpenTAKServer's administration: {user, password, api}. |
| GET | `/api/video/{sid}/status` | admin | video | A managed server's state: its containers and whether they run. |
| GET | `/api/video/{sid}/streams` | admin | video | The streams a managed video server carries. |
| POST | `/api/video/{sid}/streams/announce` | admin | video | Announce a video stream to the TAK devices and server MeshFu is connected to: {name}. |
| POST | `/api/video/{sid}/users` | admin | video | Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu makes one up and returns it once; "" leaves the password as it is. |
| DELETE | `/api/video/{sid}/users/{name}` | admin | video | Remove a user from a managed server. |

## view

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/view` | viewer |  | This account's view: full, simple or kids; whether it may go back to the full view; whether a PIN is set. An adult or kid account always has its level's view (api/simple_access.py). |
| POST | `/api/view` | viewer |  | Move this account to another view: {mode: full\|simple\|kids, pin (to leave the kids' screen), new_pin (to enter it the first time)}. |

## views

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/views` | admin |  | Every account's view, for administrators. |
| PUT | `/api/views/{name}` | admin |  | An account's view, chosen by an administrator: {start: full\|simple\|kids, leave (may switch to the full view itself), pin (4 to 8 digits, to leave the kids' screen), clear_pin}. |

## voice

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/voice` | admin | voice | The servers of this kind that MeshFu manages, and the container tool it uses. |
| PUT | `/api/voice` | admin | voice | Change the management settings: {tool} (the container tool) or {server} (add or change a server). |
| DELETE | `/api/voice/{sid}` | admin | voice | Stop managing a server (it keeps running). |
| POST | `/api/voice/{sid}/backup` | admin | voice | Take a backup of a managed server. |
| POST | `/api/voice/{sid}/certs` | admin | voice | Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}. |
| GET | `/api/voice/{sid}/certs/{name}/package` | admin | voice | Download the data package one TAK device imports to connect to a managed server. |
| POST | `/api/voice/{sid}/certs/{name}/{action}` | admin | voice | Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete). |
| POST | `/api/voice/{sid}/control` | admin | voice | Start, stop or restart a managed server or one of its containers: {action, container}. |
| GET | `/api/voice/{sid}/health` | admin | voice | Whether a managed server answers. |
| POST | `/api/voice/{sid}/install` | admin | voice | Create a managed server's containers. |
| DELETE | `/api/voice/{sid}/install` | admin | voice | Remove a managed server's containers. |
| GET | `/api/voice/{sid}/joining` | admin | voice | The details people need to join a managed server. |
| GET | `/api/voice/{sid}/logs` | admin | voice | The last lines of a container's log (?container=, ?lines=). |
| GET | `/api/voice/{sid}/people` | admin | voice | The users of a managed server. |
| POST | `/api/voice/{sid}/sign-in` | admin | voice | Sign in to a managed OpenTAKServer's administration: {user, password, api}. |
| GET | `/api/voice/{sid}/status` | admin | voice | A managed server's state: its containers and whether they run. |
| GET | `/api/voice/{sid}/streams` | admin | voice | The streams a managed video server carries. |
| POST | `/api/voice/{sid}/streams/announce` | admin | voice | Announce a video stream to the TAK devices and server MeshFu is connected to: {name}. |
| POST | `/api/voice/{sid}/users` | admin | voice | Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu makes one up and returns it once; "" leaves the password as it is. |
| DELETE | `/api/voice/{sid}/users/{name}` | admin | voice | Remove a user from a managed server. |

## voice-bridges

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/voice-bridges` | viewer |  | The voice bridges: each end (a Meshtastic channel's push-to-talk, a Reticulum voice room, an analog radio, or a text-only channel whose messages an analog radio speaks), what each carries, what stands in the way, and who is talking now. |
| POST | `/api/voice-bridges` | admin |  | Join two ends: {a: {radio, channel, send}, b: {...}, name, max_s, per_minute_s, speak}. A new bridge starts disabled. |
| PATCH | `/api/voice-bridges/{bridge_id}` | admin |  | Enable or disable it, rename it, change the limits, which ways it carries, and whether messages are spoken. |
| DELETE | `/api/voice-bridges/{bridge_id}` | admin |  | Remove a voice bridge. |

## waypoints

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/waypoints` | viewer |  | The waypoints sent and received. |

## ws

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| WS | `/api/radios/{radio_id}/voice/audio` | operator |  | A call's sound between this page and the Reticulum radio's Voice plugin: 16-bit mono PCM at 48 kHz both ways. For operators; Loom's token stays on this server. |
| WS | `/loom/{radio_id}/api/events` | admin |  | Live events of a Reticulum radio's node (MeshFu Loom), for its node page at /loom/<radio id>/. |
| WS | `/ws` | viewer |  | Live events; the same sign-in as every route (see API.md). |
