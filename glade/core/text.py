import unicodedata


def printable(text: str) -> str:
    """Message text from another person, safe to print in a terminal: control characters
    (escape sequences, backspace, bell...) become '?', line breaks become spaces."""
    return "".join(" " if c in "\r\n\t" else "?" if unicodedata.category(c) in ("Cc", "Cs") else c
                   for c in text)
