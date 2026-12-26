"""Opt-in, local prefix comparison for answered Hermes Responses requests.

Use Hermes's logical request, not the size-capped pre_api_request hook. A
provider or a physical retry can still transform it. Never log text, digests,
tool names, session keys, or arbitrary request fields. No prompt rewriting.
"""
from collections import OrderedDict
import hashlib
import logging
import threading
import time
from typing import NamedTuple

from agent.prompt_cache_lifecycle.divergence import request_pieces
from agent.usage_pricing import normalize_usage

log = logging.getLogger("inkbot.prefix")
_MAX_SESSIONS = 24
_MAX_ITEMS = 4096
_KINDS = {"model", "system", "assistant", "user", "tool", "other", "checkpoint"}


class _Snapshot(NamedTuple):
    started: int
    route: bytes
    model: bytes
    tools: tuple
    body: tuple
    threshold: int


def _key(value):
    return hashlib.blake2b(value.encode("utf-8"), digest_size=16).digest()


def _snapshot(request, started):
    items = request.get("input")
    tools = request.get("tools") or []
    if (not isinstance(items, list) or not isinstance(tools, list)
            or len(items) + len(tools) > _MAX_ITEMS):
        return None
    # Compare tool definitions independently, preserving the actual order.
    # The host's aggregate cache key sorts names, masking order-only changes.
    tool_parts = request_pieces({"input": tools})[1:]
    pieces = request_pieces({k: request[k] for k in ("model", "instructions", "input") if k in request})
    # Hermes classifies a native checkpoint as "other". Distinguish a
    # newly rewritten checkpoint from changes to prompts and ordinary history.
    body = list(pieces[1:])
    offset = len(body) - len(items)
    for i, item in enumerate(items, offset):
        if isinstance(item, dict) and item.get("type") == "compaction":
            body[i] = ("checkpoint", body[i][1])
    threshold = next((x.get("compact_threshold") for x in request.get("context_management") or []
                      if isinstance(x, dict) and x.get("type") == "compaction"), None)
    return _Snapshot(started, _key(request.get("prompt_cache_key") or ""),
                     pieces[0][1], tool_parts, tuple(body),
                     threshold if type(threshold) is int and 0 < threshold < 10_000_000 else 0)


def _difference(before, now):
    """Zero-based index within the tool list or instruction/input sequence."""
    if before is None:
        return "baseline", -1
    if before.model != now.model:
        return "model", -1
    if before.tools != now.tools:
        index = next((i for i, pair in enumerate(zip(before.tools, now.tools)) if pair[0] != pair[1]),
                     min(len(before.tools), len(now.tools)))
        return ("tool_order" if sorted(before.tools) == sorted(now.tools) else "tool_schema"), index
    for index, old in enumerate(before.body):
        if index >= len(now.body):
            return "shorter", index
        if old != now.body[index]:
            if "checkpoint" in (old[0], now.body[index][0]):
                return "checkpoint", index
            return old[0] if old[0] in _KINDS else "other", index
    return "extended" if len(now.body) > len(before.body) else "identical", -1


class _Audit:
    """One bounded digest cache per plugin registration (profile)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.history = OrderedDict()
        self.closed = False

    def close(self):
        with self.lock:
            self.closed = True
            self.history.clear()

    def observe(self, request, next_call, *, provider="", platform="", session_id="", api_mode="", turn_id="", **_):
        # Predictive drafts reuse the visible session ID but replace its next user
        # message. They must never become the baseline for the next real turn.
        if isinstance(turn_id, str) and turn_id.endswith(":side_question"):
            return next_call()
        started = time.monotonic_ns()
        # Let the stream and any other middleware run exactly once, unchanged.
        # In particular a failed call is neither swallowed nor our baseline.
        response = next_call()
        try:
            if (provider == "openai-codex" and api_mode == "codex_responses"
                    and platform in ("desktop", "tui") and session_id):
                usage = normalize_usage(getattr(response, "usage", None), provider=provider, api_mode=api_mode)
                if usage.prompt_tokens:
                    self._record(_key(session_id), _snapshot(request, started), usage)
        except Exception:
            # Never send exception text containing payload fragments to logs.
            pass
        return response

    def _record(self, key, current, usage):
        with self.lock:
            if self.closed:
                return
            previous = self.history.get(key)
            if current is None:
                self.history.pop(key, None)
                return
            if previous and previous.started >= current.started:
                return  # A late response cannot replace a newer baseline.
            self.history[key] = current
            self.history.move_to_end(key)
            if len(self.history) > _MAX_SESSIONS:
                self.history.popitem(last=False)
        kind, index = _difference(previous, current)
        route = "unknown" if previous is None else ("same" if previous.route == current.route else "changed")
        log.info("inkbot-prefix change=%s index=%d cache_key=%s tools=%d pieces=%d threshold=%d prompt=%d read=%d",
                 kind, index, route, len(current.tools), len(current.body), current.threshold,
                 usage.prompt_tokens, usage.cache_read_tokens)


def install(ctx):
    audit = _Audit()
    ctx.on_unload(audit.close)
    ctx.register_middleware("llm_execution", audit.observe)
    return "installed"
