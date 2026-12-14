# The lock on contacts and history

An optional passphrase locks contacts and the message history kept on a MeshFu server. It is off at first. An
administrator enables it under **Settings → History → Lock**.

## What it locks, and what it does not

Locked: the words of every kept message, and each contact's name, notes, phone numbers, email addresses, call signs
and Reticulum addresses. While the lock is on, the raw bytes of the packets that carried messages are not kept,
because they hold the words too.

Not locked, so that MeshFu keeps working while it is locked: who sent a message, when, on which radio and channel, how
it traveled and whether it was delivered; the contact dates (the days you were in touch); nodes and their names,
positions and readings; channel keys and everything else in the database. Emergency reports (MECP incidents) keep
their codes and words readable, so they can be answered while it is locked.

## Locked and unlocked

- **Unlocked:** everything reads as before. What is kept is locked on disk as it is written.
- **Locked:** the page shows "🔒 Locked" in place of a message's words and a contact's name. Messages that arrive
  are kept, sealed, and can be read once it is unlocked. While locked, the words cannot be searched (search by
  person, channel, date or route still works), history and contacts cannot be exported, contacts cannot be added or
  changed, and plugins asking for kept messages are refused with the reason. Messages still arrive and go out,
  bridges, web hooks and alerts still see a message's words as it arrives, and plugins still get live messages.
- It locks again by hand (**Lock now**), after the chosen time without anyone reading or changing anything on
  MeshFu's page (1 hour at first; "Manual only" is a choice), and whenever MeshFu restarts.
- Only an administrator unlocks it, with the passphrase or the recovery key. After five wrong tries in a minute it
  waits a minute. Each unlock, lock and wrong try is in the activity log.

## The passphrase and the recovery key

When the lock is enabled, MeshFu shows a recovery key once, to download or print. With it, the lock can be opened
and a new passphrase set if the passphrase is lost. **If both are lost, the locked contacts and history are gone for
good.** Nobody can open them. A new recovery key can be made at any time; the old one then stops working.

Exported files (history as CSV or JSON, contacts as CSV or vCard) are plain text, also while the lock is on.

## How it is done

Only well-known methods, from the Python cryptography package (version 47 or newer):

- A master secret of 32 random bytes is kept only wrapped: once under a key made from the passphrase and once under
  the recovery key (scrypt with n=2^15, r=8, p=1, then AES-256-GCM).
- From the master secret, HKDF-SHA256 makes an X25519 key pair and a data key.
- A value written while unlocked is encrypted with the data key (AES-256-GCM). In the database it reads
  `mfl1:k:` followed by base64 of the nonce and the ciphertext.
- A value written while locked is sealed to the public key with HPKE (RFC 9180, base mode: DHKEM(X25519,
  HKDF-SHA256), HKDF-SHA256, AES-256-GCM): `mfl1:s:` followed by base64. Only the private key, made from the master
  secret, opens it. At the next unlock it is written again with the data key.
- Each value is bound to its column, so a value cannot be moved to another column unnoticed.
- A stored value counts as locked only when it opens with the lock's keys; text that merely begins like a locked
  value (`mfl1:`) is plain text.
- The master secret, the private key and the data key are held only in the server's memory, from an unlock to the
  next lock.
- When the lock is enabled, the database file is rewritten (VACUUM) and its write-ahead log emptied, so no plain
  copy is left in their free space; SQLite's secure delete is on from then on.

Disabling it writes everything back as plain text.

## The API

`GET /api/lock` (anyone signed in), and for administrators: `POST /api/lock/setup` `{passphrase, idle_min,
understood: true}` (returns `recovery_key`, once), `POST /api/lock/unlock` `{passphrase}` or `{recovery_key}`,
`POST /api/lock/lock`, `PUT /api/lock` `{idle_min}`, `POST /api/lock/passphrase` `{new, passphrase | recovery_key}`,
`POST /api/lock/recovery` `{passphrase}`, `POST /api/lock/recovery-file` `{recovery_key}` (a text file, nothing
stored), `POST /api/lock/off` `{passphrase | recovery_key}`. Something refused while locked answers 423 with
`"code": "locked"` and the reason. Pages get a `lock` event when it changes.
