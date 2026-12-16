# Project structure

## What it is

How the code is split. The first version is a **Python TUI** (Textual) on a laptop. A **Kotlin Android app** comes later and must interoperate with it.

## Decisions

- A **separate `river/` folder** holds everything about sending and receiving.
- Python first. Kotlin later, with the same identity keys and the same wire format.
- The project mixes human and AI-written code. Both are expected in the repo.

## Current layout

```
run.py                 CLI entry point (menu loop)
glade/
  app.py               TUI entry point
  config.py            KEY_PATH = ~/.local/share/glade  ($GLADE_HOME overrides, used by tests)
  _mycel/              identity.py (keys), contacts.py, account.py (setup/login/add friend,
                       shared by run.py and the TUI), payload.py (glade: URI), qr.py, packet.py
  core/                pure data: basket.py (Basket, BasketState). No network imports.
  river/               transport. rns.py holds River (still LXMF until M1)
  forest/              forager.py (Forager: holds the identity for now)
  store/               empty
  ui/                  Textual app, screens/ (setup, login, menu, add_contact, manage_contacts), theme.tcss
tests/                 unittest: packet, payload, qr, identity, account, cli (end to end), tui (headless pilot)
docs/
```

`core/` has no network imports, so the Kotlin port has a clear spec to follow. Behaviour lives next to what it talks to: `river/` for networks, `_mycel/` for keys, contacts and the packet.

Run the tests with `.venv/bin/python -m unittest discover -s tests -t .`. They use a temporary data folder (`GLADE_HOME`) and never touch your real keys.

## Target (not built yet)

```
glade/
  river/     rns.py now, ble.py and lora.py later, dedup + relay behind one transport interface
  forest/    Forager and the logic between the Forager and the Rivers
  store/     pending baskets, seen IDs, message history
```

## Open

- ~~Move `River` into `river/`.~~ Done. Still to decide for the module layout inside it: one file per transport behind a shared interface (`send`, `on_basket`, `on_state`), or a subpackage per network.
- **Transport interface.** The first version only has RNS, but BLE and LoRa should plug in without changing the Forager. Define the interface before adding a second transport.
- ~~Model vs. behaviour naming.~~ Done: `basket.py` (data, in `core/`), `river/rns.py`, `forest/forager.py`. No `*_model.py` files are left.
- ~~Repo hygiene.~~ `.gitignore` added and the `.pyc` files removed from the index.
- **Storage format** for `store/` (SQLite is the obvious fit), including pending baskets and the seen-ID window.
- **Sharing the spec with Kotlin.** Where the packet format and test vectors live so both apps stay compatible. A `docs/` spec plus shared test vectors is the lightest option.
- **Tests.** The packet, payload, QR, identity, shared account logic, the CLI (piped end to end) and the TUI (headless) are covered. Dedup and the store still need tests.
- **Python version.** `.pyc` names show CPython 3.14. Pin it in the README or `pyproject.toml`.
