"""Run with python3 -B test_deployment.py from the plugin source."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import deployment as d


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "test"
        self.home.mkdir()
        self.pack = Path(tmp.name) / "pack"
        shutil.copytree(d.PACK, self.pack)
        self.slug = "inkbot-wide-research"
        self.path = self.home / "skills" / self.slug / "SKILL.md"

    def rows(self, action=None, *ids):
        body = {"action": action, "ids": list(ids)} if action else None
        return {x["id"]: x for x in d.run(self.home, body, pack=self.pack)["items"]}

    def test_read_only_and_preview(self):
        (self.home / "SOUL.md").write_text("private")
        items = self.rows()
        self.assertEqual(len(items), 38)
        self.assertEqual(sum(x["state"] == "missing" for x in items.values()), 4)
        self.assertEqual(set(self.home.iterdir()), {self.home / "SOUL.md"})
        for key in ("SOUL.md", self.slug):
            self.assertNotEqual(d.preview(key, pack=self.pack)["content"], "private")
        with self.assertRaises(ValueError):
            d.preview("../test/SOUL.md", pack=self.pack)

    def test_blocked_and_unmanaged(self):
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug, "inkbot-chat-cards")
        self.assertFalse(self.path.exists())
        for ids in (["SOUL.md"], [self.slug, self.slug], [], ["../x"], [1]):
            with self.assertRaises(ValueError):
                self.rows("install", *ids)
        self.path.parent.mkdir(parents=True)
        self.path.write_text("existing")
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug)
        self.assertEqual(self.path.read_text(), "existing")

    def test_install_restore_and_edits(self):
        self.assertEqual(self.rows("install", self.slug)[self.slug]["state"], "current")
        self.assertEqual(self.rows("restore", self.slug)[self.slug]["state"], "missing")
        self.rows("install", self.slug)
        self.path.write_text("custom")
        self.assertEqual(self.rows()[self.slug]["state"], "modified")
        for action in ("install", "restore"):
            with self.assertRaises(d.Conflict):
                self.rows(action, self.slug)
        self.assertEqual(self.path.read_text(), "custom")

    def test_update_backup_and_integrity(self):
        self.rows("install", self.slug)
        previous = self.path.read_bytes()
        rel = "skills/" + self.slug + "/SKILL.md"
        (self.pack / rel).write_bytes(previous + b"\n")
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug)
        index = self.pack / "manifest.json"
        manifest = json.loads(index.read_bytes())
        manifest["files"][rel] = d._sha((self.pack / rel).read_bytes())
        index.write_text(json.dumps(manifest))
        self.assertEqual(self.rows()[self.slug]["state"], "update")
        self.rows("install", self.slug)
        self.assertNotEqual(self.path.read_bytes(), previous)
        self.rows("restore", self.slug)
        self.assertEqual(self.path.read_bytes(), previous)

    def test_symlinks(self):
        (self.home / "skills").symlink_to(self.pack / "skills")
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug)


if __name__ == "__main__":
    unittest.main()
