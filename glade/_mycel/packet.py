"""Glade wire packet: the one format used on every network (RNS, BLE, LoRa).

    [ver:1][hops:1][sender:32][nonce:24][sent_ms:8][ciphertext:N][signature:64]

- sender      Ed25519 public key (the user ID).
- ciphertext  libsodium Box (X25519 + XSalsa20-Poly1305) from sender to recipient.
              X25519 keys are the standard conversion of the Ed25519 keys.
- signature   Ed25519 over ver + sender + nonce + sent_ms + ciphertext, so a relay
              can drop forged packets without being able to read them.
- hops        NOT signed and NOT hashed: relays change it.
- id          sha256(packet without the hops byte)[:8]. Received time is never part of it.
"""
import hashlib
import struct
import time
from dataclasses import dataclass

from nacl.exceptions import BadSignatureError, CryptoError
from nacl.public import Box
from nacl.signing import SigningKey, VerifyKey
from nacl.utils import random

VERSION = 1
_HEADER = struct.Struct(">BB32s24sQ")  # ver, hops, sender, nonce, sent_ms
_SIG_LEN = 64
_BOX_OVERHEAD = 16
MIN_LEN = _HEADER.size + _BOX_OVERHEAD + _SIG_LEN


@dataclass(frozen=True)
class Packet:
    version: int
    hops: int
    sender: bytes
    nonce: bytes
    sent_ms: int
    ciphertext: bytes
    signature: bytes

    @property
    def signed(self) -> bytes:
        """The bytes the signature covers."""
        return (bytes([self.version]) + self.sender + self.nonce
                + struct.pack(">Q", self.sent_ms) + self.ciphertext)

    @property
    def id(self) -> bytes:
        return hashlib.sha256(self.signed + self.signature).digest()[:8]

    def to_bytes(self) -> bytes:
        head = _HEADER.pack(self.version, self.hops, self.sender, self.nonce, self.sent_ms)
        return head + self.ciphertext + self.signature


def parse(raw: bytes) -> Packet:
    if len(raw) < MIN_LEN:
        raise ValueError("packet too short")
    version, hops, sender, nonce, sent_ms = _HEADER.unpack_from(raw)
    if version != VERSION:
        raise ValueError(f"unsupported packet version {version}")
    return Packet(version, hops, sender, nonce, sent_ms,
                  raw[_HEADER.size:-_SIG_LEN], raw[-_SIG_LEN:])


def verify(p: Packet) -> bool:
    """Signature check only. This is all a relay needs."""
    try:
        VerifyKey(p.sender).verify(p.signed, p.signature)
        return True
    except (BadSignatureError, ValueError):
        return False


def seal(seed: bytes, recipient: bytes, text: str, sent_ms: int | None = None) -> Packet:
    """Encrypt `text` to `recipient` (Ed25519 public key) and sign it with `seed` (Ed25519 seed)."""
    signing = SigningKey(seed)
    try:
        their_key = VerifyKey(recipient).to_curve25519_public_key()
    except (ValueError, RuntimeError):   # wrong length, or 32 bytes that are not a usable key
        raise ValueError("Not a valid public key.") from None
    box = Box(signing.to_curve25519_private_key(), their_key)
    nonce = random(Box.NONCE_SIZE)
    ciphertext = box.encrypt(text.encode(), nonce).ciphertext
    sent_ms = int(time.time() * 1000) if sent_ms is None else sent_ms
    p = Packet(VERSION, 0, bytes(signing.verify_key), nonce, sent_ms, ciphertext, b"")
    return Packet(p.version, p.hops, p.sender, p.nonce, p.sent_ms, p.ciphertext,
                  signing.sign(p.signed).signature)


def open_packet(seed: bytes, p: Packet) -> str:
    """Verify and decrypt. Raises ValueError if forged or not addressed to this key."""
    if not verify(p):
        raise ValueError("bad signature")
    me = SigningKey(seed)
    box = Box(me.to_curve25519_private_key(), VerifyKey(p.sender).to_curve25519_public_key())
    try:
        return box.decrypt(p.ciphertext, p.nonce).decode()
    except (CryptoError, UnicodeDecodeError):
        raise ValueError("not for this key") from None


MAX_HOPS = 255   # the hops field is one byte


def hopped(p: Packet) -> Packet:
    """Copy for relaying, with one more hop. Signature and id are unchanged.
    Raises ValueError at 255 hops (one byte): a relay has its own, lower, limit and checks it first."""
    if p.hops >= MAX_HOPS:
        raise ValueError("hop count at maximum")
    return Packet(p.version, p.hops + 1, p.sender, p.nonce, p.sent_ms, p.ciphertext, p.signature)
