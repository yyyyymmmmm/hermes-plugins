"""One quiet, profile-neutral reminder for interactive app conversations.

The host appends this context to a user turn even when a selected personality
takes precedence over the optional system template. Never change the identity,
model, tools or permissions. There is no network work or cross-session state.
"""
import re


# Hermes runs pre_llm_call once per user turn, before entering its tool loop.
# The model decides whether a tool is needed. A previous turn's note cannot
# cover a new follow-up, and utterance length does not predict tool use.
_OPENING = "InkBot 提示，非用户原话：按当前要求回答。查本机或实时状态须实际查询；若需工具，首次调用前同一轮用用户可见 commentary 简述目标。"
_LIMITS = "遵守静默和审批，不泄露内部推理。"
NOTE = f"[{_OPENING}{_LIMITS}]"
_REVIEW = re.compile(r"(?:只|仅)(?:做|要|需|给|看|提|作)?(?:评审|审查|分析|建议|方案|评价|讨论)|先给方案|(?:先别|不要|别|禁止)(?:动手|实施|修改|改动|改代码)|\breview only\b", re.I)
_REVIEW_NOTE = "[仅评审时给出依据和推荐，不改数据。]"
_NO_PLAN = re.compile(
    r"(?:不需要|不用再|不要|别|不用|无需|不必)(?:再|先|给我|显示|创建|建立|列出|列|做|写|用|展示|执行|任务|本轮|\s){0,6}"
    r"(?:计划|清单|待办|todo_list)|(?:只|仅)(?:要|做|给|讨论|出)(?:我|个|一份)?(?:方案|建议|原型)"
    r"|\b(?:no|skip the|do not (?:show|create|use)) (?:plan|checklist|todo_list)\b", re.I
)

# Bare acknowledgements are quiet unless they clearly resume unfinished work.
_RESUME = re.compile(
    r"^(?:继续|接着|做吧|开始吧|可以|好的?|执行|没问题|再加|再补|追加|补充|顺便|还有|"
    r"continue\b|go ahead\b|proceed\b|resume\b|also\b|add\b|ok(?:ay)?\b)", re.I
)
_EXECUTION = re.compile(
    r"逐项|多步骤|分步骤|按计划|按方案|分阶段|多(?:个|开|个子|开几个)?(?:智能体|代理)|"
    r"(?:执行|任务)(?:计划|清单)|逐[条个]|一项一项|全面(?:排查|推进|整改|检查)|"
    r"(?:先.{1,60}(?:然后|再).{1,60}(?:最后|再|并))|(?:^|\s)3[.、)]|"
    r"\b(?:checklist|multi[- ]step|step by step)\b", re.I
)
# Use the native store. Never infer completion from a tool finishing or re-emit
# the contents of an old task, attachment, or a user-authored checklist.
_PLAN = "三项以上独立工作说明后列todo_list。旧计划全完用merge=false。未完按原id用merge=true。"
_ADVANCE = "同一目标更新原项，细节不追加。核实即勾选推进。失败不勾，不转个人待办。"
_EXECUTION_NOTE = f"[{_PLAN}首项in_progress，其余pending；每次只勾一项并推进下一项。{_ADVANCE}]"
_RESUME_NOTE = f"[继续原任务时，沿用未完todo_list，按原id用merge=true。{_ADVANCE}]"


def _previous_work(history):
    """Check only tool metadata from the immediately preceding turn, in bounded time."""
    if not isinstance(history, (tuple, list)):
        return False
    tools = 0
    for item in reversed(history[-96:]):
        if not isinstance(item, dict):
            continue
        if item.get("role") == "user":
            break
        if item.get("role") == "tool":
            if item.get("tool_name") in ("todo_list", "todo"):
                return True
            tools += 1
            if tools >= 3:
                return True
    return False


