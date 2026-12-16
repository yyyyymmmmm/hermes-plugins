"""Offline checks for the InkBot fork. No Hermes server, device or relay is contacted."""
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import push


class InkBotBridgeTests(unittest.TestCase):
    def test_old_settings_do_not_enable_delivery(self):
        with patch.dict(os.environ, {"HERMES_HQ_PUSH_RELAY_URL": "https://relay.example",
                                     "DISPATCH_PUSH_RELAY_URL": "https://relay.example"}, clear=True):
            self.assertIsNone(push.sender_from_env())

    def test_explicit_private_relay_only(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(push, "SEALS", True):
            for url in ("off", "http://relay.example", "https://push.getdispatchapp.com",
                        "https://PUSH.GetDispatchApp.com./", "https://relay.example@push.getdispatchapp.com"):
                os.environ["INKBOT_PUSH_RELAY_URL"] = url
                self.assertIsNone(push.sender_from_env())
            os.environ["INKBOT_PUSH_RELAY_URL"] = "https://relay.example"
            self.assertEqual(push.sender_from_env().url, "https://relay.example")
            with patch.object(push, "SEALS", False):
                self.assertIsNone(push.sender_from_env())

    def test_isolated_store_and_advertised_features(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            for name in ("dispatch-push", "hermes-hq-push"):
                old = Path(tmp) / "plugin-data" / name
                old.mkdir(parents=True)
                (old / "sentinel").touch()
            fake = types.SimpleNamespace(get_default_hermes_root=lambda: Path(tmp))
            with patch.dict("sys.modules", hermes_constants=fake):
                root = push.data_dir()
            self.assertEqual(root, Path(tmp) / "plugin-data" / "inkbot-bridge")
            self.assertEqual(list(root.iterdir()), [])
            status = push.status_body(root, None)
            manifest = json.loads((Path(__file__).parent / "dashboard" / "manifest.json").read_text())
            self.assertEqual(status["plugin"], manifest["name"])
            self.assertEqual(status["pluginVersion"], manifest["version"])
            self.assertEqual(push.TOPIC, "app.inkbot.ios")
            self.assertFalse(status.get("desktopThemes"))
            self.assertFalse(status.get("dashboardTile"))
