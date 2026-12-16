import unittest

from nacl.signing import SigningKey

from glade._mycel import packet


def keypair():
    sk = SigningKey.generate()
    return bytes(sk), bytes(sk.verify_key)


class PacketTest(unittest.TestCase):
    def setUp(self):
        self.a_seed, self.a_pub = keypair()
        self.b_seed, self.b_pub = keypair()

    def test_round_trip(self):
        p = packet.parse(packet.seal(self.a_seed, self.b_pub, "olá, glade").to_bytes())
        self.assertTrue(packet.verify(p))
        self.assertEqual(packet.open_packet(self.b_seed, p), "olá, glade")
        self.assertEqual(p.sender, self.a_pub)

    def test_wrong_recipient_cannot_read(self):
        c_seed, _ = keypair()
        p = packet.seal(self.a_seed, self.b_pub, "secret")
        with self.assertRaises(ValueError):
            packet.open_packet(c_seed, p)

    def test_tampering_breaks_signature(self):
        raw = bytearray(packet.seal(self.a_seed, self.b_pub, "hi").to_bytes())
        raw[-70] ^= 1  # inside the ciphertext
        self.assertFalse(packet.verify(packet.parse(bytes(raw))))

    def test_forged_sender_is_rejected(self):
        p = packet.seal(self.a_seed, self.b_pub, "hi")
        forged = packet.Packet(p.version, p.hops, self.b_pub, p.nonce, p.sent_ms, p.ciphertext, p.signature)
        self.assertFalse(packet.verify(forged))

    def test_hops_do_not_change_id_or_signature(self):
        p = packet.seal(self.a_seed, self.b_pub, "hi")
        h = packet.hopped(packet.hopped(p))
        self.assertEqual(h.hops, 2)
        self.assertEqual(h.id, p.id)
        self.assertTrue(packet.verify(h))

    def test_hopped_refuses_to_go_past_one_byte(self):
        # regression, docs/bugs-m1.md bug 1: hopped() at 255 made a packet to_bytes() could not write
        p = packet.seal(self.a_seed, self.b_pub, "hi")
        for _ in range(255):
            p = packet.hopped(p)
        self.assertEqual(packet.parse(p.to_bytes()).hops, 255)
        with self.assertRaisesRegex(ValueError, "maximum"):
            packet.hopped(p)

    def test_id_is_8_bytes_and_stable_through_the_wire(self):
        p = packet.seal(self.a_seed, self.b_pub, "hi")
        self.assertEqual(len(p.id), 8)
        self.assertEqual(packet.parse(p.to_bytes()).id, p.id)

    def test_same_text_twice_gives_different_ids(self):
        a = packet.seal(self.a_seed, self.b_pub, "hi", sent_ms=1)
        b = packet.seal(self.a_seed, self.b_pub, "hi", sent_ms=1)
        self.assertNotEqual(a.id, b.id)  # fresh nonce

    def test_unusable_recipient_keys_are_a_value_error(self):
        # regression, docs/bugs-m1.md bug 5: 32 bytes that are not a key raised nacl's RuntimeError
        for bad in (bytes(32), b"\xff" * 32, self.b_pub[:31], b"", self.b_pub + b"x"):
            with self.assertRaisesRegex(ValueError, "valid public key", msg=bad.hex()):
                packet.seal(self.a_seed, bad, "hi")

    def test_garbage_is_rejected(self):
        with self.assertRaises(ValueError):
            packet.parse(b"short")
        raw = bytearray(packet.seal(self.a_seed, self.b_pub, "hi").to_bytes())
        raw[0] = 99
        with self.assertRaises(ValueError):
            packet.parse(bytes(raw))


if __name__ == "__main__":
    unittest.main()
