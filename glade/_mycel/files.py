"""How Glade writes the small files it owns (contacts, settings, profile, RNS config):
private (mode 0600, folder 0700) and replaced whole, so a crash never leaves half a file."""
import os
from pathlib import Path


def write_private(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)   # a leftover temporary file from a crash may be looser
        f.write(text)
        f.flush()
        os.fsync(f.fileno())           # the data is on disk before the new name points at it
    os.replace(tmp, path)
