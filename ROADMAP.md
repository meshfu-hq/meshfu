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

## Integrated external apps

Some of the best radio software already exists as its own program. MeshFu brings such programs in the way the
Handheld radios plugin brings in CHIRP: the program stays itself, and MeshFu gives it a page, accounts, the map
and the rest of MeshFu. Each one:

- runs in a separate process, so a program that stalls never stops MeshFu;
- is pinned to a tested version: a weekly job checks for new versions, tests them against MeshFu, and only then
  publishes them;
- updates from the page with one click, tests itself before it is used, and can go back to the version before;
- is off until an administrator switches it on, and keeps its own license.

Planned:

- **SDR analysis plugins:** spectrum and waterfall views, signal measurement and decoding through established SDR
  tools, for people who want to see what is on the air.
- **More amateur radio tools for data:** logging, propagation and band conditions, and analysis of what MeshFu
  hears over time, with the data easy to export.

## MeshFu Pocket

- Maps and simple navigation.
- More of the Meshtastic app's settings on the reader itself.

## MeshFu RadioHead

- Proven on more Raspberry Pi models and radio sticks.
