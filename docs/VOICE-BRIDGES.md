# Voice bridges

A voice bridge joins two ends the way a text bridge joins two channels (Settings → Connections, under Bridges). Code:
`meshfu/services/voice_bridges.py`, routes `meshfu/api/voice_bridge_routes.py`, page `web/src/ui/VoiceBridges.svelte`.

## The ends

| End | What it is | Rule |
|---|---|---|
| Push-to-talk | a private channel on a radio with push-to-talk (Meshtastic's Audio module) | private channels only, checked again before every transmission |
| Voice room | the Reticulum radio's Loom voice room (Partyline, in Loom's Voice plugin) | only while the room is locked with a password |
| Analog radio | an analog radio on the server's sound card (the Analog radio plugin, `radio-analog`) | only under a license: see below |
| Text only | a private channel on a radio without voice (MeshCore, Meshtastic without voice) | only joined to an analog radio, whose end speaks its messages |

## What travels

- Voice to voice: as it comes, one person at a time. Between the ends it is 16-bit sound at 8 kHz; each radio's own
  driver turns it into what its network carries (Meshtastic: Codec2 at 1300 bit/s; Loom: what the room's call uses;
  analog: sound on the sound card). So every bridge transcodes on the server.
- Text to an analog radio: when the bridge is set to speak them, text messages on the other end's channel are spoken
  ("Message from Sam: on our way"), with espeak-ng.
- Voice to text: nothing. MeshFu has no speech-to-text engine of its own.

## Rules (enforced on the server)

- Administrators only; a new bridge starts switched off.
- One talker at a time: what comes from the other end while someone is talking is dropped.
- No loops: what a radio hears while MeshFu sends into it, and for 1.5 s after, is never carried. Voice carries no
  mark as text does, so two servers bridging the same two channels could pass a transmission back and forth: each
  transmission is cut at its longest length (30 s unless set, 5 to 120) and each direction has a set number of seconds
  a minute (40 unless set, 10 to 60).
- Nothing is sent while MeshFu is dark.

## An analog radio, under a license

The analog radio transmits only when all of these hold:

1. its own settings say the administrator is licensed to transmit with it on its frequency (the "licensed" box);
2. station identification is switched on for it, with the operator's call sign (core; sending text or pressing
   push-to-talk on it is refused otherwise);
3. for a bridge, the bridge is switched on by an administrator.

MeshFu does not tune the radio and cannot check its frequency: the operator sets it. Station identification works as
on other radios: with "timer", MeshFu sends "de CALL" within ten minutes of the first transmission and when sending
has stopped; on an analog radio that identification is sent as Morse code (20 words a minute, 700 Hz), which needs no
speech program. Every transmission is in the station log.

Safety in the driver: the transmitter is let go after the longest transmission (60 s unless set lower), when no sound
has come for 5 s, when the driver stops, and on any error while keyed. A serial port's RTS and DTR lines are set low
before the port is opened, so opening it never keys the radio.

## What the server needs for a real analog radio

| Part | Needed for | In MeshFu's container |
|---|---|---|
| `aplay`, `arecord` (Debian `alsa-utils`) | playing and recording on the sound card | **no** |
| `espeak-ng` (Debian `espeak-ng`) | speaking text messages | **no**; identification goes as Morse code without it |
| the sound card (`/dev/snd`) and the keying device (`/dev/hidrawN` or a serial port) passed into the container | sound and keying | as the container guide's device options |

Until those are in the image, the Analog radio plugin works with its stand-in sound card (`analog:standin`, keys
nothing), and on a server where MeshFu runs outside a container with alsa-utils installed.

Not tried on a real radio: everything here was tested with stand-ins (stand-in sound card and keyer, stand-in serial
port and HID device, stand-in Meshtastic, Loom and MeshCore radios).
