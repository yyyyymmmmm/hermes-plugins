"""会话预热。仅在打开的本地对话中复用 Hermes 自己的分区缓存。

Hermes 1.0.8 checks the managed skill catalog near the beginning of each turn.
An empty, expired catalog can hold that turn for five seconds. Let the host
refresh it off the send path, without intercepting guide reads or tool access.
A positive catalog retains the host's revocation checks. Warm the official
Codex catalog on open so model limits remain authoritative and in memory.
"""
from __future__ import annotations

from collections import OrderedDict
from functools import wraps
from inspect import signature
import logging
import os
import sys
import threading
import time
import weakref

log = logging.getLogger(__name__)
_MARK = "_inkbot_interactive_warm_v1"
_FETCH = "_fetch_codex_oauth_context_lengths_with_source"
_REFRESH = "refresh_gateway_skills_for_turn"
_IDLE_SECONDS = 20
_MAX_DELAY_SECONDS = 90
_BASE = "https://chatgpt.com/backend-api/codex"
_prepared = weakref.WeakSet()
_prepared_lock = threading.Lock()
_send_epoch = 0
_send_quiet_until = 0.0


def note_send():
    global _send_epoch, _send_quiet_until
    with _prepared_lock:
        _send_epoch += 1
        # A delayed composer hint may arrive just after the real request.
        _send_quiet_until = time.monotonic() + 2


def is_prepared_stream(stream):
    with _prepared_lock:
        return stream is not None and stream in _prepared


def _ready(pool):
    # Only inspect the public pool snapshot. Never take ownership of a socket,
    # close it, or insert a connection into the host's pool.
    from httpcore import Origin
    origin = Origin(b"https", b"chatgpt.com", 443)
    return any(c.can_handle_request(origin) and not c.has_expired() for c in pool.connections)


def _prepare_transport(models, epoch, eligible=None):
    """Anonymous HEAD on interactive open, never a model or auth call."""
    from agent import process_bootstrap as boot
    from hermes_cli.auth_codex import resolve_codex_runtime_credentials
    from hermes_cli.config import load_config_readonly
    from hermes_cli.version_info import get_version_info

    if (get_version_info().base_version != "1.0.8" or models.model_metadata_http.is_offline()
            or boot._get_proxy_for_base_url(_BASE)
            or any(v and k.lower() in ("http_proxy", "https_proxy", "all_proxy", "ssl_cert_file", "ssl_cert_dir")
                   for k, v in os.environ.items())):
        return
    config = load_config_readonly().get("model")
    if (not isinstance(config, dict) or config.get("provider") != "openai-codex"
            or (config.get("base_url") or _BASE).rstrip("/") != _BASE):
        return
    creds = resolve_codex_runtime_credentials(read_only=True)
    if not creds.get("api_key") or (creds.get("base_url") or "").rstrip("/") != _BASE:
        return
    del creds
    for attempt in (1, 2):
        # A foreground send never waits for the worker and cancels its second
        # attempt. Retry only a refused or timed-out TCP connect before TLS.
        if (epoch != _send_epoch or models.model_metadata_http.is_offline()
                or (eligible is not None and not eligible())):
            return "cancelled"
        client = boot.build_keepalive_http_client(_BASE)
        if client is None:
            return
        with client:
            if type(client._transport).__name__ != "_SharedTransport":
                return
            if _ready(client._transport._pool):
                return "ready"
            if epoch != _send_epoch:
                return "cancelled"
            outcome = _prepare_head(client, attempt)
            if outcome != "transient":
                return outcome
    return "transient"


def _prepare_head(client, attempt):
    started = time.monotonic()
    step = "tcp"

    def trace(name, info):
        nonlocal step
        if name == "connection.start_tls.started":
            step = "tls"
        elif name.endswith(".send_request_headers.started"):
            step = "headers"

    try:
        # Dedicated client, standard certificate checks, same HTTPS origin.
        # No redirects, credentials, chat data or cookies carried across.
        response = client.head("https://chatgpt.com/robots.txt", timeout=3.0,
                               follow_redirects=False, extensions={"trace": trace})
        stream = response.extensions.get("network_stream")
        if stream is not None and response.status_code == 200:
            with _prepared_lock:
                _prepared.add(stream)
        log.info("连接准备 attempt=%d status=%d total_ms=%d", attempt, response.status_code,
                 round(1000 * (time.monotonic() - started)))
    except Exception as exc:
        from httpx import ConnectTimeout
        cause = "other"
        for _ in range(6):
            if isinstance(exc, ConnectTimeout):
                cause = "connect_timeout"
                break
            if isinstance(exc, ConnectionRefusedError):
                cause = "refused"
                break
            if exc is None:
                break
            exc = exc.__cause__ or exc.__context__
        log.info("连接准备 attempt=%d skipped=%s cause=%s total_ms=%d", attempt, step, cause,
                 round(1000 * (time.monotonic() - started)))
        if step == "tcp" and cause in ("refused", "connect_timeout"):
            return "transient"
        return "failed"
    return "prepared" if response.status_code == 200 and stream is not None else "unconfirmed"


