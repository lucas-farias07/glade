import os
import RNS
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption, Encoding, NoEncryption, PrivateFormat,
    load_ssh_private_key,
)

from glade.config import KEY_PATH

IDENTITY_FILE = KEY_PATH / "identity"
MIN_PASSPHRASE_LEN = 4


def _identity(key: Ed25519PrivateKey):
    seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    
    x = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
             info=b"glade-x25519-v1").derive(seed)

    identity = RNS.Identity(create_keys=False)
    identity.load_private_key(x + seed)

    return identity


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


def load_identity(pwd=None, path=IDENTITY_FILE):
    key = load_ssh_private_key(path.read_bytes(),
                               password=pwd.encode() if pwd else None)

    return _identity(key)