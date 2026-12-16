import hashlib
import os
import RNS
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption, Encoding, NoEncryption, PrivateFormat,
    load_ssh_private_key,
)
from nacl.signing import SigningKey, VerifyKey

from glade.config import KEY_PATH

IDENTITY_FILE = KEY_PATH / "identity"
MIN_PASSPHRASE_LEN = 4


def _identity(key: Ed25519PrivateKey):
    """RNS identity whose keys are the Ed25519 key and its standard X25519 conversion.

    RNS private key = X25519 private (32) + Ed25519 seed (32). The X25519 part is the
    libsodium conversion, so the same key pair works for packet.py and for RNS.
    """
    seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    x25519 = bytes(SigningKey(seed).to_curve25519_private_key())

    identity = RNS.Identity(create_keys=False)
    identity.load_private_key(x25519 + seed)

    return identity


def public_identity(key: bytes):
    """RNS identity of someone else, from their 32-byte Ed25519 public key alone.

    RNS public key = X25519 public (the standard conversion of `key`) + Ed25519 public.
    It has the same hash as that person's own identity, so both sides compute the
    same RNS destination without ever exchanging an RNS key."""
    identity = RNS.Identity(create_keys=False)
    identity.load_public_key(bytes(VerifyKey(key).to_curve25519_public_key()) + key)
    return identity


def user_id(identity) -> bytes:
    """The user ID: the 32-byte Ed25519 public key (not RNS's 64-byte public key)."""
    return identity.sig_pub_bytes


def fingerprint(key: bytes) -> str:
    """Short, readable check value for a 32-byte key: 32 hex characters of its SHA-256 in
    groups of four. Two people can read it to each other to confirm they have the same key."""
    h = hashlib.sha256(key).hexdigest()[:32]
    return " ".join(h[i:i + 4] for i in range(0, 32, 4))


def create_identity(pwd, path=IDENTITY_FILE):
    if pwd is not None and len(pwd) < MIN_PASSPHRASE_LEN:
        raise ValueError(f"passphrase must be at least {MIN_PASSPHRASE_LEN} characters")

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    key = Ed25519PrivateKey.generate()
    enc = NoEncryption() if pwd is None else BestAvailableEncryption(pwd.encode())
    pem = key.private_bytes(Encoding.PEM, PrivateFormat.OpenSSH, enc)

    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # fails if it exists

    with os.fdopen(fd, "wb") as f:
        f.write(pem)

    return _identity(key)


def is_key_file(path=IDENTITY_FILE) -> bool:
    """Does the file at least look like an OpenSSH private key? A wrong passphrase and a
    damaged file raise the same errors when loading; this tells them apart."""
    try:
        return path.read_bytes().lstrip().startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----")
    except OSError:
        return False


def needs_passphrase(path=IDENTITY_FILE) -> bool | None:
    """True if the key is passphrase protected, False if not, None if it cannot be told."""
    try:
        load_ssh_private_key(path.read_bytes(), password=None)
        return False
    except TypeError:
        return True
    except (ValueError, OSError):
        return None


def load_identity(pwd=None, path=IDENTITY_FILE):
    """Raises ValueError (wrong passphrase) or TypeError (passphrase given for an
    unencrypted key, or missing for an encrypted one)."""
    key = load_ssh_private_key(path.read_bytes(),
                               password=pwd.encode() if pwd else None)
    if path.stat().st_mode & 0o077:   # a private key must not be readable by others: tighten it, like ssh insists
        os.chmod(path, 0o600)

    return _identity(key)
