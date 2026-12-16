"""Profile-scoped installation of verified, bundled InkBot skills. GET is read-only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path

PACK = Path(__file__).parent / "inkbot_pack"
_LOCK = threading.RLock()
_SLUG = re.compile(r"inkbot-[a-z0-9]+(?:-[a-z0-9]+)*")
_SHA = re.compile("[a-f0-9]{64}")
_NO_CARDS = "当前聊天协议不支持此技能，已停用部署。"


class Conflict(Exception):
    pass


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _tree(root):
    if root.is_symlink() or not root.is_dir():
        raise Conflict("目录缺失或为链接，已停止。")
    files = {}
    budget = 16 * 1024 * 1024
    for p in root.iterdir():
        if p.is_symlink():
            raise Conflict("目录包含链接，已停止。")
        if p.is_dir():
            nested = _tree(p)
            if not nested:
                raise Conflict("目录包含额外空目录，已停止。")
            files.update({p.name + "/" + name: data for name, data in nested.items()})
            budget -= sum(map(len, nested.values()))
        elif p.is_file() and p.stat().st_size <= budget:
            files[p.name] = p.read_bytes()
            budget -= len(files[p.name])
        else:
            raise Conflict("包含特殊文件或文件过大，已停止。")
        if budget < 0:
            raise Conflict("目录超限，已停止。")
    return files


def _digest(tree):
    hashes = {k: _sha(v) for k, v in tree.items()}
    return _sha(json.dumps(hashes, sort_keys=True).encode())


def _catalog(pack):
    if pack.is_symlink() or not pack.is_dir():
        raise Conflict("Bridge 缺少部署包，请先更新插件。")
    manifest = pack / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise Conflict("缺少部署限制清单。")
    m = json.loads(manifest.read_bytes())
    files = {group + "/" + name: data for group in ("skills", "standing-context")
             for name, data in _tree(pack / group).items()}
    if {name: _sha(data) for name, data in files.items()} != m["files"]:
        raise Conflict("部署包完整性检查未通过，请重新获取。")
    if not isinstance(m["blocked"], dict):
        raise Conflict("部署限制清单无效。")
    allowed = m.get("core_skills")
    if not isinstance(allowed, list) or any(type(k) is not str or not _SLUG.fullmatch(k) for k in allowed):
        raise Conflict("可选技能列表无效。")
    trees, items = {}, {}
    labels = {
        "SOUL.md": "工作风格 · 务实理性", "AGENTS.md": "工作区规则", "IDENTITY.md": "身份与称呼",
        "SYSTEM_PROMPT.md": "系统提示词", "INBOX.md": "待整理记录", "MEMORY.md": "记忆索引",
        "memory/people/INDEX.md": "人物索引", "memory/people/_template.md": "人物记录模板",
        "memory/scenes/work.md": "工作场景", "deliverables/README.md": "交付文件说明",
    }
    for name, data in sorted(files.items()):
        group, _, path = name.partition("/")
        if group == "standing-context" and path.endswith(".md"):
            category = "memory" if path.startswith(("memory/", "MEMORY.", "INBOX.")) else "prompt"
            reason = m["blocked"].get(name) or m["blocked"].get(path) or "只读模板，不写入个人配置或记忆。"
            if path == "SOUL.md":
                reason = "此处显示随包人格模板。未修改当前智能体的名称与工作风格。"
            items[path] = dict(id=path, title=labels.get(path, path), category=category, state="blocked",
                               detail=reason, canRestore=False)
        elif group == "skills":
            slug, _, filename = path.partition("/")
            if not _SLUG.fullmatch(slug) or not filename:
                raise Conflict("技能名称无效。")
            trees.setdefault(slug, {})[filename] = data
    for slug, tree in trees.items():
        if "SKILL.md" not in tree or slug not in m["skill_titles"]:
            raise Conflict("技能清单不完整。")
        reason = _NO_CARDS if slug == "inkbot-chat-cards" else m["blocked"].get(slug)
        if (slug not in allowed or slug in m["blocked"]) and not reason:
            reason = "此技能尚未适配。"
        items[slug] = dict(id=slug, title=m["skill_titles"][slug], category="skill",
                           state="blocked" if reason else "missing", detail=reason or "尚未安装",
                           canRestore=False)
    for key, item in items.items():
        item["sha256"] = (_digest(trees[key]) if key in trees
                          else _sha(files["standing-context/" + key]))
    return items, trees, files


def preview(key, *, pack=PACK):
    items, trees, files = _catalog(pack)
    if not isinstance(key, str) or key not in items:
        raise ValueError("不存在此模板或技能。")
    data = trees[key]["SKILL.md"] if key in trees else files["standing-context/" + key]
    content = data.decode("utf8")
    for name, document in sorted(trees.get(key, {}).items()):
        if name.startswith("references/") and name.endswith(".md"):
            content += "\n\n—— " + name + " ——\n\n" + document.decode("utf8")
    return {"title": items[key]["title"], "content": content}


def _directory(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise Conflict("目标目录无效，请检查当前档案。")
    return path


def _records(root):
    f = root / "receipts.json"
    if f.is_symlink():
        raise Conflict("部署记录不可用。")
    result = json.loads(f.read_bytes()) if f.exists() else {}
    if not isinstance(result, dict):
        raise Conflict("部署记录不可用。")
    for key, record in result.items():
        if not _SLUG.fullmatch(key) or not isinstance(record, list) or len(record) != 2:
            raise Conflict("部署记录无效。")
        if any(not isinstance(x, str) or (x and not _SHA.fullmatch(x)) for x in record) or not record[0]:
            raise Conflict("部署摘要无效。")
    return result


def _installed(path):
    if path.is_symlink():
        raise Conflict("技能目录为链接，已保留原状。")
    return _digest(_tree(path)) if path.exists() else ""


def _inspect(home, pack):
    items, trees, _ = _catalog(pack)
    skills = _directory(home / "skills")
    root = _directory(home / ".inkbot-deployment")
    records = _records(root)
    for key, tree in trees.items():
        row = items[key]
        if row["state"] == "blocked":
            continue
        try:
            current = _installed(skills / key)
            record = records.get(key)
            if current:
                row["installedSha256"] = current
            if not current:
                continue
            if not record or current != record[0]:
                row.update(state="modified", detail="已有个人文件或本地改动，已保留。")
                continue
            latest = current == _digest(tree)
            row.update(state="current" if latest else "update",
                       detail="文件已核验，新会话中确认可用性。" if latest else "部署包中有不同版本。",
                       canRestore=not record[1] or _installed(root / record[1]) == record[1])
        except Conflict as exc:
            row.update(state="blocked", detail=str(exc))
    return items, trees, records


@contextmanager
def _exclusive(root):
    # Never create a lock or data directory during inspection.
    import fcntl
    root.mkdir(mode=0o700, exist_ok=True)
    with os.fdopen(os.open(root / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _stage(path, tree):
    path.mkdir(mode=0o700)
    for name, data in tree.items():
        dest = path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    if _digest(_tree(path)) != _digest(tree):
        raise Conflict("暂存文件核验失败。")


def _apply(home, pack, root, ids, action):
    items, trees, records = _inspect(home, pack)
    for key in ids:
        row = items.get(key)
        if not row or row["category"] != "skill" or row["state"] in ("blocked", "modified"):
            raise Conflict("选择中包含不可部署、未知或用户已修改的项目。")
        if action == "restore" and not row["canRestore"]:
            raise Conflict("无法恢复，请重新检查备份及用户改动。")
    skills = home / "skills"
    skills.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as temp, ExitStack() as undo:
        tmp = Path(temp)
        changed = 0
        for key in ids:
            if action == "install" and items[key]["state"] == "current":
                continue
            target = skills / key
            old, prior = records.get(key, ["", ""])
            if items[key]["state"] == "missing":
                old = ""
            if action == "restore":
                tree = _tree(root / prior) if prior else None
                if tree and _digest(tree) != prior:
                    raise Conflict("备份核验失败。")
            else:
                tree = trees[key]
            new = tmp / (key + ".new")
            if tree is not None:
                _stage(new, tree)
            if _installed(target) != old:
                raise Conflict("技能已变化，请刷新后重试。")
            if old:
                backup = root / old
                if not _installed(backup):
                    _stage(tmp / "snapshot", _tree(target))
                    (tmp / "snapshot").rename(backup)
                if _installed(backup) != old:
                    raise Conflict("备份核验失败。")
                saved = tmp / (key + ".old")
                target.rename(saved)
                undo.callback(saved.rename, target)
                if _installed(saved) != old:
                    raise Conflict("文件发生并发变更。")
            if tree is not None:
                new.rename(target)
                undo.callback(target.rename, new)
                if _installed(target) != _digest(tree):
                    raise Conflict("安装后核验失败。")
                records[key] = [_digest(tree), old]
            else:
                del records[key]
            changed += 1
        receipt = tmp / "receipt"
        receipt.write_text(json.dumps(records, sort_keys=True), encoding="utf8")
        receipt.replace(root / "receipts.json")
        undo.pop_all()
    return changed


def _versions(pack, items):
    # Optional release metadata cannot grant write permissions. Version labels
    # attach only to known digests. Never read a user's private prompt text.
    manifest = json.loads((pack / "manifest.json").read_bytes())
    prompts = manifest.get("prompts")
    allowed = ("SOUL.md", "SYSTEM_PROMPT.md", "AGENTS.md")
    prompt_ids = [key for key in allowed if key in items and isinstance(prompts, list)
                  and "standing-context/" + key in prompts]
    for key in prompt_ids:
        items[key].update(state="preview", detail="可预览模板并单独核对差异，确认后再应用。此处版本仅代表随包模板。")
    path = pack / "catalog.json"
    if path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024 * 1024:
        try:
            catalog = json.loads(path.read_bytes())
        except (ValueError, OSError):
            catalog = {}
        if isinstance(catalog, dict) and catalog.get("schema") == 1 and isinstance(catalog.get("items"), dict):
            for key, row in items.items():
                entry = catalog["items"].get(key)
                if not isinstance(entry, dict) or entry.get("category") != row["category"]:
                    continue
                if row["sha256"] == entry.get("sha256") and isinstance(entry.get("version"), str):
                    row["version"] = entry["version"]
                history = entry.get("history")
                if "installedSha256" in row and isinstance(history, dict):
                    version = history.get(row["installedSha256"])
                    if isinstance(version, str):
                        row["installedVersion"] = version
    return dict(packVersion=manifest.get("version"), promptIDs=prompt_ids)


def run(home, body=None, *, pack=PACK):
    if body is not None:
        if (type(body) is not dict or set(body) != {"ids", "action"}
                or body["action"] not in ("install", "restore")
                or type(body["ids"]) is not list or not 1 <= len(body["ids"]) <= 100
                or any(type(i) is not str or not _SLUG.fullmatch(i) for i in body["ids"])
                or len(set(body["ids"])) != len(body["ids"])):
            raise ValueError("部署参数无效。")
    home = Path(home)
    if not home.is_dir() or home.is_symlink():
        raise Conflict("档案目录不可用。")
    with _LOCK:
        msg = "技能和模板随 Bridge 更新。查看清单不会改动档案，记忆模板仅供预览。"
        if body is not None:
            root = _directory(home / ".inkbot-deployment")
            with _exclusive(root):
                n = _apply(home, pack, root, body["ids"], body["action"])
            msg = f"已{'恢复' if body['action'] == 'restore' else '部署'} {n} 项，请在新会话核实可用性。"
        items, _, _ = _inspect(home, pack)
        return dict(items=list(items.values()), message=msg, **_versions(pack, items))
