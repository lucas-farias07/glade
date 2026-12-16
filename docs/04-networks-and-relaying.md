# Networks and relaying

## What it is

Glade runs over one or more physical networks. Two **modes** can run at the same time. Each network is separate, and a computer does the relaying inside it.

## Decisions

### Modes
1. **First version: Reticulum (RNS) over Wi-Fi only.** The user can disable it to avoid servers.
2. **Later: "mobile mode"**, switchable in the app:
   - **Bluetooth Low Energy mesh**, using the same BLE as bitchat. Reticulum has no native peer-to-peer Bluetooth interface, so this part is custom.
   - **LoRa.**

### Relaying
- **Networks never cross.** What arrives by LoRa is relayed only over LoRa. What arrives by BLE is relayed only over BLE.
- **A computer does the relaying.**
- A device with both modes sends **its own messages on both networks**.

### Dedup and loop control
- Message ID is the first 8 bytes of SHA-256 over the full signed packet (see [Messages](03-messages.md)).
- The receiver shows the first copy and discards later ones.
- Relays keep a **seen-ID list with a limited time window**, and use a **hop limit**.

```
 Laptop ──Wi-Fi/RNS──────────── Laptop
    │                              │
   BLE (Oak)                    LoRa (Pine)
    │                              │
 Phone A ... Phone B           Radio node
 (BLE only relays BLE)    (LoRa only relays LoRa)
```

### Discovery (decided, M1)

How a contact's key becomes an address, and how we learn they are online:

- **Address.** Every user listens on one RNS destination, `glade.inbox` (aspects `glade`, `inbox`), of type SINGLE. Its hash comes from the RNS identity, and that identity is built from the Ed25519 key (see [Identity](02-identity.md)). So anyone who has a contact's **32-byte key** can compute the destination: `identity.public_identity(key)` rebuilds the 64-byte RNS public key (X25519 conversion + Ed25519) and `rns.destination_hash(key)` hashes it. Nothing but the key is ever exchanged. A test checks that the computed hash equals the one the owner listens on.
- **Announce.** `RnsTransport.start()` announces `glade.inbox` once, and then every **5 minutes** (`ANNOUNCE_INTERVAL`). The interval is modest on purpose: the start-up announce is what matters, the periodic one only covers a missed one. An announce carries no app data (no nickname), so it says only "this key is here".
- **Hearing a friend.** An announce handler (filter `glade.inbox`) gives the Forager the announcing key through `Transport.on_peer`. The Forager then resets the attempt budget of every unsent basket for that key and sends them **immediately**, without waiting for the backoff. That is the "friend comes back online" path.
- **Both sides start in either order.** If A starts first, B's start-up announce reaches A. If B starts first, A's does. No path request is needed on one LAN: with no known path RNS broadcasts on all interfaces, and the receiver's proof is the ack.
- **Ack.** The receiving side sets `PROVE_ALL` on its destination, so RNS returns a delivery proof. That proof is what turns a basket into `SENT`. If none arrives within 10 seconds (`ACK_TIMEOUT`) the attempt counts as failed.
- **The 10-second target.** Counted from "send" to "acked" while both sides are online and already know of each other (announce already heard or broadcast). It does not include start-up and the first announce.

BLE and LoRa will need their own discovery; they plug in through the same `on_peer` hook.

## Current state in code

- `requirements.txt` includes `rns` and `pyserial`. LXMF is gone.
- The packet format is in `glade/_mycel/packet.py`. Relays can use `verify()` and `hopped()` directly.
- `glade/river/transport.py` is the interface (`start`, `stop`, `send(packet_bytes, destination, on_result)`, `on_packet`, `on_peer`, `max_packet`). `glade/river/fake.py` is an in-memory network used by the tests.
- `glade/river/rns.py` is the Wi-Fi/RNS transport (`RnsTransport`): it carries `packet.to_bytes()` as the payload of an RNS packet, announces, and reports acks. Details above.
- `glade/forest/forager.py` does sending, retry and receiving on top of any transports; `glade/store/` keeps baskets, the pending queue and seen IDs.
- Nothing exists yet for BLE, LoRa, relaying, the seen-ID window or the hop limit.

## Open

- **Disabling RNS.** "Avoid servers" needs a concrete meaning. RNS may connect to public transport nodes by default, so decide whether disabling means local-only interfaces (AutoInterface) or no RNS at all. Also decide how the RNS config is generated, since the app should not depend on a user-edited file.
- **Hop limit value and seen-ID window length.** Not chosen. Both trade reach against flooding. LoRa needs much tighter values than Wi-Fi.
- ~~Where the hop count lives.~~ **Decided:** the `hops` byte is outside the signature and the hash.
- **Who relays?** "A computer does the relaying", but is it always on, opt-in, or any laptop running Glade? Phones in BLE mode: do they relay or only send and receive?
- **BLE design.** Reuse the bitchat protocol or only its radio layer? Compatibility with bitchat is a separate goal and needs a decision. Also check the platform limits (Linux BlueZ and Android background BLE).
- **LoRa design.** Hardware (Pine) is not chosen. Payload size, airtime limits and legal duty cycle all apply. Decide how LoRa devices connect (serial through `pyserial`, or Bluetooth to the phone).
- **Dual-network sending.** If a message goes out on both networks and the recipient can be reached on both, the receiver gets duplicates. Dedup by ID handles this, but the sender's own state (`SENT`) needs a rule for which ack counts.
- **Mode switching UX.** What "mobile mode" turns on and off, and how it affects battery.
- **Discovery on BLE and LoRa.** Wi-Fi is decided (above). The other two still need their own way to find a recipient.
- **Announce privacy.** An announce reveals that a key is online on the network. Acceptable on a LAN, to review before relays or public nodes.
