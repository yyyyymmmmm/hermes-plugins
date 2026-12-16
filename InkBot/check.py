"""Check the four packages in a disposable Hermes home, without enabling them."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
NAMES = ["Bridge", "Browser", "Proactive", "Screen"]


@contextmanager
def disposable_home():
    temp = tempfile.mkdtemp(prefix="inkbot-test-")
    try:
        yield temp
    finally:
        # A Hermes worker can finish writing its cache just as cleanup starts.
        for attempt in range(6):
            try:
                shutil.rmtree(temp)
                break
            except FileNotFoundError:
                if not os.path.exists(temp):
                    break
                if attempt == 5:
                    raise
            except OSError as exc:
                if exc.errno != errno.ENOTEMPTY or attempt == 5:
                    raise
            time.sleep(0.1 * (attempt + 1))


def main():
    cli = shutil.which("hermes")
    if not cli:
        raise SystemExit("Hermes CLI required")
    with disposable_home() as temp:
        plugins = Path(temp) / "hermes" / "plugins"
        plugins.mkdir(parents=True)
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
        env.update(HOME=temp, HERMES_HOME=str(plugins.parent), COLUMNS="220", NO_COLOR="1")
        def run(*args):
            return subprocess.run([cli,"plugins", *args], cwd=temp, env=env,
                                  text=True, capture_output=True, timeout=120)
        ids = {"inkbot-" + n.lower(): "InkBot-" + n for n in NAMES}
        if {p.parent.name for p in ROOT.glob("*/plugin.yaml")} != set(ids):
            raise SystemExit("Unexpected plugin set")
        for slug in ids:
            shutil.copytree(ROOT / slug, plugins / slug, ignore=shutil.ignore_patterns(
                ".build", ".git", "__pycache__", ".pytest_cache", "*.pyc", ".DS_Store"))
        found = run("list")
        if found.returncode:
            raise SystemExit(found.stderr)
        ok = True
        for slug, label in ids.items():
            base = plugins / slug
            manifest = json.loads((base / "dashboard/manifest.json").read_text())
            rows = [row for row in found.stdout.splitlines() if slug in row]
            matching = len(rows) == 1 and manifest["version"] in rows[0] and manifest["name"] == slug and manifest["label"] == label
            result = run("validate", "--json", str(base))
            if not result.stdout:
                raise SystemExit(result.stderr)
            report = json.loads(result.stdout)
            passed = matching and result.returncode == 0 and report["ok"]
            ok &= passed
            print(slug, manifest["version"], "PASS" if passed else "FAIL", len(report["checks"]),
                  "checks,", len(report.get("warnings", [])), "warnings", flush=True)
            for check in report["checks"]:
                if not check["ok"]:
                    print(check)
            for warning in report.get("warnings", []):
                print(" ", warning[:115])
        if not ok:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
