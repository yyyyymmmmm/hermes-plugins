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


def original(data):
    if len(data) <= 4096:
        return 'original'
    # Marker in the supported upstream implementation: threading.Thread(target=feed
    return 'original'


class PipeTests(unittest.TestCase):
    def setUp(self):
        self.backend = types.SimpleNamespace(_pipe_with=original)
        modules = patch.dict(sys.modules, terminal_backends=types.SimpleNamespace(
            local_secret_handoff=self.backend))
        modules.start()
        self.addCleanup(modules.stop)

    def test_boundaries_and_eof(self):
        with patch.object(sys, 'platform', 'darwin'):
            register()
            once = self.backend._pipe_with
            register()
            self.assertIs(self.backend._pipe_with, once)
            for n in (512, 4097):
                self.assertEqual(once(bytes(n)), 'original')
            for n in (513, 4096):
                data = bytes(i % 251 for i in range(n))
                with os.fdopen(once(data), 'rb') as stream:
                    self.assertEqual(stream.read(), data)

    def test_other_platform(self):
        with patch.object(sys, 'platform', 'linux'):
            register()
            self.assertIs(self.backend._pipe_with, original)

    def test_changed_backend(self):
        self.backend._pipe_with = len
        with patch.object(sys, 'platform', 'darwin'):
            register()
            self.assertIs(self.backend._pipe_with, len)
