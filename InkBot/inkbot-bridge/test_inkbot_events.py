"""Offline fixtures for the packaged Hermes Responses event bridge."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.environ.get("HERMES_AGENT", os.path.expanduser("~/.hermes/hermes-agent")))
import inkbot_events as events
from agent import codex_runtime


def announcement(name="read_file"):
    return {"type": "response.output_item.added",
            "item": {"type": "function_call", "call_id": "one", "id": "example",
                     "name": name, "arguments": "never display this"}}


def request():
    return {"tools": [{"type": "function", "name": "read_file"},
                      {"type": "function", "name": "search"}]}


def viewer():
    sent = []
    return SimpleNamespace(session_id="session", platform="desktop", provider="openai-codex",
                           _interrupt_requested=False, _stream_writer_superseded=lambda: False,
                           tool_gen_callback=sent.append, _fire_tool_gen_started=sent.append,
                           sent=sent)


@pytest.fixture
def runtime(monkeypatch):
    monkeypatch.setattr(events, "_enabled", lambda: True)
    # A private namespace avoids changing the live adapter for other tests.
    adapter = SimpleNamespace(_codex_wire_output_kind=codex_runtime._codex_wire_output_kind,
                              _event_field=codex_runtime._event_field)
    adapter.run_codex_stream = lambda agent, api_kwargs, stream: [adapter._codex_wire_output_kind(e) for e in stream]
    assert events._attach(adapter) == "installed"
    assert events._attach(adapter) == "already"
    return adapter


def test_preview_is_immediate_and_retries_do_not_repeat(runtime):
    a = viewer()

    def frames():
        yield announcement()
        assert a.sent == ["read_file"]
        yield {"type": "response.function_call_arguments.delta", "delta": "private"}
        yield announcement()
        yield SimpleNamespace(type="response.output_item.added",
                              item=SimpleNamespace(type="function_call", id="second", name="search"))

    assert runtime.run_codex_stream(a, request(), frames()) == ["tool"] * 4
    assert a.sent == ["read_file", "search"]


def test_text_reasoning_and_unknown_names_never_become_tools(runtime):
    a = viewer()
    frames = [announcement("unknown"), announcement("invalid/name"), announcement(None),
              {"type": "response.reasoning_summary_text.delta", "delta": "public"},
              {"type": "response.output_item.added", "item": {"type": "message", "phase": "analysis"}},
              {"type": "response.output_text.delta", "delta": "private"},
              {"type": "response.output_item.done", "item": announcement()["item"]}]
    assert runtime.run_codex_stream(a, request(), frames) == [
        codex_runtime._codex_wire_output_kind(frame) for frame in frames]
    assert a.sent == []


@pytest.mark.parametrize("changes", [
    {"platform": "cron"}, {"provider": "other"}, {"_parent_session_id": "parent"},
    {"_delegate_depth": 1}, {"_interrupt_requested": True}, {"_stream_writer_superseded": lambda: True},
    {"_hold_stream": True}, {"_hold_silence_reply": True}, {"tool_gen_callback": None},
])
def test_only_visible_active_desktop_calls(runtime, changes):
    a = viewer()
    vars(a).update(changes)
    assert runtime.run_codex_stream(a, request(), [announcement()]) == ["tool"]
    assert a.sent == []


def test_cleanup_nested_requests_and_unloaded_profile(runtime, monkeypatch):
    a, b = viewer(), viewer()

    def frames():
        runtime.run_codex_stream(b, request(), [announcement("search")])
        yield announcement()
        raise TimeoutError("retired")

    with pytest.raises(TimeoutError, match="retired"):
        runtime.run_codex_stream(a, request(), frames())
    assert runtime._codex_wire_output_kind(announcement("search")) == "tool"
    monkeypatch.setattr(events, "_enabled", lambda: False)
    runtime.run_codex_stream(a, request(), [announcement("search")])
    assert a.sent == ["read_file"]
    assert b.sent == ["search"]


def test_viewer_rebound_or_error_cannot_corrupt_stream(runtime):
    a = viewer()

    def frames():
        a.session_id = "different"
        yield announcement()
        a.session_id = "session"
        a.tool_gen_callback = lambda name: None
        yield announcement()

    assert runtime.run_codex_stream(a, request(), frames()) == ["tool", "tool"]
    assert a.sent == []
    a._fire_tool_gen_started = lambda name: 1 / 0
    assert runtime.run_codex_stream(a, request(), [announcement()]) == ["tool"]


def test_skip_unknown_runtime(monkeypatch):
    import hermes_cli.version_info
    monkeypatch.setattr(hermes_cli.version_info, "get_version_info", lambda: SimpleNamespace(base_version="new"))
    assert events.install() == "unsupported"


def test_exclusive_client_reports_network_stage_without_sending_or_logging_content(runtime, caplog):
    from agent import process_bootstrap
    import httpx
    import logging

    a = viewer()
    waits = []
    a.thinking_callback = waits.append
    base = "https://chatgpt.com/backend-api/codex"
    view = process_bootstrap._shared_transport_cls()(httpx.MockTransport(lambda _: pytest.fail("network")))
    http = httpx.Client(transport=view)

    class Client:
        base_url = base
        _client = http

        def __iter__(self):
            hooks = http.event_hooks["request"]
            assert len(hooks) == 1
            for method, url in [("GET", base + "/models"), ("POST", "https://example.org/backend-api/codex/responses")]:
                skipped = httpx.Request(method, url)
                hooks[0](skipped)
                assert not skipped.extensions
            existing = httpx.Request("POST", base + "/responses", extensions={"trace": 42})
            hooks[0](existing)
            assert existing.extensions["trace"] == 42
            for phase in ("reset", "new", "reused"):
                req = httpx.Request("POST", base + "/responses?secret=never-print")
                hooks[0](req)
                trace = req.extensions["trace"]
                if phase != "reused":
                    trace("connection.connect_tcp.started", {})
                    trace("connection.connect_tcp.complete", {})
                    trace("connection.start_tls.started", {})
                if phase == "reset":
                    exc = RuntimeError("never-print")
                    exc.__cause__ = ConnectionResetError("never-print")
                    trace("connection.start_tls.failed", {"exception": exc})
                    assert waits == ["⏳ Connecting to model…"]
                    continue
                if phase == "new":
                    trace("connection.start_tls.complete", {})
                trace("http11.send_request_headers.started", {"request": req})
            yield announcement()
            raise TimeoutError("retired")

    client = Client()
    a._request_client_cache = {"client": client, "in_use": True, "key": {}}
    with http, caplog.at_level(logging.INFO, logger=events.__name__):
        with pytest.raises(TimeoutError, match="retired"):
            runtime.run_codex_stream(a, request(), client)
        assert not http.event_hooks["request"]
    assert a.sent == ["read_file"]
    assert waits == ["⏳ Connecting to model…", "↻ Retrying…", ""]
    assert "attempt=1 failed=tls cause=reset" in caplog.text
    assert "attempt=2 route=new" in caplog.text
    assert "attempt=3 route=reused" in caplog.text
    assert "never-print" not in caplog.text and "chatgpt.com" not in caplog.text


@pytest.mark.parametrize("phase", ["pooled", "new", "retired", "broken_view"])
def test_first_socket_only_and_cleanup(phase):
    import httpx
    from agent import process_bootstrap

    agent, waits = viewer(), []
    def sink(text):
        if phase == "broken_view":
            raise RuntimeError("viewer gone")
        waits.append(text)
    agent.thinking_callback = sink
    base = "https://chatgpt.com/backend-api/codex"
    view = process_bootstrap._shared_transport_cls()(httpx.MockTransport(lambda _: pytest.fail("network")))
    with httpx.Client(transport=view) as http:
        client = SimpleNamespace(base_url=base, _client=http)
        agent._request_client_cache = {"client": client, "in_use": True, "key": {}}
        detach = events._observe_connection(agent, client)
        req = httpx.Request("POST", base + "/responses")
        http.event_hooks["request"][0](req)
        trace = req.extensions["trace"]
        if phase != "pooled":
            trace("connection.connect_tcp.started", {})
        if phase == "retired":
            agent._interrupt_requested = True
        trace("http11.send_request_headers.started", {})
        detach()
        assert not http.event_hooks["request"]
    if phase == "new":
        assert waits == ["⏳ Connecting to model…", ""]
    elif phase == "retired":
        assert waits == ["⏳ Connecting to model…"]
    else:
        assert not waits


def test_no_trace_on_shared_custom_or_aborted_client():
    a, client = viewer(), object()
    slot = a._request_client_cache = {"client": client, "in_use": True, "key": {}}
    a.client = client
    assert events._observe_connection(a, client) is None
    a.client = None
    for state in ({"key": {"http_client": object()}}, {"poisoned": True}, {"in_use": False}):
        a._request_client_cache = {**slot, **state}
        assert events._observe_connection(a, client) is None


def test_real_adapter_preserves_summary_commentary_and_call(monkeypatch):
    """Run the original Hermes consumer, replacing only network and timers."""
    from agent import relay_llm
    import hermes_cli.version_info

    monkeypatch.setattr(events, "_enabled", lambda: True)
    monkeypatch.setattr(hermes_cli.version_info, "get_version_info", lambda: SimpleNamespace(base_version="1.0.8"))
    # Restore process-level functions even when assertion fails.
    for key in ("run_codex_stream", "_codex_wire_output_kind"):
        monkeypatch.setattr(codex_runtime, key, getattr(codex_runtime, key))
    monkeypatch.setattr(codex_runtime, "_stream_drain_timeout", lambda: 0)
    a = viewer()
    summaries, commentary = [], []
    a._touch_activity = lambda _: None
    a._fire_reasoning_delta = summaries.append
    a._fire_streamed_codex_commentary = commentary.append
    a.interim_assistant_callback = commentary.append
    note = {"type": "message", "id": "progress", "phase": "commentary"}
    call = announcement()

    def stream(*args, **kwargs):
        yield {"type": "response.reasoning_summary_text.delta", "delta": "Checking"}
        yield {"type": "response.output_item.added", "item": note}
        yield {"type": "response.output_text.delta", "item_id": "progress", "delta": "Reading."}
        yield {"type": "response.output_item.done", "item": note}
        # The viewer receives real public commentary before the first tool
        # announcement, not after the caller returns its final answer.
        assert commentary == ["Reading."] and a.sent == []
        yield call
        assert a.sent == ["read_file"]
        yield {"type": "response.output_item.done", "item": call["item"]}
        yield {"type": "response.completed"}

    monkeypatch.setattr(relay_llm, "stream", stream)
    assert events.install() in {"installed", "already"}
    response = codex_runtime.run_codex_stream(a, request(), client=object())
    assert summaries == ["Checking"]
    assert commentary == ["Reading."]
    assert a.sent == ["read_file"]
    assert response.status == "completed"
    assert response.output == [note, call["item"]]
