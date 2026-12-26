"""Host-native cache normalization with synthetic payloads only."""
import copy
import logging
from types import SimpleNamespace

import pytest

import inkbot_prefix as audit


def request():
    return {"model": "private-model", "prompt_cache_key": "private-route",
            "tools": [{"type": "function", "name": "private-action"}, {"type": "function", "name": "private-other"}],
            "input": [{"role": "developer", "content": "private-persona"},
                      {"role": "user", "content": "private-user"},
                      {"type": "function_call_output", "output": "private-output"}],
            "extra_headers": {"Authorization": "private-auth"}}


def invoke(a, req, session="private-session", platform="desktop"):
    response = SimpleNamespace(usage={"input_tokens": 100100, "input_tokens_details": {"cached_tokens": 13568}})
    calls = []

    def downstream():
        calls.append(True)
        return response

    result = a.observe(req, downstream, session_id=session, platform=platform,
                       provider="openai-codex", api_mode="codex_responses")
    assert calls == [True] and result is response


def test_content_free_comparison_and_order(caplog):
    caplog.set_level(logging.INFO, logger="inkbot.prefix")
    a = audit._Audit()
    req = request()
    original = copy.deepcopy(req)
    invoke(a, req)
    assert req == original
    assert "change=baseline" in caplog.text and "prompt=100100 read=13568" in caplog.text
    req["input"].append({"role": "assistant", "content": "private-result"})
    invoke(a, req)
    assert "change=extended" in caplog.text
    req["tools"].reverse()
    invoke(a, req)
    assert "change=tool_order index=0" in caplog.text
    req["tools"][1]["description"] = "private-changed"
    invoke(a, req)
    assert "change=tool_schema index=1" in caplog.text
    req["input"][0]["content"] += "!"
    req["prompt_cache_key"] += "!"
    invoke(a, req)
    assert "change=system index=0 cache_key=changed" in caplog.text
    req["input"][2]["output"] += "!"
    invoke(a, req)
    assert "change=tool index=2" in caplog.text
    req["input"].pop()
    invoke(a, req)
    assert "change=shorter index=3" in caplog.text
    assert "private-" not in caplog.text + repr(a.history)


def test_long_message_after_hook_truncation_and_json_key_order():
    req = request()
    req["input"][1]["content"] = "a" * 65000 + "b"
    first = audit._snapshot(req, 1)
    req["input"][1] = dict(reversed(list(req["input"][1].items())))
    assert audit._difference(first, audit._snapshot(req, 2)) == ("identical", -1)
    req["input"][1]["content"] = "a" * 65000 + "c"
    assert audit._difference(first, audit._snapshot(req, 3)) == ("user", 1)


def test_checkpoint_is_not_misattributed_to_system_prompt():
    req = request()
    req["context_management"] = [{"type": "compaction", "compact_threshold": 71808}]
    first = audit._snapshot(req, 1)
    req["input"].insert(0, {"type": "compaction", "encrypted_content": "private-one"})
    second = audit._snapshot(req, 2)
    assert second.threshold == 71808
    assert audit._difference(first, second) == ("checkpoint", 0)
    req["input"][0]["encrypted_content"] = "private-two"
    third = audit._snapshot(req, 3)
    assert audit._difference(second, third) == ("checkpoint", 0)
    assert "private-" not in repr(third)


def test_background_draft_cannot_replace_foreground_baseline():
    a = audit._Audit()
    invoke(a, request())
    previous = tuple(a.history.values())
    assert previous
    calls = []
    def draft():
        calls.append(True)
        return SimpleNamespace(usage={"input_tokens": 100})
    a.observe(request(), draft, session_id="private-session", provider="openai-codex",
              platform="desktop", api_mode="codex_responses", turn_id="demo:side_question")
    assert calls == [True] and tuple(a.history.values()) == previous


def test_registration_isolation_limits_and_unload(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="inkbot.prefix")
    hooks, unload = {}, []
    ctx = SimpleNamespace(on_unload=unload.append, register_middleware=lambda k, fn: hooks.update({k: fn}))
    assert audit.install(ctx) == "installed"
    a = hooks["llm_execution"].__self__
    monkeypatch.setattr(audit, "_MAX_SESSIONS", 2)
    invoke(a, request(), platform="cron")
    assert not a.history
    for session in ("one", "two", "three", "one"):
        invoke(a, request(), session)
    assert len(a.history) == 2 and caplog.text.count("change=baseline") == 4
    unload[0]()
    invoke(a, request())
    assert not a.history


def test_failed_calls_and_bad_observations_do_not_retry_or_leak(monkeypatch, caplog):
    a = audit._Audit()
    calls = []

    def fail(*args):
        calls.append(True)
        raise RuntimeError("private-content")

    with pytest.raises(RuntimeError):
        a.observe(request(), fail, session_id="session", provider="openai-codex", platform="tui",
                  api_mode="codex_responses")
    assert calls == [True] and not a.history
    monkeypatch.setattr(audit, "_snapshot", fail)
    invoke(a, request())
    assert calls == [True, True] and not a.history and "private-" not in caplog.text
