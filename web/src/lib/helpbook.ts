// The help book: what to do when something does not work, by subject, shown under Help and searched there. It is
// part of the page, so it is there with no internet. The guides for beginners (lib/guides.ts) are its first section.
//
// Each paragraph is one piece of text for translation, written for someone who is not a radio person, with the names
// exactly as the page shows them. Say only what is true whatever the make of radio, or name the kind it is true of.
// A command to type is { code: '...' }: it is shown as it is and never translated.
// a paragraph, a block of code, or the table of every variable (ui/VariableTable.svelte, the server's list)
export type HelpItem = string | { code: string } | { variables: true }
export type HelpTopic = { id: string; title: string; paras: HelpItem[] }
export type HelpSection = { id: string; icon: string; title: string; summary: string; topics: HelpTopic[] }

export const HELP: HelpSection[] = [
  {
    id: 'radio', icon: '📻', title: 'A radio will not connect', summary: 'Cable, Bluetooth and network connections between MeshFu and a radio.',
    topics: [
      {
        id: 'radio-states', title: 'What the words beside a radio mean',
        paras: [
          'Each radio has a button at the top of the page with a small light. Press it to see how the radio is doing.',
          'Connected means MeshFu and the radio are talking. Connecting… means MeshFu is trying, and it keeps trying by itself.',
          'Disconnected means MeshFu is not connected to the radio; connect it again from the same button. Error means something stopped the connection, and the words beside it say what.',
          'Linked, nothing heard yet means the radio is connected but has heard no other radio. That is a matter of radio reach, not of the connection: see Connected, but nothing is heard.',
        ],
      },
      {
        id: 'radio-usb', title: 'A radio on a USB cable is not found',
        paras: [
          'Plug the radio into the computer that runs MeshFu, not into the phone or laptop you are reading this on.',
          'Use a cable that carries data. Many USB cables only charge: with one of those the radio lights up, but the computer never sees it.',
          'Open Radios and look under Add radio. If the list says No USB radios found on the server, the computer does not see the radio: try another cable and another USB port, and check that the radio is switched on.',
          "Only one program can use a radio's cable at a time. Close any other program that talks to the radio, such as its maker's own app or a flashing tool, then connect again.",
          'If MeshFu runs in a container, the container must be given the radio. Settings, Server, Devices check shows which serial ports MeshFu can open, and says what to do about one it cannot.',
        ],
      },
      {
        id: 'radio-bluetooth', title: 'A radio over Bluetooth will not pair or connect',
        paras: [
          "Bluetooth here is the Bluetooth of the computer that runs MeshFu, not your phone's. The radio must be within a few meters of that computer.",
          'A radio must be paired before it can be added. Open Radios, pair it under Bluetooth, then add it under Add radio.',
          'Most radios accept one Bluetooth connection at a time. If the radio is connected to an app on a phone, disconnect it there first.',
          "If pairing asks for a code, it is the one shown on the radio's screen, or the fixed code given in the radio's own instructions.",
          'If no radio is found, check that Bluetooth is switched on in the radio and that the computer has a Bluetooth adapter. Settings, Server, Devices check says whether MeshFu can use it.',
        ],
      },
      {
        id: 'radio-network', title: 'A radio on Wi-Fi or Ethernet will not connect',
        paras: [
          'A radio with Wi-Fi or Ethernet is added by its address. The radio and the computer that runs MeshFu must be on the same network, or on networks that can reach each other.',
          'If it worked and then stopped, the radio may have been given a new address. Give the radio a fixed address in your router, or add it again with its new address.',
          "Many radios switch their Wi-Fi off to save power, or while Bluetooth is in use. Check the radio's own network settings.",
          'A firewall between the two can block the connection. Meshtastic radios listen on port 4403.',
        ],
      },
      {
        id: 'radio-drops', title: 'A radio connects, then drops',
        paras: [
          "MeshFu connects again by itself. A minute of Connecting… after you change a radio's settings is normal: many radios restart to apply them.",
          'Drops on a cable are most often the cable, a loose plug, or a USB hub that gives too little power. Try a short cable straight into the computer.',
          'Drops over Bluetooth or Wi-Fi are most often distance, walls, or the radio saving power. Move the radio closer, or use a cable.',
          'Monitor, Health lists what looks wrong with each radio.',
        ],
      },
      {
        id: 'radio-silent', title: 'Connected, but nothing is heard',
        paras: [
          'Check the antenna first. A radio should never transmit without its antenna: it reaches nowhere and can be damaged.',
          'Radios hear each other only when they use the same region, the same radio settings and the same channel. A Meshtastic radio whose region has not been set does not transmit at all.',
          'There may simply be nobody in reach. How far a radio reaches depends on what is in the way: try from higher up, outdoors or beside a window.',
          'My mesh, Who can hear me? sends a test message marked DRILL and shows which radios answered.',
        ],
      },
    ],
  },
  {
    id: 'messages', icon: '💬', title: 'Messages do not arrive', summary: 'What the marks under a message mean, and what to do when one is not delivered.',
    topics: [
      {
        id: 'msg-marks', title: 'The marks under your message',
        paras: [
          '… means the message is waiting for the radio to take it.',
          '✓ means your radio sent it. ✓✓, for a message to one person, means their radio received it.',
          "⏳ means MeshFu is waiting for the other radio's key before it can send a private message.",
          '! means the message was not delivered, or nothing confirms that it was. The reason is written with the mark.',
        ],
      },
      {
        id: 'msg-reasons', title: 'Not delivered: what the reasons mean',
        paras: [
          'No acknowledgement came back, the other node did not answer, or it timed out: the other radio is most likely out of reach or switched off. Try again later, or from higher up.',
          'No route to that node was found: no radio between you and it passed the message on.',
          'The message was too large: shorten it. A mesh message is about as long as a text message.',
          'The radio has used all the airtime it is allowed, or too many messages in a short time: wait a little and send again. Radios limit how much they transmit so that the mesh stays usable for everyone.',
          "The radio has no channel for it: the channel the conversation belongs to is no longer on the radio. Add the channel again under Radios, the radio, Channels and keys.",
          'Not confirmed means the radio never said what became of the message, and it may not have gone out. Check that the radio is connected, then send the message again.',
        ],
      },
      {
        id: 'msg-private', title: 'Private messages and keys',
        paras: [
          "A private message to one person is locked with the key of that person's radio, so your radio needs that key first. Radios tell their keys now and then; a radio you have only just heard may not have told its key yet.",
          'Waiting for its key means MeshFu has asked for the key and will send the message when it arrives. If the key has not arrived within 15 minutes, the message is marked as not delivered.',
          'Where the kind of radio allows it, Request its key in the conversation asks again.',
          "If MeshFu says that a node's key has changed, the node was reset or given new firmware, or someone else is using its name. If you did not expect the change, ask the person in another way before you choose Use the new key. Keep the old key leaves things as they were.",
          'Not delivered: the other node could not read it means that the key your radio holds for that node is not the one the node uses now.',
        ],
      },
      {
        id: 'msg-channel', title: 'Nobody answers on a channel',
        paras: [
          'Everyone on a channel must have the same channel name and the same key. Two channels with the same name and different keys cannot read each other.',
          "A radio's channels are under Radios, the radio, Channels and keys. Compare them on each radio.",
          'The radios must also use the same region and the same radio settings; for Meshtastic, the same preset, such as Long Fast.',
          'If all of that matches, it is a matter of reach: see Reaching farther.',
        ],
      },
      {
        id: 'msg-farther', title: 'Reaching farther',
        paras: [
          'Height matters most. A radio in an upstairs window, on a roof or on a hill reaches many times farther than one on a table indoors.',
          'Hills, buildings and wet trees stop the signal. Radios that can see each other reach farthest.',
          'A better antenna, outdoors and upright, helps more than more power.',
          'A radio placed high between two places passes messages on for both. A message can make only a few hops; raising the hop limit rarely helps, and it makes the mesh busier for everyone.',
          "The Coverage estimate plugin draws where a radio's signal should reach, from the shape of the land.",
        ],
      },
      {
        id: 'msg-slow', title: 'Messages are slow',
        paras: [
          'Mesh radio trades speed for distance. A message can take a few seconds for each hop, and longer when many radios are talking.',
          'Keep messages short, and do not repeat them quickly: each repeat makes the air busier.',
          "Positions, telemetry and other automatic reports use the same air. On a busy mesh, have them sent less often in the radio's settings.",
        ],
      },
    ],
  },
  {
    id: 'variables', icon: '🔤', title: 'Variables in messages', summary: 'Names in braces that MeshFu fills in when a message is sent. One list, the same in quick responses, in Automation rules and wherever a message is written ahead of time.',
    topics: [
      {
        id: 'var-all', title: 'All variables',
        paras: [
          'Every variable there is, in one list. Each works wherever a message is written ahead of time: in quick responses, in the text of an Automation rule, and in plugins that send messages.',
          { variables: true },
          'The variables about where this server is need the server to know its position (the pin at the top of the page) and a list of place names (Admin, Place names).',
          'In a quick response the time, the date and the day are written the way this device writes them. In an Automation rule they are written the way the server writes them: 14:05, 2026-01-31, Saturday.',
          'In an Automation rule, the variables about the other node and the message are about the node or the message that set the rule off.',
          "A rule gets the variables Automation is allowed to read. Where this server is, and how far away a node is, need Automation to have the server location permission (Plugin manager).",
        ],
      },
      {
        id: 'var-how', title: 'How variables work',
        paras: [
          'A variable is a name in braces, such as {node} or {time}. When the message is sent, MeshFu puts the value in its place. Angle brackets work too, <node>, and capital letters do not matter.',
          'The same variables work everywhere a message is written ahead of time: in quick responses (Settings, Quick responses) and in the text of an Automation rule. The whole list is on the page All variables.',
          'A quick response is filled in when you insert it, so you see the result and can change it before you send. It takes its values from the message you are replying to; with no reply chosen, from the last message received in that conversation.',
          'A variable that has no value where it is used is filled with a question mark, and MeshFu says which one. The signal of a message you sent yourself is an example: it was never received here.',
          'A name in braces that is not on the list is left as you wrote it.',
          'Example: the quick response "Heard you, {node}: {hops}, {snr}. I am in {municipality}." is sent as "Heard you, Alex: 2 hops, -7.5 dB. I am in Springfield."',
        ],
      },
    ],
  },
  {
    id: 'map', icon: '🗺️', title: 'The map and positions', summary: 'An empty map, a node that is missing, and what the lines on the map mean.',
    topics: [
      {
        id: 'map-empty', title: 'The map is gray or empty',
        paras: [
          'The pictures of the map come from a map source, through this server. The server keeps every piece it has shown, so places someone has looked at still show without the internet.',
          'Without the internet, places nobody has looked at stay gray. Under Map layers an administrator can fetch a whole area ahead of time, where the source allows it.',
          "If the map's Layers panel says None configured under Base map, no base map has been set up yet: add one under Map layers.",
          'While MeshFu is dark, online maps stop. The pieces already kept still show.',
        ],
      },
      {
        id: 'map-missing', title: 'A node is not on the map',
        paras: [
          'A node is on the map only if it tells its position. Many nodes have no GPS, or have position sharing disabled.',
          "Some nodes tell their position only on a private channel, and some tell a rounded one. A rounded position is drawn as an area that the node is somewhere inside: enable Areas of approximate positions in the map's Layers panel.",
          'Check the filters: the map shows only the nodes that pass them. They are in Settings, under Map and node filtering.',
          "A position can be old. The node's popup says when it was told.",
        ],
      },
      {
        id: 'map-path', title: 'The line drawn when you click a node',
        paras: [
          "When you click a node, the map draws its path: a line through the places the node reported being, from the oldest to the newest, over the length of time chosen in the Layers panel beside Movement paths (24 hours to begin with).",
          'The line shows where the node has been. It is not a radio link and not a route to the node. It stays until you click another node.',
          'A node that shares a rounded position draws a path between the centers of the areas it was in, so the line can end a few kilometers from where the node really was.',
          'Movement paths in the Layers panel keeps paths on the map all the time, for the nodes you track or for every node.',
        ],
      },
      {
        id: 'map-looks', title: 'Day and night maps',
        paras: [
          'The Day | Night switch beside Layers changes the map between its day look and its night look. The rest of the page keeps its own light or dark colors.',
          'Open Layers to set the look of the side shown: its base map and its colors. Normal is the base map as its maker draws it; Dimmed, Dark gray, Red night vision and Inverted are for the dark. Dark gray is the easiest to read at night; Red night vision keeps your eyes used to the dark. Each side keeps its own choice.',
          'Adjust the day look or Adjust the night look sets the details of that side: on a base map drawn from data, the colors and strength of water, roads and place names; on a picture base map (topo, satellite), brightness and contrast. Changes are kept on this device. Reset puts the side back as it comes.',
          'Contour lines have their color and strength in their own group under On the map, beside the contour layers: the lines, and the heights on them with nothing, an outline or a box behind them. They are set for the side shown, so day and night each keep theirs. Calculated contour colors puts them back as they come.',
          'Tick Switch day and night with this device\'s light and dark setting to have the map follow the phone or computer by itself.',
          'Under On the map, open a group to choose what is drawn. Places opens as a tree: tick a whole kind of place, or open it and tick single layers.',
        ],
      },
    ],
  },
  {
    id: 'nodes', icon: '🛰️', title: 'Managing your nodes', summary: 'The Node manager, changing a node\'s settings over the air, asking a node where it is, and sensor limits.',
    topics: [
      {
        id: 'nodes-manager', title: 'The Node manager',
        paras: [
          'Network, Node manager lists your nodes with what needs a look first: not heard for a while, a low battery, a weak signal, or no position. Set how many hours count as not heard and which battery level counts as low at the top.',
          'It starts with your Personal and Team nodes. Mark a node as Personal or Team in its details: click its name on the map or anywhere it is shown. Choose Every node heard to see all of them.',
          'Battery says Powered when a node runs on outside power. Firmware says not reported for Meshtastic nodes: they do not send their firmware version by themselves.',
          'Click a row to open the node\'s details.',
        ],
      },
      {
        id: 'nodes-admin-key', title: 'Letting MeshFu change a node\'s settings',
        paras: [
          'A Meshtastic node takes settings over the air only from a radio it trusts. It trusts a radio whose public key is in its list of admin keys.',
          'To add the key: connect to the node with the Meshtastic app, open Settings, Security, and paste the public key of the radio connected to MeshFu as an Admin key. A node can hold three. Save, and the node restarts.',
          'The key to paste is shown in Network, Node manager, under Admin key to put on your nodes, with a Copy button (administrators only). It is the public key of the radio connected to MeshFu.',
          'Leave Managed remotely off until you have seen a change made from MeshFu work. With it on, the node takes changes only from its admin keys, and a mistake can lock you out of it.',
          'Changing settings over the air needs the admin role in MeshFu, and every change is written to the audit log.',
        ],
      },
      {
        id: 'nodes-remote', title: 'Changing one node\'s settings',
        paras: [
          'Open the node\'s details and go to Remote settings. Choose a section, then Load. MeshFu asks the node over the air; the answer can take up to a minute, and Asking the node shows while it waits.',
          'Change what you need and choose Save to node. Only the settings you changed are sent. When the node confirms, the page says what was saved.',
          'The Position section holds the node\'s position settings: how often it sends its position, smart position, a fixed position. It does not ask where the node is; see Asking a node where it is.',
          'Restart asks the node to restart in five seconds. The page says when the node confirmed it.',
          'If the page says the node did not answer, it does not list this radio\'s key as an admin key, or its answer was lost: try again. If it says the node refused, add the key again on the node, or wait a minute and try again. If it says a relay passed the request on but the node has not confirmed it, the change may still arrive.',
          'The radio and security sections can cut a node off the mesh or lock this radio out of it. Change them one node at a time, and only when you can reach the node by hand if something goes wrong.',
        ],
      },
      {
        id: 'nodes-bulk', title: 'Changing several nodes at once',
        paras: [
          'In the Node manager, tick the nodes to change (administrators see the boxes), then choose Change chosen nodes. The nodes must be on the same radio.',
          'Choose a section and Read settings: they are read from the first chosen node that answers. Change what you need and choose Write: only the settings you changed are sent, to each node in turn, and each node\'s result is listed.',
          'Restart all asks each chosen node to restart, one at a time.',
          'The radio and security sections are not offered here: a wrong value there could cut many nodes off at once.',
        ],
      },
      {
        id: 'nodes-ask', title: 'Asking a node where it is, and for its readings',
        paras: [
          'Open the node\'s details and choose Request position, or one of the readings. The answer appears on the map or in the details, usually within a minute.',
          'A node answers a position request only on a channel where it shares its position. MeshFu asks on the channel where the node has shared its position most precisely.',
          'If the page says the node received the request but sent nothing back, the node shares its position on no channel it was asked on, or it has no position, or it does not have that reading. Its last position is still shown on the map and in its details.',
          'A node with a fixed position always reports the same place: the one set on it, not where it is now.',
          'Nodes answer a few requests a minute at most. If the page says to try again in some seconds, wait that long.',
        ],
      },
      {
        id: 'nodes-meshcore', title: 'MeshCore repeaters and room servers',
        paras: [
          'A MeshCore repeater or room server is managed with a password instead of a key. Open its details: administrators sign in there with its admin password, then can ask for its status and neighbors and send it commands.',
          'The password is not kept: sign in again each time.',
        ],
      },
      {
        id: 'nodes-sensors', title: 'Sensor readings and limits',
        paras: [
          'Network, Sensor manager lists the readings nodes send from their sensors: temperature, humidity, pressure, power, air quality and light, and wireless sensors when a receiver is set up. A node\'s own battery and signal are in the Node manager.',
          'Click a reading to see it over the period chosen at the top.',
          'Choose Limit beside a reading to be alerted when it goes below or above a value, for that node or for every node. MeshFu checks every two minutes and alerts once when the reading crosses the limit, and again only after it has come back. The alerts are under Settings, Upkeep and alerts.',
        ],
      },
    ],
  },
  {
    id: 'location', icon: '📍', title: 'Where the server is', summary: "The server's own position: where it comes from, and what to do when it is missing or wrong.",
    topics: [
      {
        id: 'loc-none', title: 'MeshFu does not know where it is',
        paras: [
          "Press the pin at the top of the page to open Server location. It lists where a position can come from: a GPS receiver, a cellular modem, a radio's own GPS, the browser of a device, or a fixed place that you set.",
          'For a server that stays in one place, set a fixed place. It needs no GPS and never goes stale.',
          'The sources are tried in the order shown, and the first one with a fresh position is used.',
          "Distances, the Municipalities page, quick responses that name where you are and some radios need the server's position.",
        ],
      },
      {
        id: 'loc-gps', title: 'A GPS receiver gives no position',
        paras: [
          'A GPS receiver needs a view of the sky. Indoors it may never find its position, and the first one after switching on can take several minutes even outdoors.',
          'MeshFu reads the receiver through the gpsd service of the computer. Settings, Server, Devices check says whether gpsd answers, and whether it answers but has no receiver giving positions.',
          'If MeshFu runs in a container, gpsd must accept connections from the container. The container guide that comes with MeshFu (docs/CONTAINER.md) has the steps.',
        ],
      },
      {
        id: 'loc-browser', title: "Using the position of this phone or computer",
        paras: [
          'A browser gives its position only to a page opened with https, and only after you allow it. If the address of this page starts with http, ask your administrator to enable https.',
          "If you once answered Block, the browser does not ask again: allow location for this site in the browser's site settings.",
        ],
      },
      {
        id: 'loc-radio', title: 'A radio or a plugin is waiting for a position',
        paras: [
          'Some radios must be told where the server is. The Aircraft and ships plugin, for example, uses it to ask an online service what is nearby.',
          "In Server location, under Radios, press Keep updated for that radio. From then on MeshFu tells it the server's position whenever the position changes.",
        ],
      },
      {
        id: 'loc-municipality', title: 'The municipality named is the neighboring one',
        paras: [
          'Without boundaries, MeshFu names the place whose center is nearest, which near a boundary can be the neighboring municipality.',
          "An administrator can fetch an administrative division's boundaries under Admin, Place names, Municipal boundaries. After that a position is named for the municipality it is inside.",
          'Boundaries can be fetched for the administrative divisions of the United States.',
        ],
      },
    ],
  },
  {
    id: 'reach', icon: '📱', title: 'Opening MeshFu from a phone or another computer', summary: 'The address, the certificate warning, the home screen and signing in.',
    topics: [
      {
        id: 'reach-open', title: 'The page does not open',
        paras: [
          'Your device must be on the same network as the computer that runs MeshFu, or on one that can reach it. A phone on mobile data cannot reach a server at home unless that was set up on purpose.',
          "Use the server's address with its port, for example https://192.168.1.20:8200/. The address is the server's own, as your router shows it.",
          "If the page opened before and does not now, check that the server is switched on, that MeshFu is running, and that the server's address has not changed.",
        ],
      },
      {
        id: 'reach-certificate', title: 'The browser warns that the connection is not private',
        paras: [
          'MeshFu can make its own certificate, so that the page can use https on your own network. Browsers do not know that certificate, so they warn the first time. On your own network, choose to continue; the choice is often under Advanced.',
          "https matters: without it a browser will not give a page the device's position or its microphone, and will not install the page as an app.",
        ],
      },
      {
        id: 'reach-install', title: "Put MeshFu on a phone's home screen",
        paras: [
          "Open MeshFu in the phone's browser with https, then choose Add to Home screen or Install app in the browser's menu.",
          'It then opens like an app. If the server cannot be reached it still opens, and says so.',
        ],
      },
      {
        id: 'reach-signin', title: 'You cannot sign in',
        paras: [
          'Check the name and the password, capital letters included.',
          'An administrator adds accounts under Admin, Accounts.',
          'If no administrator can sign in, run this on the server itself. It gives a one-time code to sign in with.',
          { code: 'meshfu break-glass' },
          'If MeshFu runs in a container named meshfu, the same command is run inside it.',
          { code: 'docker exec -it meshfu meshfu break-glass' },
        ],
      },
      {
        id: 'reach-stale', title: 'The page looks out of date after an update',
        paras: [
          'Reload the page. A phone that has MeshFu on its home screen may need the app closed and opened again.',
        ],
      },
    ],
  },
  {
    id: 'offline', icon: '🌑', title: 'Without the internet', summary: 'What keeps working, what to fetch ahead of time, and going dark.',
    topics: [
      {
        id: 'off-works', title: 'What works with no internet',
        paras: [
          'Everything on the mesh works: messages, positions, the pieces of the map the server has kept, place names, this help, and every plugin that does not say it fetches from the internet.',
          'What stops is what reaches outside: weather, map pieces not yet kept, online sources of aircraft and ships, web hooks and the like.',
        ],
      },
      {
        id: 'off-prepare', title: 'What to fetch while you have the internet',
        paras: [
          'The map of your area, under Map Settings: Download a region keeps a full base map of an administrative district or of the area the map shows, at every zoom level, as a light and a dark base map that need no internet. Check the size first: a state such as Vermont is about 65 MB with streets and paths, 130 MB with every building.',
          'Some map sources, such as the OpenStreetMap tile servers, may not be downloaded ahead by their terms; what you have looked at is still kept and shown without the internet.',
          "Place names and your administrative division's municipal boundaries, under Admin, Place names.",
          "Contour lines and Places for your administrative division, on those plugins' pages.",
          'The translation models for the languages you need, on the Translation page.',
          'The elevation data for Coverage estimate, which it fetches once for each area.',
        ],
      },
      {
        id: 'off-dark', title: 'Going dark',
        paras: [
          'Go dark, at the top of the page, is for when you must not transmit or reach outside. Every radio is disconnected, and told to stop transmitting where its firmware allows.',
          'Weather, online maps, web hooks and the TAK gateway stop. Scheduled and automatic messages are skipped, not saved up.',
          'MeshFu stays dark, even after a restart, until someone chooses Go live.',
        ],
      },
      {
        id: 'off-downloads', title: 'Fetching from the internet does not work',
        paras: [
          'The server fetches, not your phone: it is the server that needs the internet.',
          'Nothing is fetched while MeshFu is dark.',
          'If fetching fails, the message says why. Try again later: the service may be busy or down.',
        ],
      },
    ],
  },
  {
    id: 'devices', icon: '🔌', title: 'Printers, GPS and other devices', summary: 'What the computer that runs MeshFu lets it use.',
    topics: [
      {
        id: 'dev-check', title: 'See what MeshFu can reach',
        paras: [
          'Settings, Server, Devices check lists what MeshFu can reach of the computer it runs on: serial ports, Bluetooth, a cellular modem, printers, the GPS service and Docker. Each line says what is wrong, if anything, and what to do.',
          'Press Check now after you change something.',
        ],
      },
      {
        id: 'dev-container', title: 'MeshFu in a container',
        paras: [
          'A container sees only what it is given. USB radios, the Bluetooth service, the printing service and the GPS service each need a line in the way the container is started.',
          'The container guide that comes with MeshFu (docs/CONTAINER.md) lists the lines for each.',
        ],
      },
      {
        id: 'dev-print', title: 'Printing does not work',
        paras: [
          'Guides, plans and maps print from your browser, on any printer your own device can use. If the print window does not open, allow pop-ups for MeshFu and try again.',
          "A page that offers the server's printer uses the printers set up on the server. Devices check lists the ones MeshFu can see.",
        ],
      },
    ],
  },
  {
    id: 'server', icon: '🛡️', title: 'Server maintenance', summary: 'Backups, plugins that do not show, and the health of the server.',
    topics: [
      {
        id: 'srv-backup', title: 'Back up and restore',
        paras: [
          'Admin, Server backup, Download backup gives one file with the database, the key that encrypts stored secrets, the installed plugins and the radio backups.',
          'The file contains keys and password hashes: protect it like a key.',
          'To restore, stop the server and run this on it.',
          { code: 'meshfu restore FILE' },
          "A radio's own settings are saved and put back under Radios, the radio, Backup and restore.",
        ],
      },
      {
        id: 'srv-plugins', title: 'A plugin is missing from the left bar',
        paras: [
          'A plugin shows in the left bar only while it is enabled. Plugin manager lists every installed plugin, enabled or disabled; an administrator enables or disables them.',
          'A radio plugin has no page of its own: it adds a kind of radio under Radios, Add radio.',
        ],
      },
      {
        id: 'srv-health', title: 'Is the server well?',
        paras: [
          'Monitor, Health lists what looks wrong, radio by radio. Monitor, Diagnostics shows the server, its storage and its checks.',
          'The Resources page shows what MeshFu costs the machine: the processor and memory used by the server and by each radio.',
        ],
      },
    ],
  },
]

