"""Check the five packages in a disposable Hermes home, without enabling them."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from build_catalog import build

ROOT = Path(__file__).resolve().parent
LABELS = {
    "inkbot-bridge": "手机互联",
    "inkbot-browser": "浏览器",
    "inkbot-proactive": "主动提醒",
    "inkbot-screen": "屏幕共享",
}


def main():
    catalog = build(check=True)
    cli = shutil.which("hermes")
    if not cli:
        raise SystemExit("Hermes CLI required")
    with tempfile.TemporaryDirectory(prefix="inkbot-test-") as temp:
        plugins = Path(temp) / "hermes" / "plugins"
        plugins.mkdir(parents=True)
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
        # Validation must not start the host's default-plugin installer. It can
        # outlive the CLI and recreate the disposable cache during cleanup.
        env.update(HOME=temp, HERMES_HOME=str(plugins.parent), COLUMNS="220", NO_COLOR="1",
                   HERMES_DISABLE_LAZY_INSTALLS="1")
        def run(*args):
            return subprocess.run([cli,"plugins", *args], cwd=temp, env=env,
                                  text=True, capture_output=True, timeout=120)
        ids = {**LABELS, **dict.fromkeys(catalog["optionalPlugins"])}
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
            manifest = (json.loads((base / "dashboard/manifest.json").read_text()) if label
                        else catalog["optionalPlugins"][slug])
            rows = [row for row in found.stdout.splitlines() if slug in row]
            matching = len(rows) == 1 and manifest["version"] in rows[0]
            if label:
                matching &= manifest["name"] == slug and manifest["label"] == label
            else:
                doctor = run("doctor", str(base), "--ci")
                matching &= doctor.returncode == 0
                if doctor.returncode:
                    print(doctor.stdout, doctor.stderr)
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