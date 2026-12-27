"""Hermes-compatible in-memory doubles. No tool service, network or account is required."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import threading

import pytest


@pytest.fixture
def env(monkeypatch):
    spec = importlib.util.spec_from_file_location("inkbot_warm_test", Path(__file__).with_name("inkbot_warm.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []
    jobs = []
    hooks = {}
    unloaded = []
    env = NS(module=module, calls=calls, jobs=jobs, hooks=hooks, unloaded=unloaded,
             ctx=NS(register_hook=lambda name, fn: hooks.update({name: fn}), on_unload=unloaded.append),
             route=("profile-a", "session-a"), scope=NS(key="catalog-a"), catalog=None, offline=False)
    skills = NS(_resolve_scope=lambda: env.scope,
                _load_catalog=lambda scope: env.catalog,
                _check_in_background=lambda scope: calls.append(("checked", scope.key)),
                refresh_gateway_skills_for_turn=lambda: calls.append("native"),
                spawn_context_thread=lambda fn, **kw: NS(start=lambda: jobs.append(fn)))

    def fetch(access_token, base_url=""):
        calls.append("probe")
        return {"model": 17}, True

    models = NS(_codex_oauth_token_fingerprint=lambda token, base: (token, base),
                _fetch_codex_oauth_context_lengths_with_source=fetch,
                model_metadata_http=NS(is_offline=lambda: env.offline))
    env.skills, env.models = skills, models
    monkeypatch.setitem(sys.modules, "tools", NS(gateway_skills=skills))
    monkeypatch.setitem(sys.modules, "agent", NS(model_metadata=models))
    monkeypatch.setattr(module, "_route", lambda: env.route)
    env.now, env.waits = 0, []

    def wait(seconds):
        env.waits.append(seconds)
        env.now += seconds

    monkeypatch.setattr(module, "time", NS(time=module.time.time, monotonic=lambda: env.now, sleep=wait))
    return env


def enter(e):
    assert e.module.install(e.ctx)
    e.hooks["on_session_open"](platform="desktop", reason="resume")


def test_no_probes_on_load_noninteractive_or_incompatible_api(env):
    assert not env.module.install()
    assert env.module.install(NS(register_hook=lambda key, fn: env.hooks.update({key: fn})))
    opened = env.hooks["on_session_open"]
    opened(platform="cli", reason="resume")
    opened(platform="desktop", reason="poll")
    env.offline = True
    opened(platform="desktop", reason="resume")
    env.offline = False
    del env.skills._resolve_scope
    opened(platform="desktop", reason="create")
    assert not env.jobs and not env.calls
    env.skills.refresh_gateway_skills_for_turn()
    assert env.calls == ["native"]


def test_empty_directory_never_waits_and_merges_repeated_requests(env, monkeypatch):
    monkeypatch.setattr(env.module, "_warm_model", lambda models: env.calls.append("warm"))
    env.catalog = NS(skills=(), due=lambda now: True)
    enter(env)
    env.hooks["on_session_open"](platform="desktop", reason="resume")
    assert len(env.jobs) == 2 and not env.calls
    env.jobs.pop(0)()
    env.jobs.pop(0)()
    for _ in range(8):
        env.skills.refresh_gateway_skills_for_turn()
    assert len(env.jobs) == 1 and env.calls == ["warm"]
    assert env.waits == []
    env.jobs.pop(0)()
    assert env.waits == [20]
    assert env.calls == ["warm", ("checked", "catalog-a")]
    env.catalog = NS(skills=(), due=lambda now: False)
    env.skills.refresh_gateway_skills_for_turn()
    assert not env.jobs


def test_empty_catalog_waits_for_latest_turn_in_same_scope(env):
    env.catalog = NS(skills=(), due=lambda now: True)
    enter(env)
    refresh = env.skills.refresh_gateway_skills_for_turn
    refresh()
    env.now = 16
    refresh()
    env.now = 19
    env.jobs.pop()()
    assert env.now == 36 and env.waits == [17]
    assert env.calls == [("checked", "catalog-a")]


def test_continuous_chat_bounds_deferral_on_one_worker(env):
    env.catalog = NS(skills=(), due=lambda now: True)
    enter(env)
    refresh = env.skills.refresh_gateway_skills_for_turn
    refresh()
    wait = env.module.time.sleep

    def another_turn(seconds):
        wait(seconds)
        refresh()

    env.module.time.sleep = another_turn
    env.jobs.pop()()
    assert env.now == 90 and env.waits == [20, 20, 20, 20, 10]
    assert len(env.jobs) == 2  # only the original session-open jobs
    assert env.calls == [("checked", "catalog-a")]


@pytest.mark.parametrize("change", ["offline", "unload", "scope"])
def test_idle_worker_rechecks_scope_and_lifecycle_after_wait(env, change):
    env.catalog = NS(skills=(), due=lambda now: True)
    enter(env)
    env.skills.refresh_gateway_skills_for_turn()
    wait = env.module.time.sleep

    def cancel(seconds):
        wait(seconds)
        if change == "offline":
            env.offline = True
        elif change == "unload":
            env.unloaded.pop()()
        else:
            env.scope = NS(key="catalog-b")

    env.module.time.sleep = cancel
    env.jobs.pop()()
    assert env.waits == [20] and not env.calls


def test_do_not_use_unverified_grants_or_refresh_after_profile_change(env):
    enter(env)
    env.catalog = NS(skills=("existing",), due=lambda now: True)
    env.skills.refresh_gateway_skills_for_turn()
    assert env.calls == ["native"]
    env.catalog = None
    env.skills.refresh_gateway_skills_for_turn()
    env.scope = NS(key="catalog-b")
    env.jobs.pop()()
    assert env.calls == ["native"]
    env.skills.refresh_gateway_skills_for_turn()
    env.jobs.pop()()
    assert env.calls[-1] == ("checked", "catalog-b")
    assert not env.waits
    env.route = ("profile-b", "session-a")
    env.skills.refresh_gateway_skills_for_turn()
    assert env.calls[-1] == "native"


def test_unload_restores_originals_and_cancels_queued_jobs(env, monkeypatch):
    monkeypatch.setattr(env.module, "_warm_model", lambda models: env.calls.append("warm"))
    original_refresh = env.skills.refresh_gateway_skills_for_turn
    original_fetch = env.models._fetch_codex_oauth_context_lengths_with_source
    enter(env)
    env.unloaded.pop()()
    for job in env.jobs:
        job()
    assert not env.calls
    assert env.skills.refresh_gateway_skills_for_turn is original_refresh
    assert env.models._fetch_codex_oauth_context_lengths_with_source is original_fetch


def test_only_current_official_codex_route_is_warmed_read_only(env, monkeypatch):
    cfg = {"provider": "openai-codex"}
    credential = {"base_url": "custom", "api_key": "example"}
    reads = []
    monkeypatch.setitem(sys.modules, "agent.codex_headers", NS(is_official_codex_base_url=lambda base: base == "official"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", NS(load_config_readonly=lambda: {"model": cfg}))

    def read(**kw):
        reads.append(kw)
        return credential

    monkeypatch.setitem(sys.modules, "hermes_cli.auth_codex", NS(resolve_codex_runtime_credentials=read))
    env.module._warm_model(env.models)
    credential["base_url"] = "official"
    env.module._warm_model(env.models)
    cfg["provider"] = "other"
    env.module._warm_model(env.models)
    assert reads == [{"read_only": True}] * 2
    assert env.calls == ["probe"]


def test_live_probe_single_flight_without_crossing_account_or_route(env):
    entered, finish = threading.Event(), threading.Event()
    cached = set()

    def fetch(access_token, base_url=""):
        key = (access_token, base_url)
        if key in cached:
            return {"model": 17}, False
        env.calls.append(key)
        if key == ("a", "home"):
            entered.set()
            finish.wait(timeout=2)
        cached.add(key)
        return {"model": 17}, True

    env.models._fetch_codex_oauth_context_lengths_with_source = fetch
    enter(env)
    current = env.models._fetch_codex_oauth_context_lengths_with_source
    results = []
    first = threading.Thread(target=lambda: results.append(current("a", "home")))
    second = threading.Thread(target=lambda: results.append(current("a", "home")))
    first.start()
    try:
        assert entered.wait(timeout=2)
        second.start()
        assert current("a", "other")[1]
        assert current("b", "home")[1]
    finally:
        finish.set()
        first.join(timeout=2)
        if second.ident is not None:
            second.join(timeout=2)
    assert env.calls == [("a", "home"), ("a", "other"), ("b", "home")]
    assert sorted(fresh for _, fresh in results) == [False, True]


@pytest.mark.parametrize("age,allowed,base,token,hit", [
    (3601, True, "official", "a", True),
    (3616, True, "official", "a", False),
    (3601, False, "official", "a", False),
    (3601, True, "custom", "a", False),
    (3601, True, "official", "other", False),
])
def test_in_flight_probe_only_reuses_recent_same_account_catalog(env, monkeypatch, age, allowed, base, token, hit):
    monkeypatch.setitem(sys.modules, "agent.codex_headers",
                        NS(is_official_codex_base_url=lambda url: url == "official"))
    env.models._codex_catalog_probe_allowed = lambda token, url: allowed
    env.models._CODEX_OAUTH_CONTEXT_CACHE_TTL = 3600
    env.models.model_metadata_http.TOTAL_DEADLINE_S = 15
    prior = ({"known": 32}, env.module.time.time() - age)
    env.models._codex_oauth_context_cache = {("a", "official"): prior}
    enter(env)
    adapter = getattr(env.skills, env.module._MARK)
    adapter.probes[(env.route[0], (token, base))] = NS(wait=lambda timeout: env.waits.append(timeout))
    result = getattr(env.models, env.module._FETCH)(token, base)
    assert env.waits == ([] if hit else [30])
    assert result == (({"known": 32}, False) if hit else ({"model": 17}, True))
    assert env.models._codex_oauth_context_cache[("a", "official")] == prior


def test_idle_window_scoped_and_restored(env):
    from agent.codex_headers import is_official_codex_base_url
    url = "https://chatgpt.com/backend-api/codex"
    boot = NS(_keepalive_expiry=lambda base_url, proxy: 20.0)
    old = boot._keepalive_expiry
    scope = ["a"]
    def lease(home):
        return env.module._lease_idle_policy(boot, is_official_codex_base_url, lambda: scope[0], home)
    first, second = lease("a"), lease("b")
    assert boot._keepalive_expiry(url, None) == 60
    assert boot._keepalive_expiry(url, "proxy") == 20
    assert boot._keepalive_expiry("https://example.com/backend-api/codex", None) == 20
    assert boot._keepalive_expiry("https://chatgpt.com/other", None) == 20
    first()
    assert boot._keepalive_expiry(url, None) == 20
    scope[0] = "b"
    assert boot._keepalive_expiry(url, None) == 60
    second()
    assert boot._keepalive_expiry is old


def test_unknown_idle_policy_and_newer_hooks_are_preserved(env, monkeypatch):
    monkeypatch.delenv("INKBOT_CODEX_KEEPALIVE", raising=False)
    assert env.module._idle_policy() is None
    lease = env.module._lease_idle_policy
    boot = NS(_keepalive_expiry=lambda x: 20)
    assert lease(boot, bool, lambda: "a", "a") is None
    boot._keepalive_expiry = lambda base_url, proxy: 10
    release = lease(boot, bool, lambda: "a", "a")
    assert boot._keepalive_expiry("url", None) == 10
    later = lambda base_url, proxy: 30
    boot._keepalive_expiry = later
    release()
    assert boot._keepalive_expiry is later


def test_longer_window_is_opt_in_per_profile_and_does_not_override_other_leases(env, monkeypatch):
    boot = NS(_keepalive_expiry=lambda base_url, proxy: 20.0)
    scope = ["a"]
    def lease(seconds):
        return env.module._lease_idle_policy(boot, bool, lambda: scope[0], "a", seconds)
    for value, expected in [("0", None), ("1", 60.0), ("75", 75.0), ("99999", None)]:
        monkeypatch.setenv("INKBOT_CODEX_KEEPALIVE", value)
        assert env.module._idle_seconds() == expected
    longer = lease(75.0)
    shorter = lease(60.0)
    assert boot._keepalive_expiry("official", None) == 60.0
    shorter()
    assert boot._keepalive_expiry("official", None) == 75.0
    assert boot._keepalive_expiry("official", "proxy") == 20.0
    scope[0] = "b"
    assert boot._keepalive_expiry("official", None) == 20.0
    longer()
    assert not hasattr(boot, "_inkbot_idle_policy")


def test_open_prepares_in_background_and_coalesces_bursts(env, monkeypatch):
    monkeypatch.setenv("INKBOT_CODEX_PRECONNECT", "1")
    monkeypatch.setattr(env.module, "_prepare_transport", lambda m, epoch, eligible=None: env.calls.append(epoch))
    enter(env)
    assert len(env.jobs) == 3 and not env.calls
    env.jobs.pop(0)()
    env.hooks["on_session_open"](platform="desktop", reason="resume")
    assert len(env.jobs) == 2 and env.calls == [0]
    env.now = 31
    env.hooks["on_session_open"](platform="desktop", reason="create")
    assert len(env.jobs) == 3
    env.unloaded[0]()
    env.jobs.pop()()
    assert env.calls == [0]


@pytest.fixture
def hint(env, monkeypatch):
    rpc = {}
    env.ctx.register_rpc = lambda name, handler: rpc.update({name: handler})
    env.home = env.route[0]
    monkeypatch.setitem(sys.modules, "hermes_constants", NS(
        get_default_hermes_root=lambda: "profile-a", get_hermes_home=lambda: env.home))
    monkeypatch.delenv("INKBOT_CODEX_PRECONNECT", raising=False)
    monkeypatch.setattr(env.module, "_prepare_transport", lambda m, epoch, eligible=None: env.calls.append(epoch))
    assert env.module.install(env.ctx)
    preflight = rpc["composer.preflight"]
    assert preflight({}, session_id=None) == {"accepted": False, "supported": False}
    monkeypatch.setenv("INKBOT_CODEX_PRECONNECT", "1")
    assert preflight({}) == {"accepted": False, "supported": True}
    env.hooks["on_session_open"](platform="desktop", reason="resume")
    assert not preflight({})["accepted"]  # coalesced with open
    env.jobs.pop(0)()
    assert env.calls == [0]
    env.calls.clear()
    # RPC dispatch has a profile scope but no bound session.
    env.route = None
    env.now = 31
    return preflight


def test_short_cooldown_once_then_back_off(hint, env, monkeypatch, caplog):
    outcomes = iter(["transient", "transient", "ready", "transient", "prepared"])
    monkeypatch.setattr(env.module, "_prepare_transport", lambda *_: next(outcomes))
    caplog.set_level("INFO")
    for seconds in [5, 30, 30, 5, 30]:
        assert hint({})["accepted"]
        env.jobs.pop()()
        env.now += seconds - 1
        assert not hint({})["accepted"]
        env.now += 1
    assert "result=transient cooldown_s=5" in caplog.text
    assert "result=prepared cooldown_s=30" in caplog.text


def test_composer_uses_only_the_owners_background_transport(hint, env):
    jobs = len(env.jobs)
    assert not hint({"text": "example"})["accepted"]
    assert not hint({"profile": "other"})["accepted"]
    assert not hint({}, session_id="other")["accepted"]
    env.home = "other"
    assert not hint({})["supported"]
    env.home = "profile-a"
    assert hint({}) == {"accepted": True, "supported": True}
    assert not hint({})["accepted"]
    assert len(env.jobs) == jobs + 1 and not env.calls
    env.jobs.pop()()
    assert env.calls == [0] and len(env.jobs) == jobs
    env.now += 29
    assert not hint({})["accepted"]
    env.now += 1
    assert hint({})["accepted"]


@pytest.mark.parametrize("change", ["unload", "offline", "profile", "send", "disable"])
def test_composer_drops_stale_hints_before_work(hint, env, monkeypatch, change):
    assert hint({})["accepted"]
    if change == "unload":
        env.unloaded.pop()()
    elif change == "offline":
        env.offline = True
    elif change == "profile":
        env.home = "other"
    elif change == "send":
        env.module.note_send()
    else:
        monkeypatch.delenv("INKBOT_CODEX_PRECONNECT")
    env.jobs.pop()()
    assert not env.calls and not hint({})["accepted"]
    if change == "send":
        env.now += 3
        assert hint({})["accepted"]
        env.jobs.pop()()
        assert env.calls == [1]


def test_composer_reports_spawn_failure_without_charging_cooldown(env, hint, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("not available")

    with monkeypatch.context() as patch:
        patch.setattr(env.skills, "spawn_context_thread", fail)
        assert hint({}) == {"supported": True, "accepted": False}
    assert hint({})["accepted"]


def test_incompatible_plugin_rpc_does_not_disable_open(env):
    def unsupported(*args):
        raise TypeError("unsupported")

    env.ctx.register_rpc = unsupported
    enter(env)
    assert len(env.jobs) == 2


@pytest.mark.parametrize("mode,expected", [
    ("timeout", 2), ("recover", 2), ("tls_timeout", 1), ("read_timeout", 1),
    ("send_timeout", 1), ("unknown", 1), ("cold", 1), ("refused", 2), ("already", 0), ("foreground", 1), ("custom", 0),
    ("proxy", 0), ("offline", 0), ("retired", 0), ("unsupported", 0), ("tls", 1),
])
def test_prepare_is_anonymous_conditional_and_never_replays_model_traffic(env, monkeypatch, mode, expected):
    import httpx
    mod = env.module
    for k in list(mod.os.environ):
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "ssl_cert_file", "ssl_cert_dir"):
            monkeypatch.delenv(k)
    fake_profile = NS(load_config_readonly=lambda: {"model": {"provider": "openai-codex"}})
    monkeypatch.setitem(sys.modules, "hermes_cli.config", fake_profile)
    monkeypatch.setitem(sys.modules, "hermes_cli.version_info", NS(get_version_info=lambda: NS(
        base_version="unknown" if mode == "unsupported" else "1.0.8")))
    def creds(*, read_only):
        assert read_only
        return {"base_url": "custom" if mode == "custom" else mod._BASE, "api_key": "never-send"}
    monkeypatch.setitem(sys.modules, "hermes_cli.auth_codex", NS(resolve_codex_runtime_credentials=creds))
    env.offline = mode == "offline"
    calls = []
    class Stream:
        pass
    stream = Stream()
    class _SharedTransport(httpx.BaseTransport):
        _pool = NS(connections=[NS(can_handle_request=lambda o: True, has_expired=lambda: False)]
                   if mode == "already" else [])
        def handle_request(self, request):
            calls.append(request)
            if mode == "tls_timeout":
                request.extensions["trace"]("connection.start_tls.started", {})
                raise httpx.ConnectTimeout("tls")
            if mode == "read_timeout":
                raise httpx.ReadTimeout("read")
            if mode == "unknown":
                raise OSError("unknown")
            if mode == "send_timeout":
                mod.note_send()
                raise httpx.ConnectTimeout("send")
            if mode == "timeout" or (mode == "recover" and len(calls) == 1):
                raise httpx.ConnectTimeout("test")
            if mode in ("foreground", "refused", "tls"):
                if mode == "foreground":
                    mod.note_send()
                if mode == "tls":
                    request.extensions["trace"]("connection.start_tls.started", {})
                raise ConnectionRefusedError("test")
            return httpx.Response(200, extensions={"network_stream": stream})
    boot = NS(_get_proxy_for_base_url=lambda url: "proxy" if mode == "proxy" else None,
              build_keepalive_http_client=lambda url: httpx.Client(transport=_SharedTransport()))
    monkeypatch.setattr(sys.modules["agent"], "process_bootstrap", boot, raising=False)
    mod._prepare_transport(env.models, -1 if mode == "retired" else 0)
    assert len(calls) == expected
    for request in calls:
        assert request.method == "HEAD" and str(request.url) == "https://chatgpt.com/robots.txt"
        assert "authorization" not in request.headers and "cookie" not in request.headers and not request.content
    assert mod.is_prepared_stream(stream) == (mode in ("cold", "recover"))
    assert not mod.is_prepared_stream(Stream())
