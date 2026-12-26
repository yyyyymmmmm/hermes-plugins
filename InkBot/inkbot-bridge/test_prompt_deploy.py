"""Only temporary synthetic profiles. Run under the Hermes Python runtime."""
import json
import tempfile
import unittest
from unittest.mock import patch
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

    def test_soul_upgrade(self):
        current = d._template('SOUL.md')
        self.assertIn('按需加载专业技能', current)
        old = current.replace('- 问候、复述、短翻译和无风险的简单整数四则运算在宿主规则允许时直接答，不额外查资料、调工具或汇报进度；遵守指定输出格式。复杂计算或涉及钱款、精度、统计时用工具复核。面对决策，明确目标、约束、代价和风险，给出推荐及其成立条件。\n- 时间、实时事实、机器状态、文件、Git、哈希和编码必须用相应工具核实。先查前提，按原样使用标识符和参数；缺信息先查，无法核实时说明限制，不猜。结果异常或不全时换路径核对。\n- 执行任务先确认授权范围，写入时明确关键参数，外部变更后回读原目标；汇总用程序查重、核对总数。按要求逐项验收后再报完成。复杂任务按需加载专业技能、并行处理独立步骤，避免重复读取。', '- 简单问题直接回答。面对决策，明确目标、约束、代价和风险，给出推荐及其成立条件。证据不足时说明需要什么信息才能改变判断。')
        self.assertEqual(d._sha(old), '5ff7fc670af56b3dfabd95dcf6c7db219e128458a648e0074dc32f8f5cc8b7c1')
        self.soul.write_text(old)
        row = self.view()
        self.assertEqual(row['proposed'], current)
        self.save(self.save(row), 'restore')
        self.assertEqual(self.soul.read_text(), old)
        self.soul.write_text(old + '个人偏好')
        self.assertFalse(self.view()['canApply'])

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

    def test_unmarked_template_upgrades_without_duplicating(self):
        # Synthetic old digest keeps the test valid as the current bundle evolves.
        legacy = d._LEGACY_TITLE + "\n\n旧规则"
        replacement = d._LEGACY_TITLE + "\n\n新规则"
        prompt = "自定义偏好\n" + legacy + "\n个人要求"
        self.cfg.write_text(d._config(self.cfg.read_text(), prompt))
        with patch.object(d, "_LEGACY_SHA", d._sha(legacy)), patch.object(d, "_LEGACY_SIZE", len(legacy)), \
                patch.object(d, "_template", return_value=replacement):
            before = self.view(d._SYS)
            self.assertTrue(before["canApply"], before["detail"])
            page = self.save(before)
            self.assertFalse(page["canApply"])
            self.assertEqual(page["current"].count(d._LEGACY_TITLE), 1)
            self.assertNotIn("旧规则", page["current"])
            self.assertTrue(page["current"].startswith("自定义偏好\n"))
            self.assertTrue(page["current"].endswith("\n个人要求"))
            self.assertEqual(self.save(page, "restore")["current"], prompt)

    def test_unmarked_edits_and_duplicates_block_automatic_merge(self):
        legacy = d._LEGACY_TITLE + "\n\n旧规则"
        with patch.object(d, "_LEGACY_SHA", d._sha(legacy)), patch.object(d, "_LEGACY_SIZE", len(legacy)):
            for edited in (legacy + "已编辑", legacy + "\n" + legacy, legacy.replace("旧", "改")):
                self.cfg.write_text(d._config(self.cfg.read_text(), edited))
                view = self.view(d._SYS)
                self.assertFalse(view["canApply"])
                self.assertEqual(view["current"], edited)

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
        self.assertTrue(self.view("AGENTS.md")["canApply"])
        self.cfg.write_text("terminal:\n  cwd: " + str(work))
        applied = self.save(self.view("AGENTS.md"))
        self.assertTrue(applied["managed"])
        self.save(applied, "restore")
        self.assertFalse((work / "AGENTS.md").exists())
        (work / "HERMES.md").write_text("existing")
        self.assertFalse(self.view("AGENTS.md")["canApply"])


    def test_all_templates(self):
        self.assertEqual(len(d.TEMPLATE_IDS), 10)
        for key in sorted(d.TEMPLATE_IDS - d._MEMORY):
            with self.subTest(key=key):
                page = self.view(key)
                self.assertTrue(page["canApply"], page["detail"])
                self.assertTrue(page["canReplace"])
                original = page["current"]
                merged = self.save(page)
                self.assertEqual(merged["current"], page["proposed"])
                self.assertIn(original, merged["current"])
                replaced = self.save(merged, "replace")
                self.assertEqual(replaced["current"], merged["replacement"])
                self.assertFalse(replaced["canReplace"])
                self.assertFalse(replaced["canApply"])
                self.assertNotIn("hidden_value", json.dumps(replaced))
                restored = self.save(replaced, "restore")
                self.assertEqual(restored["current"], merged["current"])
                self.assertEqual(self.save(restored, "restore")["current"], original)

    def test_native_memory(self):
        native = self.home / "memories"
        native.mkdir()
        path = native / "MEMORY.md"
        path.write_text("A\n§\nB\n")
        first = self.view("MEMORY.md")
        self.assertEqual(first["memoryEntries"], ["A","B"])
        with self.assertRaises(ValueError):
            self.save(first, "replace", entryIndex=1, memoryText="C")
        saved = self.save(first, "replace", entryIndex=1, memoryText="C", confirmMemory=True)
        self.assertEqual(path.read_text(), "A\n§\nC")
        with self.assertRaises(d.Conflict):
            self.save(first, memoryText="stale")
        with self.assertRaises(ValueError):
            self.save(saved, "restore")
        self.save(saved, "restore", confirmMemory=True)
        self.assertEqual(path.read_text(), "A\n§\nB\n")
        for bad in ("", "A", "X\n§\nY", "M" * 5000, first["memoryTemplate"]):
            with self.assertRaises(d.Conflict):
                self.save(first, memoryText=bad)
        path.write_text("edited")
        with self.assertRaises(d.Conflict):
            self.save(first, memoryText="new")
        self.assertFalse((self.home / "workspace").exists())

    def test_memory_disabled(self):
        self.cfg.write_text("memory:\n  memory_enabled: false\n")
        self.assertFalse(self.view("MEMORY.md")["canApply"])

    def test_backup_failure_rolls_back(self):
        before = self.soul.read_bytes()
        replace = d._replace

        def fail_receipt(path, expected, value):
            if path.name.endswith(".json"):
                raise OSError("simulated disk failure")
            replace(path, expected, value)

        with patch.object(d, "_replace", fail_receipt), self.assertRaises(OSError):
            self.save(self.view(), "replace")
        self.assertEqual(self.soul.read_bytes(), before)

    def test_nested_symlink(self):
        (self.home / "memories").symlink_to(self.home)
        page = self.view("memory/people/INDEX.md")
        self.assertFalse(page["canApply"])
        self.assertFalse(page["canReplace"])
        self.assertFalse(page["canRestore"])


if __name__ == "__main__":
    unittest.main()
