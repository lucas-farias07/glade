import json
import os
import unittest

from glade._mycel import identity, settings
from glade.forest import network
from tests import FreshHome


class DefaultSettings(FreshHome):
    """FreshHome turns RNS off for the other tests; these check the real defaults."""

    def setUp(self):
        super().setUp()
        settings.SETTINGS_FILE.unlink()


class SettingsTest(DefaultSettings):
    def test_a_host_with_a_line_break_is_refused_so_it_cannot_reach_the_generated_config(self):
        for bad in ("host\n:80", "host\r:80", "ho\nst:80"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                settings.parse_node(bad)
        settings.SETTINGS_FILE.write_text('{"node": "host\\n:80"}')
        self.assertEqual(settings.load()["node"], "")

    def test_default_is_rns_on_and_nothing_is_written(self):
        self.assertEqual(settings.load(), settings.DEFAULTS)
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
            self.assertEqual(settings.load(), settings.DEFAULTS, text)

    def test_unknown_keys_are_ignored(self):
        settings.SETTINGS_FILE.write_text(json.dumps({"rns": False, "junk": 1}))
        self.assertEqual(settings.load(), {**settings.DEFAULTS, "rns": False})


class InternetSettingsTest(DefaultSettings):
    def test_off_by_default(self):
        cfg = settings.load()
        self.assertEqual((cfg["node"], cfg["listen"]), ("", False))

    def test_node_is_validated_and_saved_clean(self):
        self.assertEqual(settings.set_node("  node.example.org:4965 "), "node.example.org:4965")
        self.assertEqual(settings.load()["node"], "node.example.org:4965")
        self.assertEqual(settings.set_node("[::1]:4965"), "[::1]:4965")
        self.assertEqual(settings.set_node("10.0.0.5:1"), "10.0.0.5:1")
        self.assertEqual(settings.set_node("  "), "")             # clears it
        self.assertEqual(settings.load()["node"], "")

    def test_bad_nodes_are_refused_and_nothing_is_saved(self):
        settings.set_node("good.example:1")
        for bad in ("nohost", ":4965", "host:", "host:0", "host:70000", "host:abc", "ho st:1",
                    "host\n[[x]]:1", "a.example:1\n  type = X", "[zzz]:1", "-bad:1", "a;b:1", "ho/st:1"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                settings.set_node(bad)
        self.assertEqual(settings.load()["node"], "good.example:1")

    def test_hand_edited_bad_values_are_ignored_not_fed_to_rns(self):
        settings.SETTINGS_FILE.write_text(json.dumps(
            {"node": "x\ntype = Evil", "listen": True, "listen_port": 99999}))
        cfg = settings.load()
        self.assertEqual((cfg["node"], cfg["listen"], cfg["listen_port"]), ("", True, 4965))
        settings.SETTINGS_FILE.write_text(json.dumps({"listen_port": True, "listen": 1}))
        self.assertEqual(settings.load()["listen_port"], 4965)
        self.assertFalse(settings.load()["listen"])

    def test_listen_and_port(self):
        settings.set_listen(True, "5000")
        self.assertEqual((settings.load()["listen"], settings.load()["listen_port"]), (True, 5000))
        settings.set_listen(False)                                 # port is kept
        self.assertEqual((settings.load()["listen"], settings.load()["listen_port"]), (False, 5000))
        with self.assertRaises(ValueError):
            settings.set_listen(True, "99999")
        self.assertFalse(settings.load()["listen"])


class ValidationEdgeTest(DefaultSettings):
    def test_ports(self):
        for text, port in (("1", 1), (" 80 ", 80), ("65535", 65535), ("+5", 5), ("007", 7)):
            self.assertEqual(settings.parse_port(text), port, text)
        for bad in ("", " ", "0", "-1", "65536", "1e3", "1.5", "80a", "0x50", "five"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                settings.parse_port(bad)

    def test_node_edge_cases(self):
        self.assertEqual(settings.parse_node("A.Example.ORG:1"), "A.Example.ORG:1")
        self.assertEqual(settings.parse_node("localhost:65535"), "localhost:65535")
        self.assertEqual(settings.parse_node("[2001:db8::1]:4965"), "[2001:db8::1]:4965")
        self.assertEqual(settings.parse_node("x:007"), "x:7")                   # port is normalised
        self.assertEqual(settings.parse_node("x:\n1"), "x:1")                    # and whitespace around it goes
        long_label = "a" * 253
        self.assertEqual(settings.parse_node(f"{long_label}:1"), f"{long_label}:1")
        for bad in ("a" * 254 + ":1", "example.org.:1", "_x:1", "bücher.de:1",
                    "::1:4965", "[::1:4965", "[::1]4965", "[]:1", "http://x:1", "x:1:2", "x:1 y",
                    "x :1", "[1.2.3.4]:1", "", ":", "x:"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                settings.parse_node(bad)

    def test_save_replaces_the_file_whole_and_keeps_it_private(self):
        settings.save(rns=False)
        os.chmod(settings.SETTINGS_FILE, 0o644)
        settings.save(listen=True)
        self.assertEqual(os.stat(settings.SETTINGS_FILE).st_mode & 0o777, 0o600)
        self.assertEqual(sorted(p.name for p in settings.SETTINGS_FILE.parent.glob("settings*")),
                         ["settings.json"])
        self.assertEqual(json.loads(settings.SETTINGS_FILE.read_text())["rns"], False)  # merged

    def test_save_drops_unknown_keys_and_a_wrong_type_falls_back_when_loaded(self):
        settings.SETTINGS_FILE.write_text(json.dumps({"rns": False, "old_option": 1}))
        settings.save(listen=True)
        self.assertNotIn("old_option", json.loads(settings.SETTINGS_FILE.read_text()))
        settings.save(rns="yes", listen_port="5000")
        cfg = settings.load()
        self.assertEqual((cfg["rns"], cfg["listen_port"]), (True, settings.DEFAULT_PORT))

    def test_set_listen_keeps_the_port_when_none_is_given(self):
        settings.set_listen(True, 5000)
        settings.set_listen(False, " ")
        settings.set_listen(True)
        self.assertEqual((settings.load()["listen"], settings.load()["listen_port"]), (True, 5000))

    def test_settings_file_that_is_a_folder_or_binary_gives_defaults(self):
        settings.SETTINGS_FILE.mkdir()
        self.assertEqual(settings.load(), settings.DEFAULTS)
        settings.SETTINGS_FILE.rmdir()
        settings.SETTINGS_FILE.write_bytes(b"\xff\xfe\x00junk")
        self.assertEqual(settings.load(), settings.DEFAULTS)


class TransportsTest(DefaultSettings):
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
        self.assertEqual((t._node, t._listen_port), ("", 0))   # internet mode is opt-in

    def test_internet_mode_reaches_the_transport_and_the_status_warns(self):
        settings.set_node("node.example.org:4965")
        settings.set_listen(True, "5000")
        (t,) = network.default_transports(identity.create_identity(None))
        self.assertEqual((t._node, t._listen_port), ("node.example.org:4965", 5000))
        text = network.status()
        self.assertIn("node.example.org:4965", text)
        self.assertIn("port 5000", text)
        self.assertIn("relay node", text)
        self.assertIn("not the message text", text)

    def test_listening_is_ignored_while_it_is_switched_off(self):
        settings.set_listen(False, "5000")
        (t,) = network.default_transports(identity.create_identity(None))
        self.assertEqual(t._listen_port, 0)

    def test_rns_off_wins_over_internet_settings(self):
        settings.set_node("node.example.org:4965")
        settings.save(rns=False)
        self.assertEqual(network.default_transports(object()), [])
        self.assertNotIn("node.example", network.status())

    def test_status_lines_say_what_is_on(self):
        self.assertIn("this local network only", network.status())
        settings.save(rns=False)
        self.assertIn("RNS off", network.status())


if __name__ == "__main__":
    unittest.main()
