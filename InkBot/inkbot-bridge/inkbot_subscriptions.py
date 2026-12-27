"""Session-local subscription selection and profile-scoped read-only Grok allowances.

The owner authenticates session:control and scopes the two plugin RPCs. A selection is
only a preference on this *live local conversation*, never an auth/config write. At the
next turn boundary Hermes has resolved the model, constructed the actual agent and
adopted it for this admission. Only that agent can take the chosen credential.
"""
from __future__ import annotations

import time
import threading
import weakref
from concurrent.futures import Future

_PROVIDERS = frozenset({"openai-codex", "anthropic", "xai-oauth"})
# Weak references avoid retaining closed conversations. No key, URL, message or login
# name is cached. Profile + authorized conversation key, never a user-supplied path.
_choices = weakref.WeakValueDictionary()
_choice_lock = threading.Lock()


def _reply(status, provider="", account=None, ids=(), pending=False):
    return dict(status=status, provider=provider, account_id=account,
                switchable_ids=list(ids), pending=pending)


def _authority():
    from gateway.run_api import _ACTIVE_RUNNER
    from gateway.session_authorities import require_active_authority
    from hermes_constants import get_hermes_home
    from pathlib import Path
    owner = require_active_authority(_ACTIVE_RUNNER)
    if Path(owner.profile_id).resolve() != Path(get_hermes_home()).resolve():
        raise ValueError("Profile scope unavailable")
    return owner


def _identity(provider, entry):
    # Same identity as hermes_cli.inventory._pool_usage_accounts, NOT the row's credential id.
    from agent.account_usage_cache import _identity_id_for
    return _identity_id_for(provider, entry)


def _entries(provider):
    from agent.credential_pool import PooledCredential
    from hermes_cli.auth import read_credential_pool
    return [PooledCredential.from_dict(provider, row) for row in read_credential_pool(provider)
            if isinstance(row, dict) and row.get("id")]


def _eligible(provider, entry, base_url):
    from agent.credential_pool import AUTH_TYPE_OAUTH, STATUS_DEAD, credential_pool_entry_serves_endpoint
    if (entry.provider != provider or entry.auth_type != AUTH_TYPE_OAUTH or entry.last_status == STATUS_DEAD
            or not entry.runtime_api_key or not credential_pool_entry_serves_endpoint(entry, base_url)):
        return False
    if base_url and not entry.runtime_base_url:
        from agent.allowance.route import endpoint_id
        if provider != "anthropic" or endpoint_id(provider, base_url):
            return False
    if provider == "openai-codex":
        from agent.allowance.route import destination_bound
        from hermes_cli.inventory import _pool_entry_route_base_url
        return destination_bound(provider, _pool_entry_route_base_url(provider, entry), entry.runtime_api_key)
    return True


def _limited(provider, entry, model, identity):
    from agent.account_usage_cache import cached_account_usage, snapshot_is_stale
    from agent.credential_pool import _exhausted_until
    from agent.credential_pool_model_cooldowns import model_cooldown_until
    from hermes_cli.inventory import _pool_entry_route_base_url
    if max(_exhausted_until(entry) or 0, model_cooldown_until(entry, model) or 0) > time.time():
        return True
    snapshot = cached_account_usage(provider, identity_id=identity,
                                    base_url=_pool_entry_route_base_url(provider, entry))
    return bool(snapshot and not snapshot_is_stale(snapshot) and any(
        window.scope == "account" and (window.used_percent or 0) >= 100 for window in snapshot.windows))


def _catalog(provider, base_url, model, key):
    ids, unavailable, current = {}, set(), None
    for entry in _entries(provider):
        if not _eligible(provider, entry, base_url):
            continue
        identity = _identity(provider, entry)
        if key and key == entry.runtime_api_key:
            current = identity
        if _limited(provider, entry, model, identity):
            unavailable.add(identity)
        else:
            ids.setdefault(identity, entry.id)
    return ids, unavailable - ids.keys(), current


