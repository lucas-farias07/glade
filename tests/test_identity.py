import os
import unittest

from cryptography.hazmat.primitives.serialization import load_ssh_private_key
from nacl.public import Box, PrivateKey
from nacl.signing import SigningKey, VerifyKey

from glade._mycel import identity, packet
from tests import FreshHome, pubkey


class IdentityTest(FreshHome):
    def test_user_id_is_the_32_byte_ed25519_key(self):
        ident = identity.create_identity("abcd")
        self.assertEqual(len(identity.user_id(ident)), 32)
        self.assertEqual(identity.user_id(ident), ident.get_public_key()[32:])  # RNS: x25519 + ed25519
        self.assertEqual(len(ident.get_public_key()), 64)

    def test_x25519_key_matches_the_standard_conversion(self):
        ident = identity.create_identity("abcd")
        seed = ident.sig_prv_bytes
        self.assertEqual(ident.prv_bytes, bytes(SigningKey(seed).to_curve25519_private_key()))
        self.assertEqual(ident.pub_bytes,
                         bytes(VerifyKey(identity.user_id(ident)).to_curve25519_public_key()))

    def test_key_file_is_a_standard_openssh_ed25519_key(self):
        ident = identity.create_identity("abcd")
        key = load_ssh_private_key(identity.IDENTITY_FILE.read_bytes(), password=b"abcd")
        self.assertEqual(key.public_key().public_bytes_raw(), identity.user_id(ident))

    def test_file_mode_is_private(self):
        identity.create_identity(None)
        self.assertEqual(os.stat(identity.IDENTITY_FILE).st_mode & 0o777, 0o600)

    def test_create_never_overwrites(self):
        identity.create_identity(None)
        with self.assertRaises(FileExistsError):
            identity.create_identity(None)

    def test_short_passphrase_is_refused(self):
        with self.assertRaises(ValueError):
            identity.create_identity("abc")
        self.assertFalse(identity.IDENTITY_FILE.exists())

    def test_reload_gives_the_same_identity(self):
        a = identity.create_identity("abcd")
        b = identity.load_identity("abcd")
        self.assertEqual(identity.user_id(a), identity.user_id(b))
        self.assertEqual(a.get_private_key(), b.get_private_key())

    def test_load_error_types(self):
        identity.create_identity("abcd")
        with self.assertRaises(ValueError):   # wrong passphrase
            identity.load_identity("wrong")
        with self.assertRaises(TypeError):    # none given for an encrypted key
            identity.load_identity(None)
        identity.IDENTITY_FILE.unlink()
        identity.create_identity(None)
        with self.assertRaises(TypeError):    # given for an unencrypted key
            identity.load_identity("abcd")

    def test_packet_sealed_to_the_user_id_opens_with_the_rns_keys(self):
        ident = identity.create_identity(None)
        sender_seed = bytes(SigningKey.generate())
        sender_pub = bytes(SigningKey(sender_seed).verify_key)
        p = packet.parse(packet.seal(sender_seed, identity.user_id(ident), "olá").to_bytes())

        # via the Ed25519 seed (what packet.open_packet uses) ...
        self.assertEqual(packet.open_packet(ident.sig_prv_bytes, p), "olá")
        # ... and via the RNS identity's own X25519 private key: they are the same key
        box = Box(PrivateKey(ident.prv_bytes), VerifyKey(sender_pub).to_curve25519_public_key())
        self.assertEqual(box.decrypt(p.ciphertext, p.nonce).decode(), "olá")

    def test_packet_from_the_user_opens_for_a_friend_and_not_for_a_stranger(self):
        ident = identity.create_identity(None)
        friend = SigningKey.generate()
        p = packet.seal(ident.sig_prv_bytes, bytes(friend.verify_key), "hi")
        self.assertEqual(p.sender, identity.user_id(ident))
        self.assertEqual(packet.open_packet(bytes(friend), p), "hi")
        with self.assertRaises(ValueError):
            packet.open_packet(bytes(SigningKey.generate()), p)


if __name__ == "__main__":
    unittest.main()
