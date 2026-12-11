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

## Through the API

- `POST /api/people/import` `{format: "vcf" | "csv", text}`: the preview (`rows`: `row`, `name`, `action` new | update |
  skip, `adds`, `reason`, `problems`). With `apply: true` (and `skip`: rows to leave out) it is done.
- `GET /api/people/export?format=vcf|csv&ids=1,2`: all contacts, or the ones listed.
- `GET /api/people/template`: the CSV columns with one example row.
