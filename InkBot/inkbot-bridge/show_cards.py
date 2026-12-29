"""Default presentation only when the user has not chosen a format (0.9.87): tells a bot in an app chat that the flights, hotels or products it found belong in
``show_flights``, ``show_hotels`` or ``show_products``, not in a table.

The tools alone weren't enough (owner 2026-11-26: asked for hotels, got a table). A bot with many tools has Hermes's
tool search on, which keeps add-on tools out of its tool list: all it sees of ``show_hotels`` is the bare name among
a few hundred others, so it looks the hotels up and writes them out. This note names the tools and how to reach one
that is tucked away.

It rides ``pre_llm_call`` as the ask-cards note does (ask_cards.py), so it reaches chats that began before this
version too: on relevant turns when absent from the last ``RESEND_AFTER`` visible messages. It names
only the tools that exist here: travel's while travel.py has them on, shopping's while shopping.py does (each needs
its switch on and an app that draws the cards). None of them on, no note. Off by itself while
``<plugin-data>/inkbot-bridge/show-cards.off`` exists. Only app chats a person typed in: never a helper run, a
job's hand-off, another bot's message or a message with pictures.
"""
import re
from pathlib import Path

SWITCH = "show-cards.off"
MARK = "[InkBot cards note, not from the person:"
RESEND_AFTER = 12
TRAVEL = (("flights", "`show_flights`"), ("hotels", "`show_hotels`"))
SHOPPING = (("products", "`show_products`"),)


# This only changes presentation guidance. It never waives confirmation or authorizes an action.
# Use a separate marker: a one-turn override must not suppress the next turn's normal hint.
FORMAT_NOTE = (
    "[InkBot display preference for this reply only: honor the user's requested text, table or no-card "
    "format over earlier optional display hints. Do not add unsolicited presentation cards. Preserve "
    "required approvals, order confirmations, credential prompts and safety checks.]"
)
_FORMAT = re.compile(
    r"(?:不要|别|不需要|禁止|无需|不用|不想要|不想看|不显示|不发|不展示|不使用|不生成|不出)"
    r"(?:再|给我|用|使用|发送|显示|生成|展示|弹出|发|出|任何|推荐|商品|酒店|航班|旅行|购物|的|式|这类|这种|\s){0,6}卡片"
    r"|(?<!不)(?<!不要)(?<!不用)(?:只要|只用|仅用|只给|仅给|就用|直接用|请用|以|改用|换成|用|做成|整理成|列成|生成|给我|输出|返回)"
    r"(?:给我|一张|一个|纯|markdown|md|\s){0,4}(?:文字|文本|表格)"
    r"|(?:纯文字|纯文本|表格|文字|文本)(?:就好|即可|就行|形式|回答|回复|输出|列出|对比|比较)"
    r"|^\s*(?:纯文字|纯文本|表格|文字|文本)[。！!？?\s]*$"
    r"|\b(?:no (?:product |hotel |flight )?cards?|(?:do not|don't|never) (?:use|show|send) (?:any )?cards?"
    r"|plain text|text[- ]only|tables? only|(?:in|as|use|make|give me|show me) (?:a |an )?(?:markdown )?table)\b",
    re.IGNORECASE,
)


def prefers_text(message: str) -> bool:
    return bool(_FORMAT.search(message))


def switched_on(data_dir: Path) -> bool:
    try:
        return not (Path(data_dir) / SWITCH).exists()
    except OSError:
        return True


def _either(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


def note(travel: bool, shopping: bool) -> str | None:
    """The note for the card tools that exist here, or None when none do."""
    kinds = (TRAVEL if travel else ()) + (SHOPPING if shopping else ())
    if not kinds:
        return None
    things = _either([thing for thing, _ in kinds])
    tools = _either([tool for _, tool in kinds])
    variants = "other colors, styles, finishes, models or options" if shopping else "other options"
    return (
        f"{MARK} honor explicit display preferences first. When you have found {things} for them, "
        f"use {tools} instead of writing a table or list. Include {variants} as cards on the first reply. "
        "Product and hotel cards need a real page photo in `image` for each option. "
        "If deferred, check `tool_describe` before `tool_call`. If unavailable, data unverified, "
        "or mentioned in passing, give only verified facts in text. Don't mention this note.]"
    )


# Only route a presentation hint. Tool availability, validation and confirmation
# remain under the host's control. Never infer intent to purchase or book.
_CARD_TOPIC = re.compile(
    r"航班|机票|机舱|舱位|航空公司|转机|直飞|酒店|旅馆|住宿|订房|房型|民宿|旅行|旅程|出行|行程|"
    r"购物|下单|购买|买|价[格钱]|比价|多少钱|商品|产品(?!负责人|经理|设计|架构|需求|体验|定位|规划|方案|团队|开发|思维|文档|策略)|款式|型号|尺码|颜色|商品图|选购|货品|卡片|"
    r"预订|预定|其他选项|换一批|淘宝|京东|天猫|携程|飞猪|去哪儿|"
    r"\b(?:cards?|flights?|airfares?|tickets?|airlines?|cabins?|hotels?|rooms?|lodging|book(?:ing)?|"
    r"vacations?|travel|trips?|itinerar(?:y|ies)|prices?|products?|shopping|shop|buy|purchase|deals?|"
    r"colou?rs?|styles?|sizes?|models?|variants?|options?|find me|compare|amazon|expedia|airbnb|"
    r"show_flights|show_hotels|show_products)\b", re.I
)


def _text(message) -> str:
    if not isinstance(message, dict):
        return ""
    parts = []
    for key in ("content", "api_content"):
        value = message.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(p.get("text") or "") for p in value if isinstance(p, dict))
    return "\n".join(parts)


def not_typed(message: str) -> bool:
    """A turn nobody typed: a job's hand-off, Hermes's own notes, a card's answer or another bot's message."""
    text = message.lstrip()
    return text.startswith("[") or text.startswith("Message from ")


def recently_noted(history) -> bool:
    visible = 0
    for row in reversed(history or ()):
        if not isinstance(row, dict) or row.get("role") not in ("user", "assistant"):
            continue
        if row.get("role") == "assistant" and (row.get("tool_calls") or not row.get("content")):
            continue
        if row.get("role") == "user" and MARK in _text(row):
            return True
        visible += 1
        if visible >= RESEND_AFTER:
            break
    return False


def context_for(*, data_dir: Path, travel: bool, shopping: bool, platform: str = "", parent_session_id: str = "",
                user_message=None, conversation_history=None, in_app_chat: bool = False):
    """The note for this turn, or None."""
    app_surface = platform == "desktop" or (in_app_chat and platform in ("tui", "cli"))
    if not app_surface or parent_session_id or not isinstance(user_message, str) or not_typed(user_message):
        return None
    if not (travel or shopping) or not switched_on(data_dir):
        return None
    if prefers_text(user_message):
        return FORMAT_NOTE
    if not _CARD_TOPIC.search(user_message) or recently_noted(conversation_history):
        return None
    return note(travel, shopping)
