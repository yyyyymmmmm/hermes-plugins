"""Owner-confirmed prompt changes. Never load a prompt from a client-provided path."""
from __future__ import annotations

from contextlib import contextmanager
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
_SYS = "SYSTEM_PROMPT.md"
_LOCK = threading.RLock()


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
    if key not in _LOC:
        raise ValueError()
    if PACK.is_symlink() or (PACK / "standing-context").is_symlink():
        raise Conflict("模板目录不可核验。")
    name = "standing-context/" + key
    manifest = json.loads(_read(PACK / "manifest.json") or "{}")
    value = _read(PACK / name)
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


def _target(home, key, config):
    if key == _SYS:
        doc = _config(config)
        display = doc.get("display") or {}
        if (not isinstance(display, dict) or display.get("personality") or doc.get("channel_overrides")
                or os.environ.get("HERMES_EPHEMERAL_SYSTEM_PROMPT")):
            raise Conflict("存在其他优先级更高的提示设置，保留原有配置。")
        return home / "config.yaml"
    if key == "AGENTS.md":
        work = home / "workspace"
        terminal = _config(config).get("terminal") or {}
        if (not isinstance(terminal, dict) or terminal.get("cwd") != str(work)
                or not work.is_dir() or work.is_symlink()
                or any((work / n).exists() for n in (".hermes.md", "HERMES.md", "AGENTS.override.md"))
                or any(p.name == "agents.md" for p in work.iterdir())):
            raise Conflict("无法确认当前档案的专属工作区或已有优先规则。")
        return work / key
    return home / key


def _plan(home, profile, key):
    home = Path(home)
    if not profile or not home.is_absolute() or not home.is_dir() or home.is_symlink():
        raise Conflict("无法确认目标档案。")
    template = _template(key)
    row = dict(id=key, title=key, profile=profile, current="", proposed="", digest="",
               canApply=False, canRestore=False, restoreContent="", managed=False,
               location=_LOC[key], detail="")
    try:
        root = home / ".inkbot-prompts"
        if root.is_symlink() or (root.exists() and not root.is_dir()):
            raise Conflict("备份路径不可用。")
        config = _read(home / "config.yaml") if key != "SOUL.md" else None
        path = _target(home, key, config)
        raw = _read(path)
        if key == _SYS and config != raw:
            raise Conflict("配置已变化。")
        current = _content(key, raw)
        row["current"] = current
        receipt = root / (key + ".json")
        record = _read(receipt)
        start = "<!-- InkBot managed " + key + " -->"
        end = "<!-- /InkBot managed " + key + " -->"
        block = start + "\n以下补充规则不得覆盖当前档案的姓名、身份、用户明确要求或更严格的权限限制。\n" + template + "\n" + end
        if record:
            saved = json.loads(record)
            if (saved["profile"] != profile or saved["key"] != key or raw is None
                    or saved["after"] != _sha(raw) or _sha(json.dumps(saved["before"])) != saved["hash"]
                    or current.count(start) != 1 or current.count(end) != 1 or not current.endswith(end)):
                raise Conflict("上次应用后文件或备份有改动，请保留个人修改并手动核对。")
            prefix = current[:current.index(start)]
            row["restoreContent"] = _content(key, saved["before"])
            row["canRestore"] = True
        else:
            if start in current or end in current or template.strip() in current:
                raise Conflict("已有同类内容但缺少受管记录，已保留原文。")
            prefix = current + ("\n\n" if current else "")
        proposed = prefix + block
        row.update(proposed=proposed, managed=current == proposed)
        if key != _SYS and len(proposed) > 20_000:
            raise Conflict("合并结果可能被宿主截断，请先核对。")
        updated = _config(raw, proposed) if key == _SYS else proposed
        row["canApply"] = current != proposed
        row["digest"] = _sha(json.dumps([str(home.resolve()), profile, key, template, config, raw, updated, record]))
        row["detail"] = ("本版本已写入。" if row["managed"] else "保留原文，仅合并受管区块。") + "保存后请在新会话核对效果。"
        return row, path, raw, updated, receipt, record
    except Conflict as exc:
        row.update(detail=str(exc), canApply=False, canRestore=False)
        return (row,)


def preview(home, profile, key):
    with _LOCK:
        return _plan(home, profile, key)[0]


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
    if (type(body) is not dict or set(body) != {"id", "action", "profile", "confirmed", "digest"}
            or body["confirmed"] is not True or body["action"] not in ("apply", "restore")
            or body["profile"] != profile or not isinstance(body["id"], str)
            or not isinstance(body["digest"], str) or len(body["digest"]) != 64):
        raise ValueError()
    key = body["id"]
    restoring = body["action"] == "restore"
    with _locked(home):
        plan = _plan(home, profile, key)
        row = plan[0]
        if body["digest"] != row["digest"] or not row["canRestore" if restoring else "canApply"]:
            raise Conflict("预览、档案或内容已变化，请重新核对。")
        _, path, raw, updated, receipt, record = plan
        receipt.parent.mkdir(mode=0o700, exist_ok=True)
        if restoring:
            old = json.loads(record)
            updated, next_record = old["before"], old["previous"]
        else:
            next_record = json.dumps(dict(key=key, profile=profile, before=raw,
                                          hash=_sha(json.dumps(raw)), after=_sha(updated), previous=record),
                                     ensure_ascii=False)
            if len(next_record.encode()) > 4_000_000:
                raise Conflict("备份过大，停止应用。")
        # Keep an immutable recovery copy until both the target and receipt are verified.
        with tempfile.NamedTemporaryFile(dir=receipt.parent, delete=False) as backup:
            backup.write(json.dumps([key, profile, raw, record], ensure_ascii=False).encode())
            backup.flush()
            os.fsync(backup.fileno())
        if (_read(receipt) != record or _plan(home, profile, key)[0]["digest"] != row["digest"]):
            raise Conflict("备份或工作区发生变化，请重新预览。")
        _replace(path, raw, updated)
        try:
            if _read(path) != updated:
                raise Conflict("内容回读失败。")
            _replace(receipt, record, next_record)
        except Exception:
            _replace(path, updated, raw)
            raise
        Path(backup.name).unlink(missing_ok=True)
        return dict(preview(home, profile, key), message="已恢复并回读。" if restoring else "已应用并回读，请在新会话核对。")
