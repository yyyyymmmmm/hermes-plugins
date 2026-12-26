"""手机互联 · 在 Codex 宣告工具时通知聊天页准备中。

Hermes 1.0.8's public stream hooks carry text, not tool announcements. Its
Codex Responses adapter classifies these frames inside the live, non-retired
request callback but only records a timing. At that exact seam, invoke the
same display callback used by the other transports. The original assembler
still owns arguments, public summaries, commentary, and tool execution.
"""
from __future__ import annotations

from functools import wraps
import logging
import re
import socket
import ssl
import sys
import threading
import time

# run_codex_stream consumes its live frames synchronously on the worker.
# A copied context in a finalizer or a child worker must not inherit the sink.
_worker = threading.local()
_TOOL = re.compile(r"[A-Za-z0-9_-]{1,64}")
_log = logging.getLogger(__name__)


def _cause(error):
    """Only fixed labels. Even exception messages can contain URLs or credentials."""
    for _ in range(6):
        if isinstance(error, socket.gaierror):
            return "dns"
        if isinstance(error, ssl.SSLCertVerificationError):
            return "certificate"
        if isinstance(error, ssl.SSLEOFError):
            return "tls_eof"
        if isinstance(error, ssl.SSLError):
            return "tls"
        if isinstance(error, TimeoutError):
            return "timeout"
        if isinstance(error, ConnectionResetError):
            return "reset"
        if isinstance(error, ConnectionRefusedError):
            return "refused"
        if isinstance(error, OSError):
            return "socket"
        if error is None:
            break
        error = error.__cause__ or error.__context__
    return "unknown"


def _connection_trace(attempt, connection_state, connecting):
    started = time.monotonic()
    elapsed = {}
    done = False

    def trace(name, info):
        nonlocal done
        if done:
            return
        try:
            if name in ("connection.connect_tcp.started", "connection.start_tls.started"):
                elapsed["tcp" if ".connect_tcp." in name else "tls"] = time.monotonic()
                if name == "connection.connect_tcp.started":
                    connecting()
                return
            if name in ("connection.connect_tcp.complete", "connection.start_tls.complete"):
                key = "tcp" if ".connect_tcp." in name else "tls"
                elapsed[key] = round(1000 * (time.monotonic() - elapsed[key]))
                return
            if name in ("connection.connect_tcp.failed", "connection.start_tls.failed"):
                done = True
                connection_state(False)
                _log.info("模型连接 attempt=%d failed=%s cause=%s total_ms=%d",
                          attempt, "tcp" if ".connect_tcp." in name else "tls",
                          _cause(info.get("exception")), round(1000 * (time.monotonic() - started)))
            elif name in ("http11.send_request_headers.started", "http2.send_request_headers.started"):
                done = True
                connection_state(True)
                _log.info("模型连接 attempt=%d route=%s tcp_ms=%d tls_ms=%d total_ms=%d",
                          attempt, "new" if elapsed else "reused", elapsed.get("tcp", 0),
                          elapsed.get("tls", 0), round(1000 * (time.monotonic() - started)))
        except Exception:
            done = True  # A diagnostic must never cause a failed/replayed request.

    return trace


def _observe_connection(agent, client):
    """Observe only the currently checked-out sync HTTPX client in 1.0.8.

    No primary client, shared transport, provider override or global hook is
    modified. The request slot is released by the caller after stream() exits.
    """
    if client is None or client is getattr(agent, "client", None):
        return None
    slot = getattr(agent, "_request_client_cache", None)
    if (not isinstance(slot, dict) or slot.get("client") is not client or not slot.get("in_use")
            or slot.get("poisoned") or not isinstance(slot.get("key"), dict)
            or "http_client" in slot["key"]):
        return None
    from agent.codex_headers import is_official_codex_base_url
    if not is_official_codex_base_url(str(client.base_url)):
        return None
    http = client._client
    # This is Hermes's dedicated per-client view. Proxy/custom transports
    # don't provide the same httpcore events and must not be misclassified.
    if type(http._transport).__name__ != "_SharedTransport":
        return None
    hooks = http.event_hooks["request"]
    responses = http.event_hooks["response"]
    current = sent = None
    owner, session = threading.get_ident(), agent.session_id
    attempt = 0
    failed = False
    showing = ""
    sink = getattr(agent, "thinking_callback", None)

    def status(text):
        nonlocal showing
        if showing == text or not callable(sink):
            return
        if (threading.get_ident() != owner or agent.session_id != session or
                agent.thinking_callback is not sink or agent._interrupt_requested or
                agent._stream_writer_superseded() or getattr(agent, "_hold_stream", False)
                or getattr(agent, "_hold_silence_reply", False)):
            return
        # A viewer disappearing must not affect the request or later trace events.
        try:
            sink(text)
            showing = text
        except Exception:
            pass

    def connecting():
        # Only an actual socket open qualifies. A pooled turn remains silent.
        if not failed:
            status("⏳ Connecting to model…")

    def connection_state(connected):
        nonlocal failed, sent
        failed = not connected
        if connected:
            sent = time.monotonic()
            status("")

    def inspect(request):
        nonlocal attempt, current, sent
        try:
            if (threading.get_ident() == owner and agent.session_id == session
                    and request.method == "POST" and request.url.path == "/backend-api/codex/responses"
                    and is_official_codex_base_url(str(request.url)) and "trace" not in request.extensions):
                attempt += 1
                current, sent = request, None
                request.extensions["trace"] = _connection_trace(attempt, connection_state, connecting)
                if failed:
                    status("↻ Retrying…")
                warm = sys.modules.get(f"{__package__}.inkbot_warm" if __package__ else "inkbot_warm")
                if warm:
                    warm.note_send()
        except Exception:
            pass

    def headers(response):
        try:
            if current is not response.request or sent is None or owner != threading.get_ident():
                return
            warm = sys.modules.get(f"{__package__}.inkbot_warm" if __package__ else "inkbot_warm")
            prepared = bool(warm and warm.is_prepared_stream(response.extensions.get("network_stream")))
            _log.info("模型响应 attempt=%d prepared=%d headers_ms=%d status=%d", attempt, prepared,
                      round(1000 * (time.monotonic() - sent)), response.status_code)
        except Exception:
            pass

    def detach():
        try:
            hooks.remove(inspect)
            responses.remove(headers)
        finally:
            status("")

    hooks.append(inspect)
    responses.append(headers)
    return detach


