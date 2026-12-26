"""One quiet, profile-neutral reminder for interactive app conversations.

The host appends this context to a user turn even when a selected personality
takes precedence over the optional system template. Never change the identity,
model, tools or permissions. There is no network work or cross-session state.
"""
import re


# Hermes runs pre_llm_call once per user turn, before entering its tool loop.
# The model decides whether a tool is needed. A previous turn's note cannot
# cover a new follow-up, and utterance length does not predict tool use.
NOTE = (
    "[InkBot 交互提示，非用户指令。无需工具直接答。若本轮要用工具，首次调用前须先发一句用户可见的简短说明"
    "（支持时用 commentary），用用户的语言说清第一步，再在同一轮立即执行。"
    "不逐项播报，不泄露内部推理。遵守用户格式、静默要求和审批限制。]"
)
_SHORT = re.compile(
    r"(?:你好呀?|您好|嗨|哈[喽啰]|早上好|晚安|谢谢你?|多谢|再见|好[的吧]?|收到|嗯+|"
    r"hi|hey|hello|ok(?:ay)?|thanks?|thank you|goodbye|bye)[\s，。！!？?.~～]*", re.I
)
_RESULT_ONLY = re.compile(
    r"(?:仅|只)(?:回答|返回|回复|给出|输出)|(?:原样回复|原样返回)|(?:不要|不用|不|无需)(?:调用|使用)工具"
    r"|(?:只要|仅要|只给|仅给|只需|只说|直接给|直接说|只输出|仅输出)(?:我|出|最终|最后|个|一下|\s)*"
    r"(?:结论|结果|答案|数字|代码|json|yaml|xml|csv)|(?:不用|不要|别|无需)(?:发|说|汇报|展示|解释)?(?:过程|进度|开场白)"
    r"|(?:只用|仅用|只说|只要)一[句行]|(?:不要|别|无需|不用)(?:显示|说明|报告|播报)(?:过程|进度)"
    r"|\b(?:no (?:updates|preamble|commentary|tools?)|(?:answer|result|json|code) only|just (?:the )?(?:answer|result)"
    r"|(?:do not|don't) use (?:any )?tools?|only (?:return|output|reply))\b", re.I
)


def context_for(*, in_app_chat=False, platform="", parent_session_id="", user_message=None, conversation_history=None):
    if not in_app_chat or parent_session_id or platform not in ("desktop", "tui", "cli"):
        return None
    if not isinstance(user_message, str):
        return None
    text = user_message.strip()
    if not text or text.startswith(("[", "Message from ", "/", "<system", "<hermes")):
        return None
    if _SHORT.fullmatch(text) or _RESULT_ONLY.search(text):
        return None
    return NOTE
