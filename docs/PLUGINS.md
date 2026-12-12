# Plugins

A plugin is a small app for MeshFu: **one HTML file**. It gets its own item in the sidebar and its own pane.
This is interface version 1 (`meshfu.api`); it is new and may still change.

A plugin runs in the browser, never on the server. The page shows it in a locked frame, and everything the plugin
gets from the mesh it asks for through one object, `meshfu`.

## Three kinds

- **Built in** (Plan and print, Reticulum files and pages, Weather): part of MeshFu itself. Their pane is compiled into the page and they may
  have a server component, which only responds while the plugin is enabled. Weather is the only part of
  MeshFu that connects to the internet, and it starts disabled.
- **Included** and **installed** plugins: one HTML file each, in a locked frame. The rest of this page is about
  these.

New features are added as plugins where they can be, so that an install carries only what its people use.

## Where plugins come from

- **Included:** the files in `meshfu/plugins/`. They are enabled from the start: Nearby, Radar, Trip,
  Signal log, Stopwatch and timer, Town locator.
- **Installed on a server:** an administrator installs a file in the Plugin manager. It is stored in `<data folder>/plugins/`.
  The file name is the plugin's ID on the server: up to 24 letters, digits, `-` or `_`, then `.html`.
  A file installed with the same ID as an included plugin replaces it until it is removed.

An installed plugin is **disabled until an administrator enables it**, and enabling it shows the permissions the plugin requests.
If a new copy of the file requests more permissions, it is disabled again until it is enabled again. Enabling, disabling,
installing and removing are recorded in the audit log.

A file is at most 256 KB.

## Your first plugin, step by step

1. **Write one HTML file** with the header lines below and your script. Plain JavaScript runs as it is: there is
   nothing to build. Start from the small example below, or from the larger one in
   [`examples/checkin.html`](examples/checkin.html).
2. **Install it.** Sign in as an administrator, open the Plugin manager (in the sidebar), and under
   **Install a plugin** pick your file and press **Install**. Its file name becomes its ID: up to 24 letters, digits, `-` or `_`,
   then `.html`. A script can do the same with `POST /api/plugins` and `{"id": "...", "code": "..."}` (see
   [API.md](API.md)).
3. **Enable it.** It starts disabled; enabling it shows the permissions it asks for. It then appears in the
   sidebar for everyone allowed to use it.
4. **Try it without radios.** A server started with `MESHFU_DEMO=1` offers a demo network (simulated nodes and
   messages) under Radios, which a plugin sees like any other radio. One click removes it again.
5. **Change and reinstall.** Installing a file with the same ID replaces it; reopen the pane to run the new copy.
   The browser's developer tools show the plugin's console messages and errors (the plugin is the frame inside
   the page).
6. **Share it.** A plugin is one file: send it, put it in a repository, or offer it for MeshFu itself with a pull
   request that adds it to `meshfu/plugins/` (then it ships with MeshFu and starts enabled).

## What a plugin looks like

```html
<!-- name: Hello -->
<!-- about: Counts the nodes that were heard -->
<!-- icon: 👋 -->
<!-- needs: nodes -->
<h2>Hello</h2>
<p id="out" class="big"></p>
<script>
  async function draw() {
    const nodes = await meshfu.nodes()
    document.getElementById('out').textContent = nodes.length + ' nodes'
  }
  meshfu.on('node', draw)
  draw()
</script>
```

The header lines are HTML comments near the top of the file. All are optional.

| Line | Meaning |
|---|---|
| `name` | what the sidebar and the plugin list show (otherwise the file name) |
| `about` | one line for the plugin list |
| `icon` | one emoji for the sidebar |
| `needs` | the permissions the plugin requests, from the list below, separated by spaces |
| `api` | the interface version it was written for (now 1). A plugin written for a newer one is not run |

## Options

A plugin can declare options. The Plugin manager shows all of them; options marked `quick` are also shown at the
bottom of the plugin's own pane. Options are stored on the server and changed by administrators.

```html
<!-- option: unit | Units | select:km=Kilometers,mi=Miles | mi | quick -->
<!-- option: rings | Range rings | number | 4 -->
<!-- option: labels | Show labels | bool | true -->
<!-- option: note | Note | text | -->
```

The parts are: key (lowercase letters, digits, `_`), label, type (`text`, `number`, `bool`, or `select:` with
`value=Label` pairs), default, and optionally `quick`. Read them with `await meshfu.options()`; the `options`
event fires when they change.

## Permissions (`needs`)

| Word | Lets the plugin |
|---|---|
| `nodes` | read the radios, the node list with positions, and the trails |
| `location` | read this server's location |
| `messages` | read messages |
| `packets` | read the packet log |
| `send` | send text messages (see `meshfu.send`) |
| `places` | look up place names stored on the server (no internet lookup) |
| `map` | draw its own shapes on the main map |

Two more words, `maps` and `internet`, appear in the Plugin manager for built-in plugins only (route planning and
printing, and the few built-in parts that reach the internet). A file plugin has no calls that use them.

A request for a permission the plugin did not list is refused. A plugin never gets more than the signed-in account may do: a
read-only account cannot send through a plugin either.

## Limits

They are what keeps a plugin from harming the server or leaking from it, so they are not adjustable.

- **No network.** The frame can make no request of any kind: no pictures, scripts, styles or fonts from
  elsewhere, no `fetch`. Everything must be in the file itself (`data:` pictures are fine).
- **No way to the page.** It cannot see the page around it, the session, cookies, or the browser's storage.
- **No keys, passwords, settings or accounts.** Nothing in `meshfu` gives them.
- **Sending requires confirmation.** The first message a plugin sends is shown to the person, who allows or refuses
  it. After that the plugin may send while it stays open, at most one message every five seconds. Sends are
  ordinary messages and show in the chat.
