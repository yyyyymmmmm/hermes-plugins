"""Profile-scoped, read-only Grok subscription windows for the native clients.

Read the same OAuth rows as Hermes' account picker. Never run the credential
resolver, rotate a token, start a model, or derive an allowance from API spend.
The RPC returns immediately. At most two short-lived workers issue GETs, using
only the already selected credentials and the fixed Grok billing destination.
"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

_PROVIDER = "xai-oauth"
_ORIGIN = "https://cli-chat-proxy.grok.com/v1"
_URL = _ORIGIN + "/billing?format=credits"
_AUTO = 240
_MANUAL = 60
_MAX_BODY = 1024 * 1024


def _date(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _window(data, now):
    """Only subscription credits count. Never substitute a top-up or a per-product cap."""
    config = data.get("config") if isinstance(data, dict) else None
    if not isinstance(config, dict) or data.get("teamName") or data.get("managedByTeam"):
        return None
    period = config.get("currentPeriod", config.get("current_period")) or {}
    if not isinstance(period, dict):
        return None
    end = _date(period.get("end", config.get("billingPeriodEnd", config.get("billing_period_end"))))
    raw_start = period.get("start")
    start = _date(raw_start)
    if not end or end.timestamp() <= now or (raw_start is not None and (not start or start.timestamp() > now)):
        return None
    kind = str(period.get("type") or period.get("periodType") or "").lower()
    label = "Weekly" if "week" in kind else "Monthly" if "month" in kind else "Allowance"
    if not kind and start:
        days = (end - start).total_seconds() / 86400
        if 6.9 <= days <= 7.1:
            label = "Weekly"
        elif 27.9 <= days <= 31.1:
            label = "Monthly"
    if "creditUsagePercent" in config or "credit_usage_percent" in config:
        used = config.get("creditUsagePercent", config.get("credit_usage_percent"))
    else:
        # Older personal monthly plans return explicit cents, not a percentage.
        # Missing fields and zero limits are unknown, never a fresh full plan.
        if label != "Monthly":
            return None
        spent, cap = config.get("used"), config.get("monthlyLimit", config.get("monthly_limit"))
        if not isinstance(spent, dict) or not isinstance(cap, dict):
            return None
        spent, cap = spent.get("val"), cap.get("val")
        if not _number(spent) or not _number(cap) or cap <= 0 or spent < 0:
            return None
        used = 100 * spent / cap
    if not _number(used) or not 0 <= used <= 100:
        return None
    return dict(label=label, used_percent=used, resets_at=end.isoformat(), scope="account")


def _fetch(token, headers):
    import httpx
    # Never follow a redirect with the bearer or use a proxy inherited by the service.
    with httpx.Client(timeout=12.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", _URL, headers={
            **headers, "Accept": "application/json", "Authorization": "Bearer " + token,
        }) as response:
            if response.status_code == 401:
                return "signin", None, 0
            if response.status_code == 429:
                retry = response.headers.get("Retry-After", "")
                return "limited", None, int(retry) if retry.isdigit() and len(retry) <= 7 else 0
            if response.status_code != 200:
                return "unavailable", None, 0
            body = bytearray()
            for part in response.iter_bytes():
                if len(body) + len(part) > _MAX_BODY:
                    return "unavailable", None, 0
                body.extend(part)
    window = _window(json.loads(body), time.time())
    return ("ok", window, 0) if window else ("unavailable", None, 0)


def _logins(entries, identity):
    """Keys match inventory._pool_usage_accounts. No labels, pool indices or tokens on the wire."""
    from agent.credential_pool import AUTH_TYPE_OAUTH, STATUS_DEAD
    from hermes_cli.auth_xai import _xai_access_token_is_expiring, _xai_oauth_inference_base_url

    if _xai_oauth_inference_base_url().rstrip("/") != _ORIGIN:
        return {}
    rows = entries(_PROVIDER)
    logins = {}
    for row in rows:
        if (row.provider != _PROVIDER or row.auth_type != AUTH_TYPE_OAUTH or row.last_status == STATUS_DEAD
                or (row.runtime_base_url or "").rstrip("/") != _ORIGIN or not row.runtime_api_key):
            continue
        token = row.runtime_api_key
        logins[identity(_PROVIDER, row)] = None if _xai_access_token_is_expiring(token) else token
    if not rows:
        # An unpooled login may exist before the first conversation. Read only
        # the persisted grant. A dead or foreign pool must never fall back here.
        from agent.account_usage_cache import _token_identity
        from hermes_cli.auth import get_provider_auth_state
        state = get_provider_auth_state(_PROVIDER) or {}
        token = (state.get("tokens") or {}).get("access_token")
        if isinstance(token, str) and token.strip():
            logins[_token_identity(_PROVIDER, token)] = None if _xai_access_token_is_expiring(token) else token
    return logins


@dataclass
class _Reading:
    status: str = "unavailable"
    window: dict | None = None
    pending: bool = False
    failures: int = 0
    due: float = 0
    manual: float = 0


class GrokUsage:
    def __init__(self, entries, identity):
        self.entries = entries
        self.identity = identity
        self.lock = threading.Lock()
        self.readings = {}
        self.running = 0
        self.closed = False

    def close(self):
        with self.lock:
            self.closed = True
            self.readings.clear()

    def __call__(self, params, *, session_id=None, **kwargs):
        try:
            from hermes_cli.profiles import profile_matches_home
            from hermes_cli.auth_xai import xai_grok_proxy_headers_for
            from hermes_constants import get_hermes_home
            # Hermes has already checked session:control and entered the owning
            # profile. Never select a profile from a user-supplied filesystem path.
            home = get_hermes_home().resolve()
            profile = params.get("profile", "")
            manual = params.get("refresh", False)
            if (session_id or set(params) - {"profile", "refresh"} or not isinstance(profile, str)
                    or (profile and not profile_matches_home(profile, home)) or type(manual) is not bool):
                return dict(status="unavailable", accounts=[])
            headers = xai_grok_proxy_headers_for(_ORIGIN)
            logins = _logins(self.entries, self.identity)
            return self.snapshot(home, logins, headers, manual)
        except Exception:
            # Plugin exceptions can be logged or surfaced to the phone by the host.
            return dict(status="unavailable", accounts=[])

    def snapshot(self, home, logins, headers, manual):
        accounts = []
        statuses = set()
        now = time.monotonic()
        with self.lock:
            if self.closed:
                return dict(status="unavailable", accounts=[])
            for key in list(self.readings):
                if key[0] == home and (key[1] not in logins or not logins[key[1]]):
                    del self.readings[key]
            for uid, token in logins.items():
                row = dict(id=uid, state="unknown", windows=[])
                accounts.append(row)
                if not token:
                    statuses.add("signin")
                    continue
                key = home, uid
                slot = self.readings.setdefault(key, _Reading())
                if slot.window and _date(slot.window["resets_at"]).timestamp() <= time.time():
                    slot.window = None
                    slot.due = 0
                if slot.pending or now >= (slot.manual if manual else slot.due):
                    statuses.add("warming")
                    if not slot.pending and self.running < 2:
                        self._start(key, slot, token, headers)
                else:
                    statuses.add(slot.status)
                if slot.window:
                    row["windows"] = [dict(slot.window)]
                    row["state"] = "limited" if slot.window["used_percent"] == 100 else "ready"
        if "warming" in statuses:
            return dict(status="warming", accounts=accounts, retry_after_seconds=3)
        status = next((s for s in ("ok", "limited", "unavailable", "signin") if s in statuses), "unavailable")
        return dict(status=status, accounts=accounts)

    def _start(self, key, slot, token, headers):
        slot.pending = True
        self.running += 1
        try:
            threading.Thread(target=self._read, args=(key, slot, token, headers),
                             name="inkbot-grok-usage", daemon=True).start()
        except Exception:
            self.running -= 1
            slot.pending = False
            slot.status = "unavailable"
            slot.manual = slot.due = time.monotonic() + _MANUAL

    def _read(self, key, slot, token, headers):
        # No profile lookups here. Background threads need not inherit Hermes' context.
        try:
            status, window, retry = _fetch(token, headers)
        except Exception:
            status, window, retry = "unavailable", None, 0
        with self.lock:
            self.running -= 1
            if self.readings.get(key) is not slot:
                return
            slot.pending = False
            slot.window, slot.status = window, status
            now = time.monotonic()
            if status == "ok":
                slot.failures = 0
                slot.due, slot.manual = now + _AUTO, now + _MANUAL
            else:
                slot.failures = min(slot.failures + 1, 7)
                delay = max(min(3600, _MANUAL * 2 ** (slot.failures - 1)), min(retry, 86400))
                slot.manual = slot.due = now + delay
