"""Synthetic OAuth identities and local transport only. Run with an isolated Hermes test HOME."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import httpx

import inkbot_grok_usage as grok
import inkbot_subscriptions as subscriptions
from agent.account_usage_cache import _token_identity
from gateway.session_contract import SessionRef
from gateway.session_plugin_rpc import call_plugin_rpc
from persistence.core.errors import AuthorityRefusal


def response(used=19, kind="weekly", now=None):
    stamp = now or datetime.now(timezone.utc)
    return {"config": {"creditUsagePercent": used,
                       "currentPeriod": {"type": kind, "start": (stamp - timedelta(days=1)).isoformat(),
                                         "end": (stamp + timedelta(days=6)).isoformat()},
                       "productUsage": {"grok": 80}}}


def login(key, **values):
    entry = dict(provider="xai-oauth", auth_type="oauth", runtime_base_url=grok._ORIGIN,
                 last_status="", runtime_api_key=key, label="Sensitive alias")
    return NS(**{**entry, **values})


def window(used=19):
    return grok._window(response(used), grok.time.time())


class TestGrokBilling(unittest.TestCase):
    def test_normalizes_explicit_credits_not_product_spend(self):
        for percent in (0, 19, 99.5, 100):
            data = response(percent)
            parsed = grok._window(data, grok.time.time())
            self.assertEqual(parsed["label"], "Weekly")
            self.assertEqual(parsed["used_percent"], percent)
            self.assertEqual(parsed["resets_at"], data["config"]["currentPeriod"]["end"])
        data = response()
        config = data["config"]
        config["credit_usage_percent"] = config.pop("creditUsagePercent")
        config["current_period"] = config.pop("currentPeriod")
        self.assertEqual(grok._window(data, grok.time.time())["used_percent"], 19)

    def test_rejects_bad_percentage_stale_period_and_team(self):
        now = grok.time.time()
        for bad in (-1, 101, None, "19", True, float("nan"), float("inf")):
            self.assertIsNone(grok._window(response(bad), now))
        self.assertIsNone(grok._window(dict(response(), teamName="team"), now))
        for delta in (-7, 2):
            self.assertIsNone(grok._window(response(now=datetime.now(timezone.utc) + timedelta(days=delta)), now))
        for value in ("not a date", "2035-01-01T01:23:00", None):
            data = response()
            data["config"]["currentPeriod"]["end"] = value
            self.assertIsNone(grok._window(data, now))

    def test_monthly_legacy_cents_require_a_positive_cap_and_explicit_usage(self):
        data = response(kind="monthly")
        cfg = data["config"]
        del cfg["creditUsagePercent"]
        cfg["used"] = {"val": 3}
        for cap in (None, {}, {"val": 0}, {"val": -1}):
            cfg["monthlyLimit"] = cap
            self.assertIsNone(grok._window(data, grok.time.time()))
        cfg["monthlyLimit"] = {"val": 12}
        self.assertEqual(grok._window(data, grok.time.time())["used_percent"], 25)
        cfg["currentPeriod"]["type"] = "weekly"
        self.assertIsNone(grok._window(data, grok.time.time()))

    def test_fixed_https_origin_no_redirects_and_throttle_is_not_quota(self):
        calls = []
        real_client = httpx.Client
        def respond(request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(302, headers={"Location": "https://example.com/"})
            if len(calls) == 2:
                return httpx.Response(429, headers={"Retry-After": "730"})
            if len(calls) == 3:
                return httpx.Response(401)
            return httpx.Response(200, json=response())
        def client(**options):
            self.assertFalse(options["trust_env"])
            return real_client(transport=httpx.MockTransport(respond), **options)
        with patch.object(httpx, "Client", side_effect=client):
            self.assertEqual(grok._fetch("demo", {}), ("unavailable", None, 0))
            self.assertEqual(grok._fetch("demo", {}), ("limited", None, 730))
            self.assertEqual(grok._fetch("demo", {}), ("signin", None, 0))
            self.assertEqual(grok._fetch("demo", {})[1]["used_percent"], 19)
        self.assertEqual(len(calls), 4)
        for request in calls:
            self.assertEqual(str(request.url), grok._URL)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["authorization"], "Bearer demo")


class TestGrokUsageRPC(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entries = [login("synthetic-one")]
        self.home = Path("/tmp/example-profile")
        self.ref = SessionRef(str(self.home), "")
        self.conn = NS(authority=NS(retired=False), actor=NS(capabilities={"session:control"}))
        self.start(patch("hermes_constants.get_hermes_home", side_effect=lambda: self.home))
        self.start(patch("hermes_cli.profiles.profile_matches_home", side_effect=lambda name, home: name == "sample"))
        self.start(patch("hermes_cli.auth_xai._xai_oauth_inference_base_url", return_value=grok._ORIGIN))
        self.start(patch("hermes_cli.auth_xai.xai_grok_proxy_headers_for", return_value={}))
        self.start(patch("hermes_cli.auth.get_provider_auth_state", return_value=None))
        self.start(patch.object(subscriptions, "_entries", side_effect=lambda slug: self.entries))
        self.fetch = self.start(patch.object(grok, "_fetch", return_value=("ok", window(), 0)))
        self.rpc = {}
        self.unload = []
        subscriptions.install(NS(register_hook=lambda *args: None, register_rpc=self.rpc.__setitem__,
                                 on_unload=self.unload.append))
        self.reader = self.rpc["subscriptions.grok_usage"]
        self.addCleanup(self.reader.close)

    def start(self, mock):
        result = mock.start()
        self.addCleanup(mock.stop)
        return result

    async def read(self, **params):
        return await call_plugin_rpc(self.conn, self.ref, "plugin.inkbot-bridge.subscriptions.grok_usage",
                                     self.reader, params)

    async def drained(self):
        for _ in range(100):
            if not self.reader.running:
                return
            await asyncio.sleep(0.01)
        self.fail("quota worker did not exit")

    async def test_authorized_no_session_first_read_returns_immediately_and_deduplicates(self):
        gate = threading.Event()
        def slow(*args):
            gate.wait(2)
            return "ok", window(), 0
        self.fetch.side_effect = slow
        try:
            answers = await asyncio.gather(*(self.read(profile="sample") for _ in range(5)))
            for answer in answers:
                self.assertEqual(answer["status"], "warming")
                self.assertEqual(answer["retry_after_seconds"], 3)
                self.assertFalse(answer["accounts"][0]["windows"])
            self.assertEqual(self.reader.running, 1)
        finally:
            gate.set()
        await self.drained()
        result = await self.read()
        self.assertEqual(result["status"], "ok")
        account, = result["accounts"]
        self.assertEqual(account["id"], _token_identity("xai-oauth", "synthetic-one"))
        self.assertEqual(account["windows"][0]["used_percent"], 19)
        self.assertNotIn("synthetic", json.dumps(result))
        self.assertNotIn("Sensitive alias", json.dumps(result))
        self.fetch.assert_called_once()

    async def test_rejects_untrusted_input_and_missing_capability(self):
        for params in (dict(profile="other"), dict(refresh=1), dict(url="https://example.com"), dict(token="demo")):
            self.assertEqual((await self.read(**params))["accounts"], [])
        self.conn.actor.capabilities.clear()
        with self.assertRaises(AuthorityRefusal):
            await self.read()
        self.fetch.assert_not_called()

    async def test_separate_pool_accounts_and_no_reuse_between_profiles(self):
        self.entries += [login("synthetic-one"), login("synthetic-two"), login("alien", auth_type="api_key"),
                         login("alien", runtime_base_url="https://example.com"), login("dead", last_status="dead")]
        self.fetch.side_effect = lambda key, _: ("ok", window(31 if key.endswith("two") else 19), 0)
        await self.read()
        await self.drained()
        result = await self.read()
        self.assertEqual([a["windows"][0]["used_percent"] for a in result["accounts"]], [19, 31])
        self.home = Path("/tmp/example-second")
        self.assertEqual((await self.read())["status"], "warming")
        await self.drained()
        self.assertEqual(self.fetch.call_count, 4)

    async def test_pool_removal_during_a_read_discards_old_result(self):
        gate = threading.Event()
        def slow(*args):
            gate.wait(2)
            return "ok", window(), 0
        self.fetch.side_effect = slow
        try:
            await self.read()
            self.entries.clear()
            self.assertEqual((await self.read())["accounts"], [])
        finally:
            gate.set()
        await self.drained()
        self.assertFalse(self.reader.readings)

    async def test_pacing_and_backoff_override_explicit_refresh(self):
        with patch.object(grok, "time", NS(time=grok.time.time, monotonic=lambda: self.clock)):
            self.clock = 100
            await self.read()
            await self.drained()
            self.clock = 159
            self.assertEqual((await self.read(refresh=True))["status"], "ok")
            self.clock = 160
            self.assertEqual((await self.read())["status"], "ok")
            self.assertEqual((await self.read(refresh=True))["status"], "warming")
            await self.drained()
            self.clock = 399
            self.assertEqual((await self.read())["status"], "ok")
            self.clock = 400
            self.fetch.return_value = ("limited", None, 600)
            self.assertEqual((await self.read())["status"], "warming")
            await self.drained()
            self.clock = 999
            throttled = await self.read(refresh=True)
            self.assertEqual(throttled["status"], "limited")
            self.assertFalse(throttled["accounts"][0]["windows"])
            self.clock = 1000
            self.assertEqual((await self.read())["status"], "warming")
            await self.drained()
            self.assertEqual(self.fetch.call_count, 4)

    async def test_failure_redaction_and_plugin_unload(self):
        self.fetch.side_effect = RuntimeError("private auth failure")
        await self.read()
        await self.drained()
        response_data = await self.read()
        self.assertEqual(response_data["status"], "unavailable")
        self.assertNotIn("private", json.dumps(response_data))
        self.unload[0]()
        self.assertFalse((await self.read())["accounts"])
        self.assertFalse(self.reader.readings)
