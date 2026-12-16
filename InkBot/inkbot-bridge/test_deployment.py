"""Run with python3 -B test_deployment.py from the plugin source."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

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
        blocked = [x for x in items.values() if x["category"] == "skill" and x["state"] == "blocked"]
        self.assertEqual(len(blocked), 24)
        self.assertTrue(all("token" not in x and x["title_zh"] and x["title_en"]
                            and x["detail_zh"] and x["detail_en"] and "dependencies" in x
                            for x in blocked))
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

    def test_select_all_and_restore(self):
        inventory = d.run(self.home, pack=self.pack)
        self.assertEqual(set(inventory["promptIDs"]), set(d._TEMPLATES))
        tokens = {x["id"]: x["token"] for x in inventory["items"]
                  if x["category"] == "skill" and x["state"] != "blocked"}
        self.assertEqual(len(tokens), 4)
        body = {"action": "install", "ids": list(tokens), "tokens": tokens, "overwrite": []}
        installed = d.run(self.home, body, pack=self.pack)["items"]
        skills = [x for x in installed if x["id"] in tokens]
        self.assertTrue(all(x["state"] == "current" and x["canRestore"] and x["restoreSha256"] == ""
                            for x in skills))
        body.update(action="restore", tokens={x["id"]: x["token"] for x in skills})
        restored = d.run(self.home, body, pack=self.pack)["items"]
        self.assertEqual(sum(x["state"] == "missing" for x in restored), 4)

    def test_blocked_cannot_be_installed_or_unblocked_by_hand(self):
        forged = "0" * 64
        for body in ({"action": "install", "ids": ["inkbot-chat-cards"]},
                     {"action": "install", "ids": ["inkbot-chat-cards"],
                      "tokens": {"inkbot-chat-cards": forged}, "overwrite": []}):
            with self.assertRaises(d.Conflict):
                d.run(self.home, body, pack=self.pack)
        self.assertFalse((self.home / "skills" / "inkbot-chat-cards").exists())
        # Removing the blocked flag by hand does not clear a connector skill:
        # the deployment layer cannot verify the connector, so it stays blocked.
        index = self.pack / "manifest.json"
        manifest = json.loads(index.read_bytes())
        manifest["skills"]["inkbot-notion"]["blocked"] = None
        manifest["core_skills"].append("inkbot-notion")
        index.write_text(json.dumps(manifest, ensure_ascii=False))
        row = self.rows()["inkbot-notion"]
        self.assertEqual(row["state"], "blocked")
        self.assertIn("connector:notion", row["unmet"])
        with self.assertRaises(d.Conflict):
            self.rows("install", "inkbot-notion")

    def test_locale(self):
        en = {x["id"]: x for x in d.run(self.home, pack=self.pack, locale="en-US")["items"]}
        self.assertEqual(en[self.slug]["title"], "Research & Places")
        self.assertEqual(en["inkbot-notion"]["detail"],
                         en["inkbot-notion"]["detail_en"])
        zh = {x["id"]: x for x in d.run(self.home, {"action": "install", "ids": [self.slug],
                                                    "locale": "zh-CN"}, pack=self.pack)["items"]}
        self.assertEqual(zh[self.slug]["title"], "调研与地点搜索")
        with self.assertRaises(ValueError):
            d.run(self.home, pack=self.pack, locale="fr")

    def test_explicit_custom_override(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("personal")
        hidden = self.path.parent / ".secret"
        hidden.write_text("private-value")
        diff = d.preview(self.slug, pack=self.pack, home=self.home)["diff"]
        self.assertIn("personal", diff)
        self.assertNotIn("private-value", diff)
        self.assertNotIn(".secret", diff)
        item = self.rows()[self.slug]
        body = {"action": "install", "ids": [self.slug], "tokens": {self.slug: item["token"]}}
        with self.assertRaises(d.Conflict):
            d.run(self.home, body, pack=self.pack)
        body.update(overwrite=[self.slug])
        with self.assertRaises(ValueError):
            d.run(self.home, {k: v for k, v in body.items() if k != "tokens"}, pack=self.pack)
        self.path.write_text("edited")
        with self.assertRaises(d.Conflict):
            d.run(self.home, body, pack=self.pack)
        self.assertEqual(self.path.read_text(), "edited")
        item = self.rows()[self.slug]
        body["tokens"][self.slug] = item["token"]
        d.run(self.home, body, pack=self.pack)
        installed = self.rows()[self.slug]
        self.assertEqual(installed["restoreSha256"], item["installedSha256"])
        self.assertFalse(hidden.exists())
        with self.assertRaises(d.Conflict):
            d.run(self.home, body, pack=self.pack)
        prior = self.rows("restore", self.slug)[self.slug]
        self.assertEqual(prior["state"], "modified")
        self.assertEqual(prior["installedSha256"], item["installedSha256"])
        self.assertEqual(self.path.read_text(), "edited")
        self.assertEqual(hidden.read_text(), "private-value")
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug)

    def test_batch_conflict_before_write(self):
        other = "inkbot-shopping"
        rows = self.rows()
        ids = [self.slug, other]
        body = {"action": "install", "ids": ids, "tokens": {i: rows[i]["token"] for i in ids}}
        (self.home / "skills" / other).mkdir(parents=True)
        with self.assertRaises(d.Conflict):
            d.run(self.home, body, pack=self.pack)
        self.assertFalse(self.path.exists())

    def test_rollback_preserves_custom_skill_if_second_install_fails(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("personal")
        ids = [self.slug, "inkbot-shopping"]
        rows = self.rows()
        body = {"action": "install", "ids": ids, "overwrite": [self.slug],
                "tokens": {i: rows[i]["token"] for i in ids}}
        stage = d._stage

        def fail_second(path, tree):
            if path.name == "inkbot-shopping.new":
                raise OSError("fixture")
            stage(path, tree)

        with patch.object(d, "_stage", side_effect=fail_second), self.assertRaises(OSError):
            d.run(self.home, body, pack=self.pack)
        self.assertEqual(self.path.read_text(), "personal")
        self.assertFalse((self.home / "skills" / ids[1]).exists())
        self.assertEqual(self.rows()[self.slug]["state"], "modified")

    def test_symlinks(self):
        (self.home / "skills").symlink_to(self.pack / "skills")
        with self.assertRaises(d.Conflict):
            self.rows("install", self.slug)


if __name__ == "__main__":
    unittest.main()
