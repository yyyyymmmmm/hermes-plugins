import importlib.util
import inspect
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inkbot_screen_compat_tests", ROOT / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class VersionCompatTests(unittest.TestCase):
    def setUp(self):
        self.adapter = plugin.load("adapter")

    def test_added_optional_parameters_stay_compatible(self):
        P = inspect.Parameter

        def old_stop():
            pass

        def new_stop(still_due=None):
            pass

        def new_stop_if_idle(launcher=None):
            pass

        def widened(**kwargs):
            pass

        self.assertTrue(self.adapter._signature_matches(old_stop, []))
        self.assertTrue(self.adapter._signature_matches(new_stop, []))
        self.assertTrue(self.adapter._signature_matches(new_stop_if_idle, []))
        self.assertTrue(self.adapter._signature_matches(widened, []))

    def test_required_added_or_renamed_parameters_are_drift(self):
        P = inspect.Parameter

        def required(still_due):
            pass

        def renamed(other):
            pass

        def changed_kind(*, profile=None):
            pass

        pinned = [("profile", P.POSITIONAL_OR_KEYWORD, None)]
        self.assertFalse(self.adapter._signature_matches(required, []))
        self.assertFalse(self.adapter._signature_matches(renamed, pinned))
        self.assertFalse(self.adapter._signature_matches(changed_kind, pinned))

    def test_source_contracts_accept_old_and_new_module_paths(self):
        display = next(needles for names, needles in self.adapter.SOURCE_CONTRACTS
                       if "tui_gateway.methods_display" in names)
        old_text = ("from tools.bot_desktop import runtime as _bd_runtime\n"
                    "return _bd_runtime.rfb_socket_path() is None\n"
                    "from tools.bot_desktop.thumbnail import thumbnail_data_url\n")
        new_text = ("from bots.desktop import runtime as _bd_runtime\n"
                    "return _bd_runtime.rfb_socket_path() is None\n"
                    "from bots.desktop.thumbnail import thumbnail_data_url\n")
        self.assertEqual(self.adapter._contract_missing(old_text, display), [])
        self.assertEqual(self.adapter._contract_missing(new_text, display), [])
        self.assertTrue(self.adapter._contract_missing("nothing here", display))


if __name__ == "__main__":
    unittest.main()
