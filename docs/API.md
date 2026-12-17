# MeshFu API

Everything the MeshFu page does, it does through this HTTP API, so a script can do it too: read radios, nodes,
positions and messages, send messages, follow events live, manage plugins and more. Every route of MeshFu itself,
with the role it needs, is listed in [API-REFERENCE.md](API-REFERENCE.md), which is generated from the code. A
plugin from the meshfu-plugins repository (Automation, Plan and print, Weather and the others) documents its
own routes; `GET /api/plugins/v2-routes/{id}` lists the routes an enabled plugin owns.

`GET /api/config` (no sign-in) gives the server's `version` and its API level `api`. The level is 3 and is not
raised when routes or fields are added, so it does not tell a client whether a route exists: check `version`, or
call the route and treat `404` as "not on this server". Existing paths, fields and event names keep their meaning.

## Signing in

There are two ways.

**The program token.** Start the server with `MESHFU_TOKEN` set to a long random string. A request that sends it as
`Authorization: Bearer <token>` acts as an administrator named `api`. This is the way for scripts and other
programs. Keep the token like a password: it can do anything an administrator can.

```sh
TOKEN=...   # the value of MESHFU_TOKEN
curl -s -H "Authorization: Bearer $TOKEN" https://meshfu.example.org/api/radios
```

**An account.** `POST /api/login` with `{"name": ..., "password": ...}` sets a session cookie; send it back with
later requests. The session has that account's role.

```sh
curl -s -c cookies.txt -H "Content-Type: application/json" \
  -d '{"name": "ops", "password": "..."}' https://meshfu.example.org/api/login
curl -s -b cookies.txt https://meshfu.example.org/api/radios
```

## Roles

Each route needs at least one role: `viewer` (read), `operator` (read and send, change their own and shared
working data), or `admin` (everything, including radios, accounts, plugins and settings). The reference lists the
role of every route; a request without enough rights gets `403`, one without a valid sign-in `401`.

