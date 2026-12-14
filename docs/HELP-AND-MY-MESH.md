# Help, the "?" beside settings, Who can hear me? and My mesh

Four parts of "MeshFu for everyone": help in plain words, the "?" beside a setting, a one-press reach test, and the fun side of a mesh.

## Help

The **Help** pane (❓) starts with short guides with a picture each: *What is a mesh radio?*, *Your first message*, *How to
check in*, *What to do when the power is out* and *Charging and batteries*. Each can be printed on its own, or all at
once; printing opens the guide alone in a new window, in the language chosen, with its picture.

- The guides are `web/src/lib/guides.ts`: a title, a one-line summary and paragraphs. Each paragraph is one piece of
  text for translation.
- The pictures are `web/src/ui/GuidePicture.svelte`: simple drawings made for MeshFu, on their own light background
  so they read the same in every theme and on paper, each with a short text for screen readers.
- The advice is general and cautious (generators outdoors only, never indoors or in a garage; damaged batteries not
  charged). There is no medical advice.

The guides are the first section, *Getting started*. After them comes the **help book**: what to do when something
does not work, by subject (a radio will not connect, messages do not arrive, variables in messages, the map and positions, where the server
is, opening MeshFu from a phone or another computer, without the internet, printers, GPS and other devices, looking
after the server), and a last section with a page for **each plugin on the server**: the plugin's own description,
where to find it, and what most often trips people up. All of it is part of the page, so it is there with no
internet.

- The help book is `web/src/lib/helpbook.ts`: sections, each with topics of paragraphs. A paragraph is one piece of
  text for translation, with the names exactly as the page shows them; a command to type is `{ code: '...' }` and is
  never translated. `PLUGIN_HELP` in the same file holds the extra paragraphs for official plugins, by plugin id.
- **Search:** one box looks through every page (title, summary, a plugin's description, paragraphs and commands), in
  the language chosen. Every word typed must be in the page; accents and capitals do not matter. The found words are
  marked, a word in the title puts a page first, and the results sort by best match, title or section.
- Sections are folded until pressed. Any page prints alone, as the guides do.

## The "?" beside a setting

`web/src/ui/Hint.svelte` (and a copy for plugin pages, `meshfu-plugins/lib/Hint.svelte`) is a small **?**: one press
shows what the setting does in a sentence or two, another press hides it. It may sit inside a `<label>`; neither the
button nor the words it shows change the setting.

```svelte
<label class="row check"><input type="checkbox" bind:checked={prefs.compact} /> Compact message view<Hint text="Shows more messages at once, in smaller rows." /></label>
```

It is on Settings (Appearance and units), on each radio's Settings tab and on the Safety page. A radio's settings take their
words from `web/src/lib/settingHelp.ts`, by kind of radio and the setting's key; a driver may give a setting its own
`help` instead, which is used first. Write for someone who knows nothing about radios, and say only what is true of
every firmware version.

## Who can hear me?

Under **My mesh** (📶). One press sends a test message marked `DRILL:`, as Safety's drills are, so nobody takes it for a
real call:

- **To each friend**: a direct message to each radio linked to a contact on that network (at most 12, one message
  each). The friend's radio answers a direct message when it arrives (the ✓✓ of a chat), so a friend counts as heard
  when that answer comes, or when they reply.
- **On a channel**: one message. Nobody's radio answers for a channel, so a friend counts as heard when they reply
  within 30 minutes. On a Meshtastic radio, MeshFu also says when another radio was heard passing the test on. An
  open channel (anyone can read it) is used only after the person says yes to the warning; the server refuses it
  otherwise (`409`, `code: open_channel`, until `open_ok`).

The result: each friend heard, waiting, not heard yet or not sent, with the distance (from where this radio, or else
this server, was to the friend's radio's last known position), how long the answer took and the hops of a reply, and a
summary such as "3 of 5 friends heard you; the furthest 4.2 km away." On a Meshtastic radio each friend has a *Trace
route* button. The last 20 tests are kept.

Sending a test needs an operator, as sending any message does; anyone signed in can see the friends, the tests and
the results. MeshFu dark: nothing is sent.

## My mesh in numbers

Figures from what MeshFu keeps (Settings, History), for the last 7 or 30 days, the last year or everything kept:
messages sent and received, radios heard, the furthest message (the sender's position at the time against this
radio's), the friend heard most and the busiest day (the contact dates kept count too). **Download as a picture**
draws the card in the browser; nothing is sent anywhere by MeshFu.

## API

| Route | Who | What |
|---|---|---|
| `GET /api/hearme/friends?radio=` | viewer | the radios of contacts on that network, with distances |
| `POST /api/hearme` | operator | `{radio, how: "direct"\|"channel", nodes?, channel?, open_ok?}`: send a test |
| `GET /api/hearme/tests?radio=` | viewer | the last tests, newest first |
| `GET /api/hearme/tests/{id}` | viewer | one test and who heard it so far |
| `GET /api/mymesh?days=` | viewer | the My mesh figures |

The code is `meshfu/services/hearme.py` and `meshfu/api/hearme_routes.py`; tests in `tests/test_hearme.py`.
