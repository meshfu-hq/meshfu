# MeshFu API reference

Generated from the code by `tools/api_reference.py`; do not edit by hand. How to use the API (signing in,
tokens, roles, live events, examples) is in [API.md](API.md).

**Role** is the least an account needs: `viewer` < `operator` < `admin`; `none` means no sign-in. **Plugin**: the
route answers 404 while that plugin is switched off. A description in italics is the handler's name: that route
has no written description yet. 425 routes.

## accounts

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/accounts` | admin |  | Every account and its role. |
| POST | `/api/accounts` | admin |  | Make an account: {name, role, password}. |
| PATCH | `/api/accounts/{account_id}` | admin |  | Change an account's role or password, or switch it off. |

## answers

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/answers` | viewer |  | _answers list_ |
| DELETE | `/api/answers` | operator |  | _answers clear_ |

## audit

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/audit` | admin |  | _audit_ |
| POST | `/api/audit/glass-reviewed` | admin |  | _glass reviewed_ |

## backup

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backup` | admin |  | Everything that makes this install, in one file. It holds keys and password hashes. |

## backup-schedule

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backup-schedule` | admin |  | The schedule, where backups go, how the last one went and the backups other servers left here. |
| PUT | `/api/backup-schedule` | admin |  | _backup schedule save_ |
| POST | `/api/backup-schedule/fingerprint` | admin |  | The fingerprint of the certificate another server shows, to compare with what that server says it is. |
| POST | `/api/backup-schedule/receive-key` | admin |  | A new key for other servers to leave backups here (the old one stops working). Shown once. |
| POST | `/api/backup-schedule/run` | admin |  | Make a backup now, test it and put it where the schedule says. |

## backups

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backups` | admin |  | _backups_ |
| POST | `/api/backups/receive` | none |  | Another MeshFu server leaves a backup here, with this server's receiving key (nothing else is allowed with it). |
| GET | `/api/backups/{fname}` | admin |  | _backup get_ |
| DELETE | `/api/backups/{fname}` | admin |  | _backup delete_ |

## bluetooth

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bluetooth` | admin |  | Scan for mesh radios in Bluetooth range of the server. Takes as long as `seconds`. |
| DELETE | `/api/bluetooth/devices/{address}` | admin |  | _bluetooth forget_ |
| POST | `/api/bluetooth/pair` | admin |  | _bluetooth pair_ |
| DELETE | `/api/bluetooth/pair` | admin |  | _bluetooth pair stop_ |
| POST | `/api/bluetooth/pair/answer` | admin |  | _bluetooth answer_ |
| POST | `/api/bluetooth/power` | admin |  | _bluetooth power_ |
| GET | `/api/bluetooth/status` | viewer |  | _bluetooth status_ |

## bridges

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bridges` | viewer |  | _bridges list_ |
| POST | `/api/bridges` | admin |  | _bridge add_ |
| PATCH | `/api/bridges/{bridge_id}` | admin |  | _bridge edit_ |
| DELETE | `/api/bridges/{bridge_id}` | admin |  | _bridge remove_ |

## bugs

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/bugs` | viewer |  | _bug list_ |
| POST | `/api/bugs` | viewer |  | _bug report_ |
| DELETE | `/api/bugs/{rid}` | admin |  | _bug remove_ |
| GET | `/api/bugs/{rid}.md` | viewer |  | _bug issue file_ |
| GET | `/api/bugs/{rid}.zip` | viewer |  | _bug get_ |
| GET | `/api/bugs/{rid}/issue` | viewer |  | _bug issue_ |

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
| POST | `/api/datapacks/get` | admin |  | Download a data pack and install it, in the background: {"id"}. Its progress is in GET /api/datapacks. |

## devices-check

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/devices-check` | admin |  | What MeshFu can reach of the computer it runs on: serial ports, Bluetooth, the cellular modem, GPS, printers, Docker and SDR receivers, each with what to do where it is out of reach (services/devices.py). Opens no port. |

## diagnostics

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/diagnostics` | viewer |  | _diagnostics system_ |

## drawings

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/drawings` | viewer |  | _drawings list_ |
| POST | `/api/drawings` | operator |  | _drawings add_ |
| PATCH | `/api/drawings/{drawing_id}` | operator |  | _drawings edit_ |
| DELETE | `/api/drawings/{drawing_id}` | operator |  | _drawings remove_ |

