# The simple view, Find, Where are my friends, and the kids' screen

MeshFu for everyone: the same server, with pages for people who know nothing about radios.

## The simple view

Four big buttons, made for a phone first:

- **Messages**: the conversations by name, newest first, and a box to answer. No channel numbers, signal figures,
  presets or settings. Sending needs an account that may send (operator or above); a viewer reads only.
- **Where is everyone**: a plain map (the chosen base map, if it is made of map tiles) with friends and family, and the
  same people as a list: how far and in which direction, how old each position is, and whether they said they are OK.
- **I'm OK or I need help**: the Safety plugin's one press (`POST /api/safety/status`): OK, need help or pick me up, told
  to the account's circle with the phone's position. It also answers an "Are you OK?" question and checks in. "Need help"
  and "Pick me up" ask once more, so a pocket press does not send them. Without the Safety plugin it says so.
- **Find**: an arrow and the distance to a person or a place.

Anyone can switch to it from the full view (the menu's "Simple view", or Settings, Appearance and units) and back
with its "Full view" button. An administrator can make it the view an account starts in (Admin, Views), with or without the right to
switch to the full view.

## Find each other

An arrow and the distance to someone or somewhere, from the phone's own position and compass (where the browser gives a
compass; otherwise the arrow points as on a map, north up). No internet is needed once the page is open. The phone
vibrates as you get close: at 200, 100, 50 and 25 m, each step again once you have moved well away from it.

What can be found (`web/src/lib/friends.svelte.ts`), only from what the account can already see:

- people in Contacts whose radios are heard here with a position (the newest among their radios);
- what the Safety plugin's board shows this account: who said OK, needs help or pick me up, and where;
- home (where this MeshFu server is), the car or tent marked with Back to the car, waypoints shared on the mesh and
  points drawn on the map;
- anything another part of the page offers with `offerTargets(source, fn)` (a family plan's meeting points, for example).

The account's own contact is left out.

## Where are my friends

The 👥 button on the map: the same people as a list (sortable by name, distance, when their radio was heard and how old
their position is), drawn on the map while the panel is open, each with "Show" and "Find". On a phone the list becomes
cards with a Sort choice.

## The kids' screen

Also for grandparents: three big buttons, **I'm OK**, **Come and get me** (Safety's "pick me up") and **Where am I**
(the nearest place name, the coordinates and a small map; "Send where I am to my family" sends an OK with the position).
Family members see them on the map through the Safety board.

Leaving it takes a PIN of 4 to 8 digits, kept hashed (scrypt) like a password. Five wrong PINs in a minute and it waits
a minute. A person can put their own phone in it (Settings, Appearance and units: they choose the PIN), or an administrator can
make it an account's start (Admin, Views, with the PIN).

For an ordinary account these views make MeshFu simpler to use; they are not a lock on the server. For a lock, give the
account one of the two levels below. The kids' screen runs in a browser; the MeshFu Pocket firmware is not part of this.

## The two levels: adult (simple) and kid

Two account levels below Viewer make the simple view and the kids' screen a real limit, kept by the server. An
administrator picks them under Admin, Accounts, like any other level.

| | Kid | Adult (simple) |
|---|---|---|
| What the page shows | the kids' screen, always | the simple view, always |
| Messages | none | its own conversations only: direct messages with the radios of the people of its Safety circles and of the people an administrator adds, and the group channels of its circles and the ones an administrator adds; it reads and sends in those |
| Where people are | its own position (from the phone) and the nearest place name | those same people, from their radios and Safety's board; home |
| Safety | I'm OK and come and get me (also "send where I am"), to its circle | I'm OK, need help, pick me up, its own check-ins and trip plans, the sweeps asking it |
| Find | no | those people, home, the car marked on the phone |
| Maps | base maps | base maps |
| Leaving the view | signing out, so someone else signs in | signing out |
| Settings, radios, channels, plugins, accounts, exports, search, other conversations | no | no |

How it is kept (`meshfu/api/simple_access.py`):

- Both levels rank below viewer, so every role check in MeshFu refuses them.
- One list says which routes each level may reach. A middleware, the first thing a request meets, answers 403 to
  anything else. A route added to MeshFu or a plugin later is closed to them until it is put on that list. A test walks
  every route of the app and every route each plugin declares (`tests/test_simple_access.py`).
- The adult's own routes, under `/api/simple`, answer only with its conversations, its people and their radios.
- The live stream sends an adult only its conversations' messages, its people's radios and a change of its view, and
  a kid only a change of its view.
- Plugins' pages and routes are closed to both, except the Safety routes an adult needs for itself. A kid's two buttons
  go through `/api/simple/status`, which allows only "OK" and "come and get me". Signing in through a plugin (IRC, for
  one) refuses both levels.
- An adult's people and channels: those of the Safety circles its contact is in (Safety's `circles` service), and what
  an administrator adds under Admin, "Adult (simple) accounts" (the preference `simple_access`).

## For programs

- `GET /api/view`, `POST /api/view` `{mode: full|simple|kids, pin, new_pin}`: the account's own view.
- `GET /api/views`, `PUT /api/views/{account}` `{start, leave, pin, clear_pin}`: administrators.
- `/api/me` includes `view`. A change is announced to open pages with the live event `views`.
- Kept in the server's preference `views` (`meshfu/services/views.py`).
- The two levels: `GET /api/simple/state`, `GET|POST /api/simple/messages`, `POST /api/simple/seen` (adult),
  `POST /api/simple/status` `{state: ok|pickup, lat, lon, where}` (kid); administrators: `GET /api/simple/access`,
  `PUT /api/simple/access/{account}` `{people: [contact ids], channels: [[radio, index], ...]}`.
