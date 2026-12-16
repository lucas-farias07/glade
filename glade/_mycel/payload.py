"""What a contact QR code (or a pasted string) carries. See docs/07-contact-qr.md.

    glade:1:<64 hex chars: the Ed25519 public key>[?n=<nickname, percent-encoded>]

A bare 64-character hex key is accepted too.
"""
from urllib.parse import parse_qs, quote

from nacl.bindings import crypto_sign_ed25519_pk_to_curve25519

SCHEME = "glade:"
VERSION = "1"
MAX_NICK_ENCODED = 40  # keeps the QR small enough for a 60-column terminal box


def parse_key(text: str) -> bytes:
    """Validate a hex Ed25519 public key. Raises ValueError with a message for the user."""
    text = text.strip()
    if not text:
        raise ValueError("Key required.")
    try:
        key = bytes.fromhex(text)
    except ValueError:
        raise ValueError("Key must be hex.") from None
    if len(key) != 32:
        raise ValueError("Key must be 32 bytes (64 hex characters).")
    try:
        crypto_sign_ed25519_pk_to_curve25519(key)  # rejects points that are not usable keys
    except RuntimeError:
        raise ValueError("Not a valid public key.") from None
    return key


def encode(key: bytes, nickname: str = "") -> str:
    uri = f"{SCHEME}{VERSION}:{parse_key(key.hex()).hex()}"
    nickname = nickname.strip()
    while nickname and len(quote(nickname, safe="")) > MAX_NICK_ENCODED:
        nickname = nickname[:-1]
    return f"{uri}?n={quote(nickname, safe='')}" if nickname else uri


def decode(text: str) -> tuple[bytes, str]:
    """Return (key, nickname hint). Hint is "" when absent."""
    text = text.strip()
    if not text.lower().startswith(SCHEME):
        return parse_key(text), ""
    body, _, query = text[len(SCHEME):].partition("?")
    version, _, key = body.partition(":")
    if version != VERSION:
        raise ValueError(f"Unsupported glade link version '{version}'.")
    nick = parse_qs(query).get("n", [""])[0].strip()
    return parse_key(key), nick
