# Proofs (Lean 4) and how they are tied to the code

Python cannot be proven directly. So `proofs/` holds a **small Lean 4 model** of four pieces
of logic, written by reading the Python line by line (each Lean definition has a comment with
the Python function and line it mirrors), and `tests/test_proofs_conformance.py` runs the same
cases through the **real** code. A theorem that fails to prove, or a test that disagrees with
the model, is a bug report: see [bugs-m1.md](bugs-m1.md).

The goal is to find bugs, not to certify the program. Bugs 1 to 5 in `bugs-m1.md`
came out of a theorem that would not prove, a model that disagreed with the code, or its conformance test
(bugs 6 to 8 came from the unit tests and the code review).

## Run it

```
export PATH=$HOME/.elan/bin:$PATH     # elan (the Lean installer) puts lean and lake here
cd proofs && lake build                # a few seconds, no downloads, no Mathlib
cd .. && .venv/bin/python -m unittest tests.test_proofs_conformance
```

No `sorry`, no `axiom`: `grep -rn "sorry\|axiom" proofs/GladeProofs` finds nothing.
Install: `curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh`
(read the script first), or on NixOS `nix-shell -p elan`. The toolchain is pinned in
`proofs/lean-toolchain` (v4.37.0). Build output (`proofs/.lake/`) is not committed.

## What is modelled, and the theorems

SHA-256 and Ed25519 are **opaque** (`H`, `V` in Lean): every theorem holds for any hash and any
signature scheme, so none of them says anything about the strength of the crypto.

### (a) packet id: `proofs/GladeProofs/Packet.lean`, mirrors `glade/_mycel/packet.py`

