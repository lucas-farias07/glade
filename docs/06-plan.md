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

- [x] 1. **Transport interface** in `river/`: `send(packet_bytes, destination, on_result)`, `on_packet(callback)`, `on_peer(callback)`, `start()`, `stop()`. Every later network implements it. In-memory fake transport for tests.
- [x] 2. **`river/rns.py`**: carries `packet.to_bytes()` as the payload of an RNS packet. LXMF removed from the code and from `requirements.txt`.
- [x] 3. **Store** (`store/`, SQLite): baskets with state, pending queue, seen IDs. File mode `0600`.
- [x] 4. **Forager** (`forest/`): the glue. Outgoing seal, store, send, `SENT` or `TO_RETRY`; incoming parse, verify, dedup, open, store, notify. Retry with backoff and an attempt limit.
- [x] 5. **Discovery**: contact key to RNS destination, announce on start and every 5 minutes. Written in `04-networks-and-relaying.md`.
- [x] 6. **RNS on/off switch** with a defined meaning, and an app-generated RNS config.
- [x] 6b. **Internet mode (opt-in)**: a `TCPClientInterface` to a user-entered `host:port` and/or a `TCPServerInterface`, off by default, with a clear relay-node warning. Settings, TUI screen, CLI menu, `08-internet-mode.md`. Tested on localhost only (two processes, and through a separate `rnsd`).
- [x] 7. **Message size**: hard limit, enforced in the Forager and shown in the UI. No fragmentation.
- [x] 8. **UI**: chat screen per contact in the TUI, "Text friend" in the CLI, both on the same Forager. Times sent and received, pending marker, key fingerprint.
- [x] 9. **Tests**: store, dedup, retry, size limit, two Foragers over the fake transport, TUI chat screen.
- [x] 10. **Real run**: two instances with different `GLADE_HOME` folders, a message each way, delay measured. Done on one laptop, see "Measured" below. **Not done: two physical machines on a real Wi-Fi.**

**Measured** (real RNS 1.5.7, real processes, one laptop, `tests/test_rns_live.py`; target 10 s):

| Setup | Message | Delay |
|-------|---------|-------|
| Default settings (RNS AutoInterface, multicast discovery). Two network namespaces joined by a virtual cable stand in for two laptops. Warm: sent 10 s after both started | A to B, B to A | 11 ms, 5 ms |
| Same, **cold start**: sent right after both started | A to B | **17.9 s** (3 runs, all 17.9 s): over the target. The first announce is lost while AutoInterface finds its peer, so the message waited for the 15 s retry timer |
| Same, after adding three early announces (3, 8, 18 s after start) | A to B, B to A | **3.0 s**, 5 ms (3 runs) |
| TCP over 127.0.0.1, one Glade hosting, one connecting (internet mode) | each way | 13 ms, 5 ms |
| TCP over 127.0.0.1 through a separate `rnsd` node | each way | 12 ms, 4 ms |

What was **not** possible or not checked: two Glade processes in the *same* network namespace cannot both run AutoInterface (the second cannot bind the port; RNS then killed the app, now reported instead). On this laptop's own Wi-Fi and virtual interface RNS logs "No multicast echoes received", so multicast on the real LAN here was not shown to work. Real latency, NAT and firewalls were not tested. The 3 s cold-start figure depends on how fast the real Wi-Fi finds peers.

Done when: two laptops on one Wi-Fi network chat, a message to an offline friend stays pending and arrives when they come back, and a duplicate packet shows once. Measure the 10-second target here.

Internet mode (6b) is part of M1 but is only **proven on localhost** (two processes, one machine). Across two real networks (NAT, firewalls, CGNAT, a real node) it has not been run: **the user will test it across two real networks themselves**, following `08-internet-mode.md`.

Risk to check first: the RNS payload limit. A packet carries 146 bytes of overhead (header, nonce, Box tag and signature), so the usable text per packet may be near 230 bytes. Decide early between a hard text limit and fragmentation.

## M1.2. Verification: proofs, tests, QA (after M1, before M1.5)

Two threads, one after the other.