def _lease_idle_policy(boot, official, current_home, home, seconds=60.0):
    """Use the host pool key as well as its timeout. Never touch a live socket.

    A measured opt-in for the stock 20s pool. On a new host version, an explicit
    proxy or a custom endpoint we retain the host policy. No keepalive traffic.
    """
    lock = vars(boot).setdefault("_inkbot_idle_lock", threading.Lock())
    owner = object()
    with lock:
        original = getattr(boot, "_keepalive_expiry", None)
        if not callable(original) or tuple(signature(original).parameters) != ("base_url", "proxy"):
            return None
        policy = getattr(boot, "_inkbot_idle_policy", None)
        if policy is None:
            owners = {}

            @wraps(original)
            def expiry(base_url, proxy):
                default = original(base_url, proxy)
                if proxy is None and default == 20.0:
                    try:
                        if official(base_url):
                            scope = str(current_home())
                            with lock:
                                return min((limit for path, limit in owners.values() if path == scope),
                                           default=default)
                    except Exception:
                        pass
                return default

            policy = boot._inkbot_idle_policy = (original, expiry, owners)
            boot._keepalive_expiry = expiry
        previous, hook, owners = policy
        if boot._keepalive_expiry is not hook:
            return None
        owners[owner] = (str(home), seconds)

    def release():
        with lock:
            owners.pop(owner, None)
            if not owners and getattr(boot, "_inkbot_idle_policy", None) is policy:
                if boot._keepalive_expiry is hook:
                    boot._keepalive_expiry = previous
                del boot._inkbot_idle_policy

    return release


def _idle_seconds():
    # Legacy opt-in stays at 60s. Never accept an unbounded pool lifetime.
    return {"1": 60.0, "75": 75.0}.get(os.environ.get("INKBOT_CODEX_KEEPALIVE"))


def _idle_policy():
    seconds = _idle_seconds()
    if seconds is None:
        return None
    try:
        from hermes_cli.version_info import get_version_info
        from hermes_constants import get_hermes_home
        from agent import process_bootstrap
        from agent.codex_headers import is_official_codex_base_url
        if get_version_info().base_version == "1.0.8":
            return _lease_idle_policy(process_bootstrap, is_official_codex_base_url,
                                      get_hermes_home, get_hermes_home(), seconds)
    except Exception:
        log.debug("手机互联：保留原连接策略")
    return None


def _route():
    from gateway.session_context import bound_session_key
    from hermes_constants import get_hermes_home

    key = bound_session_key()
    return (str(get_hermes_home()), key) if key else None


def _supported(skills, models):
    """Private entry points are optional. Leave another release's API alone."""
    return (all(callable(getattr(skills, attr, None)) for attr in
                (_REFRESH, "_resolve_scope", "_load_catalog", "_check_in_background", "spawn_context_thread"))
            and callable(getattr(models, "_codex_oauth_token_fingerprint", None))
            and callable(getattr(models, _FETCH, None))
            and not signature(getattr(skills, _REFRESH)).parameters
            and tuple(signature(getattr(models, _FETCH)).parameters) == ("access_token", "base_url"))


def _warm_model(models):
    from agent.codex_headers import is_official_codex_base_url
    from hermes_cli.auth_codex import resolve_codex_runtime_credentials
    from hermes_cli.config import load_config_readonly

    config = load_config_readonly().get("model")
    if not isinstance(config, dict) or config.get("provider") != "openai-codex" or config.get("context_length"):
        return
    if config.get("base_url") and not is_official_codex_base_url(config["base_url"]):
        return
    # Never pair a user-defined endpoint with the default credential or refresh
    # credentials. This is the same read-only lookup the model picker uses.
    credentials = resolve_codex_runtime_credentials(read_only=True)
    base, token = credentials.get("base_url"), credentials.get("api_key")
    if token and base and is_official_codex_base_url(base):
        getattr(models, _FETCH)(token, base_url=base)


def _while_refreshing(models, token, base, fingerprint):
    """Allow a follower to read the host's own positive result during a refresh.

    Only for one native probe budget beyond its TTL. Never extend the cache,
    claim a fresh HTTP hit, use the result as authorization, or copy it to disk.
    A cold miss, unsupported host or custom gateway keeps native validation.
    """
    try:
        from agent.codex_headers import is_official_codex_base_url
        if (not is_official_codex_base_url(base)
                or not models._codex_catalog_probe_allowed(token, base)):
            return None
        catalog, stamp = models._codex_oauth_context_cache[fingerprint]
        age = time.time() - stamp
        if (catalog and 0 <= age < models._CODEX_OAUTH_CONTEXT_CACHE_TTL
                + models.model_metadata_http.TOTAL_DEADLINE_S):
            return catalog
    except Exception:
        pass
    return None


