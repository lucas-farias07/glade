# Plan to finish Glade

M0.5 (QR and CLI) is a priority and runs right after M0, before any networking.

Order is chosen so that each milestone ends with something you can run and test. Wi-Fi over RNS comes first because it is the only network that already has working infrastructure. BLE, LoRa and Android follow, and each reuses the packet and the dedup logic built in the first milestones.

Assumed until you say otherwise: the key switch is applied, and `Basket` stays in `core/`.

## M0. Settle the foundation

Goal: no open structural question before building on top.

- [x] Apply the standard Ed25519 to X25519 conversion. The user ID becomes the 32-byte Ed25519 public key. Update `identity.py`, the menu and `run.py`.
- [x] Decide where models live (`core/` recommended) and move `River` to `river/`.
- [x] Rename or split the `*_model.py` files so the names match what they hold.
- [ ] Commit the work so far (`.gitignore`, docs, packet, tests). Not done on purpose: everything from M0 and M0.5 is in the working tree, uncommitted.

Done when: `unittest` passes, the app starts, and the layout in `05-project-structure.md` matches the tree.

## M0.5. Priority: QR code and a working CLI

Pulled forward on purpose. Adding a friend is the first thing a new user does, so it must work in both front-ends before the chat is built. Nothing here needs the network.

### QR code for the friend key (top priority)

- [x] **Show your own key as a QR code** on the TUI menu screen, under the text key, so a friend can scan it with a phone. Same QR printed by the CLI.
- [x] **Payload:** decide and fix it now, because the phone app must read the same thing. Recommended: a URI such as `glade:<ed25519 public key>` (plus an optional nickname), with a version, so it is not mistaken for other text.
- [x] **Library:** a small pure-Python QR generator (for example `segno`, which can print to a terminal). Render with half-block characters so it stays small. Check it is scannable on both dark and light terminals (quiet zone, inverted colours).
- [x] **Adding a friend by paste:** a terminal has no camera, so `AddContactScreen` and the CLI "Add friend" accept a bare hex key or a `glade:` URI, with the same validation.
- [ ] **Adding a friend from an image file** (next step) and a webcam scan (optional, later). Not built: it needs an image QR decoder, which is a new dependency.
- [x] Depends on M0: the QR must carry the 32-byte Ed25519 key, not the 64-byte RNS key shown today.
- [x] Tests: encode then decode the payload, reject malformed or wrong-length keys.

### Make the CLI (`run.py`) work properly

Found by reading the code and then reproduced before fixing (all five were real; the passphrase bug was worse than described, see below):

- [x] The menu is cosmetic. `input("-> ")` is never stored, and `if input == "1"` compares the built-in function to a string, so it is never true. Add friend, Text friend and Switch username do nothing. Write a real loop that dispatches on the answer.
- [x] Wrong login can crash. Only `ValueError` is caught. `cryptography` raises `TypeError` when a passphrase is given for an unencrypted key, or none is given for an encrypted one. The same gap is in the TUI `login.py`. Also found: creating a passphrase-protected key crashed outright with `Need bcrypt module`, because `bcrypt` was not in `requirements.txt`. Added.
- [x] A missing `profile.json` with an existing identity crashes with `FileNotFoundError`.
- [x] `PROFILE` is defined twice (`run.py` and `ui/constants.py`). Setup, login and the contact flows are written twice (once per front-end).
- [x] **Fix by sharing logic:** move setup, login and "add contact" into one non-UI module (for example in `_mycel/`), and let `run.py` and the TUI both call it. Then a fix lands in both.
- [x] Print the QR and the key after login, and implement "Add friend" with the same validation as the TUI (hex, nickname unique).
- [x] Handle Ctrl+C and Ctrl+D cleanly, with no traceback.
- [x] Smoke test: create identity, log in with a right and a wrong passphrase, add a contact, list contacts, exit. Run it for both front-ends.

Done when: a new user can create an identity, show a scannable QR, add a friend from a pasted key, and do it all identically in the TUI and the CLI, with no crash on a wrong passphrase.

## M1. Chat over Wi-Fi, two laptops (first usable version)

Goal: two people on one LAN can exchange baskets with times sent and received.

1. **Transport interface** in `river/`: `send(packet)`, `on_packet(callback)`, `start()`, `stop()`. Every later network implements it.
2. **`river/rns.py`**: carry `packet.to_bytes()` as the payload of an RNS packet. Remove LXMF from `River` and from `requirements.txt` once nothing uses it.
3. **Store** (`store/`, SQLite): baskets with state, pending queue, seen IDs. Create the file with mode `0600`.
4. **Forager** (`forest/`): the glue.
   - Outgoing: `seal` → store as `PENDING` → send → `SENT` on ack, `TO_RETRY` on failure.
   - Incoming: `parse` → `verify` → dedup by `id` → `open_packet` → store with `received_at` → notify the UI.
   - Retry policy: backoff using `attempt` and `last_attempt_at`, and a limit on attempts.
