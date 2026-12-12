// Short guides in plain words, with a picture each (ui/GuidePicture.svelte), shown under Help and printable.
// Each paragraph is one piece of text for translation. Keep them for someone who has never used a radio, and say only
// what is true in general: no medical advice, nothing that depends on one make of radio.
export type Guide = { id: string; title: string; summary: string; paras: string[] }

export const GUIDES: Guide[] = [
  {
    id: 'mesh', title: 'What is a mesh radio?', summary: 'Small radios that pass text messages along, with no phones, internet or cell towers.',
    paras: [
      'A mesh radio is a small radio that sends short text messages to other radios like it. It needs no phone signal, no internet and no cell tower.',
      'Each radio passes messages on for the others. A message can hop from radio to radio, so it can reach someone farther away than one radio could reach on its own.',
      'How far a radio reaches depends on what is in the way. Up high and in the open it reaches much farther than indoors, in a valley or behind hills, trees and buildings.',
      'Messages are short, like a text message, and can take a few seconds or a minute to arrive. A mesh radio is not a phone: you cannot call anyone with it.',
      'MeshFu shows your messages, the radios it hears and where they are on a map. Your radio connects to MeshFu by a cable, by Bluetooth or over your home network.',
      'Messages on a private channel can be read only by radios that have that channel\'s key. Messages on an open channel can be read by anyone nearby with a radio like yours.',
    ],
  },
  {
    id: 'first', title: 'Your first message', summary: 'Send a message and see whether it arrived.',
    paras: [
      'Check that your radio is on and charged, and that MeshFu shows it as connected at the top of the page.',
      'Open the Inbox and choose a conversation: a channel your group shares, or one person.',
      'Type a short message and press Send. Short messages travel best.',
      'A mark under your message shows how it is going. One check mark means your radio sent it. For a message to one person, two check marks mean their radio received it.',
      'If nobody answers, try again from higher up or near a window, or ask the other person to check that their radio is on.',
      'To see who can hear you at all, use Who can hear me? under My mesh. It sends a test message marked DRILL.',
    ],
  },
  {
    id: 'checkin', title: 'How to check in', summary: 'Tell the people who care about you that you are all right.',
    paras: [
      'Checking in tells the people who care about you that you are all right. It works from the Safety page, once someone in your household has switched Safety on.',
      'Press I\'m OK to tell your circle you are fine. Press I need help or Pick me up if you need them. Your position goes with it, if MeshFu knows where you are.',
      'Going somewhere? Set a time to check in, such as back by six. If you have not checked in by then, the people you chose are told, with your last known position.',
      'When you are back, press Check in. If you will be late, give yourself more time before the time runs out.',
      'Practice now and then. Practice messages are marked DRILL, so nobody takes them for a real call.',
      'In an emergency, call your local emergency number if your phone works. MeshFu helps you reach your own people when phones do not work.',
    ],
  },
  {
    id: 'power', title: 'What to do when the power is out', summary: 'Stay in touch and stay safe until the power comes back.',
    paras: [
      'Charge what you can while you still have power: phones, radios and power banks.',
      'Make your batteries last: dim phone screens and close apps you do not need. A mesh radio usually uses much less power than a phone.',
      'Check in with your household so everyone knows you are safe, and agree when you will check in next.',
      'Never run a generator, grill, camp stove or charcoal indoors or in a garage, even with the door open. They make carbon monoxide, a gas you cannot see or smell, which can kill. Run a generator outdoors, well away from doors, windows and vents.',
      'Keep fridge and freezer doors closed as much as you can, so food stays cold longer.',
      'Unplug or switch off things that were on when the power went out, so they do not all come on at once when it returns.',
      'Listen for official news on a battery or hand-crank radio if you have one.',
    ],
  },
  {
    id: 'battery', title: 'Charging and batteries', summary: 'Keep your radio ready, and charge it safely.',
    paras: [
      'Charge your radio fully before you need it, and top it up after you use it.',
      'MeshFu shows a radio\'s battery level where the radio reports it. Many radios report it; some do not.',
      'Use the charger and cable that came with the radio, or one made for it.',
      'Do not charge a battery that is swollen, damaged or very hot. Stop using it and keep it away from anything that can burn.',
      'Batteries do not like great heat or cold. In cold weather, keep your radio in an inside pocket. Do not leave it in a hot car.',
      'A charged power bank lets you recharge a radio or a phone away from home. Keep one charged and with you.',
    ],
  },
]
