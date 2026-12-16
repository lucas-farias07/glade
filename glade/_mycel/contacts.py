import json
import uuid

from glade._mycel.files import write_private
from glade._mycel.payload import parse_key
from glade.config import KEY_PATH

CONTACT_FILE = KEY_PATH / "contacts.json"

def load_contacts() -> dict:
    # {guid: {"nickname": str, "key": hex str}}
    if not CONTACT_FILE.exists():
        return {}
    try:
        data = json.loads(CONTACT_FILE.read_text())
        ok = isinstance(data, dict) and all(
            isinstance(c, dict) and isinstance(c.get("nickname"), str) and isinstance(c.get("key"), str)
            for c in data.values())
    except ValueError:
        ok = False
    if not ok:   # never guess and never overwrite: the user can still fix or move the file
        raise ValueError(f"The contacts file is damaged, nothing was changed: {CONTACT_FILE}")
    return data


def _save(contacts: dict) -> None:
    write_private(CONTACT_FILE, json.dumps(contacts, indent=2))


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