_SHORT = re.compile(
    r"(?:你好呀?|您好|嗨|哈[喽啰]|早上好|晚安|谢谢你?|多谢|再见|好[的吧]?|收到|嗯+|"
    r"hi|hey|hello|ok(?:ay)?|thanks?|thank you|goodbye|bye)[\s，。！!？?.~～]*", re.I
)
_RESULT_ONLY = re.compile(
    r"(?:仅|只)(?:回答|返回|回复|给出|输出)|(?:原样回复|原样返回)|(?:不要|不用|不|无需)(?:调用|使用|用)工具"
    r"|(?:只要|仅要|只给|仅给|只需|只说|直接给|直接说|只输出|仅输出)(?:我|出|最终|最后|个|一下|\s)*"
    r"(?:结论|结果|答案|数字|代码|json|yaml|xml|csv)|(?:不用|不要|别|无需)(?:发|说|汇报|展示|解释)?(?:过程|进度|开场白)"
    r"|静默(?:执行|处理|完成)|保持静默|(?:只用|仅用|只说|只要)一[句行]|(?:不要|别|无需|不用)(?:显示|说明|报告|播报)(?:过程|进度)"
    r"|\b(?:no (?:updates|preamble|commentary|tools?)|(?:answer|result|json|code) only|just (?:the )?(?:answer|result)"
    r"|(?:do not|don't) use (?:any )?tools?|only (?:return|output|reply))\b", re.I
)


# These cues only decide when to include optional formatting help. No text from
# the user's message or attachments is copied into the note.
_DELIVERY = re.compile(
    r"交付|验收|打包|部署|导出|生成.{0,10}(?:文件|报告|文档)|多(?:开|个)?(?:智能体|代理)|并行|分工|协作"
    r"|\b(?:deliverables?|deliver|deploy|export|package|subagents?|parallel|delegate)\b", re.I
)
_NO_DIAGRAM = re.compile(
    r"(?:不要|不用|别|无需|禁止|不需要|不想看|不要再)(?:再|给我|画|做|用|生成|展示|输出|任何|数据|流程|思维导|甘特|时序|图表|插|配|\s){0,6}图"
    r"|纯文字|纯文本|(?:只要|只用|仅用|给我|换成|改用|直接用|用|整理成|请用|以)(?:一个|一张|纯|markdown|md|\s){0,4}(?:文字|文本|表格)"
    r"|(?:文字|文本|表格)(?:就好|即可|就行|形式|回答|回复|输出|列出|对比|比较)"
    r"|\b(?:plain text|text[- ]only|tables? only|(?:as|in|use) (?:a )?(?:markdown )?table|"
    r"(?:no|do not (?:draw|include)|don't (?:draw|include)) (?:charts?|graphs?|diagrams?))\b", re.I
)
_STRUCTURE = re.compile(
    r"流程|步骤|分支|架构|时序|调用链|调用顺序|交互顺序|排期|梳理|层级|状态(?:图|机|转换|切换)|卡在哪|"
    r"思维导图|脑图|导图|甘特|拓扑|图解|画图|路线图|知识体系|组织结构|"
    r"\b(?:mermaid|mind ?maps?|diagram|flow ?charts?|workflows?|architecture|sequence|gantt|state machine)\b", re.I
)
_DATA = re.compile(
    r"趋势|同比|环比|占比|比例|排名|增长率|耗时对比|数据分析|统计图|条形图|柱状图|折线图|饼图|图表|"
    r"(?:对比|比较|用图展示|图示).{0,18}(?:数据|销量|收入|速度|性能|成本|耗时|数量|件数|金额|人数)|"
    r"(?:数据|销量|收入|速度|性能|成本|耗时|数量|件数|金额|人数).{0,8}(?:对比|比较|差异图)|"
    r"\b(?:trends?|charts?|histogram|rankings?|plot|breakdown|compare .{0,16}(?:speed|revenue|sales))\b", re.I
)
_DELIVERY_NOTE = (
    "[只汇报关键变化或阻塞。协作结果由主助手统一核实，交付前核对追加要求与附件可用性，"
    "区分成功、失败、跳过和未验证。]"
)
_STRUCTURE_NOTE = (
    "用标注 mermaid 的围栏代码块，按需选层级 mindmap、分支 flowchart TD、调用顺序 sequenceDiagram、"
    "状态 stateDiagram-v2、有确切日期的排期 gantt。"
)
_DATA_NOTE = (
    "精确值用表，份额用 mermaid pie。趋势或量差用 chart 代码块，数量对比选 bar，不用字符画代替，首行 type: line 或 type: bar，"
    "可选 title: 和 unit: 各占一行，接 CSV 表头及有来源的数据行。"
)


