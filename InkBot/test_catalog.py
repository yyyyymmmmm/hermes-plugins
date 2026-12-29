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

    def test_local_and_online_manifests_cannot_be_confused(self):
        from release_bundle import publication
        current = build(check=True)
        version = current["suiteVersion"]
        archive = f"InkBot-Hermes-Plugins-{version}.zip"
        self.assertNotIn("commit", publication(current, archive, "d" * 64))
        public = publication(current, archive, "d" * 64, "a" * 40)
        self.assertEqual(public["tag"], "inkbot-plugins-v" + version)
        self.assertEqual(public["commit"], "a" * 40)
        with self.assertRaises(ValueError):
            publication(current, archive, "d" * 64, "main")
        with self.assertRaises(ValueError):
            publication(current, "different.zip", "d" * 64, "a" * 40)

    def test_routes_are_independent_of_the_strict_four_plugin_updater(self):
        from release_bundle import compare, publication
        from build_catalog import digest, files
        current = build(check=True)
        self.assertEqual(set(current["plugins"]), {"inkbot-bridge", "inkbot-browser", "inkbot-proactive", "inkbot-screen"})
        row = current["optionalPlugins"]["inkbot-routes"]
        self.assertEqual(row["sha256"], digest(files(ROOT / "inkbot-routes")))
        legacy = dict(current)
        del legacy["optionalPlugins"]
        compare(legacy, current)
        old = json.loads(json.dumps(current))
        old["optionalPlugins"]["inkbot-routes"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            compare(old, current)
        archive = f'InkBot-Hermes-Plugins-{current["suiteVersion"]}.zip'
        with self.assertRaises(ValueError):
            publication(legacy, archive, "d" * 64)

    def test_release_rejects_drift_and_rollback(self):
        from release_bundle import compare, version
        old = build(check=True)
        current = json.loads(json.dumps(old))
        compare(old, current)
        row = current["plugins"]["inkbot-bridge"]
        row["sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "requires a new version"):
            compare(old, current)
        row["version"] = "0.0.1"
        with self.assertRaisesRegex(ValueError, "downgrade"):
            compare(old, current)
        row["version"] = "1.0.0"
        compare(old, current)
        self.assertGreater(version("0.1.10"), version("0.1.9"))
        with self.assertRaises(ValueError):
            version("1.0.0-rc1")

    def test_one_version_drives_four_plugins_without_phantom_updates(self):
        from suite_version import sync
        from build_catalog import PLUGINS
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            previous = build(check=True)
            for name in (*PLUGINS, "inkbot-routes"):
                shutil.copytree(ROOT / name, root / name)
            (root / "bundle.json").write_text('{"version":"23.0.0"}')
            (root / "inkbot-bridge" / "sample.py").write_text("pass")
            sync(root, PLUGINS)
            updated = build(root, previous=previous)
            self.assertEqual(updated, build(root, check=True, previous=previous))
            self.assertEqual(updated["suiteVersion"], "23.0.0")
            self.assertEqual(updated["optionalPlugins"], previous["optionalPlugins"])
            for key, item in updated["plugins"].items():
                self.assertEqual(item["version"], "23.0.0")
                required = "23.0.0" if key == "inkbot-bridge" else previous["plugins"][key]["changedIn"]
                self.assertEqual(item["changedIn"], required)
            (root / "bundle.json").write_text('{"version":"23.0.1"}')
            sync(root, PLUGINS)
            next_release = build(root, previous=updated)
            self.assertEqual(next_release["plugins"]["inkbot-bridge"]["changedIn"], "23.0.0")
            manifest = root / "inkbot-bridge/dashboard/manifest.json"
            manifest.write_text(manifest.read_text().replace("23.0.1", "23.0.0"))
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build(root, check=True)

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