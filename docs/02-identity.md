# Identity

## What it is

A user's ID is a **public key**. There are no usernames or accounts and no server that hands out IDs. Whoever holds the private key is that user.

The identity file is a standard **OpenSSH Ed25519 private key**, so the same file also works as an SSH key.

## Decisions

### Storage
- Location: `$HOME/.local/share/glade/`
- Key file mode `0600`, folder mode `0700`.
- Protection uses OpenSSH's own optional passphrase.

### Passphrase policy
- A short PIN of **at least 4 characters** is allowed, with a **UI warning** that it is weak.
- **No passphrase** is possible only as an **explicit opt-in**.

### Adding friends
- By **QR code of the public key**, or by pasting the key. The payload is a `glade:` URI, see [07-contact-qr.md](07-contact-qr.md).

### User ID
- The user ID is the **32-byte Ed25519 public key**. The X25519 key used for encryption is the standard (libsodium) conversion of it, so one key per user is enough everywhere: the QR code, `contacts.json`, the packet's `sender` field and the RNS identity.

### Multiple devices
- The same keys should work on laptop and phone, **synced without a server**.

## Current state in code

- `glade/_mycel/identity.py`
  - `create_identity(pwd)` generates an Ed25519 key and writes it in OpenSSH PEM format. It uses `O_EXCL`, so it never overwrites an existing identity. It enforces the 4-character minimum, and `pwd=None` means no passphrase. Creating a passphrase-protected key needs the `bcrypt` package (in `requirements.txt`).
  - `load_identity(pwd)` reads the OpenSSH key and builds an `RNS.Identity` from it. A wrong passphrase raises `ValueError`. A passphrase given for an unencrypted key, or none for an encrypted one, raises `TypeError`.
  - The RNS identity is built from the **standard Ed25519 to X25519 conversion** (PyNaCl / libsodium): RNS private key = converted X25519 private key + Ed25519 seed. `user_id(identity)` returns the 32-byte Ed25519 public key. RNS's own `get_public_key()` is 64 bytes (X25519 + Ed25519) and is **not** shown or stored anywhere.
- `glade/_mycel/account.py` is the shared, non-UI logic for `run.py` and the TUI: `setup`, `login` (raises `LoginError` for every kind of wrong passphrase), `read_username` (falls back to the device name if `profile.json` is missing), `my_payload`, `add_friend`. Fix things here, not in the front-ends.
- `glade/_mycel/payload.py` encodes and decodes the contact payload and validates keys. `glade/_mycel/qr.py` draws the QR with half-block characters.
- `glade/_mycel/contacts.py` stores contacts in `contacts.json` (mode `0600`, atomic write). Each contact is `{guid: {nickname, key (hex, 32 bytes)}}`. Nicknames are unique. Keys are validated on save.
- `glade/config.py` sets `KEY_PATH` (`~/.local/share/glade`, or `$GLADE_HOME` if set; the tests use this so they never touch real keys).
- The TUI has `setup`, `login`, `menu` (shows the key as text and as a QR code), `add_contact` and `manage_contacts` screens. `run.py` is the CLI with the same flows.

## Open

- **Sync between laptop and phone:** no mechanism chosen. Options:
  - manual export and import by QR or file,
  - a local transfer over Wi-Fi or BLE during pairing,
  - treat the key file as the thing to copy and document the risks.

  Syncing the private key is the hard part, because the key must never pass through a server.
- ~~**QR payload.**~~ Decided: `glade:1:<hex>` with an optional `?n=<nickname>`. Image-file import of a QR is not built yet (paste works).
- ~~**Ed25519 to X25519 derivation.**~~ Decided and applied: the standard conversion. The old HKDF scheme is gone. An identity file made under the old scheme still loads (same Ed25519 key); only the derived X25519 key changes. Contacts saved with the old 64-byte RNS key are rejected by the new validation.
- **Key format on Android.** The Kotlin app must read the same OpenSSH PEM, including passphrase-encrypted ones (bcrypt KDF). Check library support early.
- **Passphrase change and removal.** There is no flow for re-encrypting the key.
- **Lost key.** There is no recovery by design. Say so in the UI.
- **Contact trust.** `identity.fingerprint(key)` (first 128 bits of SHA-256 of the key, in groups of four) is shown at the top of every chat and next to each friend in the CLI, so two people can read it to each other. Warnings for a re-used nickname or a key saved twice are not built (see the plan, M1.5).
- **Contacts file** is plain JSON. Decide whether it needs protection beyond file mode.