class _Adapter:
    """One adapter per process, leased by the plugin instances of active profiles."""

    def __init__(self, skills, models):
        self.skills = skills
        self.models = models
        self.lock = threading.Lock()
        self.routes = OrderedDict()
        self.pending = {}  # scope -> most recent request, monotonic seconds
        self.probes = {}
        self.next_prepare = 0.0
        self.transport_failed = False
        self.original_refresh = getattr(skills, _REFRESH)
        self.original_fetch = getattr(models, _FETCH)

        @wraps(self.original_refresh)
        def refresh():
            try:
                if self.active():
                    return self.refresh()
            except Exception:
                log.debug("手机互联：沿用原有技能目录检查")
            return self.original_refresh()

        @wraps(self.original_fetch)
        def fetch(access_token, base_url=""):
            try:
                route = self.active()
                if route and access_token and not models.model_metadata_http.is_offline():
                    key = (route[0], models._codex_oauth_token_fingerprint(access_token, base_url))
                else:
                    key = None
            except Exception:
                key = None
            if key is None:
                return self.original_fetch(access_token, base_url)
            # One probe per profile + host + credential. Never join a slow
            # refresh on the send path if its last known window is usable.
            with self.lock:
                event = self.probes.get(key)
                if event is None:
                    self.probes[key] = threading.Event()
            if event is not None:
                catalog = _while_refreshing(models, access_token, base_url, key[1])
                if catalog is not None:
                    return catalog, False
                # Two native catalog URLs at most. A stuck worker must not
                # disable metadata lookups for the rest of this process.
                event.wait(timeout=2 * getattr(models.model_metadata_http, "TOTAL_DEADLINE_S", 15.0))
                return self.original_fetch(access_token, base_url)
            try:
                return self.original_fetch(access_token, base_url)
            finally:
                with self.lock:
                    self.probes.pop(key).set()

        self.refresh_hook = refresh
        self.fetch_hook = fetch

    def active(self):
        route = _route()
        with self.lock:
            return route if route in self.routes else None

    def attach(self, route, owner):
        with self.lock:
            if not self.routes:
                if (getattr(self.skills, _REFRESH) is not self.original_refresh
                        or getattr(self.models, _FETCH) is not self.original_fetch):
                    return False
                setattr(self.skills, _REFRESH, self.refresh_hook)
                setattr(self.models, _FETCH, self.fetch_hook)
            self.routes[route] = owner
            self.routes.move_to_end(route)
            if len(self.routes) > 128:
                self.routes.popitem(last=False)
        return True

    def detach(self, owner):
        with self.lock:
            for route in [k for k, v in self.routes.items() if v is owner]:
                del self.routes[route]
            if self.routes:
                return
            if getattr(self.skills, _REFRESH) is self.refresh_hook:
                setattr(self.skills, _REFRESH, self.original_refresh)
            if getattr(self.models, _FETCH) is self.fetch_hook:
                setattr(self.models, _FETCH, self.original_fetch)
            if getattr(self.skills, _MARK, None) is self:
                delattr(self.skills, _MARK)

    def background(self, key, task, *, defer_until_idle=False, allowed=None):
        with self.lock:
            first = time.monotonic()
            if key in self.pending:
                self.pending[key] = first
                return False
            if len(self.pending) >= 8:
                return False
            if key == ("transport",) and first < max(self.next_prepare, _send_quiet_until):
                return False
            self.pending[key] = first

        def run():
            try:
                # Even a background catalog lookup can renew a token under
                # Hermes's shared auth lock. Keep that work away from a burst
                # of sends, but never postpone discovery indefinitely.
                while not sys.is_finalizing() and (allowed or self.active)():
                    if defer_until_idle:
                        with self.lock:
                            deadline = min(first + _MAX_DELAY_SECONDS, self.pending[key] + _IDLE_SECONDS)
                        remaining = deadline - time.monotonic()
                        if remaining > 0:
                            time.sleep(remaining)
                            continue
                    return task()
            except Exception:
                # Route, auth and request errors may contain secrets.
                log.debug("手机互联：后台预热跳过，本轮由 Hermes 处理")
            finally:
                with self.lock:
                    self.pending.pop(key, None)

        try:
            self.skills.spawn_context_thread(run, name="inkbot-prewarm", daemon=True).start()
            return True
        except Exception:
            with self.lock:
                self.pending.pop(key, None)
            log.debug("手机互联：后台预热未启动")
            return False

    def prepare(self, *, allowed=None):
        # One transport pool per process. Charge the cooldown only once a
        # worker starts, never for a cancelled hint or a saturated queue.
        epoch = _send_epoch

        def start():
            with self.lock:
                if epoch != _send_epoch:
                    return
                self.next_prepare = time.monotonic() + 30
            result = _prepare_transport(self.models, epoch, allowed or self.active) or "skipped"
            with self.lock:
                # One shortened window per failure streak. Never arm a timer.
                short = result == "transient" and not self.transport_failed and epoch == _send_epoch
                if result in ("ready", "prepared"):
                    self.transport_failed = False
                elif result == "transient":
                    self.transport_failed = True
                if short:
                    self.next_prepare = time.monotonic() + 5
            log.info("预热结果 result=%s cooldown_s=%d", result, 5 if short else 30)

        return self.background(("transport",), start, allowed=allowed)

    def refresh(self):
        scope = self.skills._resolve_scope()
        if scope is None:
            return
        catalog = self.skills._load_catalog(scope)
        if catalog is not None:
            if not catalog.due(time.time()):
                return
            if catalog.skills:
                # An existing grant may have been revoked. Preserve the original
                # check, including its join and the native maximum age policy.
                return self.original_refresh()

        def check():
            if not self.models.model_metadata_http.is_offline() and self.skills._resolve_scope() == scope:
                self.skills._check_in_background(scope)

        self.background(("skills", scope.key), check, defer_until_idle=catalog is not None)


