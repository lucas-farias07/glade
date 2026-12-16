# Bugs found in M1 (thread "M1.2: proofs and tests")

Found by the Lean models ([proofs.md](proofs.md)), the conformance tests, fuzzing and the new
unit tests. Severity: **high** = loses or duplicates a message or leaks data; **medium** = wrong
state a user can see; **low** = needs odd input, a future code path, or is cosmetic.
Nothing found is high. Status says what was done.

## 1. `hopped()` breaks a packet that already has 255 hops (low, latent until M2)

- **Where:** `glade/_mycel/packet.py`, `hopped()`. Found by: Lean `hopped_overflow`.
- **What:** `hopped` adds one to `hops` without a limit. At 255 the byte is 256 and `to_bytes()` raises
  `struct.error` ("'B' format requires 0 <= number <= 255"), which is not a `ValueError`, so a relay
  that forgets to check the limit first would crash on the packet instead of dropping it.
- **Reproduce:** `packet.hopped(dataclasses.replace(p, hops=255)).to_bytes()`.
- **Impact:** none in M1 (nothing calls `hopped` yet). M2's relay loop will.
- **Status:** fixed in "Make hopped() refuse a packet at 255 hops": `hopped` raises `ValueError("hop count at maximum")`; the relay checks its own (lower) limit first.

## 2. A RECEIVED basket can be changed to PENDING or SENT by the store calls (low)

- **Where:** `glade/store/store.py`, `start_attempt()` and `mark_sent()` (the SQL only excludes `SENT`).
  Found by: Lean `received_becomes_pending`, `received_becomes_sent` (the "RECEIVED is terminal" theorem would not prove).
- **What:** a basket someone sent us is never in the outbox and the Forager never calls these for it, so
  it cannot happen today. But the guard is one `!= SENT` away from the rule "RECEIVED is terminal":
  `start_attempt(id_of_a_received_basket)` made it PENDING, and `mark_sent` made it SENT.
- **Reproduce:** store a RECEIVED basket, call `store.start_attempt(id, now)`: state is PENDING.
- **Status:** fixed in "Only let the store change baskets that are still to deliver": both statements now only touch PENDING and TO_RETRY rows.

## 3. A basket that used all 8 attempts with no answer never shows as failed (low now, medium for BLE and LoRa)

- **Where:** `glade/forest/forager.py`, `tick()` and `gave_up()`. Found by: Lean `exhausted_without_result_is_stuck`.
- **What:** `docs/05` says a transport that cannot report acks may never call `on_result`. Then the basket is
  PENDING after each attempt, never TO_RETRY. After the 8th attempt `tick` skips it and `gave_up` needs
  TO_RETRY, so it shows "retrying (8/8)" forever instead of "failed, will retry when they are back".
  RNS always reports (it has its own 10 s timeout), so M1 is not hit.
- **Reproduce:** a transport whose `send` never calls back; tick 8 times with the clock advanced.
- **Status:** fixed in "Mark a basket failed when its last attempt is never answered": `tick` marks a PENDING basket as failed when its 8th attempt has had a full backoff window with no answer.

## 4. Sent times before 2023 come back 1 ms off from the store (low, cosmetic)

- **Where:** `glade/store/store.py`, `ms()`: `int(dt.timestamp() * 1000)` truncates (`1079941470290.9999`).
  Found by: the store round-trip check in `test_proofs_conformance`/`test_store`.
- **What:** about 0.2 to 0.9 % of millisecond values between 1970 and 2023 are stored one less; present
  day values happened to be exact in 600 000 samples. It never touches the id (stored separately) or
  the display (seconds), and would only matter for ordering two baskets 1 ms apart.
- **Status:** fixed in "Round the stored milliseconds instead of cutting them": `round()`.

## 5. `Forager.send` raises non-`ValueError` for an unusable key or text (low)

- **Where:** `glade/forest/forager.py` `send()` and `glade/_mycel/packet.py` `seal()`.
  Found by: fuzzing with odd inputs.
- **What:** a recipient key that is 32 bytes but not a valid point raises `nacl.exceptions.RuntimeError`
  ("Unexpected library error"), and a text with a lone surrogate raises `UnicodeEncodeError` with a
  Python message. The TUI and CLI catch only `ValueError`, so the first crashes the screen. Contacts
  are validated when added (`parse_key`), so the key can only be bad if `contacts.json` is edited by hand.
- **Status:** fixed in "Refuse an unusable key or text with a ValueError": both become a `ValueError` with a clear message.

## 6. Contacts accept a blank nickname, and rename does not strip (low)

- **Where:** `glade/_mycel/contacts.py`, `add_contact()` and `rename_contact()`; the TUI's rename box
  (`manage_contacts.py`) passes what was typed. Found by: probing the contacts layer while writing its unit tests.
- **What:** `add_contact("   ", key)` saved a nickname of three spaces (a contact with an invisible name in the
  list); renaming to spaces did the same; " bob " and "bob" were two different names; renaming an id that is gone
  raised `KeyError`. `account.add_friend` stripped first, so only the rename box and direct callers were exposed.
- **Reproduce:** `contacts.add_contact("   ", key)`, or type spaces in the rename box.
- **Status:** fixed in "Clean nicknames in the contacts layer": both functions strip and refuse a blank one;
  an unknown id is `ValueError("No such contact.")`.

## 7. `Store()` leaves its connection open when the file is not a database (low)

- **Where:** `glade/store/store.py`, `__init__`. Found by: a `ResourceWarning` while writing the corrupt-file test.
- **What:** when the schema step fails (corrupt file, locked), the exception left the connection (and the file)
  open until garbage collection.
- **Status:** fixed in "Close the store's connection when opening it fails": the connection is closed
  before the error goes up.

## 8. `profile.json` is written world-readable (0644), not 0600 (low)

- **Where:** `glade/_mycel/account.py`, `save_username`. Found by: the improvement review (`ls -l` of the data folder: `identity` was 0600, `profile.json` 0644).
- **What:** the username file used `write_text`, so it got the umask default and was written in place.
  Contacts, settings and the RNS config already used a private, replace-whole writer, each with its own copy of the code.
- **Status:** fixed in "Write every small file privately": one `write_private` in `glade/_mycel/files.py`
  (0600 file, 0700 folder, temporary file, `fsync`, `os.replace`) now used by profile, contacts, settings and the
  RNS config. `tests/test_files.py` checks the modes of all four.

## Not fixed (user decides, or belongs to a later milestone)

- **A user can add their own key as a contact** and send themself a message that can never be delivered
  (the Forager drops its own packets). Belongs to the M1.5 contact warnings. Reproduce: `account.add_friend(my_key, "me")`, send.
- **A received message may be empty or whitespace only.** `send` refuses it, `receive` does not (a modified
  client can send one); it is stored and shown as a blank line. Left as is: the packet format allows it.
