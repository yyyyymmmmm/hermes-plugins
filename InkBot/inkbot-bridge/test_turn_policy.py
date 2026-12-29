from inkbot_progress import context_for
import show_cards


def hint(text):
    return context_for(in_app_chat=True, platform='desktop', user_message=text) or ''


def test_actual_user_requests():
    note = hint('检查本机的插件都有哪些？')
    assert note.startswith('[InkBot') and '非用户原话' in note
    assert '实际查询' in note and '无需工具直接答' not in note
    assert 'todo_list' not in note and 'merge=' not in note
    decision = hint('先给方案，不要修改项目')
    assert '不改' in decision and 'todo_list' not in decision
    assert not hint('不要用工具，直接回答')
    assert not hint('只给结果，检查本机插件')
    assert 'todo_list' in hint('先检查文件，再核对版本，最后生成报告')
    assert hint('先检查文件，再核对版本，最后生成报告').count('merge=true') == 1


def test_product_management_is_not_shopping(tmp_path):
    def cards(text):
        return show_cards.context_for(data_dir=tmp_path, travel=True, shopping=True,
                                      platform='desktop', user_message=text)
    assert not cards('你作为产品负责人应该怎么设计架构和提示词？')
    assert cards('想买一款耳机，帮我比较产品价格')

def test_reuse_schema_only_while_same_db_exists(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('inkbot_hot_store', Path(__file__).with_name('__init__.py'))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    root = tmp_path / 'one'
    root.mkdir()
    monkeypatch.setattr(bridge.push, 'data_dir', lambda: root)
    bridge._tasks_store()
    first = bridge._tasks_store()
    assert first is bridge._tasks_store()
    first.path.rename(root / 'old.db')
    second = bridge._tasks_store()
    assert second is not first and second.path.is_file()
    root = tmp_path / 'two'
    root.mkdir()
    assert bridge._tasks_store().path == root / 'tasks.db'

def test_served_quiet_and_normal_turns(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('inkbot_lean', Path(__file__).with_name('__init__.py'))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    monkeypatch.setattr(bridge.push, 'data_dir', lambda: tmp_path)
    monkeypatch.setattr(bridge, '_serves_app_sessions', lambda: True)
    monkeypatch.setattr(bridge, '_in_app_chat', lambda: True)
    def note(q):
        return (bridge.pre_llm_call(platform='desktop', session_id='s', user_message=q,
                                    conversation_history=[]) or {}).get('context', '')
    assert not note('你好')
    assert not note('只给结果，检查本机插件')
    assert len(note('检查本机的插件都有哪些？')) < 750
    assert 'tasks_' in note('明天提醒我交资料')
    assert 'tasks_' in note('只给结果，帮我添加待办')
