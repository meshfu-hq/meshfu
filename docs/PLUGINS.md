# Plugins with a one-file screen

The simplest plugin to write is one whose whole screen is **one HTML file**. It gets its own item in the left bar
and its own pane. It runs in the browser, never on the server: the page shows it in a locked frame, and everything
the plugin gets from the mesh it asks for through one object, `meshfu`.

Such a plugin is a folder with two files:

```
checkin/
  meshfu-plugin.json      the manifest: its name, what it may do, its options
  page/index.html         the screen
```

This is a plugin of kind `frame` on the plugin interface every MeshFu plugin uses (interface version 2). Plugins
with a server part, a page built as a module or a radio driver are described in [PLUGIN-HOST.md](PLUGIN-HOST.md);
the manifest and the permissions are the same for all of them.

Before MeshFu 1.0 a plugin could also be a single HTML file with its name and permissions in comment lines at the
top (interface version 1). MeshFu no longer loads those; see [Moving a single-file plugin](#moving-a-single-file-plugin)
below.

## Your first plugin, step by step

1. **Make the folder** with the two files below. Plain JavaScript runs as it is: there is nothing to build. Start
   from the small example here, or from the larger one in [`examples/checkin/`](examples/checkin/).
2. **Put it where MeshFu looks.** Copy the folder into `<data folder>/plugins/`, or start MeshFu with
   `MESHFU_PLUGINS` set to the folder that holds it (several folders are separated by `:`). Restart MeshFu.
3. **Enable it.** Sign in as an administrator and open the Plugin manager. The plugin is listed as third party and
   starts disabled; enabling it shows the permissions it asks for. It then appears in the left bar for everyone.
4. **Try it without radios.** A server started with `MESHFU_DEMO=1` offers a demo network (simulated nodes and
   messages) under Radios, which a plugin sees like any other radio. One click removes it again.
5. **Change and reload.** The screen is read from the folder each time its pane is opened, so after a change to
   `page/index.html` reopen the pane. A change to the manifest needs a restart of MeshFu. The browser's developer
   tools show the plugin's console messages and errors (the plugin is the frame inside the page).
6. **Share it.** Zip the contents of the folder, with `meshfu-plugin.json` at the top of the zip, and name the file
   `<id>-<version>-any.mfp`. An administrator installs that file in the Plugin manager under **Install a plugin
   file**. A plugin that is not signed by the MeshFu project is shown as third party, with a warning, and only an
   administrator can add it.

## What a plugin looks like

`meshfu-plugin.json`:

```json
{
  "manifest": 2,
  "id": "hello",
  "name": "Hello",
  "version": "1.0.0",
  "api": 2,
  "meshfu": ">=0.99",
  "author": "Your name",
  "license": "GPL-3.0-only",
  "about": "Counts the nodes that were heard",
  "icon": "👋",
  "kind": ["frame"],
  "requires": ["nodes:read"]
}
```

`page/index.html`:

```html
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

In the manifest, `id` is lowercase letters, digits, `-` or `_` (up to 32) and is the folder's name; `id`, `name`,
`version`, `api`, `author` and `license` are required. Every field is described in
[PLUGIN-HOST.md](PLUGIN-HOST.md), "The manifest".

## Options

A plugin can declare options in its manifest. The Plugin manager shows all of them; options marked `"quick": true`
are also shown at the bottom of the plugin's own pane. Options are stored on the server and changed by
administrators.

```json
"options": [
  {"key": "unit", "label": "Units", "type": "select", "choices": [["km", "Kilometers"], ["mi", "Miles"]], "default": "mi", "quick": true},
  {"key": "rings", "label": "Range rings", "type": "number", "default": 4},
  {"key": "labels", "label": "Show labels", "type": "bool", "default": true},
  {"key": "note", "label": "Note", "type": "text", "default": ""}
]
```

A key is lowercase letters, digits and `_`. The types are `text`, `number`, `bool`, `select` (with `choices` as
`[value, label]` pairs) and `list`. Read the values with `await meshfu.options()`; the `options` event fires when
they change.

## Permissions

What the plugin may do is listed in its manifest as scopes: `requires` for what it cannot work without, `optional`
for what an administrator may leave out. An administrator sees them before enabling the plugin. These are the
scopes the `meshfu` object of a frame uses:

| Scope | Lets the plugin |
|---|---|
| `nodes:read` | read the radios and the node list |
| `positions:read` | the nodes' positions (without it a node's `lat` and `lon` are `null`) |
| `tracks:read` | the trails (with `nodes:read`) |
| `location:read` | read this server's location |
| `messages:read` | read messages |
| `packets:read` | read the packet log |
| `messages:send` | send text messages (see `meshfu.send`); written with its rate, for example `messages:send?rate=lora:6/h,ip:60/h` |
| `places:read` | look up place names stored on the server (no internet lookup) |
| `map:draw` | draw its own shapes on the main map |

A call the plugin was not granted is refused. A scope granted for one radio, channel or peer
(`messages:read@mt1/channel/3`) gives that one only, and a `precision` (`positions:read?precision=3km`,
`location:read?precision=3km`) blurs every position the plugin gets to that size. A plugin never gets more than the
signed-in account may do: a read-only account cannot send through a plugin either. Every scope there is, with its rules, is in
[API-PLAN.md](API-PLAN.md).

## Limits

They are what keeps a plugin from harming the server or leaking from it, so they are not adjustable.

- **No network.** The frame can make no request of any kind: no pictures, scripts, styles or fonts from
  elsewhere, no `fetch`. Everything must be in the file itself (`data:` pictures are fine). One thing a browser does
  not stop: the frame can open another address in itself, and whatever it puts in that address leaves with it.
  MeshFu then closes the frame and the page from elsewhere gets no answers, but what was in the address has left.
  Grant a third-party plugin only what you would let it pass on.
- **No way to the page.** It cannot see the page around it, the session, cookies, or the browser's storage.
- **No keys, passwords, settings or accounts.** Nothing in `meshfu` gives them.
- **Sending requires confirmation.** The first message a plugin sends is shown to the person, who allows or refuses
  it. After that the plugin may send while it stays open, at most one message every five seconds, and within the
  radios, channels and rate of its `messages:send` scope (checked on the server). Sends are ordinary messages and
  show in the chat.
- **Storage:** 64 KB for each account and plugin.
- A plugin lives while its pane is shown. Leaving the pane ends it; keep what must last with `meshfu.store`.

## The `meshfu` object

Every function returns a promise, except `on`, `distance` and `bearing`.

| Call | Scope | Gives |
|---|---|---|
| `meshfu.api` | | `2`, the interface version |
| `meshfu.lang`, `meshfu.units` | | the person's language (for example `en-US`) and units (`imperial` or `metric`), as plain values |
| `meshfu.zone` | | the time zone the person chose (for example `America/Denver`), or empty for the browser's own |
| `theme()` | | `{name, vars}`: the current theme and its colors (the same as the `theme` event) |
| `who()` | | `{name, role}` of the signed-in account |
| `radios()` | `nodes:read` | `[{id, name, kind, connected, me}]` |
| `nodes()` | `nodes:read` | every node, see below |
| `tracks({radio, id?, hours?})` | `nodes:read`, `tracks:read` | positions over time, oldest first: `[{node_id, t, lat, lon, alt}]`; `hours` up to 720, or less if the scope's `since` says so |
| `here()` | `location:read` | `{lat, lon, alt, source, t, speed, course}` or `null` when the server has no position; with a `precision`, `lat` and `lon` blurred and the rest `null` |
| `messages({radio, channel})` or `({radio, peer})` | `messages:read` | the conversation's messages (refused while the lock keeps the history closed) |
| `packets({radio, limit?})` | `packets:read` | the newest packets of a radio (up to 500); without `radio`, what the page has seen since it was opened |
| `send({radio, channel, text})` or `({radio, peer, text})` | `messages:send` | sends a text message |
| `places.near({lat, lon, limit?, km?})` | `places:read` | the places closest to a point, nearest first: `[{name, kind, admin, country, lat, lon, km, bearing}]` |
| `places.at({lat, lon})` | `places:read` | where a point is: `{name, kind, admin, country, by}`; `by` is `boundary` when the municipality was found by its boundary, `nearest` when it is only the nearest place (then with `km`); `{}` when nothing is known there |
| `places.find(text, from?)` | `places:read` | places by name; with `from` (`{lat, lon}`) nearest first and with `km` and `bearing` |
| `map.show(geojson)` | `map:draw` | draws a GeoJSON Feature or FeatureCollection on the main map (500 KB at most); a feature's `color` property is its color. A new call replaces the last |
| `map.clear()` | `map:draw` | takes the plugin's shapes off the map |
| `open({place: {lat, lon, name}})` | | shows a place on the map with a marker |
| `open({node: {radio, id}})` | | opens the node's details |
| `nodeLink({radio, id, name})` | | returns an element showing the node's name that opens its details when clicked. Any element with `data-node="radio\|id"` does the same |
| `open({map: {radio, id}})` | | shows the node on the map |
| `open({chat: {radio, peer}})` or `({chat: {radio, channel}})` | | opens that chat |
| `say(text)` | | shows a short notice at the bottom of the page |
| `download(name, text, type)` | | saves a file to the person's device (the frame cannot start a download itself): `name` a plain file name whose extension fits the type (`log.csv`), `type` one of `text/csv`, `text/plain`, `text/tab-separated-values`, `text/markdown`, `text/calendar`, `application/json`, `application/geo+json`, `application/gpx+xml`, `application/vnd.google-earth.kml+xml` (never a web page), 5 MB at most, one file every three seconds |
| `options()` | | the plugin's option values, by key |
| `status(key, spec)` | | puts a line on the top bar that stays while the person is in another view: `{label, since}` counts up from a time (ms), `{label, until, ring}` counts down and can sound at the end, `{label, text}` shows text; `null` removes it |
| `store.get(key, otherwise)` | | a kept value, or `otherwise` |
| `store.set(key, value)` | | keeps a value (anything JSON can hold); `null` forgets it |
| `on(kind, fn)` | as below | calls `fn` for every live event of that kind |
| `clock(t, withDate?)` | | a moment (seconds since 1970) as text, the way the person set it: date `YYYY-MM-DD`, time 12 or 24 hour |
| `distance(a, b)` | | meters between two `{lat, lon}` |
| `bearing(a, b)` | | degrees from north, from `a` to `b` |

A **node** is `{radio, id, name, short, mine, lat, lon, alt, exact, heard, snr, rssi, hops, battery, color, starred}`
(`starred`: the person looking has starred it in the map's node list).
`lat` and `lon` are `null` when the node has given no position or the plugin has no `positions:read` for its radio,
and blurred to the scope's `precision`; `exact` is false when the position was given or blurred coarsely; `heard` is seconds since 1970; `mine` marks the server's own radios.

**Events** for `on`: `node` (`nodes:read`; a node as above), `location` (`location:read`; as `here()`),
`message` (`messages:read`; only of the radios, channels and peers granted), `packet` (`packets:read`), `theme` (the colors changed), `options` (an administrator
changed the plugin's options; read them again with `options()`).

## Looks

The frame is given the page's colors as CSS variables, and they follow the theme the person chose:
`--bg`, `--panel`, `--ink`, `--soft`, `--line`, `--accent`, `--bad`, `--ok`. Buttons, inputs and tables are
styled already. Ready classes: `card`, `row`, `grow`, `soft`, `small`, `big`, `bad`, `ok`, `primary` (button).
A plugin that draws on a canvas should draw again on the `theme` event.

A plugin is written in English. Where the page has a language file, the sentences of the plugin's screen that are
in that file are shown in the person's language.

## A larger example

[`examples/checkin/`](examples/checkin/) is a complete plugin: it lists the nodes heard in the last few hours and
sends a check-in message to a channel with one click. It shows options (one of them `quick`), `meshfu.store` for
the time of the last check-in, `nodeLink` and `clock`, live `node` events, and `send` with its error handling.

## Moving a single-file plugin

A plugin written as one HTML file with comment lines at the top (interface version 1) becomes a folder:

1. Make a folder named after the plugin, and in it `page/index.html` holding the file without its comment lines.
2. Write `meshfu-plugin.json` beside `page/`. `name`, `about` and `icon` come from the comment lines of the same
   names. Each `option` line becomes an entry of `options`. Each word of `needs` becomes a scope:

   | `needs` word | Scope |
   |---|---|
   | `nodes` | `nodes:read` |
   | `location` | `location:read` |
   | `messages` | `messages:read` |
   | `packets` | `packets:read` |
   | `send` | `messages:send` with a rate |
   | `places` | `places:read` |
   | `map` | `map:draw` |

3. The script needs no change: the `meshfu` object has the same calls. `meshfu.api` now gives `2`.

The Plugin manager names any single-file plugin still in `<data folder>/plugins/`. Those files are not loaded and
can be deleted.

## Built-in features (for contributors)

A few features are still part of MeshFu's own source and are enabled and disabled in the Plugin manager like a
plugin (TAK devices, TAK Server and its management, voice and video relays, node groups, the Provisioner). They are becoming
separate plugins one by one; new features are written as plugins from the start. A built-in feature has:

- an entry in `BUILT` in `meshfu/services/plugins.py` (name, icon, the words for what it does, whether a new
  install starts with it enabled, an `about` line, and the `bundle` it belongs to, if any: the TAK features are the
  bundle SifuTAK, shown as a label in the Plugin manager and as a box of its own in the left bar);
- its server part as a service in `meshfu/services/`, with its routes in `meshfu/api/app.py` under one prefix that
  is listed in `PARTS`, so that every route answers 404 while the feature is disabled;
- its pane as a Svelte component in `web/src/ui/`, shown by `App.svelte` for the tab `plugin:<id>`;
- tests in `tests/` (`tests/test_provision.py` is a good model).