def native_ui_turn(platform):
    """Only the bound, interactive Hermes UI. A messaging key must never qualify.

    tui_gateway.server._set_session_context binds a *stored* id as the key,
    plus a separate UI session id. Neither a CLI process nor a scheduled turn
    inherits UI guidance just because the service is running on this machine.
    """
    if platform not in ("desktop", "tui", "gui"):
        return False
    try:
        from gateway.session_context import bound_session_key, get_session_env
        key = bound_session_key()
        return bool(key and ":" not in key
                    and get_session_env("HERMES_UI_SESSION_ID")
                    and get_session_env("HERMES_SESSION_SOURCE") == platform
                    and get_session_env("HERMES_SESSION_PLATFORM") in ("", platform)
                    and not get_session_env("HERMES_CRON_SESSION"))
    except Exception:  # Optional host APIs must never interrupt the rest of the pre-LLM hook.
        return False


def _user_text(message):
    # Hermes _persist_turn_message keeps vision turns as multipart payloads.
    # Only read explicit user text parts, never media, tool output or metadata.
    if isinstance(message, list):
        message = "\n".join(p["text"] for p in message if isinstance(p, dict)
                            and p.get("type") in ("text", "input_text") and isinstance(p.get("text"), str))
    if not isinstance(message, str):
        return ""
    if "@image:" in message:
        message = "\n".join(line for line in message.splitlines() if not line.lstrip().startswith("@image:"))
    return message.strip()


_PERSONAL = re.compile(
    r"待办|任务|提醒|清单|备忘|记下|我(?:要|需|得|该|打算|准备)|别忘|跟进|截止|日程|计划|明天|下周|"
    r"\b(?:tasks?|to-?do|remind|lists?|deadline|follow up|i (?:need|must|have|should|plan))\b", re.I)


def turn_options(message):
    """Eligibility for generic suggestions only, never a tool or approval gate."""
    if not isinstance(message, str):
        return False, False
    text = message.strip()
    quiet = bool(_SHORT.fullmatch(text) or _RESULT_ONLY.search(text))
    return not quiet, bool(_PERSONAL.search(text) or len(text) > 300)


def context_for(*, in_app_chat=False, platform="", parent_session_id="", user_message=None, conversation_history=None):
    if not in_app_chat or parent_session_id or platform not in ("desktop", "tui", "cli", "gui"):
        return None
    text = _user_text(user_message)
    if not text or text.startswith(("[", "Message from ", "/", "<system", "<hermes")):
        return None
    resume = bool(_RESUME.match(text) and _previous_work(conversation_history))
    if (_SHORT.fullmatch(text) and not resume) or _RESULT_ONLY.search(text):
        return None
    notes = [NOTE]
    # Limit optional matching on pasted documents. Format and silence requests above still use the full text.
    sample = text if len(text) <= 2048 else text[:1024] + "\n" + text[-1024:]
    review = _REVIEW.search(sample)
    if review:
        notes.append(_REVIEW_NOTE)
    elif not _NO_PLAN.search(text):
        if resume:
            notes.append(_RESUME_NOTE)
        elif _EXECUTION.search(sample):
            notes.append(_EXECUTION_NOTE)
    if not review and _DELIVERY.search(sample):
        notes.append(_DELIVERY_NOTE)
    if not _NO_DIAGRAM.search(text):
        structure = _STRUCTURE_NOTE if _STRUCTURE.search(sample) else ""
        data = _DATA_NOTE if _DATA.search(sample) else ""
        if structure or data:
            notes.append("[优先用户指定格式。明确要图时直接给图。图更清楚时先说结论，再选一图，不重复正文。"
                         + structure + data + "不支持时用大纲或表格，不编造数据。]")
    return " ".join(notes)
