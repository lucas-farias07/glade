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
