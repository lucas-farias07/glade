# Improvements after M1 (thread "M1.2: proofs and tests")

A review of the whole code base (about 1,900 lines in `glade/`, plus tests, scripts and docs) at the end of M1.2.
Ranked: the first items matter most. **Effort:** S = under an hour, M = a few hours, L = a day or more.
**Done** marks what this thread already fixed; the rest is for the user to decide.
Bugs found by the proofs and tests are in [bugs-m1.md](bugs-m1.md); this file is about design and upkeep.
Nothing here is a feature request: storage encryption, the replay window and the contact warnings are
M1.5 items already in [06-plan.md](06-plan.md), and are listed only so their risk is ranked.

Line numbers are for the commit that adds this file.

## Ranked list

### 1. Messages are stored in plain text in `glade.db` (M1.5, effort M)
- **Where:** `glade/store/store.py:19-24` (`msg TEXT`), `glade/_mycel/contacts.py` (`contacts.json`).
- **Problem:** the identity can be passphrase-protected, but anyone who can read the data folder reads every message
  and every contact, with or without the passphrase. The file mode (0600) only helps against other users on the same machine.
- **Fix:** the field-level scheme already decided in 06-plan.md (HKDF subkey with its own label, SecretBox on the message text
  and the contacts file). Do it before the Kotlin app copies the schema.
- **Note:** this is the largest gap between what the docs let a user assume and what the code does.

### 2. The sender's clock decides the order and is never checked (M1.5 replay window, effort M)
- **Where:** `glade/forest/forager.py:201` (`sent_ms` goes straight into `sent_at`), `glade/store/store.py:141-147` and `149-` (order by `sent_ms`),
  `glade/store/store.py:29-32` (`seen` is never pruned: there is no `DELETE FROM seen`).
- **Problem:** (a) a contact with a wrong clock, or a bad one on purpose, can pin messages at the end of the conversation for ever
  by using a time in the far future, or hide them in the past. (b) A recorded packet replayed years later is shown again once `seen`
  is cleared, but today `seen` never shrinks, so it grows without limit (one row per received message, 8 bytes plus time).
  The two are the same design question: how long do we remember ids, and which times do we accept.
- **Fix:** the plan's replay window: refuse a `sent_ms` outside a window (for example +/- 1 day), keep `seen` rows at least that long,
  then prune. Order the conversation by `received_ms` for incoming messages, or show `sent_at` but sort by arrival.
- **Effort note:** needs a TLA+ model first (see the list below).

### 3. A contact can be your own key, or reuse a name, with no warning (M1.5, effort S)
- **Where:** `glade/_mycel/account.py:67-74` (`add_friend`), `glade/_mycel/contacts.py` (`add_contact`).
- **Problem:** adding your own key makes a conversation that can never deliver (the Forager drops its own packets,
  `forager.py:196`); two contacts can have lookalike names; nothing shows the fingerprint when adding. See "Not fixed" in bugs-m1.md.
- **Fix:** the three warnings already listed in 06-plan.md, in `add_friend` so the CLI and the TUI share them.

### 4. `import glade._mycel.account` imports RNS, even when RNS is switched off (effort S)
- **Where:** `glade/_mycel/identity.py:3` (`import RNS` at module level); `glade/_mycel/account.py:6`, `glade/river/rns.py:16`.
- **Problem:** the docs say that with RNS off, RNS is never imported. Confirmed false: importing `account` already loads RNS
  (`'RNS' in sys.modules` is True). Importing it does not start the network (that happens in `Reticulum(...)`, `rns.py:132`), but it is a large import and it ties
  every test and the future headless tools to a network library.
- **Fix:** move `_identity()` and `public_identity()` (the only users of `RNS.Identity`, `identity.py:19-40`) into `river/rns.py`
  (or import RNS inside them). The 32-byte key code stays free of RNS. Add a test: import `account` in a fresh process, assert `'RNS' not in sys.modules`.
- **Note:** I did not do it in this thread because `identity.py` is imported from several places and the move touches
  the RNS tests; it is small but not a one-line change.

### 5. One bad transport could break `send` and the retry tick (effort S) — **Done**
- **Where:** `glade/forest/forager.py` `_attempt`, `stop`.
- **Problem:** `Transport.send` "never raises" is only a promise. If one did, the message was already stored but `Forager.send` raised
  to the UI, and the other transports were skipped. Also `stop()` did not wait for the retry thread, so a tick could run against a store being closed.
- **Fix:** commit "Forager: join the retry thread on stop and survive a transport that raises".

### 6. Files were written with different permissions and three copies of the same code (effort S) — **Done**
- **Where:** `glade/_mycel/account.py`, `contacts.py`, `settings.py`, `river/rns.py`.
- **Problem:** `profile.json` was 0644, the others 0600 (bug 8).
- **Fix:** commit "Write every small file privately" (one `write_private`, `glade/_mycel/files.py`).
- **Left:** `glade/_mycel/identity.py` writes the identity with its own code (it must keep the OpenSSH format and mode 0600; it already did).
  Could use `write_private` too; low value, so left alone.

### 7. The RNS transport has no test that exercises a real send failure path, and its announce thread is not joined (effort M)
- **Where:** `glade/river/rns.py:148` (announce thread started, never joined in `stop`, lines 150-158), `rns.py:160-181` (`send`).
- **Problem:** `stop()` sets the stop event and deregisters, and the loop (`rns.py:191-197`) ends at its next wait, but a call to
  `self._inbox.announce()` that is already running is not waited for, so a stop followed at once by a new start could overlap with it.
  Today an error there is only logged at debug level. RNS can start once per process, so this cannot be tested without the live suite.