## export

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/export` | viewer |  | _export_ |

## ftsadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/ftsadmin` | admin | ftsadmin | _manage view_ |
| PUT | `/api/ftsadmin` | admin | ftsadmin | _manage put_ |
| DELETE | `/api/ftsadmin/{sid}` | admin | ftsadmin | _manage remove_ |
| POST | `/api/ftsadmin/{sid}/backup` | admin | ftsadmin | _manage backup_ |
| POST | `/api/ftsadmin/{sid}/certs` | admin | ftsadmin | _manage cert_ |
| GET | `/api/ftsadmin/{sid}/certs/{name}/package` | admin | ftsadmin | _manage package_ |
| POST | `/api/ftsadmin/{sid}/certs/{name}/{action}` | admin | ftsadmin | _manage cert action_ |
| POST | `/api/ftsadmin/{sid}/control` | admin | ftsadmin | _manage control_ |
| GET | `/api/ftsadmin/{sid}/health` | admin | ftsadmin | _manage health_ |
| POST | `/api/ftsadmin/{sid}/install` | admin | ftsadmin | _manage install_ |
| DELETE | `/api/ftsadmin/{sid}/install` | admin | ftsadmin | _manage uninstall_ |
| GET | `/api/ftsadmin/{sid}/joining` | admin | ftsadmin | _manage joining_ |
| GET | `/api/ftsadmin/{sid}/logs` | admin | ftsadmin | _manage logs_ |
| GET | `/api/ftsadmin/{sid}/people` | admin | ftsadmin | _manage people_ |
| POST | `/api/ftsadmin/{sid}/sign-in` | admin | ftsadmin | _manage sign in_ |
| GET | `/api/ftsadmin/{sid}/status` | admin | ftsadmin | _manage status_ |
| GET | `/api/ftsadmin/{sid}/streams` | admin | ftsadmin | _manage streams_ |
| POST | `/api/ftsadmin/{sid}/streams/announce` | admin | ftsadmin | _manage announce_ |
| POST | `/api/ftsadmin/{sid}/users` | admin | ftsadmin | _manage user_ |
| DELETE | `/api/ftsadmin/{sid}/users/{name}` | admin | ftsadmin | _manage user delete_ |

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
| PUT | `/api/history/level` | admin |  | Set a level: {scope: person\|peer\|channel\|default, radio, person\|peer\|channel\|key, level: none\|dates\|full\|null}. A lower level removes at once what it no longer keeps; null takes a person's, node's or channel's own level back. |
| GET | `/api/history/of` | viewer |  | One conversation: its level, where the level comes from (the person, its own, the default), and the days in touch. |
| POST | `/api/history/preview` | admin |  | What a change of level would remove now, for the warning: {messages, dated, days, lowered}. Changes nothing. |
| PUT | `/api/history/settings` | admin |  | {keep_hours}: how long every message is kept in full after it arrives (1 to 168 hours). |

## home

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/home/picture` | admin |  | _home picture_ |

## hooks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/hooks` | admin |  | The web hooks: URLs this server calls on events. |
| POST | `/api/hooks` | admin |  | Add a web hook: {url, kinds, secret}; with a secret each call carries an HMAC signature. |
| PATCH | `/api/hooks/{hook_id}` | admin |  | _hook edit_ |
| DELETE | `/api/hooks/{hook_id}` | admin |  | _hook remove_ |
| POST | `/api/hooks/{hook_id}/test` | admin |  | Call a web hook once with a test event. |

## incidents

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/incidents` | viewer |  | _incidents list_ |
| POST | `/api/incidents/{incident_id}/{action}` | operator |  | _incident act_ |

## incidents.csv

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/incidents.csv` | viewer |  | _incidents csv_ |

## installer

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/installer` | admin |  | _installer view_ |
| POST | `/api/installer/choose` | admin |  | For the kinds not installed from here: switch on the screen where the rest is done. |
| POST | `/api/installer/freetakserver` | admin |  | _installer fts_ |
| DELETE | `/api/installer/freetakserver` | admin |  | _installer fts remove_ |
| POST | `/api/installer/freetakserver/reinstate` | admin |  | _installer fts back_ |
| POST | `/api/installer/noted` | admin |  | _installer noted_ |
| POST | `/api/installer/offered` | admin |  | _installer offered_ |
| POST | `/api/installer/official` | admin |  | _installer official_ |
| DELETE | `/api/installer/official` | admin |  | _installer official remove_ |
| PUT | `/api/installer/official/file` | admin |  | The release file the person downloaded from tak.gov in their own browser, handed over as the body of the request. |
| POST | `/api/installer/opentakserver` | admin |  | _installer ots_ |
| DELETE | `/api/installer/opentakserver` | admin |  | _installer ots remove_ |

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
| POST | `/api/kinds/{kind}` | admin |  | Switch a kind of radio on. A kind with conditions of use needs {"accept": true}. |
| DELETE | `/api/kinds/{kind}` | admin |  | _kinds off_ |

## lang

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/lang` | none |  | The languages on offer. No sign-in: the sign-in page is in a language too. |
| GET | `/api/lang/{code}` | none |  | _lang words_ |

## layers

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/layers` | viewer |  | _layers list_ |
| POST | `/api/layers` | admin |  | _layers add_ |
| POST | `/api/layers/file` | admin |  | _layers add file_ |
| GET | `/api/layers/jobs/{job_id}` | viewer |  | _layers job_ |
| DELETE | `/api/layers/jobs/{job_id}` | admin |  | _layers job stop_ |
| PATCH | `/api/layers/{layer_id}` | admin |  | _layers edit_ |
| DELETE | `/api/layers/{layer_id}` | admin |  | _layers remove_ |
| POST | `/api/layers/{layer_id}/ahead` | admin |  | _layers ahead_ |
| DELETE | `/api/layers/{layer_id}/cache` | admin |  | _layers clear_ |
| GET | `/api/layers/{layer_id}/glyphs/{stack}/{span}.pbf` | viewer |  | _layers style glyphs_ |
| GET | `/api/layers/{layer_id}/shapes` | viewer |  | A layer's shapes as GeoJSON. For a live layer a plugin offers, give the view: w, s, e, n. |
| GET | `/api/layers/{layer_id}/sprite{suffix}` | viewer |  | _layers style sprite_ |
| GET | `/api/layers/{layer_id}/style` | viewer |  | _layers style_ |
| GET | `/api/layers/{layer_id}/vt/{n}/{z}/{x}/{y}` | viewer |  | _layers style tile_ |
| GET | `/api/layers/{layer_id}/{z}/{x}/{y}` | viewer |  | _layers tile_ |

## library

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/library` | admin |  | _library list_ |
| POST | `/api/library` | admin |  | _library add_ |
| DELETE | `/api/library/{lib_id}` | admin |  | _library remove_ |
| GET | `/api/library/{lib_id}/share` | admin |  | _library share_ |

