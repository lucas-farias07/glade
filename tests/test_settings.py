import json
import os
import unittest

from glade._mycel import identity, settings
from glade.forest import network
from tests import FreshHome


class SettingsTest(FreshHome):
    def test_default_is_rns_on_and_nothing_is_written(self):
        self.assertEqual(settings.load(), {"rns": True})
        self.assertTrue(settings.rns_enabled())
        self.assertFalse(settings.SETTINGS_FILE.exists())

    def test_save_and_reload_with_private_mode(self):
        settings.save(rns=False)
        self.assertFalse(settings.rns_enabled())
        self.assertEqual(os.stat(settings.SETTINGS_FILE).st_mode & 0o777, 0o600)
        settings.save(rns=True)
        self.assertTrue(settings.rns_enabled())

    def test_broken_or_wrong_typed_files_fall_back_to_defaults(self):
        for text in ("{not json", "[]", "null", json.dumps({"rns": "no"}), json.dumps({"rns": 0})):
            settings.SETTINGS_FILE.write_text(text)
            self.assertEqual(settings.load(), {"rns": True}, text)

    def test_unknown_keys_are_ignored(self):
        settings.SETTINGS_FILE.write_text(json.dumps({"rns": False, "junk": 1}))
        self.assertEqual(settings.load(), {"rns": False})


class TransportsTest(FreshHome):
    def test_rns_off_builds_no_transport_and_never_loads_rns(self):
        import subprocess, sys
        settings.save(rns=False)
        self.assertEqual(network.default_transports(object()), [])
        # a fresh interpreter: asking for transports with RNS off must not import RNS
        r = subprocess.run([sys.executable, "-c",
                            "import sys; from glade.forest import network; "
                            "print(network.default_transports(None)); print('RNS' in sys.modules)"],
                           capture_output=True, text=True,
                           env={**os.environ, "GLADE_HOME": str(settings.SETTINGS_FILE.parent)})
        self.assertEqual(r.stdout.split(), ["[]", "False"], r.stderr)

    def test_rns_on_builds_one_local_only_transport(self):
        ident = identity.create_identity(None)
        (t,) = network.default_transports(ident)
        self.assertEqual(type(t).__name__, "RnsTransport")
        self.assertEqual(str(t._configdir), str(network.RNS_DIR))
        self.assertEqual(t._nodes, [])          # no public nodes unless the user opts in

    def test_status_lines_say_what_is_on(self):
        self.assertIn("this local network only", network.status())
        settings.save(rns=False)
        self.assertIn("RNS off", network.status())


if __name__ == "__main__":
    unittest.main()
