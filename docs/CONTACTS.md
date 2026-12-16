# Contacts: importing and exporting

A contact in MeshFu brings together one person's nodes on every radio and their other details: phone numbers, email
addresses, call signs (amateur or GMRS), Reticulum (LXMF) addresses and notes, with the way they prefer to be reached.
Contacts come in and go out as vCard (`.vcf`) or as CSV in the columns below. Contacts → Import… shows what would happen
first, row by row; nothing is saved until you press Import, and an import only adds: nothing already kept is removed or
replaced. Notes that differ from the ones kept are added below them.

## CSV

Download the template from Contacts → Import… → "Download the CSV template" (`GET /api/people/template`). The first line
names the columns; their order may differ and unknown columns are ignored. Several values in one cell are separated by
`;`. Commas or tabs between columns both work (the file is read as a spreadsheet saves it).

| Column | What goes in it | Example |
|---|---|---|
| `name` | The contact's name (required) | `Alex Example` |
| `mobile` | Mobile phone numbers, with the country code after a `+` where possible | `+1 555 0100` |
| `home` | Home phone numbers | `+1 555 0101` |
| `work` | Work phone numbers | |
| `satellite` | Satellite phone numbers | |
| `email` | Email addresses | `alex@example.org` |
| `callsign` | Amateur or GMRS call signs (an SSID like `-7` is kept) | `N0CALL; WRXX123` |
| `reticulum` | Reticulum (LXMF) addresses, 32 hexadecimal characters | |
| `nodes` | Nodes as `network:id`: `meshtastic:!a1b2c3d4`, `meshcore:<key>`, `aprs:W1AW-9` | `meshtastic:!a1b2c3d4` |
| `preferred` | The way they prefer: one of the values above (a phone number, an email address, a call sign, an address) | `alex@example.org` |
| `notes` | Anything else | `Has a generator` |

A node this server has not heard yet is kept with the contact ("not heard here yet") and linked by itself when such a
node turns up on a radio of that network, unless it is already someone else's.

## Matching

A row is added to an existing contact when one of its email addresses or phone numbers (compared on the last nine
digits) is already a contact's, or else when the name is the same. Otherwise it becomes a new contact. Rows in one
file with the same name become one contact. The preview says, for each row: a new contact, what it adds to which
existing contact, or why it is left out (no name, nothing new). Values that are not what their column needs (a phone
number with letters, an email address without `@`) are listed as problems and left out; the rest of the row is used.

## vCard

vCard 3.0 and 4.0 are read, and 2.1 as many phones still write it (quoted-printable names included): `FN` (or `N`),
`TEL` with its `TYPE` (cell, home, work; `X-SATELLITE`), `EMAIL` and `NOTE`, plus MeshFu's own fields:
`X-MESHFU-CALLSIGN`, `X-MESHFU-LXMF`, `X-MESHFU-NODE` (`network:id`) and `X-MESHFU-PREFERRED`. `X-CALLSIGN` is read as a
call sign too. MeshFu writes vCard 3.0, which phones and mail programs import.

To bring in a phone's contacts: on Android with Chrome, Contacts → Import… → "From this phone's contacts" picks them
directly. Elsewhere, share or export the contacts from the phone as a `.vcf` file and choose that file.

## Sharing a contact

Contacts → Share… makes a card from one contact. Only the name goes on it unless more is ticked: their nodes on each
network (with the node's public key where MeshFu holds one), phone numbers, email addresses, call signs, Reticulum
addresses, notes, and where they were last. The card then goes:

- **to a phone or computer** as a vCard: a QR code for a phone's camera, a `.vcf` file, or, on a phone, the phone's
  own share menu (Bluetooth, messages and the other apps it offers);
- **to another contact**, by one of their ways: to a mesh node as one line other MeshFu servers recognize
  (`MFC1 n=Sam Lee;mt=!a1b2c3d4;tel=+15550100`), by SMS or email as plain lines a person can read. A card longer
  than a message on that radio is refused with its size, so that details can be unticked.

A card received in a conversation shows "Preview and add…": it opens the same preview as an import. Nothing is added
until Import is pressed, and an import only adds. Public keys on a card are shown, never stored: MeshFu takes a node's
key from the node itself.

The mesh line: `MFC1 ` then `key=value` pairs separated by `;`. Keys: `n` name; a network's two letters (`mt`
Meshtastic, `mc` MeshCore, `rn` Reticulum, `mx` MeshCom, `ap` APRS…) for a node id and the same letters with `k` for that
node's public key; `tel`, `em`, `call`, `lx` (Reticulum address), `note`, `pos` (`lat,lon`). In values `;`, `=`, `%`
and line breaks are written `%3B`, `%3D`, `%25` and `%0A`. Values that would not pass an import are left out.

## Contact codes, and a node's key before the first message

Newer Meshtastic firmware sends a private message only when the radio holds the other node's public key. A node's key
arrives with its details, which nodes send every few hours, so a first message to a new contact can wait that long.
MeshFu has the key there sooner in five ways:

