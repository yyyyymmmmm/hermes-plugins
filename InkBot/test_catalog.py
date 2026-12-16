"""Offline tests for content versions and profile-safe version reporting."""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from build_catalog import ROOT, build, build_items, sha

spec = importlib.util.spec_from_file_location("catalog_deployment", ROOT / "inkbot-bridge/deployment.py")
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)


class CatalogTests(unittest.TestCase):
    def test_changes_are_independent(self):
        files = {"skills/inkbot-demo/SKILL.md": sha(b"hello"),
                 "skills/inkbot-demo/references/guide.md": sha(b"guide"),
                 "standing-context/SOUL.md": sha(b"user"),
                 "standing-context/MEMORY.md": sha(b"memory")}
        old = build_items({"files": files}, {})
        files["skills/inkbot-demo/references/guide.md"] = sha(b"new")
        new = build_items({"files": files}, old)
        self.assertEqual(new["inkbot-demo"]["version"], "0.1.1")
        self.assertEqual(new["SOUL.md"], old["SOUL.md"])
        self.assertEqual(new["MEMORY.md"], old["MEMORY.md"])
        self.assertEqual(new, build_items({"files": files, "version": "3.1.0"}, new))
        files["standing-context/SOUL.md"] = sha(b"update")
        last = build_items({"files": files}, new)
        self.assertEqual(last["SOUL.md"]["version"], "0.1.1")
        self.assertEqual(last["inkbot-demo"], new["inkbot-demo"])

    def test_pack_metadata_and_installed_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            pack = Path(tmp) / "pack"
            shutil.copytree(deployment.PACK, pack)
            (home / "SOUL.md").write_text("private content")
            slug = "inkbot-wide-research"
            report = deployment.run(home, {"action": "install", "ids": [slug]}, pack=pack)
            by_id = {item["id"]: item for item in report["items"]}
            self.assertEqual(by_id[slug]["version"], by_id[slug]["installedVersion"])
            self.assertEqual(by_id[slug]["sha256"], by_id[slug]["installedSha256"])
            self.assertNotIn("installedSha256", by_id["SOUL.md"])
            self.assertNotIn(sha(b"private content"), json.dumps(report))
            manifest = pack / "manifest.json"
            data = json.loads(manifest.read_bytes())
            self.assertEqual(report["packVersion"], data["version"])
            data["prompts"] = ["standing-context/SOUL.md", "standing-context/MEMORY.md", "bad"]
            manifest.write_text(json.dumps(data))
            self.assertCountEqual(deployment.run(home, pack=pack)["promptIDs"], ["SOUL.md", "MEMORY.md"])
            del data["prompts"]
            manifest.write_text(json.dumps(data))
            self.assertEqual(deployment.run(home, pack=pack)["promptIDs"], [])
            (home / "skills" / slug / "SKILL.md").write_text("custom")
            custom = next(row for row in deployment.run(home, pack=pack)["items"] if row["id"] == slug)
            self.assertEqual(custom["state"], "modified")
            self.assertNotIn("installedVersion", custom)
            self.assertNotEqual(custom["sha256"], custom["installedSha256"])

    def test_no_shared_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("inkbot-bridge", "inkbot-proactive", "inkbot-browser", "inkbot-screen"):
                shutil.copytree(ROOT / name, root / name)
            initial = build(root)
            self.assertEqual(initial, build(root, check=True))
            (root / "inkbot-browser" / "sample.py").write_text("pass")
            with self.assertRaises(ValueError):
                build(root, check=True)
            changed = build(root)
            self.assertNotEqual(initial["plugins"]["inkbot-browser"], changed["plugins"]["inkbot-browser"])
            for name in ("inkbot-bridge", "inkbot-proactive", "inkbot-screen"):
                self.assertEqual(initial["plugins"][name], changed["plugins"][name])
            self.assertNotIn("items", initial)
            self.assertEqual(initial["pack_catalog"], changed["pack_catalog"])


if __name__ == "__main__":
    unittest.main()
