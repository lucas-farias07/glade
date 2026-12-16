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

## Current state in code

- `requirements.txt` already includes `rns`, `lxmf` and `pyserial`.
- The packet format is in `glade/_mycel/packet.py`. Relays can use `verify()` and `hopped()` directly.
- `River` starts `RNS.Reticulum()` and an LXMF router, announces the identity, and registers an announce handler. This is the Wi-Fi/RNS path.
- Nothing exists yet for BLE, LoRa, relaying, the seen-ID list or the hop limit.

## Open

- **Disabling RNS.** "Avoid servers" needs a concrete meaning. RNS may connect to public transport nodes by default, so decide whether disabling means local-only interfaces (AutoInterface) or no RNS at all. Also decide how the RNS config is generated, since the app should not depend on a user-edited file.
- **Hop limit value and seen-ID window length.** Not chosen. Both trade reach against flooding. LoRa needs much tighter values than Wi-Fi.
- ~~Where the hop count lives.~~ **Decided:** the `hops` byte is outside the signature and the hash.
- **Who relays?** "A computer does the relaying", but is it always on, opt-in, or any laptop running Glade? Phones in BLE mode: do they relay or only send and receive?
- **BLE design.** Reuse the bitchat protocol or only its radio layer? Compatibility with bitchat is a separate goal and needs a decision. Also check the platform limits (Linux BlueZ and Android background BLE).
- **LoRa design.** Hardware (Pine) is not chosen. Payload size, airtime limits and legal duty cycle all apply. Decide how LoRa devices connect (serial through `pyserial`, or Bluetooth to the phone).
- **Dual-network sending.** If a message goes out on both networks and the recipient can be reached on both, the receiver gets duplicates. Dedup by ID handles this, but the sender's own state (`SENT`) needs a rule for which ack counts.
- **Mode switching UX.** What "mobile mode" turns on and off, and how it affects battery.
- **Discovery.** How a device finds the recipient's address on each network (RNS announce on Wi-Fi, and something custom on BLE and LoRa).
