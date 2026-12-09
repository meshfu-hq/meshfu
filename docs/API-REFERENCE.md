# MeshFu API reference

Generated from the code by `tools/api_reference.py`; do not edit by hand. How to use the API (signing in,
tokens, roles, live events, examples) is in [API.md](API.md).

**Role** is the least an account needs: `viewer` < `operator` < `admin`; `none` means no sign-in. **Plugin**: the
route answers 404 while that plugin is switched off. A description in italics is the handler's name: that route
has no written description yet. 402 routes.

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

## automation

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/automation` | admin | automation | _automation view_ |
| PUT | `/api/automation` | admin | automation | _automation put_ |
| POST | `/api/automation/notify/{nid}/test` | admin | automation | _automation test_ |

## backup

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backup` | admin |  | Everything that makes this install, in one file. It holds keys and password hashes. |

## backups

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/backups` | admin |  | _backups_ |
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

## board

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/board` | viewer | board | _board view_ |
| PUT | `/api/board` | admin | board | _board put_ |
| DELETE | `/api/board/posts/{post_id}` | operator | board | _board remove_ |
| GET | `/api/board/{name}` | viewer | board | _board posts_ |
| POST | `/api/board/{name}` | operator | board | _board post_ |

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

## coverage

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/coverage` | viewer | coverage | _coverage status_ |
| GET | `/api/coverage/area` | viewer | coverage | One coverage picture for the stretch of map given: best signal from any node, or hops from an origin (a node as "radio\|node", or the home base). |
| GET | `/api/coverage/{radio_id}/{node_id}` | viewer | coverage | _coverage node_ |

## dark

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/dark` | viewer |  | Whether the server has gone dark (everything that transmits stopped). |
| POST | `/api/dark` | operator |  | Go dark, or come back: {on: true\|false}. |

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

## exports

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/exports` | viewer | plan | _exports_ |
| POST | `/api/exports` | operator | plan | _export start_ |
| GET | `/api/exports/jobs/{job_id}` | viewer | plan | _export job_ |
| GET | `/api/exports/{name}` | viewer | plan | _export get_ |
| DELETE | `/api/exports/{name}` | operator | plan | _export delete_ |

## feed

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/feed` | admin | feed | _feed view_ |
| PUT | `/api/feed` | admin | feed | _feed put_ |
| POST | `/api/feed/push` | admin | feed | _feed push_ |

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

## games

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/games/{kind}` | viewer |  | _games list_ |
| POST | `/api/games/{kind}` | operator |  | _games invite_ |
| POST | `/api/games/{kind}/{game_id}/{action}` | operator |  | _games act_ |

## handhelds

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/handhelds` | viewer | handhelds | _handhelds view_ |
| GET | `/api/handhelds/backups/{name}` | admin | handhelds | _handhelds backup_ |
| POST | `/api/handhelds/drivers/check` | admin | handhelds | _handhelds drivers check_ |
| POST | `/api/handhelds/drivers/undo` | admin | handhelds | _handhelds drivers undo_ |
| POST | `/api/handhelds/drivers/update` | admin | handhelds | _handhelds drivers update_ |
| GET | `/api/handhelds/job` | viewer | handhelds | _handhelds job_ |
| GET | `/api/handhelds/library` | viewer | handhelds | _handhelds library_ |
| POST | `/api/handhelds/library` | operator | handhelds | _handhelds library add_ |
| DELETE | `/api/handhelds/library/{bid}` | operator | handhelds | _handhelds library remove_ |
| POST | `/api/handhelds/lists` | viewer | handhelds | _handhelds new_ |
| GET | `/api/handhelds/lists/{lid}` | viewer | handhelds | _handhelds list_ |
| PUT | `/api/handhelds/lists/{lid}` | viewer | handhelds | _handhelds put_ |
| DELETE | `/api/handhelds/lists/{lid}` | viewer | handhelds | _handhelds delete_ |
| GET | `/api/handhelds/lists/{lid}.csv` | viewer | handhelds | _handhelds list csv_ |
| GET | `/api/handhelds/models` | operator | handhelds | _handhelds models_ |
| POST | `/api/handhelds/order` | operator | handhelds | _handhelds order_ |
| POST | `/api/handhelds/read` | admin | handhelds | _handhelds read_ |
| POST | `/api/handhelds/restore` | admin | handhelds | _handhelds restore_ |
| POST | `/api/handhelds/write` | admin | handhelds | _handhelds write_ |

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

## irc

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/irc` | admin | irc | _irc view_ |
| PUT | `/api/irc` | admin | irc | _irc put_ |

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
| GET | `/api/layers/{layer_id}/shapes` | viewer |  | _layers shapes_ |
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
| GET | `/api/macros` | viewer |  | Ready-made lines for the chat box, shared by everyone. |
| PUT | `/api/macros` | operator |  | _macros put_ |
| GET | `/api/macros/mine` | viewer |  | This account's own quick responses. |
| PUT | `/api/macros/mine` | viewer |  | _macros mine put_ |

## me

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/me` | viewer |  | The signed-in account: name, role and how the session ends. |

