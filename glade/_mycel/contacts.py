import json
import os
import uuid

from glade._mycel.payload import parse_key
from glade.config import KEY_PATH

CONTACT_FILE = KEY_PATH / "contacts.json"

def load_contacts() -> dict:
    # {guid: {"nickname": str, "key": hex str}}
    if not CONTACT_FILE.exists():
        return {}
    return json.loads(CONTACT_FILE.read_text())


def _save(contacts: dict) -> None:
    CONTACT_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = CONTACT_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(contacts, f, indent=2)
    os.replace(tmp, CONTACT_FILE)  # swap whole file. no half-written json.


def add_contact(nickname, key) -> bool:
    nickname = nickname.strip()
    if not nickname:
        raise ValueError("nickname required")
    key = parse_key(key).hex()  # ValueError if not a 32-byte hex Ed25519 key

    contacts = load_contacts()
    if any(c["nickname"] == nickname for c in contacts.values()):
        return False

    contacts[str(uuid.uuid4())] = {"nickname": nickname, "key": key}
    _save(contacts)
    return True

def rename_contact(guid, nickname) -> bool:
    nickname = nickname.strip()
    if not nickname:
        raise ValueError("nickname required")
    contacts = load_contacts()
    if guid not in contacts:
        raise ValueError("No such contact.")
    if any(g != guid and c["nickname"] == nickname for g, c in contacts.items()):
        return False
    contacts[guid]["nickname"] = nickname
    _save(contacts)
    return True


def delete_contact(guid) -> None:
    contacts = load_contacts()
    contacts.pop(guid, None)
    _save(contacts)
