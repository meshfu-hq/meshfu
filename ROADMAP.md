# Roadmap

Where MeshFu is going. Plans change with what people need: suggest something with **💡 Suggest a feature** in
MeshFu, or open an [issue](https://github.com/arugulax/meshfu/issues/new?template=feature_request.yml).

## Now: 0.98 (testing preview)

Most features work; some bugs remain in less common setups. This preview is out so people can try it while those are
worked out. Version 0.9 stays the release GitHub points to until 1.0.

New since 0.9: full Reticulum, through **MeshFu Loom**, a separate program that MeshFu starts for each Reticulum radio.

- Reticulum over the internet and the local network, not only through a LoRa radio.
- Messages that wait for people who are offline, held by propagation nodes (mailboxes on the network).
- Nomad Network pages and files: read them, and serve your own.
- The same inbox, map, bridges and plugins as Meshtastic and MeshCore.
- Voice calls and voice rooms, with the Loom Voice add-on.

Also in this preview: Meshtastic and MeshCore radios, maps, routes, TAK, plugins and the Handheld radios plugin
(CHIRP). MeshFu Pocket 0.9 and MeshFu RadioHead 0.5.

Why Loom is a separate program, and how to run it on its own: [meshfu.com/loom.html](https://meshfu.com/loom.html).

## 1.0

- Finish the checks with other Reticulum apps: voice calls with Columba on a real phone, MeshChatX's side of a call,
  address cards and paper messages with Sideband, setting up an RNode on a real board.
- Voice notes recorded in the browser that other apps can play (some browsers record a format they do not).
- Fix the bugs people report from 0.98.
- Publish Loom and its add-ons on PyPI, so `pip install meshfu-loom` works.

The full Reticulum plan: [docs/RETICULUM-PLAN.md](docs/RETICULUM-PLAN.md).

## After 1.0: more Reticulum

- File sync between nodes.
- Bulletin boards.
- HF radios and sound-card modems.
- Bluetooth links to Columba phones.
- Reticulum over HTTP.

## Integrated external apps

Some of the best radio software already exists as its own program. MeshFu brings such programs in the way the
Handheld radios plugin brings in CHIRP: the program stays itself, and MeshFu gives it a page, accounts, the map
and the rest of MeshFu. Each one:

- runs as its own program, so one that stalls never stops MeshFu;
- is pinned to a tested version: a weekly job checks for new versions, tests them against MeshFu, and only then
  publishes them;
- updates from the page with one click, checks itself before it is used, and can go back to the version before;
- is off until an administrator switches it on, and keeps its own license.

Planned, roughly in this order:

1. **Hamlib (`rigctld`):** sets a radio's frequency and mode, for hundreds of models. Several of the tools below
   build on it.
2. **Pat (Winlink):** email over radio, used by emergency groups, with Pat's own page inside MeshFu.
3. **JS8Call:** typed chat over HF radio that can pass messages along through other stations, with its messages in
   MeshFu's inbox like any other network's.
4. **WSJT-X (FT8, FT4):** shows on MeshFu's map which bands are open and to where.
5. **rtl_433:** readings from hundreds of wireless sensors (weather stations, thermometers, tire pressure) picked up
   with a cheap SDR receiver, in MeshFu's telemetry charts.
6. **multimon-ng (SAME):** the alert codes NOAA Weather Radio broadcasts, decoded and raised as MeshFu alerts.
7. **SatDump:** weather-satellite pictures received with an SDR and laid over the map, with no internet needed.
8. **OpenWebRX+:** a radio receiver in the browser, with a waterfall and many decoders, as a page MeshFu manages.
9. **Satellite passes (predict or Gpredict):** when the ISS and the amateur satellites pass overhead. The ISS relays
   APRS, which MeshFu already speaks.
10. **Wavelog:** a logbook on the web, so contacts made with any of the above are logged by themselves.

Each keeps its own license and runs beside MeshFu, not inside it.

## Further out

- **Steganography:** a message hidden inside an ordinary-looking picture or text, so that only people who know
  where to look can tell there is a message at all. Off until switched on, and never on amateur radio bands, whose
  rules forbid hiding what a message means.

## MeshFu Pocket

- Maps and simple navigation.
- More of the Meshtastic app's settings on the reader itself.

## MeshFu RadioHead

- Proven on more Raspberry Pi models and radio sticks.
