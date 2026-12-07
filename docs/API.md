# MeshFu API

Everything the MeshFu page does, it does through this HTTP API, so a script can do it too: read radios, nodes,
positions and messages, send messages, follow events live, manage plugins and more. Every route, with the role it
needs, is listed in [API-REFERENCE.md](API-REFERENCE.md), which is generated from the code.

`GET /api/config` (no sign-in) gives the server's `version` and its API level `api`. The level goes up when routes or
fields are added; existing paths, fields and event names keep their meaning.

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

## Conventions

- JSON in and out (`Content-Type: application/json`). Times are seconds since 1970 (UTC); positions are decimal
  degrees.
- Errors answer with a status code and `{"detail": "a sentence saying what is wrong"}`.
- **Other websites are refused.** A request that carries an `Origin` header from another site gets `403`, so a web
  page elsewhere cannot use a signed-in browser's session. Scripts send no `Origin` header and are not affected.
- **Plugin routes** answer `404` while their plugin is switched off (the reference names the plugin).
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
curl -s -H "$H" "$API/radios/mt1/messages?peer=!a1b2c3d4"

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
| `dark` | going dark was switched on or off |

Other kinds (plugins, people, bridges, incidents, layers and more) say that the matching list changed; read it
again from its route. A client that cannot keep up is disconnected (code 1013) and should connect again.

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

- **Web hooks** (`/api/hooks`): MeshFu calls your URL on events, signed with a shared secret.
- **Data feed** plugin: messages, packets and node changes on an MQTT broker.
- **Chat apps (IRC)** plugin: every channel as an IRC room.
- **Plugins** run inside the page and use the `meshfu` object instead: see [PLUGINS.md](PLUGINS.md).