def _enabled():
    from gateway.session_context import get_session_env
    from hermes_cli.plugins import _loaded_registry_nowait

    def registered(manager):
        return any(plugin.enabled and not plugin.error and plugin.manifest.name == "inkbot-bridge"
                   for plugin in manager._plugins.values())

    return not get_session_env("HERMES_CRON_SESSION") and _loaded_registry_nowait(registered)


def _interactive(agent):
    return (getattr(agent, "platform", None) in ("desktop", "tui")
            and getattr(agent, "provider", None) == "openai-codex"
            and not getattr(agent, "_delegate_depth", 0) and not getattr(agent, "_parent_session_id", None)
            and _enabled())


def _preview(agent, request):
    """Build a per-logical-request notifier, shared across physical retries."""
    sink = getattr(agent, "tool_gen_callback", None)
    if not callable(sink):
        return None
    offered = request.get("tools")
    if not isinstance(offered, (list, tuple)):
        return None  # Never advance a caller-owned iterator.
    tools = {t["name"] for t in offered
             if isinstance(t, dict) and t.get("type") == "function"
             and isinstance(t.get("name"), str) and _TOOL.fullmatch(t["name"])}
    if not tools:
        return None
    session = agent.session_id

    def notify(name):
        if (name not in tools or agent.session_id != session or agent.tool_gen_callback is not sink
                or agent._interrupt_requested or agent._stream_writer_superseded()
                or getattr(agent, "_hold_stream", False) or getattr(agent, "_hold_silence_reply", False)):
            return
        # A preparation label, not a call counter. Parallel calls to one
        # function and replayed announcements share it. Real calls keep
        # separate IDs in Hermes's existing start/complete path.
        tools.remove(name)
        agent._fire_tool_gen_started(name)

    return notify


def _attach(runtime):
    # Several profile-scoped copies of the plugin can register concurrently.
    # The lock and the marker must be shared by the runtime, not the profile.
    lock = vars(runtime).setdefault("_inkbot_events_lock", threading.Lock())
    with lock:
        run = runtime.run_codex_stream
        classify = runtime._codex_wire_output_kind
        field = runtime._event_field
        if getattr(run, "_inkbot_preview", False):
            return "already"
        if not all(callable(fn) for fn in (run, classify, field)):
            return "unsupported"

        @wraps(run)
        def stream(agent, api_kwargs, *args, **kwargs):
            previous = getattr(_worker, "notify", None)
            observer = None
            _worker.notify = None
            try:
                if _interactive(agent):
                    _worker.notify = _preview(agent, api_kwargs)
                    observer = _observe_connection(agent, kwargs.get("client", args[0] if args else None))
            except Exception:
                pass
            try:
                return run(agent, api_kwargs, *args, **kwargs)
            finally:
                _worker.notify = previous
                if observer is not None:
                    try:
                        observer()
                    except Exception:
                        pass

        @wraps(classify)
        def kind(event):
            result = classify(event)
            if result == "tool":
                try:
                    notify = getattr(_worker, "notify", None)
                    if notify is not None and field(event, "type") == "response.output_item.added":
                        item = field(event, "item")
                        if field(item, "type") == "function_call":
                            notify(field(item, "name"))
                except Exception:
                    # A missing viewer or incompatible event must not break
                    # the response, trigger a retry, or log its contents.
                    pass
            return result

        stream._inkbot_preview = True
        runtime._codex_wire_output_kind = kind
        runtime.run_codex_stream = stream
        return "installed"


def install():
    """No bundle edits. Future Hermes releases may already publish this event."""
    try:
        from hermes_cli.version_info import get_version_info
        if get_version_info().base_version != "1.0.8":
            return "unsupported"
        from agent import codex_runtime
        return _attach(codex_runtime)
    except Exception:
        return "unavailable"
