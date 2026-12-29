"""Local-only prompt routing, including cases with a selected personality."""
import inkbot_progress as progress


def hint(message="查查最近更新了哪些文件", **kw):
    args = dict(in_app_chat=True, platform="desktop", user_message=message, conversation_history=[])
    args.update(kw)
    return progress.context_for(**args)


def test_opening_precedes_plan_and_new_work_resets_finished_plan():
    note = hint('分步骤排查，修改，测试')
    assert note.index('用户可见') < note.index('todo_list')
    assert '先直接调用' not in note and '说明后' in note
    assert '旧计划全完' in note and 'merge=false' in note
    assert '未完' in note and 'merge=true' in note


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


def test_plan_and_delivery_use_host_todos_without_making_personal_tasks():
    note = hint("让多个智能体分工检查、修复、导出并核实报告")
    assert note.count(progress.NOTE) == 1
    assert "todo_list" in note and "三项以上独立工作" in note
    assert "同一目标更新原项，细节不追加" in note and "核实即勾选推进" in note
    assert "失败不勾" in note and "不转个人待办" in note
    assert "主助手统一核实" in note and "附件可用性" in note and "未验证" in note
    assert "chart " not in note and "mermaid" not in note
    assert hint("静默执行并导出报告") is None


def test_choose_only_relevant_visual_syntax_and_respect_user_format():
    for question in ("梳理系统的分支和调用顺序", "Describe the deployment workflow"):
        note = hint(question)
        assert all(name in note for name in ("mindmap", "flowchart TD", "sequenceDiagram", "gantt"))
        assert "type: bar" not in note
    for question in ("对比网关速度和耗时", "分析一周的占比和趋势", "Compare revenue", "用图展示三批产品的数量对比", "比较门店件数"):
        note = hint(question)
        assert all(name in note for name in ("type: line", "type: bar", "CSV", "mermaid pie"))
        assert "不支持时" in note and "不编造数据" in note
        assert "flowchart" not in note
    for question in ("梳理架构，纯文字就好", "用表格比较收入趋势", "用表格展示数量对比", "不要画图，梳理步骤",
                     "Plain text, explain the workflow", "Compare revenue, no charts"):
        assert hint(question) == progress.NOTE
    assert hint("只返回 JSON，包含收入同比趋势") is None
    assert hint("梳理层级，并比较收入趋势").count(progress.NOTE) == 1


def test_vision_turn_uses_only_explicit_text_in_order():
    media = {"type": "image_url", "text": "只回答一个数字", "image_url": {"url": "ignored"}}
    assert hint([media, {"type": "tool_result", "text": "流程图"}]) is None
    assert hint([{"type": "text", "text": "@image:example.png"}, media]) is None
    assert hint([{"type": "text", "text": "你好\n@image:example.png"}, media]) is None
    assert hint([media, {"type": "text", "text": "查询原始数据\n@image:flowchart.png"}]) == progress.NOTE
    assert hint([media, {"type": "text", "text": "查趋势"}, {"type": "input_text", "text": "只要结果"}]) is None
    assert "mindmap" in hint([{"type": "text", "text": "梳理层级"}, media])
    assert hint([{"type": "text", "text": "[Cronjob test]"}, media]) is None


