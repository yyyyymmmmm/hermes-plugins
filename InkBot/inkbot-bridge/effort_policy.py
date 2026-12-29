"""Bounded request-only routing via Hermes middleware. Never touch model selection or stored effort."""
from collections import OrderedDict
import re
from threading import Lock
from time import monotonic

_SIMPLE = re.compile(
    r"(?:你好呀?|您好|早上好|晚安|谢谢你?|hi|hello|thanks?|good morning)"
    r"|[0-9]{1,3} *[+＋×*-] *[0-9]{1,3}(?:等于多少|=)?"
    r"|(?:请)?翻译成(?:中|英)文[：:] *[a-zA-Z一-龥 ，,。'’]{1,40}", re.I)
_pending = OrderedDict()
_lock = Lock()


def quick(text):
    return isinstance(text, str) and 0 < len(text) <= 64 and bool(
        _SIMPLE.fullmatch(text.strip().rstrip('！!。.?？')))


def enabled():
    from hermes_constants import get_hermes_home
    home = get_hermes_home()
    soul = home / 'SOUL.md'
    if (home / 'inkbot-auto-effort.off').exists() or soul.is_symlink() or not soul.is_file():
        return False
    with soul.open('rb') as f:
        return b'<!-- InkBot managed SOUL.md -->' in f.read(65536)


def note(session, turn, text, eligible):
    if not session or not turn:
        return
    with _lock:
        _pending.pop((session, turn), None)
        if eligible and quick(text):
            _pending[session, turn] = monotonic(), hash(text)
            if len(_pending) > 256:
                _pending.popitem(last=False)


def rewrite(*, request, turn_id='', session_id='', platform='', provider='', model='', api_mode='', **kwargs):
    if platform not in ('desktop', 'tui') or provider != 'openai-codex' or api_mode != 'codex_responses':
        return None
    if model not in ('gpt-6.3-astra', 'openai-codex/gpt-6.3-astra') or request.get('model', model) != model:
        return None
    reasoning = request.get('reasoning')
    if not isinstance(reasoning, dict) or reasoning.get('effort') != 'medium':
        return None
    items = request.get('input')
    if not isinstance(items, list) or not items or not isinstance(items[-1], dict) or items[-1].get('role') != 'user':
        return None
    content = items[-1].get('content')
    if isinstance(content, list):
        if len(content) != 1 or not isinstance(content[0], dict) or content[0].get('type') != 'input_text':
            return None
        content = content[0].get('text')
    if not isinstance(content, str):
        return None
    with _lock:
        pending = _pending.pop((session_id, turn_id), None)
    if pending is None or monotonic() - pending[0] > 120 or hash(content.partition('\n\n')[0]) != pending[1]:
        return None
    return {'request': {**request, 'reasoning': {**reasoning, 'effort': 'low'}},
            'source': 'inkbot-bridge', 'reason': 'simple-first-turn'}


def register(ctx):
    add = getattr(ctx, 'register_middleware', None)
    if callable(add):
        add('llm_request', rewrite)
