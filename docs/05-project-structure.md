# Project structure

## What it is

How the code is split. The first version is a **Python TUI** (Textual) on a laptop. A **Kotlin Android app** comes later and must interoperate with it.

## Decisions

- A **separate `river/` folder** holds everything about sending and receiving.
- Python first. Kotlin later, with the same identity keys and the same wire format.
- The project mixes human and AI-written code. Both are expected in the repo.

## Current layout

```
run.py                 CLI entry point (menu loop, chat loop)
scripts/               check.sh (the commit suite), install-hooks.sh (git pre-commit hook)
proofs/                Lean 4 models of the packet id, dedup, retry and size limit (docs/proofs.md)
glade/
  app.py               TUI entry point
  config.py            KEY_PATH = ~/.local/share/glade  ($GLADE_HOME overrides, used by tests)
  _mycel/              identity.py (keys, RNS identity, fingerprint), contacts.py, account.py (setup/login/
                       add friend, shared by run.py and the TUI), settings.py (settings.json),
                       payload.py (glade: URI), qr.py, packet.py
  core/                pure data: basket.py (Basket, BasketState), text.py (printable). No network imports.
  river/               transports. transport.py (the interface), rns.py (Wi-Fi/RNS, internet mode config),
                       fake.py (in-memory network for tests)
  forest/              forager.py (the glue: send, retry, receive, dedup), network.py (which transports to
                       run, from the settings), view.py (how a basket is described, TUI and CLI)
  store/               store.py (SQLite: baskets, outbox, seen)
  ui/                  Textual app, screens/ (setup, login, menu, add_contact, manage_contacts,
                       pick_contact, chat, network), theme.tcss
tests/                 unittest, see below
docs/
```

`core/` has no network imports, so the Kotlin port has a clear spec to follow. Behaviour lives next to what it talks to: `river/` for networks, `_mycel/` for keys, contacts and the packet.

Data folder (`~/.local/share/glade`, or `$GLADE_HOME`): `identity`, `profile.json`, `contacts.json`, `settings.json`, `glade.db` (baskets), `reticulum/` (generated RNS config, its storage and log). Files written by Glade are `0600`, folders `0700`.

## Tests

`scripts/check.sh` is the **commit suite**: it runs every `tests/test_*.py` module in its own process, side by side, and exits non-zero if one fails. It takes about 6 seconds, starts no real RNS and uses no network. Run it before every check-in. `scripts/check.sh --all` also runs what is marked `@slow` (`tests/__init__.py`): the live RNS tests (`test_rns_live`, about 30 seconds). `scripts/install-hooks.sh` installs a git `pre-commit` hook that runs `check.sh`; it never replaces a hook it did not write, and `git commit --no-verify` skips it once. Single module: `.venv/bin/python -m unittest tests.test_forager`; everything in one process: `.venv/bin/python -m unittest discover -s tests -t .`.

Tests use a temporary data folder (`GLADE_HOME`) with RNS switched off, and never touch your real keys. `GLADE_SKIP_LIVE=1` still skips the live tests even with `--all`.

- `test_forager`, `test_forager_callbacks`, `test_store`, `test_view`: Forager (two instances over the fake network, its timer and listeners), store (also its error paths), display text.
- `test_packet`, `test_payload`, `test_qr`, `test_identity`, `test_account`, `test_contacts`, `test_settings`: the `_mycel/` modules.
- `test_proofs_conformance`: runs the cases of `proofs/` (Lean) through the real code, see [proofs.md](proofs.md).
- `test_tui*` (`test_tui`, `_network`, `_chat`, `_chat_events`, `_contacts`, `_manage`), `test_cli`, `test_cli_chat`, `test_entrypoints`: both front-ends (Textual pilot; piped subprocess; scripted in process). The TUI tests switch off the button press effect and asyncio debug mode (`instant_buttons`, `press` in `tests/__init__.py`) so they do not wait.
- `test_rns`: addressing, size limit, generated config, `start`/`stop` with RNS mocked, send results. `test_rns_live` starts **real RNS in separate processes** (`tests/live_node.py`) on localhost and in network namespaces, about 30 seconds, `@slow`.
- `test_river_fake`: the in-memory network.

## Still to come

`river/ble.py` and `river/lora.py` (M4, M5) behind the same transport interface, and relaying with a seen-ID window (M2).

## Open

- ~~Move `River` into `river/`.~~ Done, one file per transport behind `transport.Transport`.
- ~~Transport interface.~~ Done (M1): `start`, `stop`, `send(packet_bytes, destination, on_result)`, `on_packet`, `on_peer`, `max_packet`. BLE and LoRa implement it. If a network cannot report acks, `on_result` may never be called; the Forager then retries after the backoff.
- ~~Model vs. behaviour naming.~~ Done: `basket.py` (data, in `core/`), `river/rns.py`, `forest/forager.py`. No `*_model.py` files are left.
- ~~Repo hygiene.~~ `.gitignore` added and the `.pyc` files removed from the index.
- ~~Storage format.~~ SQLite, done. Still open: pruning the seen table (M2) and purging old messages.
- **Sharing the spec with Kotlin.** Where the packet format and test vectors live so both apps stay compatible. A `docs/` spec plus shared test vectors is the lightest option.
- ~~Tests.~~ Covered, see above. Not covered: a real phone camera on the QR, and anything across real networks.
- **Python version.** `.pyc` names show CPython 3.14. Pin it in the README or `pyproject.toml`.
