# Contact payload (QR code and paste)

## What it is

What a friend scans or pastes to add you. The Kotlin app must read and write exactly the same thing. Code: `glade/_mycel/payload.py` (format and validation) and `glade/_mycel/qr.py` (drawing). Tests: `tests/test_payload.py`, `tests/test_qr.py`.

## Format

```
glade:1:<64 hex characters>[?n=<nickname>]
```

- `glade:` is the scheme, so a scanner or a person can tell it apart from other text.
- `1` is the payload version. A reader must **reject** versions it does not know.
- The hex is the **32-byte Ed25519 public key** (the user ID), in lowercase when written, any case when read.
- `n` is an optional nickname suggestion, percent-encoded (UTF-8). It is only a hint: the person adding the contact can type another one, and it must still be unique in their list. Writers cut it so the encoded form is at most 40 characters, which keeps the QR small. Readers ignore unknown parameters.
- Example: `glade:1:0b6f…c3e1?n=bob`

A **bare 64-character hex key** is also accepted wherever a key is pasted.

## Validation (same in the TUI, the CLI and `contacts.json`)

1. Not empty.
2. Hex only.
3. Exactly 32 bytes.
4. A usable Ed25519 public key (libsodium must be able to convert it to X25519). Small-order points and values that are not on the curve are rejected, because no message could be encrypted to them.
5. The nickname must be non-empty (typed, or taken from `n`) and unique.

The 64-byte RNS public key (what `RNS.Identity.get_public_key()` returns) is rejected.

## The QR code

- Made with `segno` (pure Python), error correction level M, always a full QR (never Micro QR, which phones read poorly).
- Drawn with half-block characters, two QR rows per text row, so modules are roughly square. A typical code is 45 columns by 23 rows.
- **Quiet zone:** 4 modules on every side, as the QR standard asks, and it is part of the drawing.
- **Colours:** the characters only say which half of a cell is dark. The code must be shown **black on white** whatever the terminal theme: the CLI wraps each line in `ESC[30;47m` when stdout is a terminal, and the TUI sets the style `black on white`. Without that, a dark terminal draws light modules on a dark field, an inverted code that many scanners reject.
- The menu code carries the user's username as the nickname hint.
- In the TUI the code is centred in the menu box and a "Hide QR code" / "Show QR code" button under the key toggles it.

### What was checked

Rendered to pixels the way a terminal draws it (each character one module wide and two tall) and decoded with zxing-cpp and OpenCV, on 40 random keys with nicknames from none to the longest allowed:

| Case | zxing-cpp | OpenCV |
|------|-----------|--------|
| black on white, 6 px per module | 40/40 | 39/40 |
| 3 px per module (small or far away) | 40/40 | 39/40 |
| 3 px per module and blurred | 40/40 | 40/40 |
| inverted (unstyled text on a dark terminal) | 0/40 | 0/40 |
| inverted, scanner that retries inverted | 40/40 | not tried |
| no quiet zone, on a dark background | 0/40 | 0/40 |

The TUI was also decoded from the cells Textual actually paints. This check was done by hand with a scratch virtualenv, because the decoders are not project dependencies. Not tested: a real phone camera pointed at a real screen.

## Not built

- Importing a QR from an image file, and scanning with a webcam. A terminal has no camera, so paste comes first.