## mecp

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/mecp` | viewer |  | _mecp words_ |

## nodes

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/nodes` | viewer |  | The nodes of every radio together. |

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

## paper

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/paper` | viewer | plan | _paper_ |

## people

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/people` | viewer |  | _people_ |
| POST | `/api/people` | operator |  | _person add_ |
| PATCH | `/api/people/{person_id}` | operator |  | _person edit_ |
| DELETE | `/api/people/{person_id}` | operator |  | _person remove_ |
| POST | `/api/people/{person_id}/send` | operator |  | Send to a person by the best way, or by the one given ({"radio", "node_id"}); says which way it used. |
| GET | `/api/people/{person_id}/ways` | viewer |  | How a person can be reached, best first (see "reach a person"). |

## pictures

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/pictures/{name}` | viewer |  | _picture get_ |

## places

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/places` | viewer |  | _places status_ |
| GET | `/api/places/near` | viewer |  | _places near_ |
| GET | `/api/places/search` | viewer |  | _places search_ |

## planner

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/planner` | viewer |  | _planner about_ |

## plugins

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/plugins` | viewer |  | Everyone gets the plugins that are switched on; an administrator gets every one. |
| POST | `/api/plugins` | admin |  | _plugin add_ |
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

## print

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/print` | operator | plan | _print place_ |
| GET | `/api/print/files/{name}` | viewer | plan | _print file_ |
| POST | `/api/print/files/{name}/paper` | operator | plan | _to paper_ |
| GET | `/api/print/jobs/{job_id}` | viewer | plan | _print job_ |

## provision

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/provision` | admin | provision | _provision view_ |
| POST | `/api/provision/kits` | admin | provision | _provision kit_ |
| DELETE | `/api/provision/kits/{kit_id}` | admin | provision | _provision kit remove_ |
| POST | `/api/provision/sheet` | admin | provision | _provision sheet_ |
| POST | `/api/provision/write` | admin | provision | _provision write_ |

## public

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/public` | admin | public | _public view_ |
| PUT | `/api/public` | admin | public | _public put_ |

## radios

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/radios` | viewer |  | Every radio: its kind, connection, state, how it is linked, when it last heard anything, and what it can do. |
| POST | `/api/radios` | admin |  | Add a radio: {protocol, conn, label, options}. |
| PATCH | `/api/radios/{radio_id}` | admin |  | Change a radio's label, color or options. |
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
| POST | `/api/radios/{radio_id}/contacts` | operator |  | _contact add_ |
| POST | `/api/radios/{radio_id}/disconnect` | operator |  | Disconnect a radio for everyone until it is connected again. |
| GET | `/api/radios/{radio_id}/files` | viewer |  | _files list_ |
| POST | `/api/radios/{radio_id}/files` | operator |  | _files send_ |
| GET | `/api/radios/{radio_id}/files/{file_id}` | viewer |  | _files get_ |
| DELETE | `/api/radios/{radio_id}/files/{file_id}` | operator |  | _files forget_ |
| GET | `/api/radios/{radio_id}/findings` | viewer |  | _radio findings_ |
| GET | `/api/radios/{radio_id}/graph` | viewer |  | _radio graph_ |
| POST | `/api/radios/{radio_id}/mecp` | operator |  | _mecp send_ |
| GET | `/api/radios/{radio_id}/messages` | viewer |  | The messages of one conversation: ?channel=N for a channel, ?peer=ID for a direct conversation. |
| POST | `/api/radios/{radio_id}/messages` | operator |  | Send a text: {text, channel} to a channel or {text, peer} to one node; optional reply_to. |
| DELETE | `/api/radios/{radio_id}/messages` | operator |  | Delete the stored messages of one conversation (?channel= or ?peer=) on this server. |
| GET | `/api/radios/{radio_id}/nodes` | viewer |  | The nodes a radio knows, with position, signal, battery and when each was last heard. |
| POST | `/api/radios/{radio_id}/nodes/cleanup` | operator |  | Forget nodes not heard for that many days, except any the user marked (a name, a note, a color, a pin, one of mine, a person). |
| PATCH | `/api/radios/{radio_id}/nodes/{node_id}` | operator |  | Change what this server keeps about a node: nickname, notes, color, team, tags, the person it belongs to, and whether it is one of ours. |
| DELETE | `/api/radios/{radio_id}/nodes/{node_id}` | operator |  | Forget a node; with radio=1 also drop it from the radio's own list. |
| GET | `/api/radios/{radio_id}/nodes/{node_id}/history` | viewer |  | A node's readings and positions over time. |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | _node picture_ |
| DELETE | `/api/radios/{radio_id}/nodes/{node_id}/picture` | operator |  | _node picture remove_ |
| POST | `/api/radios/{radio_id}/nodes/{node_id}/tool` | operator |  | _node tool_ |
| GET | `/api/radios/{radio_id}/packets` | viewer |  | NEW: the packet log, newest first. |
| POST | `/api/radios/{radio_id}/position` | admin |  | NEW: mode "once" writes the server's position to the radio now; "follow" keeps it set; "off" stops following. |
| POST | `/api/radios/{radio_id}/restore` | admin |  | _restore_ |
| GET | `/api/radios/{radio_id}/rf` | viewer |  | _radio rf_ |
| POST | `/api/radios/{radio_id}/seen` | viewer |  | _seen_ |
| GET | `/api/radios/{radio_id}/settings` | admin |  | A radio's own settings, as far as its kind can tell them. |
| PUT | `/api/radios/{radio_id}/settings` | admin |  | Change a radio's own settings (administrators). |
| GET | `/api/radios/{radio_id}/stats` | viewer |  | A radio's traffic statistics. |
| GET | `/api/radios/{radio_id}/tracks` | viewer |  | Positions over time, oldest first (?id= one node, ?hours= up to 720). |
| GET | `/api/radios/{radio_id}/voicemail/{mid}` | operator |  | A voicemail message's sound (WAV), from the Reticulum radio's Voice plugin. |
| POST | `/api/radios/{radio_id}/waypoints` | operator |  | Send a waypoint to the mesh. |
| DELETE | `/api/radios/{radio_id}/waypoints/{wp_id}` | operator |  | _waypoint delete_ |

