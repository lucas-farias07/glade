"""Regressions found by QA (docs/qa-m1.md) for run.py, through a pipe like a real session."""
from glade._mycel import account, contacts
from tests import FreshHome
from tests.test_cli import cli


class CliQaTest(FreshHome):
    def test_a_damaged_contacts_file_is_explained_not_a_traceback(self):
        account.setup("bob", "", "")
        contacts.CONTACT_FILE.write_text("{broken")
        r = cli("", "2", "4")                       # login, text friend, exit
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)
        self.assertIn("contacts file is damaged", r.stdout)
        self.assertEqual(contacts.CONTACT_FILE.read_text(), "{broken")

    def test_a_damaged_identity_file_ends_the_login_instead_of_asking_for_ever(self):
        account.setup("bob", "", "")
        account.identity.IDENTITY_FILE.write_bytes(b"")
        r = cli("", "", "", "")                     # four empty answers would loop 4 times before
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count("damaged"), 1)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_the_login_prompt_says_when_no_passphrase_is_set(self):
        account.setup("bob", "", "")
        self.assertIn("no passphrase set", cli("", "4").stdout)

    def test_a_profile_with_a_username_that_is_not_text_does_not_crash(self):
        account.setup("bob", "", "")
        account.PROFILE.write_text('{"username": {"a": 1}}')
        r = cli("", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_a_message_store_that_cannot_be_opened_is_explained_not_a_traceback(self):
        account.setup("bob", "", "")
        (account.KEY_PATH / "glade.db").write_bytes(b"not a database " * 50)
        r = cli("", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Cannot open the message store", r.stdout)
        self.assertNotIn("Traceback", r.stdout + r.stderr)
