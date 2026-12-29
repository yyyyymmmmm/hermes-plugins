"""Run with unittest; INKBOT_PREVIOUS_PACK may point at an intact 0.1.1 pack."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deployment
import prompt_deploy as prompts


class PackUpgradeTests(unittest.TestCase):
    keys = ('SOUL.md', 'SYSTEM_PROMPT.md', 'AGENTS.md', 'IDENTITY.md', 'deliverables/README.md')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.cfg = self.home / 'config.yaml'
        self.cfg.write_text('# keep\nagent: {}\n')

    def view(self, key):
        return prompts.preview(self.home, 'default', key)

    def save(self, row, action='apply'):
        return prompts.apply(self.home, 'default', dict(id=row['id'], profile='default',
                             action=action, confirmed=True, digest=row['digest']))

    def test_pack(self):
        listing = deployment.run(self.home)
        self.assertEqual(listing['packVersion'], '0.1.2')
        catalog = json.loads((prompts.PACK / 'catalog.json').read_text())
        self.assertEqual(catalog['packVersion'], listing['packVersion'])
        for key in prompts.TEMPLATE_IDS:
            text = prompts._template(key)
            entry = catalog['items'][key]
            self.assertEqual(entry['sha256'], hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(entry['history'][entry['sha256']], entry['version'])
        self.assertEqual(catalog['items']['SOUL.md']['history'][
            'd3ff7e815f5f245155ecc860ed5d6de492d5ddd560bf67691ea4bddcc01a4b99'], '0.1.1')

    def test_install_repeat_restore(self):
        for key in self.keys:
            with self.subTest(key=key):
                before = self.view(key)
                self.assertTrue(before['canApply'], before['detail'])
                saved = self.save(before)
                self.assertIn(prompts._template(key), saved['current'])
                self.assertFalse(self.view(key)['canApply'])
                with self.assertRaises(prompts.Conflict):
                    self.save(before)
                self.assertEqual(self.save(saved, 'restore')['current'], before['current'])
        self.assertEqual(self.cfg.read_text(), '# keep\nagent: {}\n')

    def test_custom_identity_and_edited_block(self):
        soul = self.home / 'SOUL.md'
        soul.write_text('# 小墨\n我的习惯')
        saved = self.save(self.view('SOUL.md'))
        self.assertTrue(saved['current'].startswith('# 小墨\n我的习惯'))
        changed = saved['current'].replace('# 工作原则', '# 个人工作原则')
        self.assertNotEqual(changed, saved['current'])
        soul.write_text(changed)
        self.assertFalse(self.view('SOUL.md')['canApply'])
        with self.assertRaises(prompts.Conflict):
            self.save(saved, 'restore')
        self.assertEqual(soul.read_text(), changed)

    def check_unmarked_upgrade(self, pack, key):
        with patch.object(prompts, 'PACK', pack):
            old = self.save(self.view(key), 'replace')['current']
        row = self.view(key)
        self.assertTrue(row['canApply'], row['detail'])
        self.assertNotIn(old.strip(), row['proposed'])
        saved = self.save(row)
        self.assertFalse(saved['canApply'])
        self.assertEqual(self.save(saved, 'restore')['current'], old)
        self.save(self.view(key), 'restore')
        if key != 'SYSTEM_PROMPT.md':
            target = self.home / prompts._LOC[key]
            edited = old + '个人要求'
            target.write_text(edited)
            self.assertFalse(self.view(key)['canApply'])
            self.assertEqual(target.read_text(), edited)
            target.unlink()

    def test_managed_upgrade(self):
        previous = os.environ.get('INKBOT_PREVIOUS_PACK')
        if previous:
            pack = Path(previous)
            self.assertEqual(json.loads((pack / 'manifest.json').read_text())['version'], '0.1.1')
        for key in self.keys:
            with self.subTest(key=key):
                if previous:
                    self.check_unmarked_upgrade(pack, key)
                source = (patch.object(prompts, 'PACK', pack) if previous else
                          patch.object(prompts, '_template', return_value='旧版规则'))
                with source:
                    old = self.save(self.view(key))['current']
                row = self.view(key)
                self.assertTrue(row['canApply'], row['detail'])
                saved = self.save(row)
                self.assertEqual(saved['current'].count(prompts._template(key)), 1)
                self.assertFalse(saved['canApply'])
                self.assertEqual(self.save(saved, 'restore')['current'], old)