## location

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/location` | viewer |  | This server's position and where it comes from (GPS, a radio, or set by hand). |
| PUT | `/api/location` | admin |  | Set a fixed place ({lat, lon, alt, name}, or {fixed: null} to clear it), the order of the sources, or a source's settings. |
| POST | `/api/location/offer` | operator |  | NEW: a signed-in device offers its own position (used while fresh, if the browser source is on). |

## lock

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/lock` | viewer |  | Whether the lock is on and locked, the idle time, how many messages wait sealed, and the methods used. |
| PUT | `/api/lock` | admin |  | {"idle_min"}: minutes without anyone using MeshFu's page before it locks again; 0 locks only by hand. |
| POST | `/api/lock/lock` | admin |  | _lock now_ |
| POST | `/api/lock/off` | admin |  | {"passphrase"} or {"recovery_key"}: switch the lock off; everything is written back as plain text. |
| POST | `/api/lock/passphrase` | admin |  | {"new", and "passphrase" (the current one) or "recovery_key"}. |
| POST | `/api/lock/recovery` | admin |  | {"passphrase"}: a new recovery key; the old one stops working. Shown once. |
| POST | `/api/lock/recovery-file` | admin |  | A page to print or keep with the recovery key just shown ({"recovery_key"}); nothing is stored. |
| POST | `/api/lock/setup` | admin |  | Switch the lock on: {"passphrase", "idle_min", "understood": true}. Everything kept is locked at once. Returns the recovery key, shown once: with neither it nor the passphrase, what is locked is gone. |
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
| GET | `/api/macros` | viewer |  | Ready-made lines for the chat box, shared by everyone. A server that never saved its own has the default set. |
| PUT | `/api/macros` | operator |  | _macros put_ |
| GET | `/api/macros/mine` | viewer |  | This account's own quick responses. |
| PUT | `/api/macros/mine` | viewer |  | _macros mine put_ |

## me

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/me` | viewer |  | The signed-in account: name, role, how the session ends, and its view (full, simple or the kids' screen). |

## mecp

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/mecp` | viewer |  | _mecp words_ |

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
| GET | `/api/network-check` | admin |  | This server's addresses and way out, and whether each radio with a network address and each service answers, from which address, and why not. |

## nodes

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/nodes` | viewer |  | The nodes of every radio together. |

## offline-maps

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/offline-maps` | viewer |  | The regions kept offline, with how far each download has got. |
| POST | `/api/offline-maps` | admin |  | Keep an area's map offline: downloaded once, in the background, and kept. |
| POST | `/api/offline-maps/estimate` | admin |  | What keeping an area offline would take: tiles and bytes, for each level of detail. |
| DELETE | `/api/offline-maps/{rid}` | admin |  | Forget a region; with tiles=true its tiles go too, except those another region needs. |
| POST | `/api/offline-maps/{rid}/resume` | admin |  | _offline resume_ |
| POST | `/api/offline-maps/{rid}/stop` | admin |  | _offline stop_ |

## otsadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/otsadmin` | admin | otsadmin | _manage view_ |
| PUT | `/api/otsadmin` | admin | otsadmin | _manage put_ |
| DELETE | `/api/otsadmin/{sid}` | admin | otsadmin | _manage remove_ |
| POST | `/api/otsadmin/{sid}/backup` | admin | otsadmin | _manage backup_ |
| POST | `/api/otsadmin/{sid}/certs` | admin | otsadmin | _manage cert_ |
| GET | `/api/otsadmin/{sid}/certs/{name}/package` | admin | otsadmin | _manage package_ |
| POST | `/api/otsadmin/{sid}/certs/{name}/{action}` | admin | otsadmin | _manage cert action_ |
| POST | `/api/otsadmin/{sid}/control` | admin | otsadmin | _manage control_ |
| GET | `/api/otsadmin/{sid}/health` | admin | otsadmin | _manage health_ |
| POST | `/api/otsadmin/{sid}/install` | admin | otsadmin | _manage install_ |
| DELETE | `/api/otsadmin/{sid}/install` | admin | otsadmin | _manage uninstall_ |
| GET | `/api/otsadmin/{sid}/joining` | admin | otsadmin | _manage joining_ |
| GET | `/api/otsadmin/{sid}/logs` | admin | otsadmin | _manage logs_ |
| GET | `/api/otsadmin/{sid}/people` | admin | otsadmin | _manage people_ |
| POST | `/api/otsadmin/{sid}/sign-in` | admin | otsadmin | _manage sign in_ |
| GET | `/api/otsadmin/{sid}/status` | admin | otsadmin | _manage status_ |
| GET | `/api/otsadmin/{sid}/streams` | admin | otsadmin | _manage streams_ |
| POST | `/api/otsadmin/{sid}/streams/announce` | admin | otsadmin | _manage announce_ |
| POST | `/api/otsadmin/{sid}/users` | admin | otsadmin | _manage user_ |
| DELETE | `/api/otsadmin/{sid}/users/{name}` | admin | otsadmin | _manage user delete_ |