def install(ctx=None):
    """Register a local-only observer. Loading the add-on performs no probes."""
    register = getattr(ctx, "register_hook", None)
    if not callable(register):
        return False
    owner = object()
    adapter = None
    closed = False
    lifecycle = threading.Lock()
    release_idle = None

    def composer_preflight(params, *, session_id=None, **kwargs):
        # Use the session authority's authenticated plugin RPC. A separate
        # dashboard worker owns a different pool and cannot warm this one.
        # No input, routing parameters, filesystem fallback or token renewal.
        unavailable = {"supported": False, "accepted": False}
        if params != {} or session_id is not None or closed:
            return unavailable
        try:
            from hermes_constants import get_default_hermes_root, get_hermes_home

            home = get_default_hermes_root()
            if os.getenv("INKBOT_CODEX_PRECONNECT") != "1" or get_hermes_home() != home:
                return unavailable
            current = adapter

            def eligible():
                # A plugin RPC has no bound chat. Only a previously attached
                # interactive owner in this profile may schedule a worker.
                if (current is None or closed or get_hermes_home() != home
                        or os.getenv("INKBOT_CODEX_PRECONNECT") != "1"
                        or current.models.model_metadata_http.is_offline()):
                    return False
                with current.lock:
                    return any(route[0] == str(home) and lease is owner
                               for route, lease in current.routes.items())

            return {"supported": True, "accepted": eligible() and current.prepare(allowed=eligible)}
        except Exception:
            return unavailable

    def opened(platform="", reason="", **kwargs):
        nonlocal adapter
        if platform not in ("desktop", "tui") or reason not in ("create", "resume"):
            return
        try:
            from agent import model_metadata as models
            from tools import gateway_skills as skills

            route = _route()
            if not route or not _supported(skills, models) or models.model_metadata_http.is_offline():
                return
            with lifecycle:
                if closed:
                    return
                if adapter is None:
                    adapter = getattr(skills, _MARK, None)
                    if adapter is None:
                        adapter = vars(skills).setdefault(_MARK, _Adapter(skills, models))
                if not adapter.attach(route, owner):
                    return
            # Hermes waits for on_session_open callbacks to return before
            # admitting a turn. Never wait for a network worker in this hook.
            if os.getenv("INKBOT_CODEX_PRECONNECT") == "1":
                adapter.prepare()
            adapter.background(("models", route[0]), lambda: _warm_model(models))
            adapter.background(("catalog", route[0]), adapter.refresh)
        except Exception:
            log.debug("手机互联：当前版本沿用原有目录加载方式")

    def close():
        nonlocal closed
        with lifecycle:
            closed = True
            if adapter is not None:
                adapter.detach(owner)
            if release_idle is not None:
                release_idle()

    try:
        if callable(getattr(ctx, "on_unload", None)):
            ctx.on_unload(close)
            release_idle = _idle_policy()
            if release_idle:
                log.info("手机互联：已启用模型连接复用窗口 %ds", _idle_seconds())
        register("on_session_open", opened)
        register_rpc = getattr(ctx, "register_rpc", None)
        if callable(register_rpc):
            try:
                register_rpc("composer.preflight", composer_preflight)
            except Exception:
                # Older or restricted hosts can still prepare on session open.
                log.debug("手机互联：当前网关不支持输入预热")
        return True
    except Exception:
        close()
        return False
