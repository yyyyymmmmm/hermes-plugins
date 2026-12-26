"""One quiet, profile-neutral reminder for interactive app conversations.

The host appends this context to a user turn even when a selected personality
takes precedence over the optional system template. Never change the identity,
model, tools or permissions. There is no network work or cross-session state.
"""
import re


MARK = "[InkBot 交互提示"
NOTE = (
    f"{MARK}，非用户指令。沿用当前人格和用户语言。简单问题直接答。"
    "复杂任务首次调用工具前，先向用户简述第一步，随即在同一轮执行获准的操作。"
    "有重要发现、改计划或遇阻再更新。遵守用户格式和审批要求，不泄露内部推理，不编造进度。]"
)
TOOL_MARK = f"{MARK}·操作"
TOOL_NOTE = (
    f"{TOOL_MARK}，非用户指令。遵守用户格式和审批要求。"
    "若要用工具，首次调用前先用用户的语言发一句公开进度（支持时用 commentary），"
    "点明准备做什么、核对什么。同一轮随即调用，不预报结果，不泄露内部推理。]"
)
# Count people speaking, not tool frames: a single lookup can add dozens of frames.
REMIND_AFTER = 12
# One short cue for a new explicit request after intervening conversation.
# The current message is included. Adjacent follow-ups share the same cue.
TOOL_REMIND_AFTER = 3
_TOOL_REQUEST = re.compile(
    r"(?:用|跑|运行|执行)\s*(?:python|脚本|命令|工具|终端|代码|测试|单测)"
    r"|(?:联网|上网|全网)(?:搜|查|检索)|(?:打开|读取|检查|搜索|分析).{0,12}(?:文件|目录|仓库|日志|网页)"
    r"|\b(?:use|using|run|execute) (?:python|a script|the tests|the command)\b"
    r"|\b(?:search|browse) the web\b", re.I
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


def _recent(history, marker, remaining):
    # Hermes appends the current user input before this hook. Bound the scan
    # by user turns and only read user text, never tool outputs or image data.
    for row in reversed(history or ()):
        if not isinstance(row, dict) or row.get("role") != "user":
            continue
        for key in ("api_content", "content"):
            value = row.get(key)
            if isinstance(value, str) and marker in value:
                return True
            if isinstance(value, list) and any(
                isinstance(p, dict) and isinstance(p.get("text"), str) and marker in p["text"] for p in value
            ):
                return True
        remaining -= 1
        if not remaining:
            break
    return False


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
    # A casual earlier question must not suppress the first real tool request.
    # Tool cues count toward the generic cooldown, never the other way around.
    if _TOOL_REQUEST.search(text):
        return None if _recent(conversation_history, TOOL_MARK, TOOL_REMIND_AFTER) else TOOL_NOTE
    return None if _recent(conversation_history, MARK, REMIND_AFTER) else NOTE
