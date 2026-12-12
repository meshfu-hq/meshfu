# The email and SMS gateway

The gateway reaches a contact who is not on a LoRa radio right now: a message from the mesh goes out as an SMS or an
email, and the answer comes back onto the mesh. It is off until an administrator switches it on (Settings → Gateway),
and it goes through radios of its own kinds:

- **SMS**: the SMS plugin, with a cellular modem on the server (ModemManager);
- **email**: the Email plugin, with an ordinary mailbox (SMTP to send, IMAP to read replies). Use a mailbox kept for
  MeshFu. Replies to mail MeshFu sent are always read (their Message-IDs carry a tag made with the mailbox password, so
  they are recognised after a restart too); other mail is read only from the addresses listed in the radio's settings
  and is otherwise left unread. Only the new words of a reply are passed on, not the quoted mail below them.

SMS and email leave the mesh. They cross the phone network or the internet and are not end-to-end encrypted. The page
says so wherever they are chosen, and in every SMS or email conversation.

## Who may use it

Nothing is allowed until an administrator ticks it, contact by contact (Settings → Gateway → Contacts allowed):

| Allowance | Means |
|---|---|
| By SMS | the contact may be reached by SMS through the gateway, and their texts may be passed onto the mesh |
| By email | the same, by email |
| May send from the mesh | the contact's own nodes may use the gateway to reach other contacts |
| Onto the mesh an hour | how many of their messages may be passed onto the mesh in an hour (1 to 60, 6 at first); the rest stay in their SMS or email conversation |

## From the mesh

A direct message to one of the server's radios that starts with `@` and a contact's name:

    @Mom running late, home by six

goes to Mom by SMS if that is allowed and an SMS radio is connected, otherwise by email, as
`Alice (from the mesh): running late, home by six`. The sender gets `Sent to Mom by SMS.` back (this can be switched off),
or why it was not sent: the gateway is not open to them, no contact has that name, more than one does, or the contact
cannot be reached that way now.

## Back onto the mesh

What Mom answers by SMS or email in the next day goes back, as a direct message, to the node that wrote to her:
`Mom (SMS): OK, drive safe`, cut to fit the radio. What an allowed contact sends with no such exchange open goes to the
gateway's channel if one is chosen (a private channel only; if it is removed, re-keyed or opened up, nothing goes to it
until it is chosen again), and otherwise stays in their conversation.

Every message the gateway sends carries the mark "through the gateway" in the conversation and is sent as an automatic
message, so the radios' own limits for automatic messages apply too. Nothing is sent while MeshFu is dark (the radios
are disconnected then, so no mail is read either). Settings → Gateway → Recently lists what went through and what was
held back, and why.

## Through the API

- `GET /api/gateway`: `settings` (`on`, `confirm`, `inbox`), `log`, `ways` (which kinds of gateway radio exist) and each
  contact's `gateway` allowance.
- `PUT /api/gateway` `{on, confirm, inbox: {radio, channel} | null}` (administrators).
- `PUT /api/people/{id}/gateway` `{sms, email, send, limit}` (administrators).
