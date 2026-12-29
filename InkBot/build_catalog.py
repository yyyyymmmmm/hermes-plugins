"""Build deterministic per-component versions. Run after preparing the final bundled pack.
python3 -B build_catalog.py [--check]  (no network, no user profile access).
"""
import argparse
import suite_version
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGINS = ("inkbot-bridge", "inkbot-browser", "inkbot-proactive", "inkbot-screen")


# Kept outside plugins: older gateway updaters require exactly four entries.
INDEPENDENT = ("inkbot-routes",)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(files):
    return sha(json.dumps(files, sort_keys=True).encode())


def build_items(manifest, previous, reset=False):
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
        if reset:
            # 0.1.0 reset (new product, no installed base): every item starts
            # at 0.1.0 and pre-reset history is dropped.
            history, version = {}, "0.1.0"
        else:
            history = dict(old.get("history", {}))
            version = old.get("version", "0.1.0")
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


def build(root=ROOT, check=False, previous=None):
    suite = (json.loads((root / "bundle.json").read_bytes())["version"]
             if (root / "bundle.json").is_file() else None)
    path = root / "catalog.json"
    old = json.loads(path.read_bytes()) if path.exists() else {}
    pack = root / "inkbot-bridge/inkbot_pack"
    manifest = json.loads((pack / "manifest.json").read_bytes())
    actual = {group + "/" + name: checksum for group in ("skills", "standing-context")
              for name, checksum in files(pack / group).items()}
    if manifest["files"] != actual:
        raise ValueError("Bundled pack differs from its manifest")
    bundled_old = {}
    if (pack / "catalog.json").exists():
        try:
            bundled_old = json.loads((pack / "catalog.json").read_bytes())
        except ValueError:
            bundled_old = {}
    items = build_items(manifest, bundled_old.get("items", old.get("items", {})),
                        reset=manifest["version"] == "0.1.0"
                        and bundled_old.get("packVersion", old.get("packVersion")) != "0.1.0")
    kit = dict(schema=1, packVersion=manifest["version"], items=items)
    bundled = encode(kit)
    plugins, independent = {}, {}
    for slug in (*PLUGINS, *INDEPENDENT) if suite else PLUGINS:
        folder = root / slug
        text = (folder / "plugin.yaml").read_text(encoding="utf8")
        def field(key):
            return re.search(r"^" + key + r""":\s*["']?([a-z0-9.-]+)["']?\s*$""", text, re.M).group(1)
        if field("name") != slug:
            raise ValueError("Incorrect plugin name: " + slug)
        # Metadata in the host, dashboard and published catalog must agree.
        version = field("version")
        if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
            raise ValueError("Expected a stable plugin version: " + slug)
        if slug in INDEPENDENT:
            if not (folder / "__init__.py").is_file():
                raise ValueError("Missing entry point: " + slug)
            independent[slug] = dict(version=version, sha256=digest(files(folder)))
            continue
        panel = json.loads((folder / "dashboard/manifest.json").read_bytes())
        if panel.get("name") != slug or panel.get("version") != version:
            raise ValueError("Dashboard name/version mismatch: " + slug)
        if suite:
            if version != suite or any((folder / key).read_bytes() != data
                                       for key, data in suite_version.metadata(folder, suite)):
                raise ValueError("Run build_catalog.py --sync with the prior catalog: " + slug)
        tree = files(folder, ("inkbot_pack/catalog.json",))
        if slug == "inkbot-bridge":
            tree["inkbot_pack/catalog.json"] = sha(bundled)
        plugins[slug] = dict(version=version, sha256=digest(tree))
        if suite:
            base = previous if previous is not None else old
            prior = base.get("plugins", {}).get(slug)
            plugins[slug]["changedIn"] = suite_version.required(folder, tree, prior, suite, digest, sha)
    # Single source of truth: per-item versions/hashes live only in the bundled
    # pack catalog; the root catalog carries plugin hashes and points at it.
    catalog = dict(schema=1, packVersion=manifest["version"], plugins=plugins,
                   pack_catalog="inkbot-bridge/inkbot_pack/catalog.json")
    if suite:
        catalog["suiteVersion"] = suite
        catalog["optionalPlugins"] = independent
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
    parser.add_argument("--sync", type=Path, metavar="PREVIOUS_RELEASE_CATALOG")
    args = parser.parse_args()
    if args.sync and args.check:
        parser.error("--check cannot update files")
    previous = None
    if args.sync:
        previous = json.loads(args.sync.read_bytes())
        if not (ROOT / "bundle.json").exists() or previous.get("schema") != 1 or not set(PLUGINS).issubset(previous.get("plugins", {})):
            raise ValueError("Missing bundle version or previous release")
        suite_version.sync(ROOT, PLUGINS)
    result = build(check=args.check, previous=previous)
    print("Pack", result["packVersion"], result["pack_catalog"])
    for key, row in {**result["plugins"], **result.get("optionalPlugins", {})}.items():
        print(key, row["version"], row["sha256"][:12])