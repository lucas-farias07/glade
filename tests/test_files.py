"""Every small file Glade owns is private (0600, folder 0700) and replaced whole."""
import os
import stat
from unittest import mock

from glade._mycel import account, contacts, settings
from glade._mycel.files import write_private
from glade.river import rns
from tests import KEY_PATH, FreshHome


def mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


class WritePrivateTest(FreshHome):
    def test_new_file_is_0600_and_folder_0700(self):
        path = KEY_PATH / "sub" / "f.json"
        write_private(path, "x")
        self.assertEqual(path.read_text(), "x")
        self.assertEqual(mode(path), 0o600)
        self.assertEqual(mode(path.parent), 0o700)

    def test_overwrite_stays_0600_and_leaves_no_temp_file(self):
        path = KEY_PATH / "f.json"
        write_private(path, "one")
        path.chmod(0o644)
        write_private(path, "two")
        self.assertEqual(path.read_text(), "two")
        self.assertEqual(mode(path), 0o600)
        self.assertEqual(os.listdir(KEY_PATH).count("f.json.tmp"), 0)

    def test_a_loose_leftover_temp_file_is_tightened(self):
        path = KEY_PATH / "f.json"
        tmp = KEY_PATH / "f.json.tmp"
        tmp.write_text("old")
        tmp.chmod(0o666)
        write_private(path, "new")
        self.assertEqual(mode(path), 0o600)

    def test_failed_write_keeps_the_old_file(self):
        path = KEY_PATH / "f.json"
        write_private(path, "good")
        with mock.patch("os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                write_private(path, "bad")
        self.assertEqual(path.read_text(), "good")


class OwnersAreAllPrivateTest(FreshHome):
    def test_profile_is_0600(self):
        account.save_username("ana")
        self.assertEqual(mode(account.PROFILE), 0o600)

    def test_settings_are_0600(self):
        settings.save(rns=False)
        self.assertEqual(mode(settings.SETTINGS_FILE), 0o600)

    def test_contacts_are_0600(self):
        from nacl.signing import SigningKey
        key = bytes(SigningKey.generate().verify_key).hex()
        contacts.add_contact("bob", key)
        self.assertEqual(mode(contacts.CONTACT_FILE), 0o600)

    def test_rns_config_is_0600_and_its_folder_0700(self):
        path = rns.write_config(KEY_PATH / "rns")
        self.assertEqual(mode(path), 0o600)
        self.assertEqual(mode(path.parent), 0o700)
