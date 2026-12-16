"""Setup, login and add-friend. No UI code: run.py and the TUI both call this,
so a fix here lands in both."""
import json
from getpass import getuser

from glade._mycel import contacts, identity, payload
from glade.config import KEY_PATH

PROFILE = KEY_PATH / "profile.json"
SHORT_PASSPHRASE_LEN = 8  # below this we warn, we do not refuse

NO_PASSPHRASE_WARNING = "No passphrase: anyone who copies your key file can act as you."
SHORT_PASSPHRASE_WARNING = ("Short passphrase: protects against casual access, "
                            "not against someone who copies your file.")


class LoginError(Exception):
    pass


def has_identity() -> bool:
    return identity.IDENTITY_FILE.exists()


def read_username() -> str:
    """The saved username, or the device name if profile.json is missing or unreadable."""
    try:
        return json.loads(PROFILE.read_text())["username"]
    except (OSError, ValueError, KeyError, TypeError):
        return getuser()


def save_username(username: str) -> str:
    username = username.strip() or getuser()
    PROFILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    PROFILE.write_text(json.dumps({"username": username}))
    return username


def setup(username: str, pwd: str, repeat: str) -> str:
    """Create the identity and profile. Empty `pwd` means no passphrase.
    Returns a warning to show the user ("" if none). Raises ValueError."""
    if pwd == "":
        pwd, warning = None, NO_PASSPHRASE_WARNING
    else:
        if repeat != pwd:
            raise ValueError("They don't match, try again.")
        warning = SHORT_PASSPHRASE_WARNING if len(pwd) < SHORT_PASSPHRASE_LEN else ""
    identity.create_identity(pwd)  # ValueError if shorter than the minimum
    save_username(username)
    return warning


def login(pwd: str):
    """Return the RNS identity. Raises LoginError on a wrong or missing passphrase."""
    try:
        return identity.load_identity(pwd or None)
    except (ValueError, TypeError):  # wrong passphrase / passphrase given but key not encrypted
        raise LoginError("Password incorrect or error in decrypting.") from None


def my_payload(ident, username: str) -> str:
    """The `glade:` URI to show as a QR code."""
    return payload.encode(identity.user_id(ident), username)


def add_friend(text: str, nickname: str = "") -> str:
    """Add a contact from a bare hex key or a `glade:` URI. An empty nickname falls
    back to the one in the URI. Returns the nickname used. Raises ValueError."""
    key, hint = payload.decode(text)
    nickname = nickname.strip() or hint
    if not contacts.add_contact(nickname, key.hex()):
        raise ValueError("Nickname already exists.")
    return nickname
