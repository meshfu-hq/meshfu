// What a radio's settings do, in plain words: the "?" beside each setting on a radio's Settings tab (ui/Hint.svelte).
// Keyed by the kind of radio, then by the setting's key as its driver names it. A driver may also give a setting its
// own `help`, which is used first. Keep each to a sentence or two, for someone who knows nothing about radios, and
// say only what is true of every firmware version: where it depends, say what to check instead.
export const SETTING_HELP: Record<string, Record<string, string>> = {
  meshtastic: {
    long_name: 'The name other people see for this radio. Use something they will recognize, such as your name or your place.',
    short_name: 'A nickname of up to four letters, shown where there is little room, such as on a radio\'s small screen and on the map.',
    'lora.region': 'Which country\'s radio rules this radio follows. It must be set to where you are: it decides the frequencies the radio may use.',
    'lora.use_preset': 'Use one of the ready-made speed and range settings instead of setting each part by hand. Leave it on unless your group agreed otherwise.',
    'lora.modem_preset': 'The speed and range everybody on the mesh shares. Radios hear each other only when they use the same one. Long Fast is the usual choice.',
    'lora.hop_limit': 'How many times other radios may pass your messages on. A higher number reaches farther but makes the mesh busier; 3 is the usual setting.',
    'lora.tx_enabled': 'Whether this radio may transmit at all. When off, it only listens.',
    'lora.tx_power': 'How strongly the radio transmits, in dBm. 0 means the highest power allowed in your region.',
    'lora.channel_num': 'Which frequency slot the radio uses within your region. Every radio that should hear this one needs the same slot; 0 lets the radio work it out from the channel name.',
    'lora.ignore_mqtt': 'Leave out messages that came through the internet (MQTT) instead of over the air.',
    'lora.ok_to_mqtt': 'Lets other radios pass your messages on to the internet (MQTT). Off keeps them on the air only.',
    'device.role': 'What this radio does on the mesh. Client suits a radio you carry or keep at home; Router and Repeater are for radios placed high up to pass messages on for everyone.',
    'device.node_info_broadcast_secs': 'How often the radio tells others its name and its key, in seconds. Others need the key to send it private messages.',
    'device.rebroadcast_mode': 'Which messages this radio passes on for others. All is the usual choice.',
    'position.position_broadcast_secs': 'How often the radio sends its position, in seconds. Less often saves battery and air time.',
    'position.gps_mode': 'Whether the radio\'s GPS is in use. Not present means the radio has none.',
    'position.fixed_position': 'Use a set position instead of the GPS, for a radio that never moves.',
    'position.position_broadcast_smart_enabled': 'Sends the position sooner when the radio has moved far enough, and less often while it stays put.',
    'power.is_power_saving': 'Saves battery by letting the radio sleep between tasks. It may then be slower to answer a phone or show its screen.',
    'power.on_battery_shutdown_after_secs': 'Turns the radio off after this many seconds on battery once outside power is gone. 0 never turns it off.',
    'bluetooth.enabled': 'Lets a phone connect to this radio by Bluetooth.',
    'bluetooth.mode': 'How a phone pairs with the radio: with a random PIN shown on its screen, a fixed PIN, or no PIN.',
    'bluetooth.fixed_pin': 'The PIN a phone types to pair with this radio, when the pairing mode uses a fixed PIN.',
    'network.wifi_enabled': 'Connects the radio to a Wi-Fi network. On many radios, Bluetooth stops while Wi-Fi is on.',
    'network.wifi_ssid': 'The name of the Wi-Fi network the radio joins.',
    'display.screen_on_secs': 'How long the radio\'s screen stays on after a button press, in seconds.',
    'mqtt.enabled': 'Connects this radio to an internet server (MQTT) to pass messages between the air and the internet. Off keeps it on the air only.',
  },
  demo: {                         // the stand-in radio of the demo
    name: 'The name other people see for this radio. Use something they will recognize, such as your name or your place.',
  },
  meshcore: {
    name: 'The name other people see for this radio. Use something they will recognize.',
    ble_pin: 'The PIN a phone types to pair with this radio by Bluetooth.',
    radio_freq: 'The frequency the radio uses. Every radio that should hear this one needs the same frequency, bandwidth, spreading factor and coding rate.',
    radio_bw: 'How wide a slice of the airwaves the radio uses. Radios hear each other only when they match.',
    radio_sf: 'The trade-off between range and speed: a higher number reaches farther but sends more slowly. Radios hear each other only when they match.',
    radio_cr: 'How much extra the radio sends to correct errors. Radios that should hear each other use the same.',
    tx_power: 'How strongly the radio transmits, in dBm. Stay within what your region allows.',
    repeat: 'Whether this radio passes on messages for others. Usually on only for radios placed high up as repeaters.',
    adv_lat: 'The latitude this radio tells others it is at, in degrees.',
    adv_lon: 'The longitude this radio tells others it is at, in degrees.',
  },
}

/** The plain explanation for one of a radio's settings, or '' when there is none yet. */
export function settingHelp(protocol: string | undefined, s: { key: string; help?: string }): string {
  return s.help || (protocol && SETTING_HELP[protocol]?.[s.key]) || ''
}