## people

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/people` | viewer |  | _people_ |
| POST | `/api/people` | operator |  | _person add_ |
| POST | `/api/people/card/read` | viewer |  | A card received ({text}: the message), read: {card, vcard} to look at and, if wanted, to add through the contacts import with its preview. Nothing is added here. |
| GET | `/api/people/export` | operator |  | All contacts, or those in ids (1,2,3), as vCards (.vcf) or CSV in MeshFu's columns. |
| POST | `/api/people/import` | operator |  | {format: "vcf" \| "csv", text, apply, skip: [row, ...]}. Without apply: what would happen, row by row (new, update with what it adds, skip with the reason). With apply: done, except the rows in skip; only adds. |
| GET | `/api/people/template` | viewer |  | The CSV columns MeshFu reads, with one example row: a starting point for a list made in a spreadsheet. |
| PATCH | `/api/people/{person_id}` | operator |  | _person edit_ |
| DELETE | `/api/people/{person_id}` | operator |  | _person remove_ |
| POST | `/api/people/{person_id}/card` | viewer |  | A contact's card with only the chosen fields ({fields: [nodes, phones, emails, calls, lxmf, notes, position]}; the name always): the card, its mesh line and length, its vCard, plain lines and a QR code. |
| PUT | `/api/people/{person_id}/gateway` | admin |  | What the gateway may do for one contact: {sms, email, send, limit}. |
| POST | `/api/people/{person_id}/send` | operator |  | Send to a person by the best way, or by the one given ({"radio", "node_id"}); says which way it used. |
| POST | `/api/people/{person_id}/share` | operator |  | Send a contact's card ({fields}) to one of another contact's ways ({to: person id, radio, node_id}): the mesh line to a node, plain lines by SMS or email. Says what was sent and how. |
| GET | `/api/people/{person_id}/ways` | viewer |  | How a person can be reached, best first (see "reach a person"), and the ways this server cannot use itself (email, a phone number with no SMS modem here) to show. |

## pictures

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/pictures/{name}` | viewer |  | _picture get_ |

## places

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/places` | viewer |  | _places status_ |
| POST | `/api/places/fetch` | admin |  | Fetch a list of place names to keep on this server, in the background: {"which": "us"} (the United States, from the US Census Bureau) or {"which": "world"} (cities worldwide, from GeoNames). Its progress is in GET /api/places ("job"). The same as `meshfu places fetch` on the server. Not while dark. |
| GET | `/api/places/near` | viewer |  | _places near_ |
| GET | `/api/places/search` | viewer |  | _places search_ |

## plugins

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/plugins` | viewer |  | Everyone gets the plugins that are switched on; an administrator gets every one. |
| POST | `/api/plugins` | admin |  | _plugin add_ |
| GET | `/api/plugins/v2` | viewer |  | Plugins written for interface version 2: everyone gets those switched on; an administrator gets every one, with what each was granted, its countdown if superseded, and why one cannot run here. |
| GET | `/api/plugins/v2-components` | admin |  | Parts that plugins need but MeshFu may not ship, with their license, site, version and whether they are here. |
| POST | `/api/plugins/v2-components/{pid}/{cid}/file` | admin |  | Install a part from a file fetched elsewhere: {"data": base64, "accept_license": true}; it must be the tested version. |
| POST | `/api/plugins/v2-components/{pid}/{cid}/get` | admin |  | Download a part from its own project and install it: {"accept_license": true} (its license was shown). |
| POST | `/api/plugins/v2-get` | admin |  | Install an official plugin something needs, from this machine's plugin store or the project's release, and switch it on (with what it requires; its optional abilities stay off). {"id"}. No restart is needed. |
| PUT | `/api/plugins/v2-glass` | admin |  | Break glass: superseded plugins keep running with no end date, for a widespread emergency. |
| POST | `/api/plugins/v2-restart` | admin |  | Restart MeshFu so plugins switched on or installed start (radios keep their own processes). |
| GET | `/api/plugins/v2-routes/{pid}` | viewer |  | The API routes a plugin owns: its screen may call these and nothing else. |
| POST | `/api/plugins/v2/file` | admin |  | Install a plugin from a .mfp file: {"name", "data": base64}. Only administrators add plugins. |
| PUT | `/api/plugins/v2/mode` | admin |  | Where plugins run: standard (official plugins inside MeshFu) or high (every plugin in its own process). Takes effect after a restart. |
| PUT | `/api/plugins/v2/{pid}` | admin |  | Switch a plugin on (with the optional permissions allowed) or off. |
| GET | `/api/plugins/v2/{pid}/data/{what}` | viewer |  | Data for a plugin's page part, exactly as its grants allow (positions blurred to its grant). |
| POST | `/api/plugins/v2/{pid}/extend` | admin |  | _v2 extend_ |
| PUT | `/api/plugins/v2/{pid}/mine` | operator |  | An operator switches an optional permission the administrator allowed, for themselves only. |
| PUT | `/api/plugins/v2/{pid}/options` | admin |  | Change a plugin's options (only those its manifest declares, each brought to its type). |
| PUT | `/api/plugins/v2/{pid}/permissions` | admin |  | An administrator changes which optional permissions a plugin that is on may use: {optional: [scope, ...]}, the whole list of those allowed. In force at once; the plugin's page is told. |
| POST | `/api/plugins/v2/{pid}/reminded` | admin |  | _v2 reminded_ |
| POST | `/api/plugins/v2/{pid}/send` | operator |  | Send a message for a plugin's page part, within its grants and rates. |
| PUT | `/api/plugins/{pid}` | admin |  | _plugin switch_ |
| DELETE | `/api/plugins/{pid}` | admin |  | _plugin remove_ |
| GET | `/api/plugins/{pid}/code` | viewer |  | _plugin code_ |
| PUT | `/api/plugins/{pid}/options` | admin |  | _plugin options_ |
| GET | `/api/plugins/{pid}/store` | viewer |  | _plugin kept_ |
| PUT | `/api/plugins/{pid}/store/{key}` | viewer |  | _plugin keep_ |