Two more levels rank below `viewer`: `adult` (the simple view) and `kid` (the kids' screen). An account of either
level may use only the `/api/simple` routes and the few others its screen needs (signing in and out, `/api/me`,
`/api/config`, languages, base maps, place names, and for `adult` the Safety routes); every other route answers it
with `403`. The `/api/simple` routes in turn refuse `viewer`, `operator` and `admin` accounts. The list is in
[SIMPLE-VIEW.md](SIMPLE-VIEW.md) and `meshfu/api/simple_access.py`.

## Conventions

- JSON in and out (`Content-Type: application/json`). Times are seconds since 1970 (UTC); positions are decimal
  degrees.
- Errors answer with a status code and `{"detail": "a sentence saying what is wrong"}`, some with a `code` as well.
  `409` means the request conflicts with what is there (a radio with the same kind and connection already exists, a
  kind of radio that is not enabled, MeshFu is dark); `507` with `code: disk_full` means a write was refused because
  the disk is full (reading goes on working, and writing works again once there is space).
- **Other websites are refused.** A request that carries an `Origin` header from another site gets `403`, so a web
  page elsewhere cannot use a signed-in browser's session. Scripts send no `Origin` header and are not affected.
- **Plugin routes** answer `404` while their plugin is disabled. For the plugins built into MeshFu (the TAK cluster,
  Provisioner and the others) the reference names the plugin in its Plugin column; the routes of other plugins are
  not in the reference (see above).
- **Going dark** (`/api/dark`) stops everything that transmits; sending then fails with a message saying so.

## Examples

These use the program token; with an account, use the cookie instead. `mt1` is a radio's ID, from `GET /api/radios`.

```sh
API=https://meshfu.example.org/api
H="Authorization: Bearer $TOKEN"

# the radios, their state, and what each can do
curl -s -H "$H" $API/radios

# the nodes a radio knows, with positions
curl -s -H "$H" $API/radios/mt1/nodes

# the messages of a channel, or of a direct conversation
curl -s -H "$H" "$API/radios/mt1/messages?channel=0"
curl -s -H "$H" "$API/radios/mt1/messages?peer=%21a1b2c3d4"   # %21 is the "!" of the node ID

# send to a channel, or to one node
curl -s -H "$H" -H "Content-Type: application/json" -d '{"text": "Hello", "channel": 0}' $API/radios/mt1/messages
curl -s -H "$H" -H "Content-Type: application/json" -d '{"text": "Hello", "peer": "!a1b2c3d4"}' $API/radios/mt1/messages
```

The same in Python, with only the standard library:

```python
import json, urllib.request

API, TOKEN = "https://meshfu.example.org/api", "..."

def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or "null")

for radio in call("GET", "/radios"):
    print(radio["id"], radio["label"], radio["status"]["state"])
call("POST", "/radios/mt1/messages", {"text": "Hello from a script", "channel": 0})
```

A server with a certificate of its own making: give its authority (`GET /api/tls/authority`) to your client, or
pass `-k` to curl while testing.

## Live events

`/ws` is a WebSocket with the same sign-in (the token header, or the session cookie). Each message is JSON:

```json
{"radio": "mt1", "kind": "message", "data": {...}, "t": 1765123456.7}
```

With `/ws?batch=1`, a frame may hold several events, one JSON object per line (split on `\n`): a busy server sends
what was waiting in one frame instead of falling behind. Without it, each frame is one event.

`radio` is `null` for events that are not about one radio. On connecting you first get one `status` event per radio.
The kinds you will use most:

| Kind | Data |
|---|---|
| `status` | a radio's state (`connected`, `connecting`, `disconnected`, `error`) and details |
| `packet` | a packet as it was heard or sent |
| `message` | a stored message (new, or its delivery state changed) |
| `node` | a node's new or changed details, position included |
| `node_gone` | a node was removed |
| `channels` | a radio's channels changed: read them again |
| `radios` | radios were added, removed or changed: read the list again |
| `location` | this server's position changed |
| `dark` | going dark was turned on or off |
| `tool` | the answer to something asked of a node (`tool` names what was asked, with `node_id`, `ok` and the result) |
| `alert` | an alert row: `{t, key, kind, level, title, text, radio, node_id}` |
| `cleared` | stored messages were deleted; `data` names the conversation (`{channel, peer}`) or is empty: read the messages again |

Most other kinds (plugins, people, bridges, incidents, layers and more) say that the matching list changed; read it
again from its route. A client that cannot keep up is disconnected (code 1013) and should connect again; a connection without a valid
sign-in, or from another website, is closed with code 1008.

```python
# pip install websockets
import asyncio, json, websockets

async def follow():
    async with websockets.connect("wss://meshfu.example.org/ws", additional_headers={"Authorization": "Bearer ..."}) as ws:
        async for raw in ws:
            ev = json.loads(raw)
            if ev["kind"] == "message":
                print(ev["radio"], ev["data"].get("from_name"), ev["data"].get("text"))

asyncio.run(follow())
```

## Other ways to connect

- **Web hooks** (`/api/hooks`, administrators): MeshFu POSTs each chosen event (`message`, `node`, `status`, `tool`,
  `alert`, `incident`) to your URL as the same JSON as `/ws`. With a secret set, the header `X-Multimesh-Signature`
  carries `sha256=` and the HMAC-SHA256 of the body.
- **Data feed** plugin: messages, packets and node changes on an MQTT broker.
- **Chat apps (IRC)** plugin: every channel as an IRC room.
- **Plugins** have their own interface: a plugin with a one-file screen (a folder with a manifest, kind `frame`)
  runs in a locked frame in the page and uses the `meshfu` object (see [PLUGINS.md](PLUGINS.md)); every other kind
  is in [PLUGIN-HOST.md](PLUGIN-HOST.md).
