"""Offline compatibility tests. Never install a screen backend or contact a helper."""
import importlib.util
import inspect
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inkbot_screen_profile_tests", ROOT / "__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
adapter = plugin.load("adapter")
helper = plugin.load("helper")


def _dial_sandbox(profile_home):
    from agent.runtime_scope import bind_profile_scope
    from bots.desktop import runtime as _bd_runtime
    with bind_profile_scope(profile_home, hydrate_secrets=False):
        return _bd_runtime.open_rfb_stream() if _bd_runtime.sandbox_screen_running() else None


async def _open_rfb(profile_home):
    relay = await asyncio.to_thread(_dial_sandbox, profile_home)
    if relay is None:
        sock = profile_home / "bot-desktop" / "rfb.sock"
        if not sock.exists():
            raise OSError("rfb.sock missing")
        reader, writer = await asyncio.open_unix_connection(str(sock))
        return reader, writer, None
    raise RuntimeError("unexpected relay")


async def _bridge(ws, info):
    profile_home = str(info["hermes_home"])
    return await _open_rfb(Path(profile_home))


class RouterCompatTests(unittest.TestCase):
    def problem(self, old="", new=""):
        router = SimpleNamespace(_dial_sandbox=_dial_sandbox, _open_rfb=_open_rfb, _bridge=_bridge)
        source = {fn: inspect.getsource(fn).replace(old, new) for fn in vars(router).values()}
        with patch.object(inspect, "getsource", side_effect=source.__getitem__):
            return adapter._router_socket_problem(router, "")

    def test_scoped_dial_and_legacy_routes(self):
        self.assertIsNone(self.problem())
        self.assertIsNone(adapter._router_socket_problem(
            SimpleNamespace(), 'sock = Path(info["hermes_home"]) / "bot-desktop" / "rfb.sock"'))

        async def old_opener(profile_home):
            if _bd_runtime.sandbox_screen_running():
                return
            sock = profile_home / "bot-desktop" / "rfb.sock"
            await asyncio.open_unix_connection(str(sock))

        self.assertIsNone(adapter._router_socket_problem(SimpleNamespace(_bridge=_bridge, _open_rfb=old_opener), ""))

    def test_scoped_route_rejects_unrecognized_variants(self):
        for old, new in [
            ("hydrate_secrets=False", "hydrate_secrets=True"),
            ("_dial_sandbox, profile_home", "_dial_sandbox, other_home"),
            ("scope(profile_home,", "scope(other_home,"),
            ('str(info["hermes_home"])', 'str(info["other"])'),
            ('sock = profile_home', 'sock = other_home'),
            ('if relay is None', 'if relay is not None'),
            ('open_unix_connection(str(sock))', 'open_unix_connection(str(other))'),
            ("sandbox_screen_running()", "other_check()"),
        ]:
            with self.subTest(old=old):
                self.assertIsNotNone(self.problem(old, new))

    def test_legacy_marker_does_not_bypass_dial_validation(self):
        router = SimpleNamespace(_bridge=_bridge, _open_rfb=_open_rfb)
        self.assertIsNotNone(adapter._router_socket_problem(
            router, '# Path(info["hermes_home"]) / "bot-desktop" / "rfb.sock"'))


class HealthTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("screen_api_test", ROOT / "dashboard/plugin_api.py")
        self.api = importlib.util.module_from_spec(spec)
        router = SimpleNamespace(get=lambda path: lambda fn: fn)
        api = SimpleNamespace(APIRouter=lambda: router)
        with patch.dict(sys.modules, {"fastapi": api}), patch.object(adapter, "install_serve_side", return_value=False):
            spec.loader.exec_module(self.api)
        self.api.installed = True
        self.api.sys = SimpleNamespace(platform="darwin", modules=sys.modules)

    def test_only_inert_stale_adapters_are_replaced_on_route_remount(self):
        with patch.dict(sys.modules, {"inkbot_screen_adapter": SimpleNamespace(installed=lambda: False)}):
            self.assertEqual(self.api._adapter().LOADED_VERSION, adapter.LOADED_VERSION)
        active = SimpleNamespace(installed=lambda: True)
        with patch.dict(sys.modules, {"inkbot_screen_adapter": active}):
            self.assertIs(self.api._adapter(), active)

    def test_platform_and_drift_are_not_reported_as_permission_problems(self):
        self.api.installed = False
        with patch.object(helper, "settings", return_value=dict(helper.DEFAULTS)), \
                patch.object(helper, "helper_status") as live, patch.object(adapter, "verify_shapes") as shapes:
            shapes.return_value = ["route changed"]
            row = self.api.health()
            self.assertEqual(row["state"], "incompatible")
            self.assertEqual(row["version"], adapter.LOADED_VERSION)
            shapes.return_value = []
            self.assertEqual(self.api.health()["state"], "unavailable")
            self.api.sys.platform = "linux"
            self.assertEqual(self.api.health()["state"], "unsupported")
            live.assert_not_called()

    def test_health_respects_consent_and_never_starts_the_helper(self):
        config = dict(helper.DEFAULTS)
        with patch.object(helper, "settings", return_value=config), \
                patch.object(helper, "helper_status") as live, patch.object(helper, "paused", return_value=False) as paused, \
                patch.object(helper, "signature_problem", return_value=None) as signature, \
                patch.object(helper, "ensure_running") as launch:
            self.assertEqual(self.api.health()["state"], "off")
            config["enabled"] = True
            denied = self.api.health("other")
            self.assertFalse(denied["profileAllowed"])
            self.assertEqual(denied["state"], "restricted")
            live.assert_not_called()
            signature.return_value = helper.BLOCK_UNSIGNED
            live.return_value = None
            self.assertEqual(self.api.health()["state"], "needs_setup")
            signature.return_value = None
            live.return_value = {"tcc": {"screen": False}}
            self.assertEqual(self.api.health()["state"], "needs_permission")
            live.return_value = {"tcc": {"screen": True}}
            self.assertEqual(self.api.health()["state"], "ready")
            paused.return_value = True
            self.assertEqual(self.api.health()["state"], "paused")
            launch.assert_not_called()