1. **Proofs and tests** (Claude thread):
   - [x] **Goal: find bugs in the implementation**, not to produce proofs for their own sake. Use Lean 4 on a small model of the core logic: the packet ID ignores `hops`, the ID ignores received time, dedup delivers a message at most once, and the retry state machine never goes backwards from `SENT`. Python cannot be proven directly, so tie the model to the code: write each Lean model from the Python source line by line, and add conformance tests that run the same cases through both (property-style tests in Python that mirror each theorem). A theorem that fails to prove, or a test that disagrees, is a bug report: list it, then fix it with a test. Say clearly which function each theorem covers and what is not covered. Keep it lean: only the small core, no big framework. Done: `proofs/`, `docs/proofs.md`, `docs/bugs-m1.md` (8 bugs, all fixed).
   - [x] Unit tests for every module that lacks them. Done: line coverage 88% to 99% (see the commit history).
   - [x] **Improvement review of the whole code base:** while reading the code for the proofs and tests, also look for improvements (duplication, unclear names, dead code, missing error handling, fragile threading, wrong layer, simpler designs, performance, anything that will hurt in M2 to M6). Write them in `docs/improvements-m1.md`, ranked, each with file, problem, suggested fix and effort. Apply only small, safe fixes with tests, in their own commits. Bigger ones are left for the user to choose. Done: the list is in `docs/improvements-m1.md`.
   - [x] A **commit suite**: a fast set of tests that must always pass before check-in, run by `scripts/check.sh` and by an installable git `pre-commit` hook. Slow or network tests stay out of it. Done: about 6 s.
2. [x] **QA** (Claude thread): exploratory QA of the TUI and CLI. Bad input, wrong passphrase, offline and online switching, duplicate and forged packets, a long message, a killed process in the middle of a send, a corrupted store. It files what it finds in `docs/qa-m1.md` and fixes small bugs with tests. It also adds any further improvement it notices to `docs/improvements-m1.md`. Done: `docs/qa-m1.md` (31 findings: 17 fixed with tests, 14 open, one of them high: QA-018, a received message acked even when saving it fails, which needs a TLA+ model before the fix), improvements 13 to 20 added.

Done when: the proofs check, the commit suite runs in a few seconds and passes, and the QA report has no open high-severity item.

## M1.5. Security checkpoint (before M2)

Agreed with the user: stop after M1 and go through the security points together, with Claude, before starting M2. Nothing here is built until each point is decided.

Because the user ID *is* the key, a key can never "change" silently: a new key is a new person. The real contact risks are a nickname re-added with a different key, one key saved under two nicknames, and look-alike nicknames. So the warning is built around those.

- [ ] **Contact warnings** (chosen for this milestone because it is a small change in the add-contact flow, and the chat header already shows the fingerprint): warn when a nickname is re-used with a different key, when a key already exists under another nickname, and show the fingerprint when adding.
- [ ] **SSH-key note:** the identity file stays permanent and keeps the OpenSSH format. Only add a warning in the docs and UI: if you also publish this public key as an SSH key (GitHub, `authorized_keys`), your Glade ID becomes linkable to that account.
- [ ] **Forward secrecy:** decided to leave out for now and document as a known limit (recorded packets can be read by someone who later gets the key file). Real forward secrecy needs ratchets or prekeys, which is heavy for offline, one-way messaging.
- [ ] **Replay:** reject packets whose sent time is too far in the past or future, and keep seen IDs at least as long as that window. To discuss.
- [ ] **Local storage encryption: decided, field-level.** Derive a separate storage key from the identity seed with HKDF (own label, never the signing key). Encrypt the message text and the contacts file with an AEAD (PyNaCl SecretBox). Times, IDs and counts stay readable. It only protects when the user has a passphrase. Put the derivation in the M3 spec so Kotlin does the same.
- [ ] **Internet mode** stays off by default and the UI says it uses a relay (already part of M1).

Done when: each point above is marked decided, built or consciously dropped.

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

- Final security review of the key handling, file modes, replay window and clock checks, ideally by someone other than the author (the checkpoint in M1.5 comes first).
- Passphrase change flow, and the "no recovery" warning for a lost key.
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
