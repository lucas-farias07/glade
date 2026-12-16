import json
import os
import unittest
from getpass import getuser

from glade._mycel import account, contacts, identity, payload
from tests import FreshHome, pubkey


class SetupAndLoginTest(FreshHome):
    def test_setup_then_login_without_passphrase(self):
        self.assertFalse(account.has_identity())
        warning = account.setup("bob", "", "")
        self.assertIn("No passphrase", warning)
        self.assertTrue(account.has_identity())
        self.assertEqual(account.read_username(), "bob")
        self.assertEqual(len(identity.user_id(account.login(""))), 32)

    def test_setup_with_passphrase_right_and_wrong_login(self):
        self.assertEqual(account.setup("bob", "long enough", "long enough"), "")
        ok = account.login("long enough")
        self.assertEqual(identity.user_id(ok), identity.user_id(account.login("long enough")))
        for bad in ("wrong", "", "long enough "):  # wrong: ValueError, empty: TypeError
            with self.assertRaises(account.LoginError, msg=repr(bad)):
                account.login(bad)

    def test_a_damaged_identity_file_is_told_apart_from_a_wrong_passphrase(self):
        account.setup("bob", "long enough", "long enough")
        with self.assertRaises(account.LoginError) as wrong:
            account.login("nope")
        self.assertFalse(wrong.exception.fatal)             # asking again can help
        for damage in (b"", b"garbage" * 40, b"-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n"[:20]):
            identity.IDENTITY_FILE.write_bytes(damage)
            with self.assertRaises(account.DamagedIdentity, msg=damage[:10]) as e:
                account.login("long enough")
            self.assertTrue(e.exception.fatal)
            self.assertIn("damaged", str(e.exception))
        identity.IDENTITY_FILE.unlink()
        identity.IDENTITY_FILE.mkdir()                      # not even a file
        with self.assertRaises(account.DamagedIdentity):
            account.login("")

    def test_setup_in_a_folder_that_cannot_be_written_is_a_clear_error(self):
        os.chmod(account.KEY_PATH, 0o500)
        self.addCleanup(os.chmod, account.KEY_PATH, 0o700)
        if os.access(account.KEY_PATH, os.W_OK):
            self.skipTest("running as a user that ignores folder modes")
        with self.assertRaisesRegex(account.StorageError, "Cannot write in the data folder"):
            account.setup("bob", "", "")
        self.assertFalse(account.has_identity())

    def test_needs_passphrase_says_what_login_will_ask_for(self):
        account.setup("bob", "", "")
        self.assertIs(identity.needs_passphrase(), False)
        identity.IDENTITY_FILE.unlink()
        account.setup("bob", "long enough", "long enough")
        self.assertIs(identity.needs_passphrase(), True)
        identity.IDENTITY_FILE.write_bytes(b"junk")
        self.assertIsNone(identity.needs_passphrase())

    def test_login_tightens_a_loose_identity_file_mode(self):
        account.setup("bob", "", "")
        os.chmod(identity.IDENTITY_FILE, 0o644)
        account.login("")
        self.assertEqual(os.stat(identity.IDENTITY_FILE).st_mode & 0o777, 0o600)

    def test_a_username_that_is_not_text_falls_back_to_the_device_name(self):
        account.setup("bob", "", "")
        for bad in ({"a": 1}, 5, None, ["x"], "   ", ""):
            account.PROFILE.write_text(json.dumps({"username": bad}))
            self.assertEqual(account.read_username(), getuser(), repr(bad))

    def test_passphrase_given_for_unencrypted_key_is_a_login_error_not_a_crash(self):
        account.setup("bob", "", "")
        with self.assertRaises(account.LoginError):  # cryptography raises TypeError here
            account.login("anything")

    def test_short_passphrase_warns_and_too_short_is_refused(self):
        self.assertIn("Short passphrase", account.setup("bob", "abcd", "abcd"))
        self.setUp()
        with self.assertRaises(ValueError):
            account.setup("bob", "abc", "abc")
        self.assertFalse(account.has_identity())

    def test_mismatch_is_refused_before_anything_is_written(self):
        with self.assertRaises(ValueError):
            account.setup("bob", "abcdefgh", "abcdefgX")
        self.assertFalse(account.has_identity())
        self.assertFalse(account.PROFILE.exists())

    def test_empty_username_falls_back_to_device_name(self):
        account.setup("  ", "", "")
        self.assertEqual(account.read_username(), getuser())

    def test_missing_or_corrupt_profile_does_not_crash(self):
        account.setup("bob", "", "")
        account.PROFILE.unlink()
        self.assertEqual(account.read_username(), getuser())
        account.PROFILE.write_text("{not json")
        self.assertEqual(account.read_username(), getuser())
        account.PROFILE.write_text(json.dumps({"other": 1}))
        self.assertEqual(account.read_username(), getuser())

    def test_save_username(self):
        account.setup("bob", "", "")
        self.assertEqual(account.save_username(" alice "), "alice")
        self.assertEqual(account.read_username(), "alice")

    def test_my_payload_carries_the_32_byte_id_and_username(self):
        account.setup("bob", "", "")
        ident = account.login("")
        self.assertEqual(payload.decode(account.my_payload(ident, "bob")),
                         (identity.user_id(ident), "bob"))


class AddFriendTest(FreshHome):
    def test_add_list(self):
        a, b = pubkey(), pubkey()
        self.assertEqual(account.add_friend(a.hex(), "alice"), "alice")
        self.assertEqual(account.add_friend(payload.encode(b), "bob"), "bob")
        got = {c["nickname"]: c["key"] for c in contacts.load_contacts().values()}
        self.assertEqual(got, {"alice": a.hex(), "bob": b.hex()})

    def test_uri_nickname_is_the_default_and_typed_one_wins(self):
        a, b = pubkey(), pubkey()
        self.assertEqual(account.add_friend(payload.encode(a, "carol")), "carol")
        self.assertEqual(account.add_friend(payload.encode(b, "carol"), "dave"), "dave")

    def test_nickname_must_be_unique_and_present(self):
        account.add_friend(pubkey().hex(), "alice")
        with self.assertRaisesRegex(ValueError, "already exists"):
            account.add_friend(pubkey().hex(), "alice")
        with self.assertRaises(ValueError):
            account.add_friend(pubkey().hex(), "  ")   # bare key, no nickname
        self.assertEqual(len(contacts.load_contacts()), 1)

    def test_bad_keys_are_refused_and_nothing_is_saved(self):
        for bad in ("", "zz", pubkey().hex()[:-2], pubkey().hex() * 2, "glade:9:" + pubkey().hex()):
            with self.assertRaises(ValueError, msg=bad):
                account.add_friend(bad, "x")
        self.assertEqual(contacts.load_contacts(), {})

    def test_contacts_file_is_private(self):
        account.add_friend(pubkey().hex(), "alice")
        self.assertEqual(os.stat(contacts.CONTACT_FILE).st_mode & 0o777, 0o600)

    def test_contacts_layer_validates_too(self):
        with self.assertRaises(ValueError):
            contacts.add_contact("x", "ab" * 31)
        with self.assertRaises(ValueError):
            contacts.add_contact("x", "ab" * 64)  # the old 64-byte RNS key


if __name__ == "__main__":
    unittest.main()
