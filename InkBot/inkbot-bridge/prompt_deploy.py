"""Owner-confirmed prompt changes. Never load a prompt from a client-provided path."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import threading

PACK = Path(__file__).parent / "inkbot_pack"
_LOC = {"SOUL.md": "SOUL.md", "SYSTEM_PROMPT.md": "config.yaml · agent.system_prompt",
        "AGENTS.md": "workspace/AGENTS.md"}
_MEMORY = frozenset({"INBOX.md", "MEMORY.md", "memory/people/INDEX.md",
                     "memory/people/_template.md", "memory/scenes/work.md"})
_LOC.update({k: "workspace/" + k for k in {"IDENTITY.md", "deliverables/README.md"}})
_LOC.update(dict.fromkeys(_MEMORY, "memories/MEMORY.md"))
TEMPLATE_IDS = frozenset(_LOC)
_SYS = "SYSTEM_PROMPT.md"
# Only exact standalone releases may be replaced. Pin hashes here rather than
# letting a mutable catalog decide which user content is safe to discard.
_LEGACY_FILES = {
    "SOUL.md": {
        "5ff7fc670af56b3dfabd95dcf6c7db219e128458a648e0074dc32f8f5cc8b7c1",  # 0.1.0
        "d3ff7e815f5f245155ecc860ed5d6de492d5ddd560bf67691ea4bddcc01a4b99",  # 0.1.1
    },
    "AGENTS.md": {
        "720dc7926da827766d6e7a6f2c4d407a35979c2a28144a497d4eebeaf8f03cf6",  # 0.1.0
    },
    "IDENTITY.md": {
        "86cb5bb5ee67a330031c7f02884de7bd9df4afb78e9b4c9bb2b8802f061c1195",  # 0.1.0
    },
    "deliverables/README.md": {
        "dbf7c0b8bd0d81e8261eb709b4156e1a5bc2f501d024dd30dc668d497c91396c",  # 0.1.0
    },
}
_LEGACY_HEADINGS = {
    "SOUL.md": "# 工作原则",
    "AGENTS.md": "# 工作区协作约定",
    "IDENTITY.md": "# 当前档案的智能体",
    "deliverables/README.md": "# 交付物归档目录（deliverables/）",
}

# 0.1.0 was also distributed as unmarked text. Only replace an intact,
# standalone copy. No fuzzy matching of user-owned instructions.
_LEGACY_TITLE = "# InkBot 会话操作规范"
_LEGACY_SIZE = 4610
_LEGACY_SHA = "554089655963fc643f819c6c90e90a17c400a102a873929ab6b91e7b905b32a7"
_TITLES = {
    "SOUL.md": ("工作风格 · 务实理性", "Working style"), "AGENTS.md": ("工作区规则", "Workspace rules"),
    "IDENTITY.md": ("身份与称呼", "Identity"), "SYSTEM_PROMPT.md": ("系统提示词", "System prompt"),
    "INBOX.md": ("待整理记录", "Inbox"), "MEMORY.md": ("记忆索引", "Memory index"),
    "memory/people/INDEX.md": ("人物索引", "People index"),
    "memory/people/_template.md": ("人物记录模板", "Person template"),
    "memory/scenes/work.md": ("工作场景", "Work scene"),
    "deliverables/README.md": ("交付文件说明", "Deliverables guide"),
}
_NATIVE_DETAIL = {"zh": "直接保存到当前智能体的 Hermes 原生记忆，新会话生效。",
                  "en": "Saved directly to this bot's Hermes native memory; applies in new sessions."}


def _locale(value):
    if value is None:
        return "zh"
    v = str(value).strip().lower().replace("_", "-")
    if v.startswith("zh"):
        return "zh"
    if v.startswith("en"):
        return "en"
    raise ValueError("locale 只支持 zh 或 en。")
_LOCK = threading.RLock()


def _parents(root, rel, create=False):
    parent = root
    for component in Path(rel).parts[:-1]:
        parent = parent / component
        if create:
            parent.mkdir(mode=0o700, exist_ok=True)
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise Conflict("目录包含链接或非目录项，已停止。")
    return root / rel


class Conflict(Exception):
    pass


def _sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _read(path):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 4_000_000:
        raise Conflict("文件超限、共享或为链接，请先手动核对。")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        if not os.path.samestat(st, os.fstat(f.fileno())):
            raise Conflict("文件已变化。")
        return f.read().decode("utf8")


def _template(key):
    if not isinstance(key, str) or key not in TEMPLATE_IDS:
        raise ValueError()
    if PACK.is_symlink() or (PACK / "standing-context").is_symlink():
        raise Conflict("模板目录不可核验。")
    name = "standing-context/" + key
    manifest = json.loads(_read(PACK / "manifest.json") or "{}")
    value = _read(_parents(PACK, name))
    if (not value or type(manifest.get("prompts")) is not list or name not in manifest["prompts"]
            or name in manifest.get("blocked", {}) or key in manifest.get("blocked", {})
            or manifest["files"].get(name) != _sha(value)):
        raise Conflict("模板未经批准或校验不通过，请更新部署包。")
    return value


def _config(raw, replacement=None):
    # Round-trip only an unambiguous YAML map. Verify independently with the
    # runtime parser, including all other values, before permitting a write.
    try:
        import yaml
        from ruamel.yaml import YAML
        from ruamel.yaml.scalarstring import LiteralScalarString
        if not raw or any(isinstance(t, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken,
                                         yaml.tokens.TagToken)) for t in yaml.scan(raw)):
            raise ValueError()
        parser = YAML(typ="rt")
        parser.preserve_quotes = True
        parser.width = 1_000_000
        doc = parser.load(raw)
        check = yaml.safe_load(raw)
        if not isinstance(doc, dict) or doc != check:
            raise ValueError()
        if replacement is None:
            return check
        doc.setdefault("agent", {})["system_prompt"] = LiteralScalarString(replacement)
        check.setdefault("agent", {})["system_prompt"] = replacement
        output = io.StringIO()
        parser.dump(doc, output)
        rendered = output.getvalue()
        if yaml.safe_load(rendered) != check:
            raise ValueError()
        return rendered
    except Exception:
        raise Conflict("配置缺失、格式特殊或缺少安全写入支持，未修改。") from None


def _content(key, raw):
    if key != _SYS:
        return raw or ""
    agent = _config(raw).get("agent", {})
    if not isinstance(agent, dict) or type(agent.get("system_prompt", "")) is not str:
        raise Conflict("agent.system_prompt 不是可安全编辑的文本。")
    return agent.get("system_prompt", "")


def _merge_legacy_system(current, block):
    """Return a safe update for exactly one old template. Preserve surrounding personal text."""
    left = current.index(_LEGACY_TITLE)
    right = left + _LEGACY_SIZE
    if (current.count(_LEGACY_TITLE) != 1 or _sha(current[left:right]) != _LEGACY_SHA
            or current[:left].split("\n")[-1].strip()
            or current[right:].split("\n", 1)[0].strip()):
        return None
    return current[:left] + block + current[right:]


def _target(home, key, config):
    if key == _SYS:
        doc = _config(config)
        display = doc.get("display") or {}
        if isinstance(display, dict) and display.get("personality"):
            raise Conflict("已保留当前人格。它优先于系统提示词，请在会话中核对实际效果。")
        if (not isinstance(display, dict) or doc.get("channel_overrides")
                or os.environ.get("HERMES_EPHEMERAL_SYSTEM_PROMPT")):
            raise Conflict("存在其他优先级更高的提示设置，保留原有配置。")
        return home / "config.yaml"
    if key == "AGENTS.md":
        work = home / "workspace"
        _parents(home, _LOC[key])
        if work.exists() and (any((work / n).exists() for n in (".hermes.md", "HERMES.md", "AGENTS.override.md"))
                              or any(p.name == "agents.md" for p in work.iterdir())):
            raise Conflict("工作区已有优先规则，请先核对。")
    return _parents(home, _LOC[key])


def _native(row, home, raw, config, root, template, locale="zh"):
    from hermes_cli.config_store import ConfigLayer, ConfigStore, OnReadError
    from tools.context import host_feature_enabled
    from tools.memory_tool import get_builtin_memory_store_flags, get_builtin_memory_config
    from tools.memory_tool_store import ENTRY_DELIMITER, MemoryStore
    try:
        cfg = ConfigStore.for_home(home).read(ConfigLayer.MERGED, on_error=OnReadError.RAISE)
        limit = int(get_builtin_memory_config(cfg).get("memory_char_limit", 2200))
    except Exception:
        raise Conflict("无法核对原生记忆配置。") from None
    if not host_feature_enabled("builtin_memory") or not get_builtin_memory_store_flags(cfg)[0] or limit <= 0:
        raise Conflict("当前档案未启用 Hermes 原生记忆。")
    receipt = root / "native-memory.json"
    record = _read(receipt)
    entries = MemoryStore._parse_entries(raw or "")
    if record:
        saved = json.loads(record)
        if (saved["profile"] != row["profile"] or saved["key"] != "native-memory"
                or _sha(json.dumps(saved["before"])) != saved["hash"]):
            raise Conflict("记忆备份校验未通过。")
        if raw is not None and saved["after"] == _sha(raw):
            row.update(canRestore=True, restoreContent=ENTRY_DELIMITER.join(
                MemoryStore._parse_entries(saved["before"] or "")))
    row.update(current=ENTRY_DELIMITER.join(entries), memoryEntries=entries, memoryTemplate=template,
               memoryLimit=limit, canApply=True, canReplace=bool(entries),
               detail=_NATIVE_DETAIL[locale], detail_zh=_NATIVE_DETAIL["zh"],
               detail_en=_NATIVE_DETAIL["en"])
    row["digest"] = _sha(json.dumps([str(home.resolve()), row["profile"], row["id"], template,
                                      raw, config, limit, record]))
    return row, home / _LOC[row["id"]], raw, None, receipt, record, None, None


def _native_change(row, body, record):
    from tools.memory_tool_store import ENTRY_DELIMITER, MemoryStore, _scan_memory_content
    entries = list(row["memoryEntries"])
    if body["action"] == "restore":
        restored = json.loads(record)["before"]
        entries = MemoryStore._parse_entries(restored or "")
        check = entries
    else:
        text = body["memoryText"]
        if not isinstance(text, str) or not text.strip() or "\x00" in text or "\r" in text or ENTRY_DELIMITER in text:
            raise Conflict("请填写一条完整的真实记忆。")
        text = text.strip()
        if text in entries or text == row["memoryTemplate"].strip():
            raise Conflict("请填写新内容，不要重复添加或直接保存模板。")
        if body["action"] == "apply":
            entries.append(text)
        else:
            index = body["entryIndex"]
            if type(index) is not int or not 0 <= index < len(entries):
                raise Conflict("请重新选择要修改的记忆。")
            entries[index] = text
        check = [text]
    if any(_scan_memory_content(value) for value in check):
        raise Conflict("内容未通过 Hermes 原生记忆检查，请调整后重试。")
    result = ENTRY_DELIMITER.join(entries)
    if len(result) > row["memoryLimit"]:
        raise Conflict("超出原生记忆容量，请缩短内容。")
    return result


def _plan(home, profile, key, locale="zh"):
    home = Path(home)
    if not profile or not home.is_absolute() or not home.is_dir() or home.is_symlink():
        raise Conflict("无法确认目标档案。")
    template = _template(key)
    zh, en = _TITLES.get(key, (key, key))
    row = dict(id=key, title=zh if locale == "zh" else en, title_zh=zh, title_en=en,
               locale=locale, profile=profile, current="", proposed="", digest="",
               canApply=False, canRestore=False, restoreContent="", managed=False,
               location=_LOC[key], detail="", replacement="", canReplace=False)
    try:
        root = home / ".inkbot-prompts"
        if root.is_symlink() or (root.exists() and not root.is_dir()):
            raise Conflict("备份路径不可用。")
        config = _read(home / "config.yaml") if key in (_SYS, "AGENTS.md") or key in _MEMORY else None
        path = _target(home, key, config)
        raw = _read(path)
        if key in _MEMORY:
            return _native(row, home, raw, config, root, template, locale)
        if key == _SYS and config != raw:
            raise Conflict("配置已变化。")
        current = _content(key, raw)
        row["current"] = current
        receipt = root / (key.replace("/", "--") + ".json")
        record = _read(receipt)
        start = "<!-- InkBot managed " + key + " -->"
        end = "<!-- /InkBot managed " + key + " -->"
        intro = ("以下补充规则不得覆盖当前档案的姓名、身份、用户明确要求或更严格的权限限制。\n"
                 if key in ("AGENTS.md", "SOUL.md", _SYS) else "")
        block = start + "\n" + intro + template + "\n" + end
        unchanged = False
        if record:
            saved = json.loads(record)
            if (saved["profile"] != profile or saved["key"] != key
                    or _sha(json.dumps(saved["before"])) != saved["hash"]):
                raise Conflict("备份校验未通过，请手动核对。")
            unchanged = raw is not None and saved["after"] == _sha(raw)
            if unchanged:
                row["restoreContent"] = _content(key, saved["before"])
                row["canRestore"] = True
        # A new preview may authorize replacement after manual edits. Never
        # silently discard edits inside a previously managed block on merge.
        notes = []
        if key == "AGENTS.md":
            notes.append("只写入档案的 workspace。若当前工作目录位于其他位置，规则可能不会加载。")
        if key not in (_SYS, "SOUL.md", "AGENTS.md"):
            notes.append("写入档案的 workspace 目录，需按实际工作区使用。")
        if record and not unchanged:
            notes.append("检测到个人改动。重新保存前将备份当前内容。")
        if current == template:
            proposed = current
        elif start in current or end in current:
            if current.count(start) == current.count(end) == 1 and current.index(start) < current.index(end):
                left, right = current.index(start), current.index(end) + len(end)
                old_block = current[left:right]
                if unchanged or old_block == block or (record and saved.get("blockHash") == _sha(old_block)):
                    proposed = current[:left] + block + current[right:]
                else:
                    proposed = None
            else:
                proposed = None
        elif key in _LEGACY_FILES and _sha(current.rstrip("\n") + "\n") in _LEGACY_FILES[key]:
            proposed = template
            notes.append("已识别完整旧版，可升级并保留恢复副本。")
        elif (key in _LEGACY_HEADINGS and current.startswith(_LEGACY_HEADINGS[key] + "\n")
              and template.strip() not in current):
            proposed = None
            notes.append("已有自定义内容，已停用自动合并以免重复。请先对照差异。")
        elif template.strip() in current:
            proposed = current
        elif key == _SYS and _LEGACY_TITLE in current:
            proposed = _merge_legacy_system(current, block)
            if proposed is not None:
                notes.append("已识别完整旧版，仅更新原有规则区段。")
        else:
            proposed = current + ("\n\n" if current else "") + block
        if proposed is None:
            notes.append("原有规则已改动或重复，请核对后再合并。")
        if key in ("SOUL.md", "AGENTS.md") and proposed and len(proposed) > 20_000:
            notes.append("合并结果过长，可能被宿主截断，已停用合并。")
            proposed = None
        updated = _config(raw, proposed) if key == _SYS and proposed is not None else proposed
        replacement = _config(raw, template) if key == _SYS else template
        row.update(proposed=proposed or "", managed=current == proposed,
                   canApply=proposed is not None and current != proposed,
                   replacement=template, canReplace=current != template)
        row["digest"] = _sha(json.dumps([str(home.resolve()), profile, key, template, config, raw,
                                         updated, replacement, record]))
        notes.append("保存后请在新会话核对效果。")
        row["detail"] = "".join(notes)
        return row, path, raw, updated, receipt, record, replacement, _sha(block)
    except Conflict as exc:
        row.update(detail=str(exc), canApply=False, canRestore=False)
        return (row,)


def preview(home, profile, key, locale=None):
    with _LOCK:
        return _plan(home, profile, key, _locale(locale))[0]


def _replace(path, expected, value):
    if value is None:
        if _read(path) != expected:
            raise Conflict("内容已变化，停止恢复。")
        path.unlink()
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(value.encode("utf8"))
            f.flush()
            os.fsync(f.fileno())
        if _read(path) != expected:
            raise Conflict("内容已变化，请刷新预览。")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def _locked(home):
    import fcntl
    with _LOCK:
        if not Path(home).is_absolute() or Path(home).is_symlink():
            raise Conflict("无法确认目标档案。")
        fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)


def apply(home, profile, body):
    if type(body) is not dict or not isinstance(body.get("id"), str):
        raise ValueError()
    fields = {"id", "action", "profile", "confirmed", "digest"}
    native = body["id"] in _MEMORY
    if native and body.get("action") in ("apply", "replace"):
        fields.add("memoryText")
        if body["action"] == "replace":
            fields.add("entryIndex")
    if native and body.get("action") in ("replace", "restore"):
        fields.add("confirmMemory")
        if body.get("confirmMemory") is not True:
            raise ValueError()
    if (set(body) != fields
            or body["confirmed"] is not True or body["action"] not in ("apply", "restore", "replace")
            or body["profile"] != profile
            or not isinstance(body["digest"], str) or len(body["digest"]) != 64):
        raise ValueError()
    key = body["id"]
    restoring = body["action"] == "restore"
    with _locked(home), ExitStack() as locks:
        if native:
            from tools.memory_tool_store import MemoryStore
            dest = _parents(Path(home), _LOC[key])
            _read(dest.with_suffix(".md.lock"))
            locks.enter_context(MemoryStore._file_lock(dest))
        plan = _plan(home, profile, key)
        row = plan[0]
        permission = {"restore": "canRestore", "apply": "canApply", "replace": "canReplace"}[body["action"]]
        if body["digest"] != row["digest"] or not row[permission]:
            raise Conflict("预览、档案或内容已变化，请重新核对。")
        _, path, raw, updated, receipt, record, replacement, block_hash = plan
        if native:
            updated = _native_change(row, body, record)
        elif body["action"] == "replace":
            updated = replacement
        if key not in (_SYS, "SOUL.md"):
            _parents(Path(home), _LOC[key], create=True)
        receipt.parent.mkdir(mode=0o700, exist_ok=True)
        if restoring:
            old = json.loads(record)
            updated, next_record = old["before"], old["previous"]
            if isinstance(next_record, dict):
                next_record = json.dumps(next_record, ensure_ascii=False)
        else:
            next_record = json.dumps(dict(key="native-memory" if native else key, profile=profile, before=raw,
                                          hash=_sha(json.dumps(raw)), after=_sha(updated),
                                          blockHash=block_hash if body["action"] == "apply" else None,
                                          previous=json.loads(record) if record else None),
                                     ensure_ascii=False)
            if len(next_record.encode()) > 4_000_000:
                raise Conflict("备份过大，停止应用。")
        if updated is not None and len(updated.encode()) > 4_000_000:
            raise Conflict("结果过大，停止应用。")
        # Keep an immutable recovery copy until both the target and receipt are verified.
        with tempfile.NamedTemporaryFile(dir=receipt.parent, delete=False) as backup:
            backup.write(json.dumps([key, profile, raw, record], ensure_ascii=False).encode())
            backup.flush()
            os.fsync(backup.fileno())
        if _read(receipt) != record or _plan(home, profile, key)[0]["digest"] != row["digest"]:
            raise Conflict("备份或工作区发生变化，请重新预览。")
        _replace(path, raw, updated)
        try:
            if _read(path) != updated:
                raise Conflict("内容回读失败。")
            _replace(receipt, record, next_record)
            if _read(receipt) != next_record:
                raise Conflict("备份回读失败，已停止。")
        except Exception:
            _replace(path, updated, raw)
            raise
        Path(backup.name).unlink(missing_ok=True)
        return dict(preview(home, profile, key), message="已恢复并回读。" if restoring else "已应用并回读，请在新会话核对。")