## resources

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/resources` | viewer | resources | _resources view_ |

## route

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/route` | viewer | plan | Plan a route through stops [[lon, lat, name?], ...]. |

## routes

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/routes` | viewer |  | _routes list_ |
| POST | `/api/routes` | operator |  | _route save_ |
| POST | `/api/routes/from-planner` | operator |  | Save what the planner page shows as a route, or as the new shape of a saved route (`id`). |
| GET | `/api/routes/{route_id}` | viewer |  | _route get_ |
| PUT | `/api/routes/{route_id}` | operator |  | _route update_ |
| DELETE | `/api/routes/{route_id}` | operator |  | _route delete_ |
| POST | `/api/routes/{route_id}/print` | operator |  | _print route_ |
| POST | `/api/routes/{route_id}/send` | operator |  | NEW: share a route's stops as waypoints on a radio's channel, a few seconds apart. |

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
| GET | `/api/search` | viewer |  | _search_ |

## setup

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| POST | `/api/setup` | none |  | Make the first administrator. Works once, while there is no account. |

## sticks

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/sticks` | viewer |  | _sticks view_ |
| POST | `/api/sticks/{serial}` | admin |  | _stick assign_ |

## stress

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/stress` | viewer | stress | _stress view_ |
| POST | `/api/stress` | operator | stress | _stress start_ |
| DELETE | `/api/stress` | operator | stress | _stress stop_ |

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

## telemetry

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/telemetry` | viewer | telemetry | The newest reading of every kind from every node heard in the last days. |
| GET | `/api/telemetry/prometheus` | viewer | telemetry | The newest readings (at most an hour old) in the Prometheus text format, for Grafana and the like. Read it with an API token. |
| GET | `/api/telemetry/series` | viewer | telemetry | One kind of reading over time, one line for each node (averaged into at most about 300 steps). |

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

## translate

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/translate` | viewer | translate | _translate status_ |
| POST | `/api/translate` | viewer | translate | _translate text_ |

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

## wardrive

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/wardrive` | viewer | wardrive | _wardrive view_ |
| POST | `/api/wardrive` | operator | wardrive | _wardrive set_ |
| DELETE | `/api/wardrive` | operator | wardrive | _wardrive remove_ |
| GET | `/api/wardrive/points` | viewer | wardrive | _wardrive points_ |

## waypoints

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/waypoints` | viewer |  | _waypoints_ |

## weather

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| GET | `/api/weather` | viewer | weather | _weather get_ |
| PUT | `/api/weather` | admin | weather | _weather put_ |
| GET | `/api/weather/hourly` | viewer | weather | _weather hourly_ |
| GET | `/api/weather/point` | viewer | weather | _weather point_ |
| GET | `/api/weather/radar/{z}/{x}/{y}.png` | viewer | weather | _weather tile_ |
| GET | `/api/weather/wind` | viewer | weather | _weather wind_ |

## ws

| Method | Path | Role | Plugin | What it does |
|---|---|---|---|---|
| WS | `/api/radios/{radio_id}/voice/audio` | viewer |  | Live events; the same sign-in as every route (see API.md). |
| WS | `/loom/{radio_id}/api/events` | admin |  | Live events of a Reticulum radio's node (MeshFu Loom), for its node page at /loom/<radio id>/. |
| WS | `/ws` | viewer |  | Live events; the same sign-in as every route (see API.md). |