- **Fix:** keep the thread and `join(timeout)` it in `stop()`, as the Forager now does. Cover it in the `@slow` live module.
- **Not done:** the live tests need two RNS instances; a change here deserves a live run, and I kept to the fast, safe fixes.

### 8. The TUI reads `contacts.json` from disk for every received message (effort S)
- **Where:** `glade/ui/app.py:52-54` (`load_contacts()` inside `_basket_event`, with the "unknown <fingerprint>" fallback for a stranger).
- **Problem:** a file read and a JSON parse on the UI thread per message. Fine at this size. The "unknown" naming rule also exists only here:
  the CLI (`run.py:138-139`) only chats with a chosen contact, so it never needs it, but the next front-end (Kotlin) must copy the rule from this line.
- **Fix:** one `account.display_name(key_hex)` that both call and the Kotlin app can mirror, with the contact list cached and cleared on add, rename and remove.

### 9. The retry timer, the announce timer and the UI all share one SQLite connection behind one lock (effort M, only when it hurts)
- **Where:** `glade/store/store.py:56-62` (`check_same_thread=False` and an `RLock`).
- **Problem:** correct and simple today. A long query (a very long conversation, `conversation()` returns everything) holds the lock
  and stalls the retry thread and the receive callback. Not a problem at hundreds of messages.
- **Fix:** later: `LIMIT` and paging in `conversation()` (needed for the UI anyway), and `PRAGMA journal_mode=WAL`.

### 10. The sender time is stored as naive local time (effort S)
- **Where:** `glade/store/store.py:41-47` (`datetime.fromtimestamp`, `.timestamp()` of naive datetimes), `forager.py:143, 201`.
- **Problem:** works as long as the time zone does not change, and the round trip is now exact (bug 4). Across a daylight-saving change the
  naive-to-timestamp step is ambiguous for one hour a year. The stored value is epoch milliseconds, so the data is right; only a `datetime` built from
  a time in the repeated hour can be off by an hour.
- **Fix:** use timezone-aware UTC datetimes inside `Basket`, convert to local only for display. Touches `Basket`, the store, the UI and many tests: M.

### 11. A test helper builds its class lazily (effort S)
- **Where:** `tests/__init__.py:49-80` (`SilentTransport` is an empty class replaced by the result of `_silent()`).
- **Problem:** it is odd to read, and editors cannot follow it. It is written that way because `tests/__init__.py` must set `GLADE_HOME`
  before any `glade` import (line 11-14), which a top-level `from glade.river.transport import Transport` would break.
- **Fix:** move `SilentTransport` to `tests/helpers.py`, imported after the package `__init__` has set `GLADE_HOME`. Cosmetic.

### 12. Smaller notes
- `glade/river/rns.py` imports and configures RNS inside `start()` (fine) but `MAX_PACKET = RNS.Packet.ENCRYPTED_MDU` at import time (line 30)
  ties the constant to the installed RNS; a test pins it to 383, good, keep that test when RNS is upgraded.
- The Forager calls `t.send` on every transport for every retry (`_attempt`); with two networks one message is sent twice per attempt.
  Dedup makes it correct, and it is what you want for reliability; revisit when BLE and LoRa exist and bytes cost real air time.
- `Forager.history` and the UI both rebuild the whole conversation after each event (`ui/screens/chat.py`); fine until chats are long (see 9).
- `glade/app.py` is the TUI entry point and `run.py` (repo root) is the CLI; docs 02 and 05 name both correctly. Nothing to change.

## Which parts would benefit most from a TLA+ model

CLAUDE.md asks for a model before changing message state, delivery, dedup, retry, relaying or the crypto flow. These existing parts are the ones where a
model would have found problems earlier, or will be needed before the next change. I wrote none of them (the brief says not to).

1. **Replay window, `seen` pruning and ordering (item 2).** The strongest candidate. The properties: "a message is shown at most once", even after pruning;
   "a packet inside the window is shown once, one outside is refused"; "clock skew between two devices never loses a message". The Lean dedup model
   proves "never shown twice" only while `seen` never forgets. Pruning breaks that assumption, so it must be modelled before it is written.
2. **Retry and acknowledgements across more than one transport.** Lean (`proofs/GladeProofs/Retry.lean`) proves the single-transport machine
   (a SENT message never goes back, attempts are bounded). It does not cover two transports answering in different orders, late acks after "failed",
   or announces that reset the budget while a send is in flight. BLE and LoRa make all of these normal. A TLA+ model with concurrency (interleavings of
   `tick`, `ack`, `announce`, `restart`) can search the orders that a test cannot list.
3. **Relaying (M2):** hop count, "do not relay what you already saw", loops between three devices, and packet id stability when `hops` changes.
   Lean proved the id ignores hops; what is left is the whole-network behaviour (no storms, eventual delivery, no duplicates shown). Do it before any relay code.
4. **Restart and crash recovery in the Store:** message stored, packet queued, process killed between the two writes.
   `add_outgoing` is one transaction today (`store.py:76`), so the property holds; a model would pin it down so a later refactor cannot split it.
5. **The crypto flow for contact verification (M1.5 warnings and M3):** "a message is only shown as from X if the signature of X verifies and the nickname
   maps to the key", including rename and re-add. Small, but it is the part a human would get wrong when adding the warnings.

Not worth a model: the UI, the QR payload, the settings file, the size limit (Lean already proves it exactly).

## What this thread already changed (for reference)

Bugs 1 to 8 in [bugs-m1.md](bugs-m1.md); items 5 and 6 above; coverage from 88% to 99%; the commit suite (`scripts/check.sh`, about 6 s).
