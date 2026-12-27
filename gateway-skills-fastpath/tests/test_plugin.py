import importlib.util, pathlib, unittest
from types import SimpleNamespace
from tools import gateway_skills as g
import hermes_cli

class Checks(unittest.TestCase):
    def setUp(self):
        path = pathlib.Path(__file__).resolve().parents[1] / '__init__.py'
        self.assertTrue(path.exists(), 'plugin entry missing')
        spec = importlib.util.spec_from_file_location('fastpath', path)
        self.plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.plugin)
        self.callbacks = []
        self.ctx = SimpleNamespace(on_unload=self.callbacks.append)
        self.addCleanup(setattr, g, 'TURN_START_TIMEOUT_SECONDS', g.TURN_START_TIMEOUT_SECONDS)

    def test_install_unload(self):
        self.plugin.register(self.ctx)
        self.assertEqual(g.TURN_START_TIMEOUT_SECONDS, .25)
        self.assertEqual(g.REQUEST_TIMEOUT_SECONDS, 10)
        self.callbacks.pop()()
        self.assertEqual(g.TURN_START_TIMEOUT_SECONDS, 5)

    def test_foreign_budget(self):
        g.TURN_START_TIMEOUT_SECONDS = 0.1
        self.plugin.register(self.ctx)
        self.assertEqual(g.TURN_START_TIMEOUT_SECONDS, 0.1)

    def test_foreign_version(self):
        self.addCleanup(setattr, hermes_cli, '__version__', hermes_cli.__version__)
        hermes_cli.__version__ = 'other'
        self.plugin.register(self.ctx)
        self.assertEqual(g.TURN_START_TIMEOUT_SECONDS, 5)

    def test_repeat_and_later_override(self):
        self.plugin.register(self.ctx)
        self.plugin.register(self.ctx)
        self.assertEqual(len(self.callbacks), 1)
        g.TURN_START_TIMEOUT_SECONDS = 1.0
        self.callbacks.pop()()
        self.assertEqual(g.TURN_START_TIMEOUT_SECONDS, 1.0)
