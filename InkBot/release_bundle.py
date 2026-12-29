"""Package only the reviewed components. This tool never publishes or touches a live gateway."""
import argparse
import hashlib
import json
import re
import stat
import subprocess
import zipfile
from pathlib import Path
from suite_version import version
from build_catalog import ROOT, PLUGINS, INDEPENDENT, build, files

OPTIONAL = ("auto-titler", "codex-connection-reuse", "gateway-skills-fastpath", "macos-pipe-compat")


def compare(old, current):
    if old["schema"] != current["schema"]:
        raise ValueError("Unsupported catalog migration")
    for name in (*PLUGINS, *INDEPENDENT):
        group = "plugins" if name in PLUGINS else "optionalPlugins"
        after = current[group][name]
        if group == "optionalPlugins" and name not in old.get(group, {}):
            continue
        before = old[group][name]
        left, right = version(before["version"]), version(after["version"])
        if right < left:
            raise ValueError("Plugin downgrade: " + name)
        if right == left and before["sha256"] != after["sha256"]:
            raise ValueError("Changed plugin requires a new version: " + name)
    if version(current["packVersion"]) < version(old["packVersion"]):
        raise ValueError("Template pack downgrade")


def publication(catalog, name, digest, commit=None):
    """Online clients require the immutable source commit. Offline manifests cannot authorize a download."""
    bundle = catalog["suiteVersion"]
    version(bundle)
    if (catalog.get("schema") != 1 or set(catalog["plugins"]) != set(PLUGINS)
            or not all(row["version"] == bundle for row in catalog["plugins"].values())
            or name != f"InkBot-Hermes-Plugins-{bundle}.zip" or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("Invalid release data")
    if set(catalog.get("optionalPlugins", {})) != set(INDEPENDENT):
        raise ValueError("Missing or unexpected independent plugin")
    for row in catalog["optionalPlugins"].values():
        version(row["version"])
        if not re.fullmatch("[0-9a-f]{64}", row["sha256"]):
            raise ValueError("Invalid independent plugin digest")
    doc = dict(catalog, tag="inkbot-plugins-v" + bundle, archive=name, sha256=digest)
    if commit is not None:
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise ValueError("Expected the full release commit")
        doc["commit"] = commit
    return doc


def source_commit(parent, snapshot):
    """The online release must be made from the matching tree, including generated files."""
    def git(*args):
        return subprocess.check_output(["git", "-C", str(parent), *args])
    revision = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != parent.resolve():
        raise ValueError("Make the release in the plugin repository")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Commit and review all changes before publishing")
    tracked = set(git("ls-files", "-z").decode().split("\0"))
    if not snapshot.keys() <= tracked:
        raise ValueError("Untracked release input")
    return revision


def assemble(previous, output, *, online=False):
    bundle = json.loads((ROOT / "bundle.json").read_bytes())["version"]
    if previous.parent.parent.resolve() == ROOT.parent.resolve():
        raise ValueError("Use the catalog from the previous published release")
    prior = json.loads(previous.read_bytes())
    if version(bundle) <= version(prior.get("suiteVersion", "0.0.0")):
        raise ValueError("Bundle must advance")
    catalog = build(check=True, previous=prior)
    compare(prior, catalog)
    parent = ROOT.parent
    paths = [parent / "README.md"]
    for folder in ("InkBot", *OPTIONAL):
        tree = parent / folder
        if tree.is_symlink() or not tree.is_dir():
            raise ValueError(folder)
        paths.extend(tree / name for name in files(tree))
    snapshot = {}
    for file in sorted(paths):
        name = file.relative_to(parent).as_posix()
        if (file.is_symlink() or any(part.startswith(".") for part in file.relative_to(parent).parts)
                or file.suffix.lower() in {".p8", ".db", ".sqlite", ".pem", ".key", ".p12", ".mobileprovision", ".log", ".zip"}):
            raise ValueError("Unexpected release file: " + name)
        snapshot[name] = (file.read_bytes(), bool(file.stat().st_mode & 0o111))
    if build(check=True) != catalog:
        raise ValueError("Source changed during packaging")
    commit = source_commit(parent, snapshot) if online else None
    manifest = output / ("InkBot-Release.json" if online else f"InkBot-Local-{bundle}.json")
    if manifest.exists():
        raise FileExistsError(manifest)
    output.mkdir(parents=True, exist_ok=True)
    target = output / ("InkBot-Hermes-Plugins-" + bundle + ".zip")
    checksum = target.with_suffix(".zip.sha256")
    if checksum.exists() or target.exists():
        raise FileExistsError(target)
    with zipfile.ZipFile(target, "x") as archive:
        for name, (body, executable) in snapshot.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(entry, body, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or any(archive.read(k) != v[0] for k,v in snapshot.items()):
            raise ValueError("Archive verification failed")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    checksum.write_text(digest + "  " + target.name + "\n", encoding="utf8")
    with manifest.open("x", encoding="utf8") as f:
        json.dump(publication(catalog, target.name, digest, commit), f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")
    print("Tag: inkbot-plugins-v" + bundle)
    print(target.name, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous-catalog", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--online", action="store_true", help="Bind the latest release manifest to a clean, committed Git checkout")
    args = parser.parse_args()
    assemble(args.previous_catalog, args.output, online=args.online)