5. **Discovery**: how a contact's key becomes an RNS destination, and when to announce.
6. **UI**: chat screen per contact, each message showing time sent and time received, pending marker, contact key fingerprint.
7. **QR**: done in M0.5. Here, only show the key fingerprint next to each chat.
8. **RNS on/off switch** with a defined meaning (local-only interfaces versus off). Generate the RNS config from the app so users never edit it.
9. **Tests**: store, dedup, retry, and an in-process test with two Forager instances over a fake transport.

Done when: two laptops on one Wi-Fi network chat, a message to an offline friend stays pending and arrives when they come back, and a duplicate packet shows once. Measure the 10-second target here.

Risk to check first: the RNS payload limit. A packet carries 146 bytes of overhead (header, nonce, Box tag and signature), so the usable text per packet may be near 230 bytes. Decide early between a hard text limit and fragmentation.

## M2. Relay

Goal: a computer forwards packets inside one network without reading them.

- Relay loop: parse → `verify` → check the seen-ID window → check the hop limit → `hopped()` → send on the same network only.
- Seen-ID list with a time window, bounded in size.
- Choose the hop limit and window length (per network).
- A headless relay mode (no TUI) for a spare machine.
- Tests: loop of three relays does not storm, forged packets are dropped, hops stop at the limit.

Done when: A and C cannot hear each other, B relays between them, and each message arrives once.

## M3. Specification and test vectors

Do this before any second implementation exists, so Kotlin has something fixed to build against.

- `docs/` spec of the packet, ID, signature scope, key conversion and the contact QR payload.
- Fixed test vectors (keys, nonce, plaintext → packet bytes, ID) as a JSON file used by both the Python and the Kotlin tests.
- Freeze `VERSION = 1`.

Done when: a second person could implement the packet from the spec alone.

## M4. BLE (Oak)

Goal: nearby devices exchange baskets with no Wi-Fi.

- Decide: bitchat radio layer only, or protocol compatibility too.
- Python side with `bleak` (Linux/BlueZ): advertise, scan, connect, exchange packets, implement the transport interface.
- Fragmentation if the packet does not fit the BLE MTU.
- Relay only BLE traffic over BLE. A device with Wi-Fi and BLE sends its own baskets on both.
- Test with two laptops first, then with the phone in M6.

Done when: two laptops without a shared network exchange baskets, and a third relays them.

## M5. LoRa (Pine)

Goal: long-range exchange through a radio node.

- Pick the hardware and how it connects (serial with `pyserial`, or via the phone).
- The 146-byte overhead is the main problem: LoRa frames are often limited to about 255 bytes. Options: a shorter header for LoRa (for example a short sender hint instead of the full key), fragmentation, or both. Decide with real airtime numbers.
- Duty-cycle limits for your region.
- Relay only LoRa over LoRa.

Done when: two nodes exchange a basket over a real radio link.

## M6. Android app (Kotlin)

Goal: same identity, same packets, on the phone.

- Read the same OpenSSH Ed25519 key (including passphrase-encrypted) and run every test vector from M3.
- Key sync between laptop and phone without a server (QR or local transfer). Decide the method before building it.
- libsodium through lazysodium for the Box and signatures.
- BLE transport (M4 protocol), LoRa through the connected node, Wi-Fi/RNS if feasible. Mobile mode switch.
- Background operation and battery limits.

Done when: laptop and phone, using the same key, exchange baskets over BLE.

## M7. Hardening and release

- Security review of the key handling, file modes, replay window and clock checks.
- Passphrase change flow, and the "no recovery" warning for a lost key.
- Contact key-change warning.
- Packaging for Linux and an APK. README with install steps.
- A longer run with several devices to tune windows and limits.

## Decisions waiting on you

| Needed by | Decision |
|-----------|----------|
| M0 | ~~Apply the key switch. Keep `Basket` in `core/`.~~ Done. |
| M0.5 | ~~QR payload and library.~~ Done: `glade:1:<hex>[?n=<nickname>]`, `segno` (see `07-contact-qr.md`). Still open: is a laptop-side scan wanted, or only paste and image file? |
| M1 | Text size limit or fragmentation. Meaning of "disable RNS". |
| M2 | Hop limit and seen-ID window. Is relaying opt-in? |
| M4 | Bitchat compatibility or only its radio layer. |
| M5 | LoRa hardware and how it connects. |
| M6 | Key sync method between laptop and phone. |

## Suggested next step

Do M0, then M0.5 right after. M0 is small and unblocks everything, and M0.5 needs its key change. M1 is the real work and should be split into pull-request-sized pieces in the order listed above.
