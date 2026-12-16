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

## Current state in code

- `glade/core/basket.py` (data only, no network imports)
  - `Basket` has: `from_addr`, `to_addr`, `msg`, `sent_at`, `state`, `received_at`, `delivered_at`, `attempt`, `last_attempt_at`, `id`.
  - `BasketState` has `SENT`, `PENDING` and `TO_RETRY`.
  - `id` is now `bytes` (the packet id) and comes first. Before, it came after fields with defaults, which made the import fail.
- `glade/_mycel/packet.py` implements the packet: `seal`, `parse`, `verify` (for relays), `open_packet`, `hopped`, and the 8-byte `id`. Tests are in `tests/test_packet.py`.
- `glade/river/rns.py` (moved from `core/river_model.py`) still sends through **LXMF**, and must be rewritten to carry packets (`LXMF.LXMessage`, `DIRECT` method). LXMF has its own message format, encryption and signing on top of Reticulum.
  - `send()` returns an empty string, so the message ID is not wired up yet.
  - Delivery and failure callbacks map to `SENT` and `TO_RETRY`.
- `glade/store/` is empty. Nothing is persisted yet.

## Open

- ~~LXMF or the custom packet?~~ **Decided: custom packet everywhere** (see above). The notes below are kept for the reasoning.
  - LXMF already gives encryption, signatures, retries, propagation nodes and store-and-forward.
  - The custom libsodium and 8-byte-ID design is **required** for BLE and LoRa, where Reticulum and LXMF are not available. It also gives a format you control.
  - Options: use LXMF for the Wi-Fi/RNS version and the custom packet for BLE and LoRa, or use the custom packet everywhere and carry it as the payload inside RNS.
  - Decide before writing the store, because the ID and the dedup rules depend on it.
- **ID size.** 8 bytes (64 bits) is fine for dedup inside a small network and a short time window. Check the collision odds against the expected message volume. Also note that anyone can craft a colliding packet, since the ID is short and not secret.
- **Clock trust.** "Time sent" is written by the sender, so it can be wrong or forged. The UI should make clear that it is the sender's claim. Replay protection needs a rule, for example reject packets with a sent time too far in the past or future.
- **Pending storage.** Where do pending baskets live (`glade/store/`), for how long, and how does the retry backoff work? `attempt` and `last_attempt_at` exist in the model, but there is no policy.
- **The 10-second target** is a goal that needs a definition. Is it end to end when both sides are online, or does it include discovery?
- **Message size limit.** BLE and LoRa have very small payloads. Define the maximum text size and whether to fragment.
- **Group chats and delivery receipts.** Not decided. `delivered_at` hints at receipts.
- **Recipient hint.** The packet does not name its recipient, so a device tries to decrypt every packet it sees. Fine for a small network. If it becomes costly, add a short hint (for example 2 bytes of a hash of the recipient key). That would also help relays on LoRa.
- **Sender privacy.** The sender public key sits in the clear in every packet, so relays can see who is talking. Decide if that is acceptable.