## ports

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/ports` | admin |  | Serial devices on the server, by their stable names where there are any. |

## prefs

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/prefs` | viewer |  | _prefs_ |
| PUT | `/api/prefs` | admin |  | _prefs set_ |

## provision

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/provision` | admin | provision | _provision view_ |
| POST | `/api/provision/kits` | admin | provision | _provision kit_ |
| DELETE | `/api/provision/kits/{kit_id}` | admin | provision | _provision kit remove_ |
| POST | `/api/provision/sheet` | admin | provision | _provision sheet_ |
| POST | `/api/provision/write` | admin | provision | _provision write_ |

## radios

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/radios` | viewer |  | Every radio: its kind, connection, state, how it is linked, when it last heard anything, and what it can do. |
| POST | `/api/radios` | admin |  | Add a radio: {protocol, conn, label, options}. |
| PATCH | `/api/radios/{radio_id}` | admin |  | Change how a radio shows: its name (label), its color, and the second words beside the name on the top bar (bar: "kind" for the kind of network, "channel" for its first channel's name, "none", or words of your own). |
| DELETE | `/api/radios/{radio_id}` | admin |  | Remove a radio and everything stored for it (nodes, messages, positions). The radio itself is not changed. |
| POST | `/api/radios/{radio_id}/action` | admin |  | _action_ |
| POST | `/api/radios/{radio_id}/backups` | admin |  | _backup make_ |
| POST | `/api/radios/{radio_id}/call` | operator |  | One of the driver's further abilities, as listed in the radio's `about.extras` (a repeater's sign-in, state and command line, a store-and-forward catch-up...). |
| GET | `/api/radios/{radio_id}/card` | viewer |  | _card_ |
| GET | `/api/radios/{radio_id}/channels` | admin |  | Every slot, WITH keys. |
| PUT | `/api/radios/{radio_id}/channels/{slot}` | admin |  | Write a channel into a radio: name, key, role. |
| DELETE | `/api/radios/{radio_id}/channels/{slot}` | admin |  | Remove a channel from a radio. |
| GET | `/api/radios/{radio_id}/channels/{slot}/members` | viewer |  | _channel members_ |
| GET | `/api/radios/{radio_id}/channels/{slot}/positions` | viewer |  | _channel positions_ |
| PUT | `/api/radios/{radio_id}/channels/{slot}/precision` | admin |  | How exactly this radio shares its position on one channel (0 = not at all, 32 = exact). The channel's name and key stay as they are. |
| POST | `/api/radios/{radio_id}/connect` | operator |  | Connect a radio that was disconnected. |
| GET | `/api/radios/{radio_id}/contact-code` | viewer |  | This radio's own contact code: {link, qr (an SVG picture), node_id, name}. Someone who reads it has this radio's key without any radio traffic. |
| POST | `/api/radios/{radio_id}/contacts` | operator |  | _contact add_ |
| POST | `/api/radios/{radio_id}/disconnect` | operator |  | Disconnect a radio for everyone until it is connected again. |
| GET | `/api/radios/{radio_id}/files` | viewer |  | _files list_ |
| POST | `/api/radios/{radio_id}/files` | operator |  | _files send_ |
| GET | `/api/radios/{radio_id}/files/{file_id}` | viewer |  | _files get_ |
| DELETE | `/api/radios/{radio_id}/files/{file_id}` | operator |  | _files forget_ |
| GET | `/api/radios/{radio_id}/findings` | viewer |  | _radio findings_ |
| GET | `/api/radios/{radio_id}/graph` | viewer |  | _radio graph_ |
| GET | `/api/radios/{radio_id}/keys` | viewer |  | How this radio gets other nodes' keys: {"mode": "off" \| "contacts" \| "direct" (fetched ahead of time), "mqtt": keys that came over MQTT are used too, "mqtt_sources": how many MQTT connections here hear keys for it, "applies": the radio uses keys for direct messages, "code": it has a contact code of its own, "keep": contacts' nodes are marked as favorites in the radio so it does not drop them when its list is full, "keep_applies": the radio can be told so, "keep_note": why it cannot be done on this radio, if so}. |
| PUT | `/api/radios/{radio_id}/keys` | admin |  | {"mode"}: fetch keys ahead of time for "off" (only when a conversation is opened), "contacts" (the nodes of people in Contacts) or "direct" (every node heard directly); one node at most every 5 minutes, each once a day. {"mqtt": true}: also use keys that came over MQTT (less sure: anyone who can send to the broker can send a false key; a key heard over the air takes its place). {"keep": true}: mark the nodes of people in Contacts as favorites in the radio, which it then does not drop when its list is full (within a minute, a few at a time; switching it off sets no more marks and takes none away). Any of them. |
| POST | `/api/radios/{radio_id}/keys/ready` | operator |  | A conversation with one node ({"peer"}) was opened: MeshFu sees that the radio has that node's key before the first message is written, putting in a key it already holds or asking the node for it (once in 12 hours: a node on current firmware answers one asker once in that time, and asking again starts it over). {needed, ready, asked, asked_at, ask_again_at, from, changed, changed_at}; needed is false on radios that use no keys for direct messages; from says where a key not heard over the air came from ("code" or "mqtt"); changed says the node has been heard announcing another key than the one the radio uses for it. |
| POST | `/api/radios/{radio_id}/mecp` | operator |  | _mecp send_ |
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
| POST | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | _node picture_ |
| DELETE | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | _node picture remove_ |
| GET | `/api/radios/{radio_id}/nodes/{node_id}/positions/by-channel` | viewer |  | A node's latest position on each channel it gave one, newest first, each with the precision it was given at (bits: 32 exact, fewer is rounded to a grid cell; none when not said), so the map can say where each came from. |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/tool` | operator |  | _node tool_ |
| GET | `/api/radios/{radio_id}/packets` | viewer |  | NEW: the packet log, newest first. |
| POST | `/api/radios/{radio_id}/position` | admin |  | NEW: mode "once" writes the server's position to the radio now; "follow" keeps it set; "off" stops following. |
| POST | `/api/radios/{radio_id}/restore` | admin |  | _restore_ |
| GET | `/api/radios/{radio_id}/rf` | viewer |  | _radio rf_ |
| POST | `/api/radios/{radio_id}/seen` | viewer |  | _seen_ |
| GET | `/api/radios/{radio_id}/settings` | admin |  | A radio's settings: its own (while connected), then its address and connection options. |
| PUT | `/api/radios/{radio_id}/settings` | admin |  | Change a radio's settings (administrators). Its own go to the radio; its address and connection options are kept by MeshFu, and changing them restarts the radio. |
| GET | `/api/radios/{radio_id}/station-id` | viewer |  | Station identification for a radio used under an amateur license: on, call sign, how (each message or a short identification of its own), and the time of the last identification. |
| PUT | `/api/radios/{radio_id}/station-id` | admin |  | Switch station identification on or off for a radio: {on, call, how: "each" \| "timer"}. |
| GET | `/api/radios/{radio_id}/station-log` | operator |  | What MeshFu sent on a radio with identification on, newest first (kept 400 days). |
| GET | `/api/radios/{radio_id}/station-log.csv` | operator |  | The same log as CSV, times in UTC. |
| GET | `/api/radios/{radio_id}/stats` | viewer |  | A radio's traffic statistics. |
| GET | `/api/radios/{radio_id}/tracks` | viewer |  | Positions over time, oldest first (?id= one node, ?hours= up to 720). |
| GET | `/api/radios/{radio_id}/voice-note` | viewer |  | A voice note received on a Reticulum radio, as sound for the page: WAV (Codec2, turned into sound on this server) or Ogg (Opus, as received). Named by its file id, or by the message it came with (packet) and its place among that message's files (i). X-Voice-Note-Guessed: 1 when the note's Codec2 mode was not kept with it. |
| GET | `/api/radios/{radio_id}/voicemail/{mid}` | operator |  | A voicemail message's sound (WAV), from the Reticulum radio's Voice plugin. |
| POST | `/api/radios/{radio_id}/waypoints` | operator |  | Send a waypoint to the mesh. |
| DELETE | `/api/radios/{radio_id}/waypoints/{wp_id}` | operator |  | _waypoint delete_ |

## scheduled

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/scheduled` | viewer |  | _scheduled list_ |
| POST | `/api/scheduled` | operator |  | _scheduled add_ |
| PATCH | `/api/scheduled/{sid}` | operator |  | _scheduled edit_ |
| DELETE | `/api/scheduled/{sid}` | operator |  | _scheduled remove_ |

## search

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/search` | viewer |  | Kept messages, newest first: every word of q in the text, narrowed by radio, channel or peer, person, network (the kind of radio), since and until (seconds), route (direct, relayed, mqtt, bridged), relay (a node id) and direction. |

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

## simple

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/simple/access` | admin |  | Every adult account with the people and channels an administrator added for it. |
| PUT | `/api/simple/access/{name}` | admin |  | {people: [contact ids], channels: [[radio id, channel index], ...]}: what this adult account may also see and talk in, besides its Safety circles. |
| GET | `/api/simple/messages` | none |  | One of this account's conversations: ?radio=&channel= or ?radio=&peer=. |
| POST | `/api/simple/messages` | none |  | Send in one of this account's conversations: {radio, text, channel} or {radio, text, peer}. |
| POST | `/api/simple/seen` | none |  | _simple seen_ |
| GET | `/api/simple/state` | none |  | What the simple view (adult) or the kids' screen (kid) shows: base maps for both; for an adult also its conversations, the radios and channels they are on (names only), the people it may see with their radios' positions, and home. |
| POST | `/api/simple/status` | none |  | The kids' screen: {state: ok \| pickup, lat, lon, where: true when it is "send where I am"}. Goes to the account's Safety circle, as Safety's own buttons do. |

## sticks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/sticks` | viewer |  | _sticks view_ |
| POST | `/api/sticks/{serial}` | admin |  | _stick assign_ |

## tak

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/tak` | viewer |  | _tak get_ |
| PUT | `/api/tak` | admin |  | _tak put_ |
| GET | `/api/tak/package` | admin |  | NEW: the data package one TAK device imports to connect over TLS: its own certificate and the settings. |

## takadmin

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takadmin` | admin | takadmin | _manage view_ |
| PUT | `/api/takadmin` | admin | takadmin | _manage put_ |
| DELETE | `/api/takadmin/{sid}` | admin | takadmin | _manage remove_ |
| POST | `/api/takadmin/{sid}/backup` | admin | takadmin | _manage backup_ |
| POST | `/api/takadmin/{sid}/certs` | admin | takadmin | _manage cert_ |
| GET | `/api/takadmin/{sid}/certs/{name}/package` | admin | takadmin | _manage package_ |
| POST | `/api/takadmin/{sid}/certs/{name}/{action}` | admin | takadmin | _manage cert action_ |
| POST | `/api/takadmin/{sid}/control` | admin | takadmin | _manage control_ |
| GET | `/api/takadmin/{sid}/health` | admin | takadmin | _manage health_ |
| POST | `/api/takadmin/{sid}/install` | admin | takadmin | _manage install_ |
| DELETE | `/api/takadmin/{sid}/install` | admin | takadmin | _manage uninstall_ |
| GET | `/api/takadmin/{sid}/joining` | admin | takadmin | _manage joining_ |
| GET | `/api/takadmin/{sid}/logs` | admin | takadmin | _manage logs_ |
| GET | `/api/takadmin/{sid}/people` | admin | takadmin | _manage people_ |
| POST | `/api/takadmin/{sid}/sign-in` | admin | takadmin | _manage sign in_ |
| GET | `/api/takadmin/{sid}/status` | admin | takadmin | _manage status_ |
| GET | `/api/takadmin/{sid}/streams` | admin | takadmin | _manage streams_ |
| POST | `/api/takadmin/{sid}/streams/announce` | admin | takadmin | _manage announce_ |
| POST | `/api/takadmin/{sid}/users` | admin | takadmin | _manage user_ |
| DELETE | `/api/takadmin/{sid}/users/{name}` | admin | takadmin | _manage user delete_ |

## takserver

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takserver` | viewer | takserver | _takserver view_ |
| PUT | `/api/takserver` | admin | takserver | _takserver set_ |
| DELETE | `/api/takserver` | admin | takserver | _takserver forget_ |
| POST | `/api/takserver/accept` | admin | takserver | _takserver accept_ |
| POST | `/api/takserver/enroll` | admin | takserver | _takserver enroll_ |
| POST | `/api/takserver/files` | admin | takserver | _takserver files_ |
| PUT | `/api/takserver/groups` | admin | takserver | _takserver groups_ |
| GET | `/api/takserver/info` | viewer | takserver | _takserver info_ |
| GET | `/api/takserver/missions` | viewer | takserver | _takserver missions_ |
| POST | `/api/takserver/missions` | operator | takserver | _takserver mission create_ |
| GET | `/api/takserver/missions/{name}` | viewer | takserver | _takserver mission_ |
| PUT | `/api/takserver/missions/{name}/contents` | operator | takserver | _takserver mission add_ |
| PUT | `/api/takserver/missions/{name}/subscription` | operator | takserver | _takserver subscribe_ |
| GET | `/api/takserver/packages` | viewer | takserver | _takserver packages_ |
| POST | `/api/takserver/packages` | operator | takserver | Upload a data package: a .zip sent in the request, or (with route=ID) a saved route packed for TAK. |
| GET | `/api/takserver/packages/{digest}` | viewer | takserver | _takserver package_ |
| POST | `/api/takserver/probe` | admin | takserver | _takserver probe_ |
| POST | `/api/takserver/stream` | admin | takserver | Start or stop the CoT stream to the server (it is the gateway's relay, pointed at the server with our certificate). |

## takstress

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/takstress` | admin | takstress | _takstress view_ |
| POST | `/api/takstress` | admin | takstress | _takstress start_ |
| DELETE | `/api/takstress` | admin | takstress | _takstress stop_ |

## threads

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/threads` | viewer |  | _threads_ |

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
| GET | `/api/upkeep` | viewer |  | _upkeep get_ |
| PUT | `/api/upkeep` | admin |  | _upkeep set_ |
| GET | `/api/upkeep/about` | viewer |  | _upkeep about_ |
| GET | `/api/upkeep/alerts` | viewer |  | _upkeep alerts_ |
| GET | `/api/upkeep/bundle` | admin |  | _upkeep bundle_ |
| POST | `/api/upkeep/clear` | admin |  | _upkeep clear_ |
| GET | `/api/upkeep/export` | admin |  | _upkeep export_ |
| GET | `/api/upkeep/licenses` | viewer |  | _upkeep licenses_ |
| GET | `/api/upkeep/licenses.txt` | viewer |  | _upkeep licenses text_ |
| GET | `/api/upkeep/log` | admin |  | _upkeep log_ |
| GET | `/api/upkeep/log.txt` | admin |  | _upkeep log text_ |
| POST | `/api/upkeep/merge` | admin |  | _upkeep merge_ |
| GET | `/api/upkeep/snapshot` | admin |  | _upkeep snapshot_ |
| POST | `/api/upkeep/tidy` | admin |  | _upkeep tidy_ |

## video

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/video` | admin | video | _manage view_ |
| PUT | `/api/video` | admin | video | _manage put_ |
| DELETE | `/api/video/{sid}` | admin | video | _manage remove_ |
| POST | `/api/video/{sid}/backup` | admin | video | _manage backup_ |
| POST | `/api/video/{sid}/certs` | admin | video | _manage cert_ |
| GET | `/api/video/{sid}/certs/{name}/package` | admin | video | _manage package_ |
| POST | `/api/video/{sid}/certs/{name}/{action}` | admin | video | _manage cert action_ |
| POST | `/api/video/{sid}/control` | admin | video | _manage control_ |
| GET | `/api/video/{sid}/health` | admin | video | _manage health_ |
| POST | `/api/video/{sid}/install` | admin | video | _manage install_ |
| DELETE | `/api/video/{sid}/install` | admin | video | _manage uninstall_ |
| GET | `/api/video/{sid}/joining` | admin | video | _manage joining_ |
| GET | `/api/video/{sid}/logs` | admin | video | _manage logs_ |
| GET | `/api/video/{sid}/people` | admin | video | _manage people_ |
| POST | `/api/video/{sid}/sign-in` | admin | video | _manage sign in_ |
| GET | `/api/video/{sid}/status` | admin | video | _manage status_ |
| GET | `/api/video/{sid}/streams` | admin | video | _manage streams_ |
| POST | `/api/video/{sid}/streams/announce` | admin | video | _manage announce_ |
| POST | `/api/video/{sid}/users` | admin | video | _manage user_ |
| DELETE | `/api/video/{sid}/users/{name}` | admin | video | _manage user delete_ |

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
| GET | `/api/voice` | admin | voice | _manage view_ |
| PUT | `/api/voice` | admin | voice | _manage put_ |
| DELETE | `/api/voice/{sid}` | admin | voice | _manage remove_ |
| POST | `/api/voice/{sid}/backup` | admin | voice | _manage backup_ |
| POST | `/api/voice/{sid}/certs` | admin | voice | _manage cert_ |
| GET | `/api/voice/{sid}/certs/{name}/package` | admin | voice | _manage package_ |
| POST | `/api/voice/{sid}/certs/{name}/{action}` | admin | voice | _manage cert action_ |
| POST | `/api/voice/{sid}/control` | admin | voice | _manage control_ |
| GET | `/api/voice/{sid}/health` | admin | voice | _manage health_ |
| POST | `/api/voice/{sid}/install` | admin | voice | _manage install_ |
| DELETE | `/api/voice/{sid}/install` | admin | voice | _manage uninstall_ |
| GET | `/api/voice/{sid}/joining` | admin | voice | _manage joining_ |
| GET | `/api/voice/{sid}/logs` | admin | voice | _manage logs_ |
| GET | `/api/voice/{sid}/people` | admin | voice | _manage people_ |
| POST | `/api/voice/{sid}/sign-in` | admin | voice | _manage sign in_ |
| GET | `/api/voice/{sid}/status` | admin | voice | _manage status_ |
| GET | `/api/voice/{sid}/streams` | admin | voice | _manage streams_ |
| POST | `/api/voice/{sid}/streams/announce` | admin | voice | _manage announce_ |
| POST | `/api/voice/{sid}/users` | admin | voice | _manage user_ |
| DELETE | `/api/voice/{sid}/users/{name}` | admin | voice | _manage user delete_ |

## voice-bridges

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/voice-bridges` | viewer |  | The voice bridges: each end (a Meshtastic channel's push-to-talk, a Reticulum voice room, an analog radio, or a text-only channel whose messages an analog radio speaks), what each carries, what stands in the way, and who is talking now. |
| POST | `/api/voice-bridges` | admin |  | Join two ends: {a: {radio, channel, send}, b: {...}, name, max_s, per_minute_s, speak}. A new bridge starts switched off. |
| PATCH | `/api/voice-bridges/{bridge_id}` | admin |  | Switch on or off, rename, change the limits, which ways it carries, and whether messages are spoken. |
| DELETE | `/api/voice-bridges/{bridge_id}` | admin |  | _voice bridge remove_ |

## waypoints

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/waypoints` | viewer |  | _waypoints_ |

## ws

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| WS | `/api/radios/{radio_id}/voice/audio` | viewer |  | Live events; the same sign-in as every route (see API.md). |
| WS | `/loom/{radio_id}/api/events` | admin |  | Live events of a Reticulum radio's node (MeshFu Loom), for its node page at /loom/<radio id>/. |
| WS | `/ws` | viewer |  | Live events; the same sign-in as every route (see API.md). |
