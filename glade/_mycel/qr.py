"""Terminal QR code using half-block characters (two QR rows per text row)."""
import segno

BORDER = 4  # quiet zone in modules; the QR spec asks for 4 and scanners need it
_CHARS = {(0, 0): " ", (1, 0): "▀", (0, 1): "▄", (1, 1): "█"}


def render(data: str) -> str:
    """Return the QR as text. Draw it BLACK ON WHITE, whatever the terminal theme is:
    the characters only mark which half of a cell is dark, so the light modules and
    the quiet zone are the background colour. Without an explicit style a dark
    terminal shows it inverted, which many phone scanners reject."""
    rows = [list(r) for r in segno.make_qr(data, error="m").matrix_iter(border=BORDER)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))
    return "\n".join("".join(_CHARS[(a, b)] for a, b in zip(top, bottom))
                     for top, bottom in zip(rows[::2], rows[1::2]))


def ansi(art: str) -> str:
    """Wrap each line in black-on-white escape codes, for a plain terminal."""
    return "\n".join(f"\x1b[30;47m{line}\x1b[0m" for line in art.split("\n"))