def _policy(authority, live):
    from gateway.session_managed_worker import policy_if_managed
    from gateway.session_policy import policy_for_source, profile_target
    policy = policy_for_source(authority.runner, live.source)
    if policy is None or policy_if_managed(policy) or policy.credential_ref:
        return None
    config, effective_model = policy.effective(authority, secrets=False)
    configured, provider = profile_target(config)
    model = effective_model or configured
    block = config.get("model")
    if isinstance(block, dict) and (block.get("api_mode") == "codex_app_server" or any(
            block.get(k) for k in ("api_key", "key_env", "api_key_from", "api_key_env"))):
        return None
    return policy, provider, model, block.get("base_url") if isinstance(block, dict) else None


def _commit(authority, ref, live, policy, choice):
    """Publish the preference in one loop step between admissions. Never wait behind a turn."""
    future = Future()

    def commit():
        if not future.set_running_or_notify_cancel():
            return
        try:
            sid = ref.session_id
            if (authority.sessions.get(sid) is not live or authority.retiring
                    or authority.runner._adapter_for_source(live.source).policies.get(live.source.chat_id) is not policy):
                result = "changed"
            elif (live.claim_gate.locked() or live.mutation_lock.locked() or live.settling or sid in authority.adopted
                  or (live.task is not None and not live.task.done())):
                result = "busy"
            else:
                with _choice_lock:
                    live._inkbot_subscription = choice
                    _choices[(authority.profile_id, sid)] = live
                result = "ok"
        except Exception:
            result = "unavailable"
        future.set_result(result)

    authority._loop.call_soon_threadsafe(commit)
    try:
        return future.result(timeout=1)
    except TimeoutError:
        return "busy" if future.cancel() else future.result()


def _request(params, session_id, write):
    from gateway.session_contract import SessionRef
    allowed = {"session_id", "profile", "provider"} | ({"account_id"} if write else set())
    if (not isinstance(params, dict) or not isinstance(session_id, str) or not session_id
            or params.get("session_id") != session_id or set(params) - allowed):
        return _reply("unsupported")
    requested = params.get("provider")
    target = params.get("account_id")
    if (requested is not None and requested not in _PROVIDERS) or (
            write and (not requested or not isinstance(target, str) or not 0 < len(target) <= 512)):
        return _reply("unsupported")
    owner = _authority()
    ref = SessionRef(owner.profile_id, session_id)
    live = owner.sessions.get(session_id)
    if live is None or owner.retiring:
        return _reply("unavailable")
    route = _policy(owner, live)
    if not route:
        return _reply("unsupported")
    policy, provider, model, base_url = route
    agent = owner.agent(ref)
    if not provider and agent:
        provider = agent.provider
    if write and requested != provider:
        return _reply("changed")
    here = requested is None or requested == provider
    slug = requested or provider
    if slug not in _PROVIDERS:
        return _reply("unsupported")
    resident = agent if here and getattr(agent, "provider", None) == slug else None
    if resident:
        if (getattr(resident, "api_mode", "") == "codex_app_server"
                or getattr(resident, "_fallback_activated", False)):
            return _reply("unsupported")
        model, base_url = model or resident.model, base_url or resident.base_url
    if not here:
        model, base_url = None, None
    ids, limited, current = _catalog(slug, base_url, model, getattr(resident, "api_key", None))
    with _choice_lock:
        pin = live._inkbot_subscription if _choices.get((owner.profile_id, session_id)) is live else None
    if write:
        if target not in ids:
            return _reply("limited" if target in limited else "unavailable", slug, current, ids)
        if owner._pending_rows(ref):
            return _reply("busy", slug, current, ids)
        pin = (slug, target, ids[target], live.route)
        status = _commit(owner, ref, live, policy, pin)
        if status != "ok":
            return _reply(status, slug, current, ids)
    if here and pin and pin[0] == slug and pin[3] == live.route and pin[1] in ids:
        return _reply("ok", slug, pin[1], ids, pending=current != pin[1])
    return _reply("ok", slug, current, ids)


def _rpc(params, session_id, write):
    try:
        return _request(params, session_id, write)
    except Exception:
        # Plugin RPC errors normally include exception text. Never forward a provider error.
        return _reply("unavailable")


