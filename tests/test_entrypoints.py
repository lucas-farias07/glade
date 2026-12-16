"""The thin start-up functions: they must hand over to the right thing and end quietly."""
import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import run
from glade import app


class EntryPointTest(unittest.TestCase):
    def test_tui_main_runs_the_app(self):
        with mock.patch.object(app, "GladeApp") as App:
            app.main()
        App.return_value.run.assert_called_once_with()

    def test_python_dash_m_glade_ui_starts_the_same_main(self):
        import sys
        sys.modules.pop("glade.ui.__main__", None)             # importing it is what runs it
        with mock.patch("glade.app.main") as main:
            import glade.ui.__main__  # noqa: F401
        main.assert_called_once_with()
        sys.modules.pop("glade.ui.__main__", None)

    def test_cli_ends_quietly_on_ctrl_c_and_ctrl_d(self):
        for exc in (KeyboardInterrupt, EOFError):
            out = io.StringIO()
            with mock.patch.object(run, "run", side_effect=exc), redirect_stdout(out):
                run.main()
            self.assertEqual(out.getvalue(), "\n")

    def test_cli_does_not_hide_a_real_error(self):
        with mock.patch.object(run, "run", side_effect=RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                run.main()


if __name__ == "__main__":
    unittest.main()
