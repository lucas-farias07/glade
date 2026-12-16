"""Setup, login and add-friend. No UI code: run.py and the TUI both call this,
so a fix here lands in both."""
import json
from getpass import getuser

from glade._mycel import contacts, identity, payload
from glade._mycel.files import write_private
from glade.config import KEY_PATH

PROFILE = KEY_PATH / "profile.json"
SHORT_PASSPHRASE_LEN = 8  # below this we warn, we do not refuse

NO_PASSPHRASE_WARNING = "No passphrase: anyone who copies your key file can act as you."
SHORT_PASSPHRASE_WARNING = ("Short passphrase: protects against casual access, "
                            "not against someone who copies your file.")


class StorageError(ValueError):
    """The data folder cannot be written (no permission, a file in the way, disk full):
    asking the user again cannot help, so the CLI stops instead of looping."""


class LoginError(Exception):
    fatal = False   # True: asking for the passphrase again cannot help


class DamagedIdentity(LoginError):
    fatal = True


def has_identity() -> bool:
    return identity.IDENTITY_FILE.exists()


def read_username() -> str:
    """The saved username, or the device name if profile.json is missing or unreadable."""
    try:
        name = json.loads(PROFILE.read_text())["username"]
    except (OSError, ValueError, KeyError, TypeError):
        return getuser()
    return name if isinstance(name, str) and name.strip() else getuser()


def save_username(username: str) -> str:
    username = username.strip() or getuser()
    write_private(PROFILE, json.dumps({"username": username}))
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
    try:
        identity.create_identity(pwd)  # ValueError if shorter than the minimum
        save_username(username)
    except OSError as e:
        raise StorageError(f"Cannot write in the data folder {KEY_PATH}: {e.strerror or e}.") from None
    return warning


def login(pwd: str):
    """Return the RNS identity. Raises LoginError on a wrong or missing passphrase."""
    try:
        return identity.load_identity(pwd or None)
    except OSError as e:
        raise DamagedIdentity(f"Cannot read the identity file {identity.IDENTITY_FILE}: "
                              f"{e.strerror or e}.") from None
    except (ValueError, TypeError):  # wrong passphrase / passphrase given but key not encrypted
        if not identity.is_key_file():
            raise DamagedIdentity(f"The identity file is damaged or is not a Glade key: "
                                  f"{identity.IDENTITY_FILE}. Restore it from a backup. If you "
                                  f"move it away, a new identity is made and friends will not "
                                  f"know you.") from None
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
