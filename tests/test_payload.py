import unittest

from glade._mycel import payload
from tests import pubkey

KEY = pubkey()


class PayloadTest(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(payload.decode(payload.encode(KEY)), (KEY, ""))
        self.assertEqual(payload.decode(payload.encode(KEY, "bob")), (KEY, "bob"))

    def test_format(self):
        self.assertEqual(payload.encode(KEY), f"glade:1:{KEY.hex()}")
        self.assertEqual(payload.encode(KEY, "a b"), f"glade:1:{KEY.hex()}?n=a%20b")

    def test_awkward_nicknames_survive(self):
        for nick in ("a&b=c", "what?", "x+y", "olá ☃", "[red]bob"):
            self.assertEqual(payload.decode(payload.encode(KEY, nick)), (KEY, nick), nick)

    def test_long_nickname_is_cut_so_the_qr_stays_small(self):
        _, nick = payload.decode(payload.encode(KEY, "ü" * 100))
        self.assertTrue(0 < len(nick) < 100)
        self.assertEqual(nick, "ü" * len(nick))

    def test_bare_hex_is_accepted(self):
        self.assertEqual(payload.decode(KEY.hex()), (KEY, ""))
        self.assertEqual(payload.decode(f"  {KEY.hex().upper()}\n"), (KEY, ""))

    def test_uri_is_tolerant_about_case_and_spaces_and_extra_params(self):
        self.assertEqual(payload.decode(f" GLADE:1:{KEY.hex()}?x=1&n=bob "), (KEY, "bob"))

    def test_rejects_empty_and_non_hex(self):
        for bad in ("", "   ", "zz" * 32, "not a key", "glade:1:", f"glade:1:{'g' * 64}"):
            with self.assertRaises(ValueError, msg=bad):
                payload.decode(bad)

    def test_rejects_wrong_length(self):
        for n in (0, 1, 31, 33, 64):
            with self.assertRaises(ValueError, msg=n):
                payload.decode(bytes(n).hex())
        with self.assertRaises(ValueError):
            payload.decode(KEY.hex()[:-2])           # 31 bytes
        with self.assertRaises(ValueError):
            payload.decode(KEY.hex() + "00")         # 33 bytes
        with self.assertRaises(ValueError):
            payload.decode(f"glade:1:{KEY.hex()[:-1]}")  # odd length

    def test_rejects_64_byte_rns_key(self):
        with self.assertRaises(ValueError):
            payload.decode(KEY.hex() * 2)

    def test_rejects_unusable_keys(self):
        for bad in (bytes(32), b"\xab" * 32, b"\xff" * 32):  # small order / not on the curve
            with self.assertRaises(ValueError, msg=bad.hex()):
                payload.decode(bad.hex())

    def test_rejects_unknown_or_missing_version(self):
        for bad in (f"glade:2:{KEY.hex()}", f"glade:{KEY.hex()}", f"glade::{KEY.hex()}"):
            with self.assertRaises(ValueError, msg=bad):
                payload.decode(bad)

    def test_encode_rejects_bad_key(self):
        with self.assertRaises(ValueError):
            payload.encode(KEY[:31])

    def test_odd_but_legal_links(self):
        k = KEY.hex()
        cases = {
            f"glade:1:{k}?n=": "",                       # empty hint
            f"glade:1:{k}?n=%20%20": "",                 # blank hint
            f"glade:1:{k}?n=a&n=b": "a",                 # first one wins
            f"glade:1:{k}?x=1": "",
            f"glade:1:{k}?": "",
            f"glade:1:{k}?n=%ff%fe": "\ufffd\ufffd",       # bad UTF-8 becomes replacement characters
            f"glade:1:{k}?n=a+b": "a b",                 # parse_qs reads + as a space
            f"glade:1:{k}?n=%5Bred%5D": "[red]",
            f"glade:1:{k}?n=%0Aline": "line",            # surrounding whitespace is stripped
        }
        for text, hint in cases.items():
            self.assertEqual(payload.decode(text), (KEY, hint), text)

    def test_things_after_the_key_are_not_ignored(self):
        k = KEY.hex()
        for bad in (f"glade:1:{k}#frag", f"glade:1:{k}/", f"glade:1:{k} x", f"glade:1:{k}:2",
                    f"glade://{k}", f"glade:1:{k}\n{k}"):
            with self.assertRaises(ValueError, msg=bad):
                payload.decode(bad)

    def test_decode_never_raises_anything_but_value_error(self):
        import random
        rng = random.Random(6)
        alphabet = "glade:1?n=%&abcdef0123456789 \n[]\x00é"
        for _ in range(3000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 90)))
            try:
                payload.decode(text)
            except ValueError:
                pass

    def test_encode_cuts_the_nickname_by_its_encoded_size_not_its_length(self):
        for nick in ("a" * 100, "é" * 100, "🌲" * 100, "[" * 100):
            link = payload.encode(KEY, nick)
            self.assertLessEqual(len(link.split("?n=")[1]), payload.MAX_NICK_ENCODED)
            self.assertEqual(payload.decode(link)[0], KEY)

    def test_encode_strips_and_drops_a_blank_nickname(self):
        self.assertEqual(payload.encode(KEY, "   "), f"glade:1:{KEY.hex()}")
        self.assertEqual(payload.decode(payload.encode(KEY, "  bob  ")), (KEY, "bob"))


if __name__ == "__main__":
    unittest.main()
