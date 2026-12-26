import os
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


def register():
    source = Path(__file__).resolve().parents[1] / '__init__.py'
    assert source.is_file(), 'Missing plugin source'
    runpy.run_path(str(source))['register'](None)


BASE = 'https://chatgpt.com/backend-api/codex'


class ReuseTests(unittest.TestCase):
    def load(self, version='1.0.8', timeout=20.0):
        boot = types.SimpleNamespace(_keepalive_expiry=lambda url, proxy: timeout)
        with patch.dict(sys.modules, hermes_cli=types.SimpleNamespace(__version__=version),
                        agent=types.SimpleNamespace(process_bootstrap=boot)):
            register()
            once = boot._keepalive_expiry
            register()
            self.assertIs(boot._keepalive_expiry, once)
            return once

    def test_direct(self):
        expiry = self.load()
        for url in (BASE, BASE + '/'):
            self.assertEqual(expiry(url, None), 30.0)

    def test_exclusions(self):
        expiry = self.load()
        for url in (BASE + '-other', BASE.replace('https:', 'http:'),
                    BASE.replace('.com', '.com:8443'), 'https://api.openai.com/v1'):
            self.assertEqual(expiry(url, None), 20.0)
        self.assertEqual(expiry(BASE, 'explicit'), 20.0)

    def test_upstream_change(self):
        self.assertEqual(self.load('1.0.9')(BASE, None), 20.0)
        self.assertEqual(self.load(timeout=15.0)(BASE, None), 15.0)
