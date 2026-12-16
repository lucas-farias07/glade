"""The contact book (contacts.json) and how nicknames are shown."""
import json
import os
import unittest

from glade._mycel import contacts
from glade.core.text import printable
from glade.ui import nickname
from tests import FreshHome, pubkey


def names():
    return sorted(c["nickname"] for c in contacts.load_contacts().values())


def guid_of(nick):
    return next(g for g, c in contacts.load_contacts().items() if c["nickname"] == nick)


class ContactsTest(FreshHome):
    def test_add_rename_delete(self):
        key = pubkey().hex()
        self.assertTrue(contacts.add_contact("bob", key))
        g = guid_of("bob")
        self.assertTrue(contacts.rename_contact(g, "robert"))
        self.assertEqual(contacts.load_contacts()[g], {"nickname": "robert", "key": key})
        contacts.delete_contact(g)
        self.assertEqual(contacts.load_contacts(), {})

    def test_no_file_means_no_contacts(self):
        self.assertEqual(contacts.load_contacts(), {})

    def test_rename_to_a_taken_name_is_refused_but_to_its_own_name_is_fine(self):
        contacts.add_contact("bob", pubkey().hex())
        contacts.add_contact("carol", pubkey().hex())
        self.assertFalse(contacts.rename_contact(guid_of("carol"), "bob"))
        self.assertTrue(contacts.rename_contact(guid_of("carol"), "carol"))
        self.assertEqual(names(), ["bob", "carol"])

    def test_empty_nickname_is_refused_when_adding_and_renaming(self):
        contacts.add_contact("bob", pubkey().hex())
        with self.assertRaises(ValueError):
            contacts.add_contact("", pubkey().hex())
        with self.assertRaises(ValueError):
            contacts.rename_contact(guid_of("bob"), "")
        self.assertEqual(names(), ["bob"])

    def test_blank_and_padded_nicknames_are_cleaned_when_adding_and_renaming(self):
        # regression, docs/bugs-m1.md bug 6: "   " was saved as a nickname, " bob " as itself
        with self.assertRaises(ValueError):
            contacts.add_contact("   ", pubkey().hex())
        self.assertTrue(contacts.add_contact("  bob  ", pubkey().hex()))
        self.assertEqual(names(), ["bob"])
        self.assertFalse(contacts.add_contact("bob ", pubkey().hex()))        # same name once cleaned
        contacts.add_contact("carol", pubkey().hex())
        with self.assertRaises(ValueError):
            contacts.rename_contact(guid_of("carol"), " \t ")
        self.assertFalse(contacts.rename_contact(guid_of("carol"), " bob"))
        self.assertTrue(contacts.rename_contact(guid_of("carol"), " caz "))
        self.assertEqual(names(), ["bob", "caz"])

    def test_renaming_a_contact_that_is_gone_is_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "No such contact"):
            contacts.rename_contact("no-such-id", "x")
        self.assertEqual(contacts.load_contacts(), {})

    def test_deleting_something_that_is_not_there_changes_nothing(self):
        contacts.add_contact("bob", pubkey().hex())
        contacts.delete_contact("no-such-id")
        self.assertEqual(names(), ["bob"])

    def test_nicknames_are_case_sensitive(self):
        self.assertTrue(contacts.add_contact("bob", pubkey().hex()))
        self.assertTrue(contacts.add_contact("Bob", pubkey().hex()))

    def test_the_same_key_can_be_saved_under_two_nicknames_for_now(self):
        # M1.5 adds a warning (docs/06-plan.md); until then this is allowed and must not crash
        key = pubkey().hex()
        self.assertTrue(contacts.add_contact("bob", key))
        self.assertTrue(contacts.add_contact("bobby", key))
        self.assertEqual({c["key"] for c in contacts.load_contacts().values()}, {key})

    def test_keys_are_checked_and_saved_in_lower_case(self):
        key = pubkey()
        contacts.add_contact("bob", key.hex().upper())
        self.assertEqual(next(iter(contacts.load_contacts().values()))["key"], key.hex())
        for bad in ("", "zz", "g" * 64, key.hex()[:-1], key.hex() + "0", "00" * 32, " " * 64):
            with self.assertRaises(ValueError, msg=repr(bad)):
                contacts.add_contact("x", bad)
        self.assertEqual(names(), ["bob"])

    def test_odd_nicknames_are_kept_as_typed(self):
        weird = ["[red]bob", "[/oops", "a" * 5000, "line\nbreak", "\x1b[31mred", "🌲 ünï", "<b>x</b>"]
        for i, nick in enumerate(weird):
            self.assertTrue(contacts.add_contact(nick, pubkey().hex()), nick)
        self.assertEqual(names(), sorted(weird))

    def test_the_file_is_private_and_replaced_whole(self):
        contacts.add_contact("bob", pubkey().hex())
        os.chmod(contacts.CONTACT_FILE, 0o644)       # someone loosened it
        contacts.add_contact("carol", pubkey().hex())
        self.assertEqual(os.stat(contacts.CONTACT_FILE).st_mode & 0o777, 0o600)
        self.assertEqual(sorted(p.name for p in contacts.CONTACT_FILE.parent.glob("contacts*")),
                         ["contacts.json"])         # no half-written temporary file left behind

    def test_a_corrupt_file_is_reported_and_never_overwritten(self):
        contacts.add_contact("bob", pubkey().hex())
        contacts.CONTACT_FILE.write_text("{broken")
        with self.assertRaises(ValueError):
            contacts.load_contacts()
        with self.assertRaises(ValueError):          # adding must not replace what it cannot read
            contacts.add_contact("carol", pubkey().hex())
        self.assertEqual(contacts.CONTACT_FILE.read_text(), "{broken")

    def test_a_contacts_file_of_the_wrong_shape_is_reported_like_a_corrupt_one(self):
        for bad in ("[]", "[1]", '{"a": 1}', '{"a": {"nickname": "x"}}', '{"a": {"nickname": 3, "key": "k"}}', '""'):
            contacts.CONTACT_FILE.write_text(bad)
            with self.assertRaisesRegex(ValueError, "damaged", msg=bad):
                contacts.load_contacts()
            self.assertEqual(contacts.CONTACT_FILE.read_text(), bad)

    def test_file_format_is_guid_to_nickname_and_key(self):
        key = pubkey().hex()
        contacts.add_contact("bob", key)
        data = json.loads(contacts.CONTACT_FILE.read_text())
        ((guid, entry),) = data.items()
        self.assertEqual(len(guid), 36)
        self.assertEqual(entry, {"nickname": "bob", "key": key})


