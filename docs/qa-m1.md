# QA report for M1 (thread "M1.2: QA")

Exploratory testing of the TUI and the CLI on branch `mvp-chat`, by hand and with scripts, always in a
temporary `GLADE_HOME`. Severity: **high** = data loss, crash, security or privacy problem, or the app cannot be used;
**medium** = wrong behaviour with a workaround; **low** = cosmetic or needs odd input.
Bugs from the earlier proofs thread are in [bugs-m1.md](bugs-m1.md) and design notes in [improvements-m1.md](improvements-m1.md); nothing here repeats them.

**Summary:** 31 findings. 17 fixed (3 high, 10 medium, 4 low), 14 open (1 high, 4 medium, 9 low). The one open high item (QA-018) needs a delivery
change and a TLA+ model first, so it is left for the user (see its entry).

Hashes: the markup fix is `ea4f0f9` (with `f2dda60`, the test update that follows it).

## Fixed

### QA-001 (high) A username like `a[/b]` made the TUI crash at every start
- **Steps:** TUI first run, type the username `a[/b]` (or `[/]`, `[link=http://x]`), create the identity. The login screen crashes with `MarkupError`, and since the name is saved, so does every later start. Only deleting `profile.json` (or using the CLI) gets out.
- **Expected:** the name is shown as typed. **Actual:** the login and menu labels read it as Textual markup.
- **Status:** fixed in `ea4f0f9`. Test: `tests/test_tui_qa.py`.

### QA-002 (high) Typing `glade:[/]:00` in "Add contact" crashed the TUI
- **Steps:** menu, Add contact, key box `glade:[/]:00`, Add. The error text "Unsupported glade link version '[/]'" repeats the input and was parsed as markup.
- **Status:** fixed in `ea4f0f9`.