// More about an official plugin, by its id: what most often trips people up. A plugin's own description is shown
// first (from the plugin itself), so only what it does not say goes here.
export const PLUGIN_HELP: Record<string, HelpItem[]> = {
  takdevices: [
    'TAK devices is the server part of SifuTAK. With it, ATAK, iTAK and WinTAK connect straight to this server. They see each other, the mesh nodes of the radios you select, one chat channel and the drawings on the map.',
    'To connect a device, enable "Let TAK devices connect" and TLS, enter a name for the device and download its connection package. Import the package in the TAK app. Each device gets a package of its own.',
    'For a phone, "Show a QR code" gives a link that works for 15 minutes: scan it, save the file and import it in the TAK app.',
    'With enrollment, under Enrollment, no file with a key is carried to the device: give each device the same enrollment package, add the person, and hand them the one-time password. The TAK app asks for the name and password and gets its certificate itself.',
    'When a device is lost, revoke its certificate under Certificates: it is disconnected and cannot connect again.',
    'Files, photos and data packages that devices send each other pass through this server and are listed under Files. An alert raised in a TAK app, such as a 911 alert, appears under Incidents and is repeated to every device until it is cancelled.',
    'One TAK home at a time: while MeshFu is connected to an external TAK server, under TAK Server, devices cannot connect here, and those that are connected are disconnected. MeshFu asks before that happens. Disconnecting from the external server lets devices connect here again.',
    'SifuTAK is the name for the TAK parts of MeshFu together. They have a box of their own in the left bar and carry the SifuTAK label in the Plugin manager.',
  ],
  takserver: ['While MeshFu is connected to an external TAK server, TAK devices cannot connect to this server. MeshFu asks first if any are connected.'],
  'radio-meshtastic': ['Trouble connecting a radio is covered under A radio will not connect.'],
  'radio-meshcore': ["Only a radio with MeshCore's companion firmware can be added. A repeater or a room server is reached through a companion radio, not connected to directly."],
  'radio-meshtastic-mqtt': ["It needs the broker's address and, on most brokers, a name and a password. The channel's name and key must match the ones the radios use, or the messages cannot be read."],
  'radio-lora-sdr': ['It needs a software-defined radio receiver plugged into the server. One receiver does one job at a time: a second job needs a second receiver.'],
  'radio-same': ['It needs a software-defined radio receiver plugged into the server. One receiver does one job at a time: a second job needs a second receiver.'],
  'radio-sensors': ['It needs a software-defined radio receiver plugged into the server. One receiver does one job at a time: a second job needs a second receiver.'],
  'radio-sms': ['It needs a cellular modem with a SIM card on the server. Settings, Server, Devices check says whether MeshFu can use the modem.'],
  'radio-traffic': [
    'If it says it is waiting for a position, open Server location (the pin at the top of the page) and, under Radios, press Keep updated for this source.',
    'The online sources need the internet and are not used while MeshFu is dark. A decoder on your own network needs neither.',
    "Where a flight comes from and is going is looked up only if you enable that in the source's settings. A ship tells its own destination.",
    'An aircraft stays on the map for 30 minutes after it was last heard. To keep them longer or shorter, choose under Aircraft heard within, beside the map.',
  ],
  contours: [
    "Download the dataset for your administrative division on the Contour lines page, then enable Contour lines in the map's Layers panel.",
    'In each view mode the lines have a color and strength calculated for it: see Day and night maps.',
  ],
  structures: ['Places are fetched one administrative division at a time on the Places page, and then work with no internet. On the map they show as icons or as dots, as you choose on that page.'],
  towns: ["If it names the neighboring municipality, an administrator can fetch your administrative division's boundaries: see The municipality named is the neighboring one."],
  translate: ['A language works only after its model has been fetched, on the Translation page or with this command on the server.', { code: 'meshfu translate fetch es fr' }],
  weather: ['Weather is fetched from public services through this server, so the server needs the internet. It stops while MeshFu is dark.'],
  coverage: ['The first estimate for an area fetches its elevation data, which needs the internet once.'],
  safety: ['Safety works once someone in your household has enabled it. Practice messages are marked DRILL, so nobody takes them for a real call.'],
  handhelds: ["Writing to a radio needs its programming cable plugged into the server and the radio switched on. Read from the radio first, so that the list matches its model."],
  telemetry: ["The page can show your own nodes, your team's, the nodes of the channels you choose, and others you pick."],
  board: ['Nodes on the mesh read and post by sending a direct message to a radio enabled for the board: BB LIST, BB READ and BB POST.'],
}