- **Storage:** 64 KB for each account and plugin.
- A plugin lives while its pane is shown. Leaving the pane ends it; keep what must last with `meshfu.store`.

## The `meshfu` object

Every function returns a promise, except `on`, `distance` and `bearing`.

| Call | Needs | Gives |
|---|---|---|
| `meshfu.api` | | `1` |
| `meshfu.lang`, `meshfu.units` | | the person's language (for example `en-US`) and units (`imperial` or `metric`), as plain values |
| `meshfu.zone` | | the time zone the person chose (for example `America/Denver`), or empty for the browser's own |
| `theme()` | | `{name, vars}`: the current theme and its colors (the same as the `theme` event) |
| `who()` | | `{name, role}` of the signed-in account |
| `radios()` | nodes | `[{id, name, kind, connected, me}]` |
| `nodes()` | nodes | every node, see below |
| `tracks({radio, id?, hours?})` | nodes | positions over time, oldest first: `[{node_id, t, lat, lon, alt}]`; `hours` up to 720 |
| `here()` | location | `{lat, lon, alt, source, t, speed, course}` or `null` when the server has no position |
| `messages({radio, channel})` or `({radio, peer})` | messages | the conversation's messages |
| `packets({radio, limit?})` | packets | the newest packets of a radio (up to 500); without `radio`, what the page has seen since it was opened |
| `send({radio, channel, text})` or `({radio, peer, text})` | send | sends a text message |
| `places.near({lat, lon, limit?, km?})` | places | the places closest to a point, nearest first: `[{name, kind, admin, country, lat, lon, km, bearing}]` |
| `places.find(text, from?)` | places | places by name; with `from` (`{lat, lon}`) nearest first and with `km` and `bearing` |
| `map.show(geojson)` | map | draws a GeoJSON Feature or FeatureCollection on the main map (500 KB at most); a feature's `color` property is its color. A new call replaces the last |
| `map.clear()` | map | takes the plugin's shapes off the map |
| `open({place: {lat, lon, name}})` | | shows a place on the map with a marker |
| `open({node: {radio, id}})` | | opens the node's details |
| `nodeLink({radio, id, name})` | | returns an element showing the node's name that opens its details when clicked. Any element with `data-node="radio\|id"` does the same |
| `open({map: {radio, id}})` | | shows the node on the map |
| `open({chat: {radio, peer}})` or `({chat: {radio, channel}})` | | opens that chat |
| `say(text)` | | shows a short notice at the bottom of the page |
| `options()` | | the plugin's option values, by key |
| `status(key, spec)` | | puts a line on the top bar that stays while the person is in another view: `{label, since}` counts up from a time (ms), `{label, until, ring}` counts down and can sound at the end, `{label, text}` shows text; `null` removes it |
| `store.get(key, otherwise)` | | a kept value, or `otherwise` |
| `store.set(key, value)` | | keeps a value (anything JSON can hold); `null` forgets it |
| `on(kind, fn)` | as below | calls `fn` for every live event of that kind |
| `clock(t, withDate?)` | | a moment (seconds since 1970) as text, the way the person set it: date `YYYY-MM-DD`, time 12 or 24 hour |
| `distance(a, b)` | | meters between two `{lat, lon}` |
| `bearing(a, b)` | | degrees from north, from `a` to `b` |

A **node** is `{radio, id, name, short, mine, lat, lon, alt, exact, heard, snr, rssi, hops, battery, color, starred}`
(`starred`: the person looking has starred it in the map's node list, since 0.99.1.2).
`lat` and `lon` are `null` when the node has given no position; `exact` is false when the position was given
coarsely; `heard` is seconds since 1970; `mine` marks the server's own radios.

**Events** for `on`: `node` (needs nodes; a node as above), `location` (needs location; as `here()`),
`message` (needs messages), `packet` (needs packets), `theme` (the colors changed), `options` (an administrator
changed the plugin's options; read them again with `options()`).

## Looks

The frame is given the page's colors as CSS variables, and they follow the theme the person chose:
`--bg`, `--panel`, `--ink`, `--soft`, `--line`, `--accent`, `--bad`, `--ok`. Buttons, inputs and tables are
styled already. Ready classes: `card`, `row`, `grow`, `soft`, `small`, `big`, `bad`, `ok`, `primary` (button).
A plugin that draws on a canvas should draw again on the `theme` event.

## A larger example

[`examples/checkin.html`](examples/checkin.html) is a complete plugin of about 60 lines: it lists the nodes heard
in the last few hours and sends a check-in message to a channel with one click. It shows options (one of them
`quick`), `meshfu.store` for the time of the last check-in, `nodeLink` and `clock`, live `node` events, and
`send` with its error handling. It is tested against the demo network.

## Built-in plugins (for contributors)

A feature that needs the server (a radio, a file on disk, a background job) is a built-in plugin instead of a file.
It is part of MeshFu's source and is switched on and off like any other plugin:

- an entry in `BUILT` in `meshfu/services/plugins.py` (name, icon, permissions, whether a new install starts with it
  on, an `about` line, and optional settings);
- its server part as a service in `meshfu/services/`, with its routes in `meshfu/api/app.py` under one prefix that
  is listed in `PARTS`, so that every route answers 404 while the plugin is off;
- its pane as a Svelte component in `web/src/ui/`, shown by `App.svelte` for the tab `plugin:<id>`;
- tests in `tests/` (`tests/test_handhelds.py` and `tests/test_provision.py` are good models).

Work that can stall (a radio, a slow device, outside code) runs in a separate process, as the Handheld radios
plugin runs CHIRP, so that it can never hang the server.
