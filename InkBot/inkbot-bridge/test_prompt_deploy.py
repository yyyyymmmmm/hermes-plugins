"""Only temporary synthetic profiles. Run under the Hermes Python runtime."""
import json
import tempfile
import unittest
from pathlib import Path
import prompt_deploy as d


class PromptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.soul = self.home / "SOUL.md"
        self.soul.write_text("# Demo\n自定义名称和个人偏好。")
        self.cfg = self.home / "config.yaml"
        self.cfg.write_text("# Comment\nagent:\n  system_prompt: 旧提示\nother: hidden_value\n")

    def view(self, key="SOUL.md"):
        return d.preview(self.home, "default", key)

    def save(self, row, action="apply", **extras):
        body = dict(id=row["id"], profile="default", action=action, digest=row["digest"], confirmed=True)
        body.update(extras)
        return d.apply(self.home, "default", body)

    def test_identity(self):
        original = self.soul.read_bytes()
        row = self.view()
        self.assertTrue(row["proposed"].startswith(original.decode()))
        applied = self.save(row)
        self.assertTrue(applied["managed"])
        self.assertFalse(applied["canApply"])
        self.assertTrue(applied["canRestore"])
        self.save(applied, "restore")
        self.assertEqual(self.soul.read_bytes(), original)

    def test_stale(self):
        row = self.view()
        for extra in [dict(profile="other"), dict(confirmed=1), dict(extra="bad")]:
            with self.assertRaises(ValueError):
                self.save(row, **extra)
        self.soul.write_text("changed")
        with self.assertRaises(d.Conflict):
            self.save(row)
        saved = self.save(self.view())
        self.soul.write_text("changed again")
        with self.assertRaises(d.Conflict):
            self.save(saved, "restore")
        self.assertFalse(self.view()["canRestore"])

    def test_system(self):
        original = self.cfg.read_bytes()
        row = self.view("SYSTEM_PROMPT.md")
        self.assertTrue(row["canApply"], row["detail"])
        applied = self.save(row)
        self.assertTrue(applied["managed"])
        self.assertNotIn("hidden_value", json.dumps(applied))
        self.assertIn("# Comment", self.cfg.read_text())
        self.save(applied, "restore")
        self.assertEqual(self.cfg.read_bytes(), original)

    def test_unsafe(self):
        for text in ("display:\n  personality: happy", "agent: &a {}\nother: *a", "agent: {}\nagent: {}"):
            self.cfg.write_text(text)
            self.assertFalse(self.view("SYSTEM_PROMPT.md")["canApply"])
        self.soul.unlink()
        self.soul.symlink_to(self.cfg)
        self.assertFalse(self.view()["canApply"])
        with self.assertRaises(ValueError):
            self.view("../config.yaml")

    def test_workspace(self):
        work = self.home / "workspace"
        work.mkdir()
        self.assertFalse(self.view("AGENTS.md")["canApply"])
        self.cfg.write_text("terminal:\n  cwd: " + str(work))
        applied = self.save(self.view("AGENTS.md"))
        self.assertTrue(applied["managed"])
        self.save(applied, "restore")
        self.assertFalse((work / "AGENTS.md").exists())
        (work / "HERMES.md").write_text("existing")
        self.assertFalse(self.view("AGENTS.md")["canApply"])


if __name__ == "__main__":
    unittest.main()
