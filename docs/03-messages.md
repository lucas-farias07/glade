# Messages (Baskets)

## What it is

A **Basket** is a message. It is encrypted to one recipient, signed by the sender, and delivered through the River.

## Decisions

### Delivery
- Target delay: **about 10 seconds at most**.
- Each message shows **time sent** and **time received**.
- Messages for offline recipients are held as **pending** until they can be delivered.

### Cryptography (proposed)
- **Encrypt** to the recipient with a **libsodium Box**, using Ed25519 keys converted to X25519.
- **Sign** with the sender's Ed25519 key, so relays can reject forged packets without being able to read them.

### One packet format everywhere (decided)
Glade uses its **own signed packet on every network**. Over Wi-Fi it travels as the payload inside RNS. Over BLE and LoRa it travels as-is. LXMF is dropped: BLE and LoRa cannot use it, and two formats would mean two dedup schemes and two implementations in Kotlin.

Layout (`glade/_mycel/packet.py`):

```
[ver:1][hops:1][sender:32][nonce:24][sent_ms:8][ciphertext:N][signature:64]
```

- The signature covers `ver + sender + nonce + sent_ms + ciphertext`.
- `hops` is **outside the signature and the hash**, so relays can bump it without breaking anything.
- The sender key is the plain Ed25519 public key. X25519 keys come from the standard conversion (libsodium), so the recipient's Ed25519 key is all you need to encrypt to them.

### Message ID
- The signed packet contains: sender public key, nonce, ciphertext, sent time, signature.
- **Message ID = first 8 bytes of SHA-256 over the full signed packet.**
- The **received time is not part of the hash**, so every copy of the same packet has the same ID.
- The receiver **shows the first copy and discards later ones**.

### Message size: a hard limit, no fragmentation (decided, M1)

Measured in the installed `RNS` 1.5.7 (`RNS.Packet.ENCRYPTED_MDU`), not estimated:

| Item | Bytes |
|------|-------|
| RNS MTU | 500 |
| RNS payload of one encrypted packet to a SINGLE destination (`ENCRYPTED_MDU`) | **383** |
| Glade packet overhead (ver 1 + hops 1 + sender 32 + nonce 24 + sent_ms 8 + Box tag 16 + signature 64) | **146** |
| **Text per message (UTF-8 bytes)** | **237** |

- The limit counts **bytes of UTF-8, not characters**: 237 ASCII letters, 118 accented letters like "é", 59 emoji.
- 383 is RNS's own conservative figure. A 384-byte payload still packs into 499 bytes when sent directly, but a packet that goes through a transport node gets 16 more header bytes and would pass the 500-byte MTU, so Glade uses 383 so the same packet works through a node (internet mode). A test checks both numbers.
- Why a hard limit: no fragmentation to build, test or port to Kotlin, one packet is one message (so one ack, one id, one dedup), and the same rule carries over to BLE and LoRa, where packets are even smaller. 237 bytes is about two short sentences, like an SMS.
- **Enforced in the Forager** (`Forager.send` raises `MessageTooLong`, `"Message too long: 238 of 237 bytes."`, and stores nothing). The limit is the smallest `max_packet` of the running transports, and never above 383 even when no network is on, so a message queued with RNS off still fits when it comes back. **Shown in the UI**: the chat screen has a live byte counter and the error message; the CLI prints the same error.
- Longer texts are for the user to split. Fragmentation can be added later without changing the packet (a message-id plus part-number inside the plaintext), if short messages turn out to be too limiting.

## Delivery rules (decided, M1)

