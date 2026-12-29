from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import pytest
import effort_policy as p


def test_native_pipeline(tmp_path):
    from hermes_cli import plugins
    from hermes_cli.middleware import apply_llm_request_middleware
    mgr = plugins.PluginManager(owner_home=tmp_path)
    ctx = plugins.PluginContext(plugins.PluginManifest(name='inkbot-bridge'), mgr)
    p.register(ctx)
    req = dict(model='gpt-6.3-astra', reasoning={'effort':'medium','summary':'auto'},
               input=[{'role':'user','content':'你好'}], tools=[{'type':'function'}])
    with patch.object(plugins, '_delivery_manager', return_value=mgr):
        def send(i):
            text = '你好' if i%2 else '分析支付系统的设计'
            sid = str(i)
            p.note(sid, 'turn', text, True)
            return apply_llm_request_middleware(dict(req,input=[{'role':'user','content':text}]),
                session_id=sid, turn_id='turn', provider='openai-codex', model=req['model'],
                platform='desktop', api_mode='codex_responses', api_call_count=1)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(send, range(32)))
        for i, result in enumerate(results):
            assert result.payload['reasoning'] == dict(effort='low' if i%2 else 'medium', summary='auto')
            assert result.payload['tools'] == req['tools']
            assert result.changed == bool(i%2)
    assert req['reasoning']['effort'] == 'medium'


@pytest.mark.parametrize('q', ['你好！','hello','12+37等于多少？','2 + 8','翻译成英文：我到了','晚安'])
def test_quick(q):
    assert p.quick(q)


@pytest.mark.parametrize('q', ['继续','帮我下单','你好，看看代码','翻译并分析合同','设计架构','1000000*899','算一下利息','请帮我发邮件','1/3','取消','帮我查插件',None,[]])
def test_keep(q):
    assert not p.quick(q)


def test_boundaries():
    p.note('s','t','你好',True)
    data = dict(session_id='s',turn_id='t',platform='desktop',provider='openai-codex',model='gpt-6.3-astra',api_mode='codex_responses')
    req = dict(reasoning={'effort':'medium'},input=[{'role':'user','content':[{'type':'input_text','text':'你好'}]}])
    for changes in [dict(provider='custom'),dict(session_id='x'),dict(turn_id='x'),dict(platform='cron'),dict(model='other')]:
        assert not p.rewrite(request=req,**{**data,**changes})
    for changes in [dict(reasoning={'effort':'high'}), dict(reasoning={'effort':'none'}),dict(input=[]),dict(input=req['input']+[{'role':'assistant'}])]:
        assert not p.rewrite(request={**req,**changes},**data)
    from agent.turn_context import compose_user_api_content
    with_note = compose_user_api_content('你好', '', '[InkBot note]')
    assert p.rewrite(request={**req, 'input':[dict(role='user',content=with_note)]}, **data)['request']['reasoning']['effort']=='low'
    assert not p.rewrite(request=req,**data)
    p.note('s','t','你好',False)
    assert not p.rewrite(request=req,**data)
