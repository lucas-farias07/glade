# Vocabulary

## What it is

Glade uses a nature theme for its names. Each term maps to one concept in the architecture, so the code, the UI and the docs all use the same words.

| Term | Meaning |
|------|---------|
| **Forest** | The layer of communication between the Forager and the Rivers. |
| **Grove** | A local cluster of devices. |
| **Mycel** | The hidden layer that makes the Forest work. It handles identity and loading contacts. |
| **River** | The communication link between devices. Mostly passive (it receives baskets addressed to it) but it can also send. There is **one River for the whole running session**. |
| **Forager** | The device or class that reads from an Oak or Pine and sends baskets down the River. |
| **Oak** | Short-range node (Bluetooth). |
| **Pine** | Long-range node (LoRa). |
| **Basket** | A message. |

How they relate:

```
Forager ──reads── Oak (BLE) / Pine (LoRa)
   │
   └── sends Baskets down the ── River ── (Forest) ── other devices / Groves
                                   ▲
                      Mycel: identity + contacts underneath
```

## Decisions

- Nature naming is used everywhere: code, UI, docs.
- A session has exactly one River, regardless of how many networks are active.
- Oak = Bluetooth and Pine = LoRa are fixed names for the two future node types.

## Where the terms already show up in code

- `glade/_mycel/` holds identity and contacts.
- `glade/river/rns.py` defines `River`. `glade/forest/forager.py` defines `Forager`. `glade/core/basket.py` defines `Basket`.
- `_Birdsong` (in `river/rns.py`) is the announce handler. The River's `birdsong()` announces "I'm here" to nearby peers. This term is not in the original summary.

## Open

- **Birdsong is not defined.** It appears in code (announce / presence) but not in the vocabulary. Add it, or rename it.
- **Grove is not used anywhere yet.** Decide what it means in practice: the set of peers seen on one network, or a user-defined group.
- **Forest vs. River boundary.** Both are described as "layers between things". Write down which one owns what, for example whether the Forest does dedup and relay policy while the River does raw transport.
- **Oak and Pine vs. Forager.** Should the Forager be one class that talks to many node types, or one subclass per node type?
- **Naming of the prefix `_mycel`.** The underscore marks it as private to the package. Confirm that this is intended.