class NicknameDisplayTest(unittest.TestCase):
    def test_markup_in_a_nickname_works_and_broken_markup_is_plain_text(self):
        self.assertEqual(nickname.render("[red]bob[/red]").plain, "bob")
        for broken in ("[/oops]", "[red", "[bold]x[/italic]", "a]b"):
            self.assertEqual(nickname.render(broken).plain, broken, broken)
        self.assertFalse(nickname.is_markup("[/oops]"))
        self.assertTrue(nickname.is_markup("plain"))

    def test_render_never_raises(self):
        for nick in ("", " ", "[", "]", "[[x]]", "[@click=x]y[/]", "\x00", "\x1b[2J", "🌲" * 300, "a" * 10000):
            nickname.render(nick)

    def test_printable_defuses_control_characters_for_a_terminal(self):
        self.assertEqual(printable("a\x1b[31mb\x07c\x00d"), "a?[31mb?c?d")
        self.assertEqual(printable("one\ntwo\r\nthree\tx"), "one two  three x")
        self.assertEqual(printable("olá 🌲 [red]x"), "olá 🌲 [red]x")
        self.assertEqual(printable("\ud800"), "?")           # a lone surrogate
        self.assertEqual(printable("\x85\x9b"), "??")        # C1 controls (8-bit CSI)
        self.assertEqual(printable(""), "")


if __name__ == "__main__":
    unittest.main()