- **When a conversation is opened**, the radio is given a key MeshFu already holds, or the node is asked for its
  details. Always on. Current firmware answers such a request from one asker once in 12 hours, and a request it
  ignores starts that time over (NodeInfoModule in the firmware), so asking again sooner only puts the answer off.
  MeshFu therefore asks a node once in 12 hours by itself, remembers it across restarts, and the conversation says
  when it asked and when it would ask again; "Request again" on a message asks once more after a quarter of an hour, in
  case the first request never arrived. A message sent meanwhile waits up to 15 minutes and goes by itself if the key arrives in that time.
- **When the radio has dropped a node** from its own list (forgotten there, or pushed out when the list was full) while
  MeshFu still holds its key, the radio refuses the message (PKI_SEND_FAIL_PUBLIC_KEY). MeshFu then puts the key back
  and sends the same message again, by itself, once.
- **A contact code.** The Meshtastic phone apps show a QR code for any node under Share contact: a link,
  `https://meshtastic.org/v/#...`, that carries the node's name and public key. Contacts, "Add from a code" reads one
  pasted, scanned with the camera (over https), or from a picture of it. What it says is shown first; Add puts the key
  into the radios chosen and the node into Contacts, with no radio traffic. A link received in a message offers the
  same. A radio's own code, for the other person to read, is on its Radio tab under "Keys for private messages": their
  radio needs this radio's key to read the first message. A key from a code stays until another code replaces it, as
  it does in the radio itself.
- **Ahead of time** (off to begin with, per radio): for the radios of people in Contacts, or for every node heard
  directly; one node at most every 5 minutes, each once a day, two short transmissions each.
- **Keys that came over MQTT** (off to begin with, per radio): keys heard by a Meshtastic over MQTT connection are put
  into the radio when it has none for a node. They cost no transmission and are less sure: anyone who can send to the
  MQTT server can send a false key for a node, and a message sent with a false key cannot be read by the real node. A
  key heard over the air takes the place of one from MQTT, in MeshFu and in the radio; one from MQTT never takes the
  place of one heard over the air or read from a code. A conversation whose key came over MQTT says so.

Three more things follow from how the radios behave:

- **A node that announces another key.** A radio keeps the first key it has for a node and drops details that carry
  another. After a node's keys change (its owner reset it), messages to it are then written
  with the old key and the node cannot read them. MeshFu keeps the key the radio uses, notes the other one, and the
  conversation says so, with two choices: "Use the new key" puts it into the radio in place of the old one, "Keep the
  old key" ends the notice for that key. Someone posing as the node would look the same, so the choice is a
  person's.
- **Contacts kept in the radio's list** (off to begin with, per radio; its Radio tab, under "Keys for private
  messages"). A radio's own list of nodes is short (100 to 250 on most boards); when it is full, the radio drops the
  node it has not heard for longest, and that node's key with it, never a favorite. With this on, the nodes of
  people in Contacts are marked as favorites in the radio, a few at a time, with nothing sent on the air. It is not
  done on a radio in the Client Base role, where a favorite is a node whose messages it always passes on.
- **A message the radio never reported on.** A Meshtastic radio says what became of every text within a minute or
  two. One it has said nothing about after five minutes is shown as not confirmed, with Resend (firmware can drop a
  text without a word, which would otherwise stay "pending" for good). The radio's own word, if it comes later,
  replaces the mark.

## Through the API

- `POST /api/people/import` `{format: "vcf" | "csv", text}`: the preview (`rows`: `row`, `name`, `action` new | update |
  skip, `adds`, `reason`, `problems`). With `apply: true` (and `skip`: rows to leave out) it is done.
- `GET /api/people/export?format=vcf|csv&ids=1,2`: all contacts, or the ones listed.
- `GET /api/people/template`: the CSV columns with one example row.
- `POST /api/people/{id}/card` `{fields}`: the card with only those fields (`nodes`, `phones`, `emails`, `calls`, `lxmf`,
  `notes`, `position`): `card`, `mesh` (and `mesh_bytes`), `vcard`, `readable`, `qr` (SVG).
- `POST /api/people/{id}/share` `{fields, to, radio, node_id}`: send it to one of contact `to`'s ways (operators).
- `POST /api/people/card/read` `{text}`: a card received, read: `card` and `vcard` (for the import's preview).
- `POST /api/radios/{id}/keys/ready` `{peer}`: the key before the first message: `needed`, `ready`, `asked`,
  `asked_at`, `ask_again_at`, `from` (code | mqtt), `changed`, `changed_at`.
- `POST /api/radios/{id}/nodes/{node}/key` `{use: "new" | "old"}`: which key to use for a node that announced another one.
- `POST /api/contact-code/read` `{text}`: what a contact code says, and what adding it would do on each radio of its
  kind (`radios`: `connected`, `own`, `has` none | same | other). Nothing is changed.
- `POST /api/contact-code/add` `{text, radios, name}`: the key goes into those radios (all of its kind when left out)
  and the node into Contacts.
- `GET /api/radios/{id}/contact-code`: the radio's own code (`link`, `qr` as SVG).
- `GET`, `PUT /api/radios/{id}/keys` `{mode, mqtt, keep}`: keys ahead of time (`off`, `contacts`, `direct`), keys from MQTT,
  and contacts kept in the radio's list.
