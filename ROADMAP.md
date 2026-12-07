# Roadmap

Where MeshFu is going. Plans change with what people need: suggest something with **💡 Suggest a feature** in
MeshFu, or open an [issue](https://github.com/arugulax/meshfu/issues/new?template=feature_request.yml).

## Now: 0.9 (beta)

Meshtastic and MeshCore radios, maps, routes, TAK, plugins, and the Handheld radios plugin (CHIRP). Reticulum over
LoRa, experimental. MeshFu Pocket 0.9 and MeshFu RadioHead 0.5.

## 1.0: full Reticulum

Reticulum beyond LoRa, as a first-class network next to Meshtastic and MeshCore:

- connecting to Reticulum networks over the internet and local networks, not only through a LoRa radio;
- LXMF messaging over any of them, with propagation nodes for people who are offline;
- Nomad Network pages and file transfers;
- the same inbox, map, bridges and plugins as the other networks.

The engine is **MeshFu Loom**, built from MeshChatX. The full plan, including a standalone form for people who want a Reticulum node without the rest of MeshFu:
[docs/RETICULUM-PLAN.md](docs/RETICULUM-PLAN.md).

## Integrated external apps

Some of the best radio software already exists as its own program. MeshFu brings such programs in the way the
Handheld radios plugin brings in CHIRP: the program stays itself, and MeshFu gives it a page, accounts, the map
and the rest of MeshFu. Each one:

- runs in a separate process, so a program that stalls never stops MeshFu;
- is pinned to a tested version: a weekly job checks for new versions, tests them against MeshFu, and only then
  publishes them;
- updates from the page with one click, tests itself before it is used, and can go back to the version before;
- is off until an administrator switches it on, and keeps its own license.

Planned, roughly in this order:

1. **Hamlib (`rigctld`):** control of a radio's frequency and mode for hundreds of models; several of the tools
   below build on it.
2. **Pat (Winlink):** email over radio, used by emergency groups, with Pat's own web interface and API inside MeshFu.
3. **JS8Call:** keyboard chat and store-and-forward relaying over HF, with its messages in MeshFu's inbox like any
   other network's.
4. **WSJT-X (FT8, FT4):** decodes and band activity on MeshFu's map, showing which bands are open and to where.
5. **rtl_433:** hundreds of wireless sensors (weather stations, temperature, tire pressure) decoded with a cheap SDR,
   their readings in MeshFu's telemetry charts.
6. **multimon-ng (SAME):** the alert codes NOAA Weather Radio broadcasts, decoded and raised as MeshFu alerts.
7. **SatDump:** weather-satellite pictures (NOAA, Meteor) received with an SDR and laid over the map, with no
   internet needed.
8. **OpenWebRX+:** a browser SDR receiver with many decoders: spectrum, waterfall and signal analysis as a
   MeshFu-managed receiver page.
9. **Satellite passes (predict or Gpredict):** when the ISS and the amateur satellites pass overhead; the ISS
   relays APRS, which MeshFu already speaks.
10. **Wavelog:** a web logbook, so contacts made with any of the above are logged by themselves.

Each keeps its own license and runs beside MeshFu, not inside it.

## MeshFu Pocket

- Maps and simple navigation.
- More of the Meshtastic app's settings on the reader itself.

## MeshFu RadioHead

- Proven on more Raspberry Pi models and radio sticks.
