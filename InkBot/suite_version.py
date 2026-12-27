"""Generate Hermes host metadata from a single reviewed suite version."""
import json
import re
from pathlib import Path

# Only these fields are release metadata. Do not rewrite examples, requirements,
# the separate desktop helper binary, protocol versions, or user template history.
FIELDS = {
    "plugin.yaml": r'(?m)^(version: ")[^"]+(")$',
    "dashboard/manifest.json": r'(?m)^(  "version": ")[^"]+(",?)$',
}
RUNTIME = {
    "inkbot-browser": ("dashboard/plugin_api.py", r'(?m)^(VERSION = ")[^"]+(")'),
    "inkbot-proactive": ("policy.py", r'(?m)^(BETA_VERSION = ")[^"]+(")'),
}


def version(text):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", text):
        raise ValueError("Expected a stable version")
    return tuple(map(int, text.split(".")))


def metadata(folder, number):
    version(number)
    fields = dict(FIELDS)
    if folder.name in RUNTIME:
        file, pattern = RUNTIME[folder.name]
        fields[file] = pattern
    for name, pattern in fields.items():
        raw = (folder / name).read_bytes()
        updated, count = re.subn(pattern, lambda m: m[1] + number + m[2], raw.decode())
        if count != 1:
            raise ValueError("Missing or duplicate version in " + str(folder / name))
        yield name, updated.encode()


def required(folder, tree, prior, number, digest, sha):
    """Reconstruct the tree at the previous stamp. No code changes means no update."""
    if not prior:
        return number
    old = prior["version"]
    if version(old) > version(number):
        raise ValueError("Cannot downgrade " + folder.name)
    comparable = dict(tree)
    for name, data in metadata(folder, old):
        comparable[name] = sha(data)
    if digest(comparable) != prior["sha256"]:
        return number
    return prior.get("changedIn", old)


def sync(root, names):
    suite = json.loads((root / "bundle.json").read_bytes())["version"]
    changes = {}
    for slug in names:
        folder = root / slug
        for name, data in metadata(folder, suite):
            path = folder / name
            if path.read_bytes() != data:
                changes[path] = data
    for path, data in changes.items():
        path.write_bytes(data)
