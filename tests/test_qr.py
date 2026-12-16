import unittest

import segno

from glade._mycel import payload, qr
from tests import pubkey

_BACK = {" ": (0, 0), "▀": (1, 0), "▄": (0, 1), "█": (1, 1)}


def read_back(art: str) -> list[list[int]]:
    rows = []
    for line in art.split("\n"):
        rows += [[_BACK[c][0] for c in line], [_BACK[c][1] for c in line]]
    return rows


class QrTest(unittest.TestCase):
    def setUp(self):
        self.data = payload.encode(pubkey(), "bob")
        self.art = qr.render(self.data)
        self.lines = self.art.split("\n")

    def test_draws_exactly_the_qr_matrix(self):
        want = [list(r) for r in segno.make_qr(self.data, error="m").matrix_iter(border=qr.BORDER)]
        got = read_back(self.art)
        self.assertEqual(got[:len(want)], want)
        self.assertTrue(all(v == 0 for row in got[len(want):] for v in row))  # padding row is light

    def test_has_a_quiet_zone_on_every_side(self):
        got = read_back(self.art)
        b = qr.BORDER
        self.assertTrue(all(v == 0 for row in got[:b] for v in row))
        self.assertTrue(all(v == 0 for row in got[-b:] for v in row))
        for row in got:
            self.assertTrue(not any(row[:b]) and not any(row[-b:]))

    def test_lines_are_equal_width_and_fit_a_60_column_box(self):
        self.assertEqual(len({len(line) for line in self.lines}), 1)
        self.assertLessEqual(len(self.lines[0]), 54)  # content width of .box in theme.tcss

    def test_fits_even_with_the_longest_nickname(self):
        art = qr.render(payload.encode(pubkey(), "ü" * 100))
        self.assertLessEqual(len(art.split("\n")[0]), 54)

    def test_not_a_micro_qr(self):
        self.assertFalse(segno.make_qr(self.data).is_micro)

    def test_ansi_forces_black_on_white(self):
        out = qr.ansi(self.art).split("\n")
        self.assertEqual(len(out), len(self.lines))
        self.assertTrue(all(l.startswith("\x1b[30;47m") and l.endswith("\x1b[0m") for l in out))


if __name__ == "__main__":
    unittest.main()