- **States** (`BasketState`): `PENDING` (stored, being sent or never tried), `TO_RETRY` (the last attempt failed, waiting), `SENT` (acknowledged by the receiving device), `RECEIVED` (a basket someone sent to us). There is no separate "failed" state: a basket that used all its attempts stays `TO_RETRY` and the UI shows it as failed.
- **Ack.** `SENT` means the other device's RNS returned a delivery proof for the packet. It does not mean the person read it.
- **Retry.** The pending queue is the `outbox` table: the exact packet bytes, so a retry has the same id. The retry timer runs every 5 seconds and resends a basket when `now >= last_attempt_at + backoff`, with `backoff = min(15 s * 2^(attempt-1), 300 s)`: 15, 30, 60, 120, 240, 300, 300 seconds. After **8 attempts** the Forager stops retrying by itself (if the last attempt is never answered, either way, it is marked failed after one more backoff window). It starts again, with a fresh budget, when the contact **announces** (they came back) and when Glade is started again.
- **Times shown.** *Time sent* is the sender's clock, written into the packet. For a basket we received, *time received* is our clock when it arrived. For a basket we sent, the UI shows *delivered* (our clock when the ack came back), because the receiver's clock is not sent to us.
- **Duplicates.** The seen table holds every accepted packet id. A copy of an accepted packet (same network, retry after a lost ack, a relayed copy with more hops) is dropped silently. Packets that fail the signature or cannot be opened are dropped silently and are **not** written to the seen table, so junk cannot fill it.
- **Unknown senders.** A valid message from a key that is not in the contact list is stored and announced to the UI (with the sender's fingerprint) rather than lost: a ack was already returned at the RNS level, so dropping it would look delivered to the sender.
- **Old messages are not purged** and the seen table is not pruned yet (16 bytes per message). The pruning window arrives with relaying in M2.

## Current state in code

- `glade/core/basket.py` (data only, no network imports)
  - `Basket` has: `from_addr`, `to_addr` (hex keys), `msg`, `sent_at`, `state`, `received_at`, `delivered_at`, `attempt`, `last_attempt_at`, `id` (`bytes`, the 8-byte packet id, first field).
  - `BasketState` has `SENT`, `PENDING`, `TO_RETRY` and `RECEIVED`.
- `glade/_mycel/packet.py` implements the packet: `seal`, `parse`, `verify` (for relays), `open_packet`, `hopped`, and the 8-byte `id`. Tests are in `tests/test_packet.py`.
- `glade/river/` carries packets: `transport.py` (interface), `rns.py` (Wi-Fi/RNS), `fake.py` (tests). LXMF is gone.
- `glade/store/store.py` is the SQLite store (`glade.db`, mode 0600): `baskets`, `outbox`, `seen`.
- `glade/forest/forager.py` is the glue described above. `glade/core/text.py` has `printable()`, which turns control characters of a received message into `?` before a terminal shows it.

## Open

- ~~LXMF or the custom packet?~~ **Decided: custom packet everywhere** (see above). The notes below are kept for the reasoning.
  - LXMF already gives encryption, signatures, retries, propagation nodes and store-and-forward.
  - The custom libsodium and 8-byte-ID design is **required** for BLE and LoRa, where Reticulum and LXMF are not available. It also gives a format you control.
  - Options: use LXMF for the Wi-Fi/RNS version and the custom packet for BLE and LoRa, or use the custom packet everywhere and carry it as the payload inside RNS.
  - Decide before writing the store, because the ID and the dedup rules depend on it.
- **ID size.** 8 bytes (64 bits) is fine for dedup inside a small network and a short time window. Check the collision odds against the expected message volume. Also note that anyone can craft a colliding packet, since the ID is short and not secret.
- **Clock trust.** "Time sent" is written by the sender, so it can be wrong or forged. The UI should make clear that it is the sender's claim. Replay protection needs a rule, for example reject packets with a sent time too far in the past or future.
- ~~Pending storage and backoff.~~ Decided, see "Delivery rules".
- **The 10-second target** is defined as: from send to ack, both sides online and already aware of each other (see [Networks](04-networks-and-relaying.md)). Measured on localhost only, see [the plan](06-plan.md).
- **Message size on BLE and LoRa.** Decided for Wi-Fi/RNS (237 bytes of text). BLE and LoRa packets are smaller, so the limit may have to drop or fragmentation may come back for them (M4, M5).
- **Spam from unknown keys.** Anyone who has your key can send you messages; they are stored and shown. A "message requests" step or a block list is not designed.
- **Group chats and delivery receipts.** Not decided. `delivered_at` hints at receipts.
- **Recipient hint.** The packet does not name its recipient, so a device tries to decrypt every packet it sees. Fine for a small network. If it becomes costly, add a short hint (for example 2 bytes of a hash of the recipient key). That would also help relays on LoRa.
- **Sender privacy.** The sender public key sits in the clear in every packet, so relays can see who is talking. Decide if that is acceptable.
