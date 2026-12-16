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

## Added by the QA thread (thread "M1.2: QA")

Found while testing, not bugs. Same ranking idea (first matters most) and the same effort scale. Findings that are bugs are in [qa-m1.md](qa-m1.md).
Numbering continues from the list above.

### 13. Glade has no log file of its own (effort S)
- **Where:** `glade/__init__.py` (a `NullHandler` since the QA fix), every `log.exception` / `log.debug` in `forest/forager.py`, `river/rns.py`.
- **Problem:** dropped packets, failed sends and transport crashes are logged but go nowhere. The QA fix had to hide Python's fallback handler (it printed tracebacks over the CLI), so the information is now invisible. RNS has its own `reticulum/logfile`; Glade has none.
- **Fix:** a rotating `glade.log` (0600, `write_private`-style) in the data folder, level WARNING by default, never the message text or keys. Then QA-029 (RNS log growth) can be handled in the same place.

### 14. `Forager.receive` returns nothing (effort S, needed by QA-018)
- **Where:** `glade/forest/forager.py` `receive`, `glade/river/rns.py` `_received`.
- **Problem:** the caller cannot tell "stored", "duplicate", "dropped" and "failed to store". RNS acks every packet whatever happens (QA-018), and tests have to inspect the store to know what happened.
- **Fix:** return an enum (`STORED`, `DUPLICATE`, `DROPPED`) and let a store error propagate as one type; the transport then proves only for the first two.

### 15. The data folder itself is not forced to 0700 (effort S)
- **Where:** `glade/_mycel/files.py`, `identity.py`, `store/store.py` (`mkdir(mode=0o700, exist_ok=True)` only applies when it creates the folder).
- **Problem:** a folder that already exists as 0755 (made by hand, by an installer, or by `mkdir -p`) stays 0755. Files inside are 0600, so nothing leaks today, but a filename list and sizes do.
- **Fix:** `os.chmod(KEY_PATH, 0o700)` once at start, one helper called by both front-ends.

### 16. A lock file for the data folder (effort S, QA-022)
- **Where:** both front-ends, before `Forager(...)`.
- **Problem:** two processes can share one data folder; see QA-022 and QA-018.
- **Fix:** `fcntl.flock` on `<data folder>/lock`, released at exit. Android needs its own rule (one process per app), so keep it out of `_mycel/`.

### 17. No test drives a real terminal (effort S)
- **Where:** `tests/` (everything uses pipes or Textual's headless pilot).
- **Problem:** `run.secret()` takes the `getpass` branch only on a tty, Textual's real key handling (`\r` for Enter, Ctrl+C priority bindings, Ctrl+D) and the QR colours on a real terminal were never run by a test. QA used a small `pty` script for this.
- **Fix:** one `@slow` test with the standard `pty` module: start `run.py` and `glade/app.py`, type a first run, press Ctrl+C at a few prompts, check the exit code and that no traceback appears. About 60 lines, no new dependency.

### 18. Textual text rules are spread over six screens (effort S)
- **Where:** `glade/ui/screens/*.py`, `glade/ui/nickname.py`.
- **Problem:** every `Label(f"...{typed text}...")` is a possible markup crash (QA-001, 002 were two of them). `nickname.plain()` now exists, but nothing stops the next screen from forgetting it.
- **Fix:** a test that builds every screen with the nastiest strings (`[/]`, `[link=x]`, `[bold`) as username, nickname and typed link and renders it; add it to the commit suite so a new screen is covered by editing one list.

### 19. The `local` setting has no UI, and the guide needs it (effort S)
- **Where:** `glade/_mycel/settings.py`, `docs/08-internet-mode.md`.
- **Problem:** the only way to test internet mode on one computer is to hand-edit `settings.json` (guide now says so). Anyone who is internet-only (a server, a Raspberry Pi in a closet) has the same need.
- **Fix:** an "Also use the local network" toggle on the Network screen and CLI menu (default on).

### 20. Rules to copy into the M3 spec and the Kotlin app (effort S)
- Text rules found by QA that the phone app must share, so the two stay interoperable: a passphrase must be NFC-normalised (QA-030); a username or nickname is shown as plain text, with colour markup only if the user wants it and never links or actions; a nickname hint inside a `glade:` link is untrusted input; a message is acked only after it is stored (QA-018).

### Models that QA adds to the earlier list
- **Receive and acknowledge** (QA-018): states `arrived`, `stored`, `proved`; actions `store_ok`, `store_fails`, `prove`; invariant "the sender is told `SENT` only if the receiver stored it, or already had it". It belongs with the retry model (item 2 of the list above), because a missing proof is what makes the sender retry.
- **Backoff with a clock that moves backwards** (QA-019): add `clock_set_back` and `clock_set_forward` actions to the retry model; the property is "an unsent message is attempted again within one backoff window of real time".