### QA-003 (medium) A nickname from a link could carry click actions
- **Steps:** add a contact with the link nickname `[@click=app.quit]x[/]` (the TUI uses the link's nickname when the nickname box is empty, so a QR from a stranger can set it). Open the chat and click the title: the app quits. `[link=...]` made a clickable link too.
- **Expected:** colours like `[red]bob` keep working (a decision of the earlier thread), actions and links do not. **Status:** fixed in `ea4f0f9` (links and actions are dropped; the "Added" toast is plain text).

### QA-004 (high) TUI setup: Enter in the username box created a permanent identity with no passphrase
- **Steps:** first run, type `bob`, press Enter. The identity is created at once, without passphrase, with only an 8-second toast. The identity file is permanent.
- **Expected:** Enter moves to the next box. **Status:** fixed in `352190c`: Enter in the username goes on to the passphrase; an empty passphrase box or the repeat box finishes.

### QA-005 (medium) A damaged identity file looked like a wrong passphrase, for ever
- **Steps:** truncate or fill `identity` with junk, start the CLI: "Password incorrect" is printed in an endless loop (Ctrl+C to leave); in the TUI the message never changes and gives no hint.
- **Status:** fixed in `8f80cc5`: a file that is not an OpenSSH key, or cannot be read, stops the login with "The identity file is damaged...". A wrong passphrase still allows another try.

### QA-006 (medium) A damaged `contacts.json` crashed the contact screens
- **Steps:** write `{` or `[]` or `{"a": 1}` into `contacts.json`; CLI "Text friend" and the TUI Text/Manage screens crash with a traceback.
- **Status:** fixed in `4abc95e`: they say "The contacts file is damaged, nothing was changed" and never overwrite it (the earlier decision). A wrongly shaped file counts as damaged.

### QA-007 (medium) A damaged, read-only or locked `glade.db` gave a traceback at login
- **Steps:** `head -c 5000 /dev/urandom > glade.db` (or `chmod 400`), log in.
- **Status:** fixed in `19aab6a`: "Cannot open the message store ...: move it away (the messages in it are lost) and start again", in the CLI and on the TUI login screen. The file is left untouched.

### QA-008 (medium) Disk full: sending crashed the chat
- **Steps:** data folder on a 96 KB tmpfs (`unshare -Urm`), send until full. `sqlite3.OperationalError` escaped from `Forager.send` and crashed both chats.
- **Status:** fixed in `19aab6a`: `send` raises `ValueError("Could not save the message, it was not sent: ...")` and nothing is sent. Receiving on a full disk is QA-018.

### QA-009 (low) `profile.json` with a username that is not text crashed the CLI
- `{"username": {"a": 1}}` gave `AttributeError`. Fixed in `8f80cc5` (falls back to the device name).

### QA-010 (medium, privacy) A world-readable identity file was accepted without a word
- `chmod 644 identity`, log in: works, nothing said. ssh refuses; here the key stayed readable by every user. Fixed in `8f80cc5`: login tightens it to 0600.

### QA-011 (low) The CLI printed a 25-line traceback when RNS could not start
- Hosting on a port that is in use: the app survived and reported it (good), but Python's last-resort log handler also dumped the traceback on the terminal. Fixed in `a17dfe7` (a `NullHandler` on the `glade` logger; Glade has no log file yet, see improvements 13).

### QA-012 (medium, safety) The CLI printed a link's nickname with raw control characters
- **Steps:** CLI Add friend with `glade:1:<key>?n=%1b%5b2J`: the "Nickname [..]" prompt and "Added ..." line wrote the escape sequence to the terminal. Fixed in `a17dfe7` (`printable()`).

### QA-013 (medium) The CLI chat kept showing `[pending]` for a message that was delivered
- A message sent over the real network is acked a moment later, but the printed line never changes; only `/history` showed `[sent]`. Fixed in `5747fc5`: the chat prints `delivered: <text>` when the ack arrives.

### QA-014 (medium) Nothing said that no network was running
- RNS off, or RNS failed to start: the chat accepts messages and shows "pending" with no reason. Fixed in `5747fc5`: both chats say "No network is running (RNS is off, or it could not start)...".

### QA-015 (low) Login for a key without a passphrase gives no hint
- Typing anything but Enter gives "Password incorrect". Fixed in `8f80cc5`: the prompt says "no passphrase set: just press Enter" (CLI) and the placeholder "none set: leave empty" (TUI).

### QA-016 (low) A node host with a trailing line break passed validation
- `parse_node("host\n:80")` was accepted (`$` matches before a final newline), so it could reach the generated RNS config. Not reachable from the UIs (single-line inputs), but a hand-edited `settings.json` could. Fixed in `3625000`.

### QA-017 (medium) First run in a folder that cannot be written crashed
- `GLADE_HOME` read-only or a file: CLI traceback, TUI crash screen, after the user had typed everything. Fixed in `15c8a27`: "Cannot write in the data folder ...", and the CLI stops instead of asking again.

## Open

### QA-018 (HIGH) A received message is lost, and still acknowledged, if saving it fails
- **Steps:** a second process holds the database lock (or the disk is full) while a message arrives: `Forager.receive` raises `OperationalError: database is locked`, the message is not stored and not in `seen`. RNS (`Destination.receive` in 1.5.7) catches the callback's exception and **still sends the delivery proof** because the destination uses `PROVE_ALL`, so the sender shows `SENT` and never retries. (Reproduced with `Forager.receive` and a locked database; the RNS order was read in `RNS/Destination.py:415` and `RNS/Transport.py:2599`.)
- **Why open:** the fix changes when the ack is given (delivery logic), so CLAUDE.md asks for a TLA+ model first.
- **Suggested fix:** `PROVE_APP` with a `proof_requested_callback` that returns true only if `Forager.receive` stored (or already had) the packet; make `Forager.receive` return that fact. Model: "SENT implies the receiver has stored it", with a store that can fail. Until then, QA-022 (two processes on one folder) is the easy way to hit it.

### QA-019 (medium) A clock that jumps backwards stalls the retries
- **Steps:** unsent message, clock set back by 1 hour: `tick()` waits until `now >= last_attempt + backoff`, so no retry for an hour (a fake-clock script: 5 minutes of ticks after the jump made 0 sends). It recovers when the friend's announce arrives (every 5 minutes) or after the hour. Forward jumps burn the 8 attempts at once. Also, sent times are the sender's clock, so after a jump back new messages sort before old ones.
- **Why open:** retry timing, needs the model. **Suggested fix:** treat `now < last_attempt` as due (or use a monotonic clock for backoff).

### QA-020 (medium) Messages from an unknown sender cannot be read
- They are stored and a toast says "New message from unknown 1a2b 3c4d", but the pick screens list only contacts and the toast shows 9 characters of a hash, not the key, so the user cannot add that person. The docs call this "stored rather than lost"; for the user it is lost.
- **Suggested fix:** an "Unknown senders" entry in the pick list with the full key and "Add as contact" (M1.5 contact work).

### QA-021 (medium) No feedback on whether the internet node is reachable, or whether RNS is running at all
- Node `nonexistent.invalid:4965`, `127.0.0.1:1` or a hosting port in use: the UI says "Internet: connecting to the node ..." / "hosting a node"; the reason is only in `reticulum/logfile`. After a failed start, Network settings still says "RNS on". This is where the two-network test will hurt: a silent firewall looks the same as success. docs/08 now says where to look.
- **Suggested fix:** show per-interface state (`RNS.Transport.interfaces[i].online`) and the transport's `problems` in Network settings and the chat header.

### QA-022 (medium) Two Glade processes can run on one data folder
- Both open the same `glade.db`, retry the same outbox and send everything twice; when one holds the database lock the other loses incoming messages (QA-018). Nothing stops or warns.
- **Suggested fix:** an exclusive `flock` on `<data folder>/lock` taken at login in both front-ends ("Glade is already running on this data folder").

### QA-023 (low) Pasting several lines into the chat keeps only the first line, silently
- TUI chat, paste `a\nb\nc`: the box holds `a`. **Suggested fix:** handle `Paste` and tell the user ("only the first line was kept").

### QA-024 (low) Only the last 100 (TUI) or 20 (CLI) messages can be read
- `SHOWN = 100` and `[-20:]`: older ones are in `glade.db` but unreachable. Needs paging (improvements 9).

### QA-025 (low) TUI menu: the actions are below the fold, and "4. Switch username" does nothing
- At 80x24 the menu shows the banner, key and QR; the first of the six buttons is 40 rows down (it scrolls, and Tab reaches it). The "Switch username" button only says "Not implemented yet." (the CLI has it). No size from 120x40 down to 1x1 crashed any screen.
- **Suggested fix:** buttons first and the QR behind "Show QR code" (it already has that button), or hide the QR when the terminal is short; remove or implement the dead button.

### QA-026 (low) Delete contact has no confirmation, and deleting keeps the chat
- One click deletes the contact (its key is then gone from the app). The conversation stays in `glade.db` and comes back if the key is added again, and unsent messages to that key are still retried and delivered when the friend appears. A user who deletes a contact will expect the chat and the queue to go too. **Design decision for the user**; at least add a confirmation.

### QA-027 (low) Look-alike and odd nicknames are accepted
- `café` (NFC) and `café` (NFD) are two nicknames that look the same; `Bob`/`bob`, `alice` with a zero-width space, a Cyrillic `а`, a name made only of U+200B, a right-to-left override and a 100,000-character name are all accepted. The earlier thread decided "nicknames are kept as typed" (`test_odd_nicknames_are_kept_as_typed`), and look-alikes are part of the M1.5 contact warnings; listed so they are not forgotten. Not rejecting control characters is safe because both UIs defuse them when drawing.

### QA-028 (low) Ctrl+D does nothing in the TUI
- The CLI says "Ctrl+C/Ctrl+D exit"; the TUI quits with Ctrl+C on the menu and Ctrl+Q everywhere (Ctrl+C elsewhere shows "Press ctrl+q to quit"). The login and setup screens do not say so.

### QA-029 (low) The RNS log file grows without limit
- On a network where multicast does not work (this laptop's Wi-Fi) RNS writes an error line every 4 seconds to `reticulum/logfile`: about 170 bytes each, roughly 3.5 MB a day, with no rotation. **Suggested fix:** lower the level for AutoInterface or rotate the file at start.

### QA-030 (low) The passphrase is not Unicode-normalised
- `café` typed as one character at creation and as `e` plus an accent at login (another keyboard, OS or phone) fails with "Password incorrect". Fix touches the key derivation input, so it is left for the M1.5 crypto review: normalise to NFC when creating, and try as-typed then NFC at login.

### QA-031 (low) The Ed25519 key is visible in announces, and message length is not hidden
- Not a bug, listed because the checks were done. A proxy between two real nodes (host and client over `127.0.0.1`) captured 1,795 bytes: the message texts were **not** in the capture, the node's public key **was** (the announce). Ciphertext length follows the text length (no padding). Already in the docs ("announce privacy", "sender privacy").

## What was tested and passed

- **First run, CLI and TUI:** no passphrase, short (`ab`: refused, `abcd`: warned), long, mismatched repeat then correct, Ctrl+C / Ctrl+D at the username, passphrase and repeat prompts (exit 0, no traceback, no files written); login right, wrong, empty; missing and garbage `profile.json`; `identity` empty, garbage, a folder.
- **Modes:** after a full run with real RNS, every file Glade writes is 0600 (`identity`, `profile.json`, `contacts.json`, `settings.json`, `glade.db`, `reticulum/config`), and `reticulum/` is 0700, so RNS's own 0644 files (`logfile`, `storage/transport_identity`) are not reachable by other users. With `umask 000` and a pre-existing 0755 data folder the files stay 0600 and `reticulum/` 0700; the data folder itself keeps the mode it had (low: `GLADE_HOME` should be 0700).
- **Secrets:** nothing secret in `reticulum/logfile` or in any traceback seen; the passphrase is read with `getpass` on a terminal; the wire capture above.
- **Contacts:** bare key, `glade:` link with and without nickname, duplicate key (allowed, M1.5), duplicate nickname (refused), 63/66 hex, `0x`, all-zero and low-order keys (refused), upper case, spaces and newlines around the key, URI version 2, uppercase scheme, `%00`, `%ff`, `+`, `#`, 10,000-character hint, emoji, markup, own key (allowed, known).
- **Chat (fake network, two and three users):** empty, whitespace, 237 and 238 bytes, a multibyte character straddling the limit (236 + `é`), 59 and 60 emoji, line breaks, NUL, ESC, RTL override, a lone surrogate (refused), send to self, send to a bad key; 3,000 messages (4 ms each with the fsync, `history()` 13 ms, TUI chat opens in 0.3 s, 55 MB); the two-way, offline-then-online and unknown-sender cases.
- **Garbage at the receiver:** empty, random, truncated, bit-flipped, wrong version, replayed, relayed copy (hops changed), forged sender, sealed to another key, own packet: all dropped silently and none enters `seen`. Times in 1970, 2999 and 9999 are accepted (improvements 2); times of 2^62 and above are dropped but still acked by RNS.
- **Crash safety:** `kill -9` inside `Transport.send`: the message was PENDING with attempt 1, and the next start retried it. A restart leaves one row in `outbox` per unsent message.
- **Terminal:** every TUI screen at 120x40, 80x24, 60x20, 40x15, 30x10, 20x6, 10x3 and 1x1: no exception, all scroll. Ctrl+C / Ctrl+D at all 14 CLI prompts: clean exit.
- **Network settings:** 33 host/port inputs through `parse_node` (one bug, QA-016); RNS off then on; unresolvable host and closed port (app keeps running); hosting on a port in use (reported, app survives, QA-011 fixed); a bad port written by hand (ignored).
- **docs/08, step by step on localhost:** Option A through the CLI menus (host on 46500, client to `127.0.0.1:46500`, keys swapped, a message each way, ack shown); it needs `"local": false` on one machine (fixed in `62ad69b`). Option B with the doc's `rnsd` config, two Glade clients, a message through the node. Problems found in the guide: no mention of `local`, `rnsd` prints nothing and its log only says "Started", Glade's own log path is not given, no warning that hosting opens the port, no "connected" indicator (QA-021). All but the last are fixed in the guide.
- **Full suite:** `scripts/check.sh --all` passes at HEAD (343 tests, 0 skipped, with the live RNS tests); `scripts/check.sh` passes too (about 8 s).

## Not tested

- Real Wi-Fi (AutoInterface multicast does not work on this laptop's Wi-Fi: "No multicast echoes"), two physical machines, NAT, CGNAT, a real firewall, a VPS, public nodes: the user will do these.
- A phone camera scanning the QR; light and dark terminal themes in a real terminal emulator (the QR style was only checked in the pilot, by the existing tests).
- `kill -9` at other instants (between the `outbox` insert and the send is one transaction, not split-tested); power loss.
- A system clock jump on the **receiver** while a message is in flight; DST changes.
- Windows and macOS; screen readers.