def test_bound_desktop_session_key_is_not_a_messaging_route(tmp_path, monkeypatch):
    import importlib.util
    import sys
    import types
    from pathlib import Path

    monkeypatch.setenv("INKBOT_PUSH_DATA_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("inkbot_test_bound_ui", Path(__file__).with_name("__init__.py"))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    monkeypatch.setattr(bridge, "_serves_app_sessions", lambda: False)
    # Same bindings as tui_gateway.server._set_session_context. Matching the
    # active source alone cannot opt a messaging or cron session into the note.
    env = {"HERMES_SESSION_SOURCE": "desktop", "HERMES_UI_SESSION_ID": "demo-ui"}
    key = "20260101_000000_abcdef"
    session = types.ModuleType("gateway.session_context")
    session.bound_session_key = lambda: key
    session.get_session_env = lambda name, default="": env.get(name, default)
    monkeypatch.setitem(sys.modules, "gateway", types.ModuleType("gateway"))
    monkeypatch.setitem(sys.modules, "gateway.session_context", session)

    def call(platform="desktop", parent=""):
        return bridge.pre_llm_call(
            platform=platform, parent_session_id=parent, conversation_history=[],
            user_message=[{"type": "text", "text": "检查一处问题"}, {"type": "image_url"}])

    assert not bridge._in_app_chat()  # Native progress does not enable unrelated cards or tools.
    assert call() == {"context": progress.NOTE}
    assert call(parent="helper") is None
    assert call("tui") is None
    for surface in ("tui", "gui"):
        env["HERMES_SESSION_SOURCE"] = surface
        assert call(surface) == {"context": progress.NOTE}
    env["HERMES_SESSION_SOURCE"] = "desktop"
    env["HERMES_SESSION_PLATFORM"] = "telegram"
    assert call() is None
    env["HERMES_SESSION_PLATFORM"] = ""
    env["HERMES_CRON_SESSION"] = "1"
    assert call() is None
    env["HERMES_CRON_SESSION"] = ""
    key = "agent:demo:telegram:dm:example"
    assert call() is None
    key = "20260101_000000_abcdef"
    env["HERMES_UI_SESSION_ID"] = ""
    assert call() is None


def test_skip_plan_is_scoped_to_one_turn():
    for text in ("查一下资料，但不要列任务计划", "不用展示清单", "这次只给方案", "Skip the checklist"):
        note = hint(text)
        assert "首次调用前" in note and "todo_list" not in note
    assert hint("继续检查并验证", conversation_history=[{"role": "user", "content": "不要列计划"}]) == progress.NOTE


def test_real_hermes_todo_snapshots_advance_one_step_at_a_time(monkeypatch):
    """Exercise Hermes's actual store and gateway callback without any model, session DB or transport."""
    import pytest
    todo = pytest.importorskip("tools.todo_tool")
    gateway = pytest.importorskip("tui_gateway.tool_progress")
    assert todo.TODO_SCHEMA["name"] == "todo_list"
    store = todo.TodoStore()
    events = []
    session = {}
    monkeypatch.setattr(gateway, "_sessions", {"demo": session}, raising=False)
    monkeypatch.setattr(gateway, "_emit", lambda kind, sid, payload: events.append((kind, payload)), raising=False)
    monkeypatch.setattr(gateway, "_publish_session_control_snapshot", lambda *a, **k: None, raising=False)
    for callback in ("_session_verbose", "_tool_progress_enabled", "_tool_lifecycle_required_for_ui"):
        monkeypatch.setattr(gateway, callback, lambda *_: False, raising=False)

    def row(number, status):
        return {"id": str(number), "content": f"Step {number}", "status": status}

    def update(rows, *, merge=True):
        args = {"todos": rows, "merge": merge}
        result = todo.todo_tool(store=store, **args)
        session["tool_result_metadata"] = {"write": {}}
        events.clear()
        gateway._on_tool_complete("demo", "write", "todo_list", args, result)

    update([row(1, "in_progress"), row(2, "pending"), row(3, "pending")], merge=False)
    for done in range(4):
        if done:
            rows = [row(done, "completed")]
            if done < 3:
                rows.append(row(done + 1, "in_progress"))
            update(rows)
        assert [kind for kind, _ in events] == ["tool.complete", "todo.updated"]
        complete, snapshot = [payload for _, payload in events]
        assert complete["revision"] == snapshot["revision"] == done + 1
        assert complete["todos"] == snapshot["todos"] == session["todo_state"]["todos"]
        assert [item["status"] for item in snapshot["todos"]] == (
            ["completed"] * done + (["in_progress"] + ["pending"] * (2 - done) if done < 3 else []))
    # Even with a proposed completion in the arguments a rejected write cannot
    # produce another todo.updated or advance the gateway's cached revision.
    update([{"id": "4", "content": "", "status": "completed"}])
    assert [kind for kind, _ in events] == ["tool.complete"]
    assert "todos" not in events[0][1]
    assert session["todo_state"]["revision"] == 4

def test_execution_plan_transitions_and_prompt_isolation():
    note = hint("先检查文件，再验证配置，最后生成报告")
    assert all(x in note for x in ("in_progress", "pending", "merge=true", "每次只勾一项"))
    assert "merge=true" not in hint("全面排查但不要列计划")
    assert "merge=true" not in hint("有什么新变化")
    assert "mermaid" not in hint("不用画甘特图，整理排期")
    assert "mermaid" in hint("画一个调用顺序图")
    assert "mermaid" not in hint("请只用文字说明调用顺序")
    history = [{"role": "tool", "tool_name": "todo_list", "content": "PRIVATE"}]
    for msg in ("继续", "好", "追加一项", "ok"):
        resumed = hint(msg, conversation_history=history)
        assert "merge=true" in resumed and "PRIVATE" not in resumed
    assert "merge=true" not in hint("继续", conversation_history=history + [{"role": "user"}])
    assert "merge=true" in hint("继续", conversation_history=[{"role": "tool"}]*3)
    assert hint("谢谢", conversation_history=history) is None
    assert hint("继续，静默执行", conversation_history=history) is None
    assert "todo_list" not in hint("继续，不要列计划", conversation_history=history)
