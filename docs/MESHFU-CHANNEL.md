# The MeshFu channel

One public channel that every MeshFu user can join, on Meshtastic and on MeshCore, so MeshFu users can find each other
on the air. It ships with MeshFu: on a Meshtastic or MeshCore radio's **Channels and keys** tab, press **Join the MeshFu
channel**. Nothing is added to a radio by itself, and MeshFu never sends anything on it by itself.

**It is public.** Its key is published here, so anyone can read what is sent on it. Do not send anything private on it.
Keep messages short and few: everyone on the channel shares its airtime.

| | Meshtastic | MeshCore |
|---|---|---|
| Channel name | `MeshFu` | `#meshfu` |
| Key (hex) | `177739c11033853a0114f53af3d1e61e` | the same |
| Key (base64) | `F3c5wRAzhToBFPU689HmHg==` | the same |
| Slot | 1 to 7, never 0 | any free slot |
| Position shared on it | not shared, unless you choose to | — |

The key is the first 16 bytes of the SHA-256 of `#meshfu`. That is MeshCore's own rule for hashtag channels, so any
MeshCore app that joins `#meshfu` gets the same key; Meshtastic uses the same 16 bytes under the name `MeshFu`.

## Why never slot 0 on Meshtastic

On Meshtastic the primary channel (slot 0) does more than carry messages: its name decides which frequency slot the
radio uses. Putting the MeshFu channel there would move the radio off the frequency the rest of its mesh uses. MeshFu
refuses slot 0 for it and puts it in the first free slot from 1 to 7. A secondary channel uses the primary channel's
frequency and settings, so it works on whatever mesh the radio is already on.

## Joining from MeshFu

**Radios → (a radio) → Channels and keys → Join the MeshFu channel.** It goes in the first free slot; **Leave** takes
it off again. The same page shows **QR codes for phone apps**. In the channel form, "The MeshFu channel, with its
published key" (Meshtastic) and "The #meshfu channel, with its published key" (MeshCore) are also offered as keys.

## Joining from the phone apps

- **Meshtastic app:** scan the QR code, or open this link, and choose to add the channel. If the app offers to replace
  all your channels, do not accept: put it in a free secondary slot instead.

  `https://meshtastic.org/e/?add=true#ChwSEBd3OcEQM4U6ART1OvPR5h4aBk1lc2hGdToA`

- **MeshCore app:** join the channel `#meshfu`, or scan the QR code, or open:

  `meshcore://channel/add?name=%23meshfu&secret=177739c11033853a0114f53af3d1e61e`

## Reticulum

Reticulum has no channels of this kind; the MeshFu channel is offered on Meshtastic and MeshCore radios only.
