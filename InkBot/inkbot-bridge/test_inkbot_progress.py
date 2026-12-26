"""Local-only prompt routing, including cases with a selected personality."""
import inkbot_progress as progress


def hint(message="查查最近更新了哪些文件", **kw):
    args = dict(in_app_chat=True, platform="desktop", user_message=message, conversation_history=[])
    args.update(kw)
    return progress.context_for(**args)


def test_interactive_only():
    for platform in ("desktop", "tui", "cli"):
        assert hint(platform=platform) == progress.NOTE
    for platform in ("", "cron", "telegram", "subagent"):
        assert hint(platform=platform) is None
    assert hint(in_app_chat=False) is None
    assert hint(parent_session_id="test-parent") is None
    for message in ("", None, [], "  [Cronjob test]", "[System: resumed]", "Message from assistant",
                    "[InkBot draft: send]", "/help", "你好！", "thanks!", "hello", "不要汇报进度",
                    "只给我最终结果", "仅回答算式结果", "请原样回复白云", "不调用工具。", "只返回引号内的文字", "JSON only", "No preamble, please"):
        assert hint(message) is None


def test_no_extra_round_or_hidden_reasoning():
    note = progress.NOTE
    for phrase in ("无需工具直接答", "首次调用前", "用户可见", "commentary", "同一轮", "不泄露内部推理", "审批"):
        assert phrase in note
    assert len(note) <= 130


def test_followups_always_cover_the_first_tool_even_after_other_user_turns():
    history = []
    for message in ("你能做什么", "查一下今天的天气", "明天呢", "再看看", "继续", "用 Python 复核", "再算一次"):
        row = {"role": "user", "content": message}
        history.append(row)
        assert hint(message, conversation_history=history) == progress.NOTE
        row["api_content"] = [{"type": "text", "text": progress.NOTE}]
        history += [{"role": "assistant", "tool_calls": [{"id": "t"}]},
                    {"role": "tool", "content": "ignored"}]


def test_explicit_tool_requests_respect_silence_and_scope():
    for message in ("请用 Python 计算，只返回结果", "请用 Python 计算，不要显示进度",
                    "用 Python 核算，仅用一句话回答", "不调用工具", "Run Python. Only return JSON.",
                    "Search the web, no commentary", "Don't use tools to run Python"):
        assert hint(message) is None
    for message in ("请检查最近的日志", "运行测试", "联网搜索最新文档", "Use Python to verify"):
        assert hint(message) == progress.NOTE
        assert hint(message, platform="cron") is None
        assert hint(message, parent_session_id="delegate") is None
        assert hint(message, in_app_chat=False) is None


def test_progress_reaches_the_real_plugin_hook_only_on_app_turns(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    monkeypatch.setenv("INKBOT_PUSH_DATA_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("inkbot_test_progress_bridge", Path(__file__).with_name("__init__.py"))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    monkeypatch.setattr(bridge, "_serves_app_sessions", lambda: False)
    monkeypatch.setattr(bridge, "_in_app_chat", lambda: True)
    event = dict(platform="desktop", user_message="检查项目并修复布局问题", conversation_history=[])
    reply = bridge.pre_llm_call(**event)
    assert reply and reply["context"].count(progress.NOTE) == 1
    event.update(user_message="用 Python 计算并核对题目中的总和",
                 conversation_history=[{"role": "user", "api_content": progress.NOTE}])
    reply = bridge.pre_llm_call(**event)
    assert reply and reply["context"].count(progress.NOTE) == 1
    assert not (bridge.pre_llm_call(**dict(event, user_message="只返回结果")) or {}).get("context")
    assert bridge.pre_llm_call(parent_session_id="other", **event) is None
    monkeypatch.setattr(bridge, "_in_app_chat", lambda: False)
    assert bridge.pre_llm_call(**event) is None
