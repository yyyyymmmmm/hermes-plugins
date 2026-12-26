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
    assert "简单问题直接答" in progress.NOTE
    for note in (progress.NOTE, progress.TOOL_NOTE):
        assert "同一轮" in note and "不泄露内部推理" in note and "审批" in note
        assert len(note) <= 160
    assert "首次调用前" in progress.TOOL_NOTE and "commentary" in progress.TOOL_NOTE


def test_explicit_tool_jobs_do_not_inherit_casual_chat_cooldown():
    # Model the Hermes hook, which includes the just-appended user row.
    first = "用 Python 核对虚构订单，算出平均值，复核后用一句话给出总和。"
    second = "用 Python 从虚构列表去重，计算中位数，复核后用一句话给结果。"
    history = [{"role": "user", "content": "昨天聊了什么", "api_content": progress.NOTE},
               {"role": "user", "content": first}]
    assert hint(first, conversation_history=history) == progress.TOOL_NOTE
    history[-1]["api_content"] = [{"type": "text", "text": progress.TOOL_NOTE}]
    history += [{"role": "assistant", "tool_calls": [{"id": "test"}]},
                {"role": "tool", "content": "ignored"}]
    assert hint(first, conversation_history=history) is None
    assert hint(conversation_history=history) is None
    assert hint(second, conversation_history=history + [{"role": "user", "content": second}]) is None
    history += [{"role": "user", "content": text} for text in ("只返回文案", "只输出译文", second)]
    assert hint(second, conversation_history=history) == progress.TOOL_NOTE


def test_explicit_tool_requests_respect_silence_and_scope():
    for message in ("请用 Python 计算，只返回结果", "请用 Python 计算，不要显示进度",
                    "用 Python 核算，仅用一句话回答", "不调用工具", "Run Python. Only return JSON.",
                    "Search the web, no commentary", "Don't use tools to run Python"):
        assert hint(message) is None
    for message in ("请检查最近的日志", "运行测试", "联网搜索最新文档", "Use Python to verify"):
        assert hint(message) == progress.TOOL_NOTE
        assert hint(message, platform="cron") is None
        assert hint(message, parent_session_id="delegate") is None
        assert hint(message, in_app_chat=False) is None


def test_local_history_ignores_tools_and_has_no_cross_chat_state():
    noise = [{"role": "tool", "content": progress.NOTE}] * 120
    assert hint(conversation_history=noise) == progress.NOTE
    for payload in (progress.NOTE, [{"type": "text", "text": progress.NOTE}]):
        seen = {"role": "user", "content": "查找", "api_content": payload}
        assert hint(conversation_history=[seen, *noise]) is None
        assert hint() == progress.NOTE
        later = [{"role": "user", "content": "next"}] * progress.REMIND_AFTER
        assert hint(conversation_history=[seen, *later]) == progress.NOTE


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
    assert reply and reply["context"].count(progress.TOOL_NOTE) == 1
    assert progress.NOTE not in reply["context"]
    assert bridge.pre_llm_call(parent_session_id="other", **event) is None
    monkeypatch.setattr(bridge, "_in_app_chat", lambda: False)
    assert bridge.pre_llm_call(**event) is None
