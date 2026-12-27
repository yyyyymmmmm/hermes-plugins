import argparse
import importlib.util
import json
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inkbot_screen_tests", ROOT / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class ScreenIdentityTests(unittest.TestCase):
    def test_new_identity(self):
        helper = plugin.load("helper")
        info = plistlib.loads((ROOT / "macos/InkBotScreen/Resources/Info.plist").read_bytes())
        manifest = json.loads((ROOT / "dashboard/manifest.json").read_text())
        self.assertEqual(manifest["name"], "inkbot-screen")
        # The plugin display name is plain words; the Mac helper app keeps its own name.
        self.assertEqual(manifest["label"], "屏幕共享")
        self.assertEqual(info["CFBundleDisplayName"], "InkBot-Screen")
        self.assertEqual(info["CFBundleIdentifier"], helper.BUNDLE_ID)
        self.assertEqual(info["CFBundleExecutable"], helper.EXECUTABLE)
        # A signed Mac helper and a gateway package have independent releases.
        self.assertRegex(info["CFBundleShortVersionString"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(plugin.load("adapter").LOADED_VERSION, manifest["version"])

    def test_no_migration_or_unsigned_enable(self):
        helper = plugin.load("helper")
        cli = plugin.load("cli")
        with tempfile.TemporaryDirectory() as tmp, patch.object(helper, "root", return_value=Path(tmp)):
            old = Path(tmp) / "hermes-hq-screen"
            old.mkdir()
            (old / "settings.json").write_text('{"enabled":true,"allow_control":true}')
            self.assertFalse(helper.settings()["enabled"])
            self.assertFalse(helper.settings()["allow_control"])
            self.assertFalse(helper.profile_allowed("other"))
            parser = argparse.ArgumentParser()
            cli.setup(parser)
            with patch.object(helper, "signature_problem", return_value=helper.BLOCK_UNSIGNED):
                self.assertEqual(cli.run(parser.parse_args(["enable", "--team-id", "EXAMPLE"])), 1)
            self.assertFalse(helper.state_dir().exists())

    def test_old_adapter_blocks_activation(self):
        with patch.dict(sys.modules, {"hermes_hq_screen_adapter": object()}):
            self.assertFalse(plugin.load("adapter").install_agent_side(platform="darwin"))