| Theorem | Says | Test |
|---|---|---|
| `id_ignores_hops`, `verify_ignores_hops` | the id and the signature check do not depend on `hops` (any value) | `PacketIdTest.test_id_ignores_hops_for_every_hop_value`, `test_hopped_copy_...` |
| `id_is_hash_of_wire_without_hops` | id = first 8 bytes of SHA-256 over the wire bytes without byte 1 | `test_id_is_sha256_of_the_wire_bytes_without_the_hops_byte` |
| `same_id_if_only_hops_differ` | two accepted inputs that differ only in byte 1 have one id | `test_copies_that_differ_only_in_byte_1_...` |
| (no received time in `Packet.id`'s type) | the id cannot depend on when it arrived | `test_received_time_cannot_change_the_id` |
| `hopped_same_id_verify_and_hops` | a relayed copy has the same id and signature check, one more hop | `test_hopped_copy_has_the_same_id_and_still_verifies` |
| `hopped_refuses_exactly_at_max`, `hopped_wellformed` | `hopped` refuses at 255 hops and only then; what it returns is encodable | `test_hopped_stays_encodable_and_refuses_at_255` |
| `old_hopped_overflow` | the old, unguarded `hopped` at 255 was not encodable (bug 1, fixed) | `test_packet.test_hopped_refuses_to_go_past_one_byte` |

### (d) parse and the size limit: `Packet.lean` and `Size.lean`

| Theorem | Says | Test |
|---|---|---|
| `parse_short` | nothing shorter than `MIN_LEN` (146) is accepted | `test_no_input_shorter_than_min_len_is_accepted` |
| `parse_accepts_only_long` | what is accepted is at least 146 bytes and version 1 | `test_only_version_1_is_accepted`, `test_exactly_min_len_...` |
| `parse_toBytes` | `parse(to_bytes(p)) = p` for a well-formed packet | `test_round_trip_for_edge_and_random_packets` |
| `toBytes_parse` | `to_bytes(parse(raw)) = raw` for every accepted input | `test_whatever_parse_accepts_is_written_back_byte_for_byte` |
| `toBytes_length`, `packetLen_eq` | wire length = 66 + ciphertext + 64; a text of n bytes gives n + 146 | same tests, and `SizeLimitTest` |
| `limit_is_237`, `limit_without_network`, `limit_at_most_237` | the limit is 237 with RNS, also with no network, and never above 237 | `SizeLimitTest.test_limit_values`, `..._for_random_networks` |
| `exactly_237_accepted`, `exactly_238_refused` | the boundary | `test_237_bytes_fit_238_do_not_and_the_packet_is_383_bytes` |
| `accepted_fits`, `refused_does_not_fit` | an accepted text fits every network, and the limit is tight | same, and `test_a_packet_of_the_limit_fits_every_network_that_set_it` |
| `utf8_widths` | "é" is 2 bytes and an emoji 4 (the limit counts bytes) | the multibyte cases of the 237/238 test |

### (b) dedup: `Dedup.lean`, mirrors `Forager.receive` and `Store.add_incoming`

| Theorem | Says | Test |
|---|---|---|
| `never_shown_twice` | any sequence of arrivals, duplicates, junk and restarts shows each id at most once | `DedupTest.test_random_streams_with_duplicates_junk_and_restarts_show_each_message_once` |
| `invalid_changes_nothing` | a packet that fails a check writes nothing (junk cannot fill `seen`) | same (checks the `seen` row count) |
| `duplicate_changes_nothing`, `first_copy_is_shown` | the first valid copy is shown, later ones change nothing | same |
| `restart_changes_nothing` | the database is durable | `test_copy_arriving_after_a_restart_is_still_a_duplicate` |

### (c) retry state machine: `Retry.lean`, mirrors `Store.start_attempt/mark_sent/mark_failed/reset_attempts` and `Forager.tick/_peer_back/start`

| Theorem | Says | Test |
|---|---|---|
| `sent_stays_sent`, `sent_absorbing`, `sent_is_never_pending_or_to_retry` | after SENT, no event (tick, announce, ack, failure, late failure, restart) changes the state | `RetryModelTest.test_random_event_sequences_agree_with_the_model` |
| `attempts_bounded` | attempts never exceed `MAX_ATTEMPTS` (8) between resets | same |
| `announce_gives_fresh_budget`, `restart_gives_fresh_budget` | after an announce or a start, attempts are at most 1 and the basket is not "gave up" | same, and `test_announce_during_backoff_sends_at_once_with_a_fresh_budget` |
| `backoff_values`, `backoff_capped`, `backoff_mono`, `time_to_give_up` | 15, 30, 60, 120, 240, 300, 300 s; never decreasing; 1065 s (17 min 45 s) until it gives up | `test_backoff_numbers` |
| `received_stays_received`, `received_terminal` | no event changes a RECEIVED basket | `test_store.test_received_stays_received` |
| `old_received_becomes_pending`, `old_received_becomes_sent` | the store before the fix of bug 2 did change it | bug 2 |
| `exhausted_without_answer_becomes_failed`, `exhausted_tick_never_sends` | 8 attempts with no answer end as failed after one more backoff window, with no 9th attempt (bug 3, fixed) | `test_forager.NoAnswerTest`, and the differential test |

The differential test (`ModelBasket` in the test file) is the Python twin of `Retry.lean`'s
`step`. It runs 25 random sequences of ticks at random times, announces, acks, failures
(also late and repeated ones) and restarts through the real `Forager` and `Store`, and checks
after every event that the real state, attempt count and outbox row equal the model's.

## What is NOT covered

- **The cryptography.** Whether a signature really verifies, whether Box really hides the text,
  hash collisions (an 8-byte id *can* collide: 2^32 packets for a birthday collision; the model
  says nothing about it, and the test only shows no collision in 3000 packets).
- **Threads and the real clock.** The model is one basket, one event at a time. `tick` reads a
  snapshot of the queue and the database lock is assumed to make each statement atomic.
  `test_same_packet_from_many_threads_is_shown_once` hits it from 16 threads but proves nothing.
- **Time.** "Due" in `tick` is a free yes/no in Lean (so the theorems hold for every clock);
  the Python twin uses the real rule. Stored times, time zones, the forged or wrong sent time
  (M1.5) are not modelled.
- **The UTF-8 encoding and `str.strip()`.** The Lean side uses byte counts. Python's own
  `encode()` and Unicode whitespace are checked only by test cases (multibyte, NBSP, ideographic space).
- **What a transport does.** Acks, timeouts, RNS itself. A transport is "calls back with
  true/false, any number of times, late".
- **The UI, the CLI, contacts, settings, the QR payload, the RNS config.** Unit tests, not proofs.
- **Relaying** (M2), BLE, LoRa: not built yet. The packet model is ready for the relay
  properties (hops outside the id and the signature) but no relay logic is modelled.
- **sent_ms as a number.** Lean has its 8 bytes only. Python's `struct.pack(">Q")` range
  (0 to 2^64-1) is tested.
