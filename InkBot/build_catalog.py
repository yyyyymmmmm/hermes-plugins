"""Build deterministic per-component versions. Run after preparing the final bundled pack.
python3 -B build_catalog.py [--check]  (no network, no user profile access).
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGINS = ("inkbot-bridge", "inkbot-browser", "inkbot-proactive", "inkbot-screen")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(files):
    return sha(json.dumps(files, sort_keys=True).encode())


def build_items(manifest, previous):
    skills, hashes = {}, {}
    for path, checksum in sorted(manifest["files"].items()):
        category, name = path.split("/", 1)
        if category == "skills":
            slug, rel = name.split("/", 1)
            skills.setdefault(slug, {})[rel] = checksum
        elif category == "standing-context" and name.endswith(".md"):
            kind = "memory" if name.startswith(("memory/", "MEMORY.", "INBOX.")) else "prompt"
            hashes[name] = (kind, checksum)
    for slug, tree in skills.items():
        if "SKILL.md" not in tree:
            raise ValueError("Missing SKILL.md: " + slug)
        hashes[slug] = ("skill", digest(tree))
    result = {}
    for key, (category, checksum) in hashes.items():
        old = previous.get(key, {})
        history = dict(old.get("history", {}))
        version = old.get("version", "1.0.0")
        if old and old["sha256"] != checksum:
            prefix, patch = version.rsplit(".", 1)
            version = prefix + "." + str(int(patch) + 1)
        history[checksum] = version
        result[key] = dict(version=version, sha256=checksum, category=category, history=history)
    return result


def files(path, exclude=()):
    out = {}
    for p in sorted(path.rglob("*")):
        name = p.relative_to(path)
        if (name.as_posix() in exclude or p.suffix == ".pyc" or
                set(name.parts) & {".DS_Store", ".git", "__pycache__", ".pytest_cache", ".build"}):
            continue
        if p.is_symlink():
            raise ValueError("Link in release: " + str(name))
        if p.is_file():
            out[name.as_posix()] = sha(p.read_bytes())
    return out


def encode(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def build(root=ROOT, check=False):
    path = root / "catalog.json"
    old = json.loads(path.read_bytes()) if path.exists() else {}
    pack = root / "inkbot-bridge/inkbot_pack"
    manifest = json.loads((pack / "manifest.json").read_bytes())
    actual = {group + "/" + name: checksum for group in ("skills", "standing-context")
              for name, checksum in files(pack / group).items()}
    if manifest["files"] != actual:
        raise ValueError("Bundled pack differs from its manifest")
    items = build_items(manifest, old.get("items", {}))
    kit = dict(schema=1, packVersion=manifest["version"], items=items)
    bundled = encode(kit)
    plugins = {}
    for slug in PLUGINS:
        folder = root / slug
        text = (folder / "plugin.yaml").read_text(encoding="utf8")
        def field(key):
            return re.search(r"^" + key + r""":\s*["']?([a-z0-9.-]+)["']?\s*$""", text, re.M).group(1)
        if field("name") != slug:
            raise ValueError("Incorrect plugin name: " + slug)
        tree = files(folder, ("inkbot_pack/catalog.json",))
        if slug == "inkbot-bridge":
            tree["inkbot_pack/catalog.json"] = sha(bundled)
        plugins[slug] = dict(version=field("version"), sha256=digest(tree))
    catalog = dict(kit, plugins=plugins)
    for p, data in ((pack / "catalog.json", bundled), (path, encode(catalog))):
        if p.exists() and p.read_bytes() == data:
            continue
        if check:
            raise ValueError("Rebuild required: " + str(p))
        tmp = p.with_suffix(".json.tmp")
        tmp.write_bytes(data)
        tmp.replace(p)
    return catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    result = build(check=parser.parse_args().check)
    print("Pack", result["packVersion"], len(result["items"]), "items")
    for key, row in result["plugins"].items():
        print(key, row["version"], row["sha256"][:12])