def current(params, *, session_id=None, **kwargs):
    return _rpc(params, session_id, False)


def select(params, *, session_id=None, **kwargs):
    return _rpc(params, session_id, True)


def _apply(agent, pin, still_current):
    from agent.credential_pool_bound_refresh import refresh_bound_entry
    slug, account, row_id, _ = pin
    pool = getattr(agent, "_credential_pool", None)
    if (agent.provider != slug or getattr(agent, "api_mode", "") == "codex_app_server"
            or getattr(pool, "provider", None) != slug or not agent.base_url
            or not callable(getattr(agent, "_swap_credential", None))):
        return False
    # A removed or replaced credential cannot inherit a previous selection, even
    # when the resident agent still has the old row. No refresh POST from this plugin.
    candidate = next((e for e in _entries(slug) if e.id == row_id), None)
    if (candidate is None or not _eligible(slug, candidate, agent.base_url)
            or _identity(slug, candidate) != account or _limited(slug, candidate, agent.model, account)):
        return False
    entry = refresh_bound_entry(pool, row_id, allow_post=False)
    if (not entry or not _eligible(slug, entry, agent.base_url)
            or _identity(slug, entry) != account or entry.runtime_api_key != candidate.runtime_api_key):
        return False
    # Revalidate after host lookups and before adopting anything. A timed-out callback
    # must not apply its choice to a later generation or another resident agent.
    if not still_current():
        return False
    if agent.api_key != entry.runtime_api_key:
        if not agent._swap_credential(entry):
            return False
        agent._credential_pool_revert_id = None
    return agent.api_key == entry.runtime_api_key


def before_turn(session_id="", parent_session_id="", **kwargs):
    if not _choices or not session_id or parent_session_id:
        return None
    selected = None
    try:
        owner = _authority()
        # Compaction can rename an agent, so use the authorized admission's
        # live agent, not an arbitrary runtime looked up by a user-supplied id.
        for sid, adoption in list(owner.adopted.items()):
            generation, agent = adoption
            if getattr(agent, "session_id", None) != session_id:
                continue
            key = (owner.profile_id, sid)
            with _choice_lock:
                live = _choices.get(key)
                if live is None or owner.sessions.get(sid) is not live:
                    return None
                pin = live._inkbot_subscription
                if live.route != pin[3] or agent.provider != pin[0]:
                    _choices.pop(key, None)
                    live._inkbot_subscription = None
                    return None
                # Only consume a manual choice once. After adoption Hermes owns
                # the live client, token renewal, cooldowns and any later failover.
                # Another hook in this generation must never swap that client again.
                if getattr(live, "_inkbot_applying", None) == generation:
                    return None
                live._inkbot_applying = generation
                selected = key, live, pin

            def still_current():
                return (owner.adopted.get(sid) is adoption and owner.sessions.get(sid) is live
                        and live.route == pin[3] and live._inkbot_subscription is pin
                        and agent.provider == pin[0])

            if _apply(agent, pin, still_current):
                return None
            break
    except Exception:
        pass
    finally:
        if selected:
            key, live, pin = selected
            with _choice_lock:
                if live._inkbot_subscription is pin and _choices.get(key) is live:
                    _choices.pop(key, None)
                    live._inkbot_subscription = None
                    live._inkbot_applying = None
    if selected:
        return {"action": "block", "message": "当前订阅不可用，请重新选择账号。"}
    return None


def install(ctx):
    if not callable(getattr(ctx, "register_rpc", None)):
        return False
    ctx.register_hook("pre_llm_call", before_turn)
    ctx.register_rpc("subscriptions.current", current)
    ctx.register_rpc("subscriptions.select", select)
    if __package__:
        from .inkbot_grok_usage import GrokUsage
    else:  # Standalone plugin harness
        from inkbot_grok_usage import GrokUsage
    reader = GrokUsage(_entries, _identity)
    ctx.register_rpc("subscriptions.grok_usage", reader)
    if callable(getattr(ctx, "on_unload", None)):
        ctx.on_unload(reader.close)
    return True
