"""End-to-end synthetic releases in a temporary home. Never touches an actual Hermes host."""
import importlib.util
import json
from pathlib import Path
import tempfile
import sys
import types
import unittest
from unittest.mock import patch
import zipfile

_spec = importlib.util.spec_from_file_location("suite_for_test", Path(__file__).with_name("suite_updates.py"))
u = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(u)


class SuiteUpdates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.config = self.home / "config.yaml"
        self.config.write_text("custom: value\n")
        self.previous = self.make(self.home / "plugins", "1.0.0")
        self.new = self.home / "build" / "InkBot"
        self.manifest = self.make(self.new, "1.0.1")
        self.archive = self.home / self.manifest["archive"]
        self.package()
        self.body = dict(profile="default", version="1.0.1", commit="c"*40, whenIdle=True)
        self.root = u._root(self.home)
        idle = patch.object(u, "_idle", return_value=42)
        self.idle = idle.start()
        self.addCleanup(idle.stop)
        launch = patch.object(u, "_launch")
        launch.start()
        self.addCleanup(launch.stop)

    @staticmethod
    def make(root, version):
        rows = {}
        for name in u.COMPONENTS:
            folder = root / name
            (folder / "dashboard").mkdir(parents=True)
            (folder / "dashboard/manifest.json").write_text(json.dumps(dict(name=name, version=version)))
            (folder / "plugin.yaml").write_text(f'name: {name}\nversion: "{version}"\n')
            (folder / "policy.py").write_text(f'VERSION = "{version}"\n')
            rows[name] = dict(version=version, sha256=u._tree(folder))
        return dict(schema=1, plugins=rows, suiteVersion=version, tag="inkbot-plugins-v" + version,
                    commit="c"*40, archive=f"InkBot-Hermes-Plugins-{version}.zip")

    def package(self, extra=None):
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("InkBot/catalog.json", json.dumps(self.manifest))
            for file in self.new.rglob("*"):
                if file.is_file():
                    z.write(file, file.relative_to(self.new.parent).as_posix())
            if extra:
                z.writestr(extra, "ignored")
        self.manifest["sha256"] = u._sha(self.archive.read_bytes())

    def install(self):
        return u.install_local(self.home, self.manifest, self.archive, previous=self.previous)

    def check_originals(self):
        self.assertEqual(self.config.read_text(), "custom: value\n")
        for name in u.COMPONENTS:
            self.assertEqual(u._tree(self.home / "plugins" / name), self.previous["plugins"][name]["sha256"])

    def test_launchd_wrapper_requires_matching_owner_and_parent_chain(self):
        with patch("subprocess.check_output", side_effect=["41 33", "40 33"]), patch("os.getuid", return_value=33):
            self.assertTrue(u._owned_by(40, 42))
        with patch("subprocess.check_output", return_value="40 51"), patch("os.getuid", return_value=33):
            self.assertFalse(u._owned_by(40, 42))
        self.assertFalse(u._owned_by(1, 42))

    def test_verified_install_then_rollback(self):
        cache = self.home / "plugins/inkbot-screen/.build/keep"
        cache.parent.mkdir()
        cache.write_text("helper")
        backup = self.install()
        self.assertEqual(cache.read_text(), "helper")
        self.assertEqual(set(u._installed(self.home).values()), {"1.0.1"})
        self.assertEqual(u.status(self.home, "1.0.0")["state"], "pendingRestart")
        u.confirm_local(self.home, backup)
        self.assertEqual(u.status(self.home, "1.0.1")["state"], "current")
        u.rollback_local(self.home, backup)
        self.check_originals()

    def test_respects_absent_component(self):
        import shutil
        folder = self.home / "plugins/inkbot-screen"
        shutil.rmtree(folder)
        backup = self.install()
        u.rollback_local(self.home, backup)
        self.assertFalse(folder.exists())

    def test_no_writes_when_idle_unknown_or_lease_changes(self):
        self.idle.return_value = False
        with self.assertRaisesRegex(u.Refused, "busy"):
            self.install()
        self.idle.side_effect = [42, 42, 43]
        with self.assertRaisesRegex(u.Refused, "busy"):
            self.install()
        self.check_originals()

    def test_manual_changes_not_replaced(self):
        file = self.home / "plugins/inkbot-proactive/policy.py"
        file.write_text("custom")
        with self.assertRaisesRegex(u.Refused, "modified"):
            self.install()
        self.assertEqual(file.read_text(), "custom")

    def test_refuse_permission_change(self):
        name = "inkbot-screen"
        (self.new / name / "plugin.yaml").write_text(f"name: {name}\nversion: 1.0.1\nprovides_hooks: [new_hook]\n")
        self.manifest["plugins"][name]["sha256"] = u._tree(self.new / name)
        self.package()
        with self.assertRaisesRegex(u.Refused, "review"):
            self.install()
        self.check_originals()

    def test_queue_can_cancel_only_matching_approval(self):
        self.idle.return_value = False
        with self.assertRaisesRegex(u.Refused, "busy"):
            u.request_update(self.home, "1.0.0", dict(self.body, whenIdle=False))
        queued = u.request_update(self.home, "1.0.0", self.body)
        self.assertEqual(queued["state"], "queued")
        self.assertTrue(queued["busy"])
        with self.assertRaisesRegex(u.Refused, "changed"):
            u.request_update(self.home, "1.0.0", dict(self.body, commit="d"*40), cancel=True)
        done = u.request_update(self.home, "1.0.0", self.body, cancel=True)
        self.assertEqual(done["state"], "current")
        self.check_originals()

    def test_no_client_source_or_profile_override(self):
        for key, value in (("profile", "another"), ("commit", "bad"), ("archive", "custom"),
                           ("source", "custom"), ("whenIdle", "false"), ("version", "0.9.0")):
            with self.assertRaises(u.Refused):
                u.request_update(self.home, "1.0.0", dict(self.body, **{key: value}))
        self.check_originals()

    def test_reject_tampering_and_unsafe_paths(self):
        self.archive.write_bytes(b"tampered")
        with self.assertRaisesRegex(u.Refused, "integrity"):
            self.install()
        self.package("InkBot/inkbot-screen/../other")
        with self.assertRaisesRegex(u.Refused, "integrity"):
            self.install()
        self.check_originals()

    def test_rollback_after_exchange_failure(self):
        swap = u._swap
        def broken(left, right):
            if left.name == "inkbot-proactive":
                raise OSError()
            swap(left, right)
        with patch.object(u, "_swap", broken), self.assertRaises(OSError):
            self.install()
        self.check_originals()

    def test_release_cannot_change_after_confirmation(self):
        u.request_update(self.home, "1.0.0", self.body)
        job = u._read(self.root / "job.json")
        manifest = json.dumps(dict(self.manifest, commit="d"*40)).encode()
        with patch.object(u, "_download", return_value=manifest) as fetch:
            u._worker(self.home, self.root, job["id"])
        fetch.assert_called_once_with("latest/download/InkBot-Release.json", 256000)
        self.assertEqual(u.status(self.home, "1.0.0")["reason"], "changed")
        self.check_originals()

    def test_queue_worker_installs_and_retains_receipt(self):
        u.request_update(self.home, "1.0.0", self.body)
        job = u._read(self.root / "job.json")
        with patch.object(u, "_download", side_effect=[json.dumps(self.manifest).encode(), self.archive.read_bytes()]), \
                patch.object(u, "_previous", return_value=self.previous), \
                patch.object(u, "_activate_if_idle") as activate:
            u._worker(self.home, self.root, job["id"])
        self.assertEqual(u.status(self.home, "1.0.0")["state"], "pendingRestart")
        activate.assert_called_once()
        self.assertEqual(u._previous(self.home, self.root), self.manifest)

    def test_activation_is_single_nonforced_and_accepts_only_the_same_idle_supervisor(self):
        from unittest.mock import Mock
        backup = self.install()
        control = types.ModuleType("gateway.control_socket")
        control.pause_gateway_for_update = Mock()
        control.query_gateway_control = Mock()
        with patch.dict(sys.modules, {"gateway.control_socket": control}), patch.object(u, "_managed_launchd") as managed:
            for actual, supervisor, known, idle in (
                    (42, "desktop", True, 42), (43, "launchd", True, 42),
                    (42, "launchd", False, 42), (42, "launchd", True, False)):
                control.query_gateway_control.return_value = dict(pid=actual, supervisor=supervisor)
                self.idle.return_value = idle
                managed.return_value = known
                u._activate_if_idle(self.home, backup)
            control.pause_gateway_for_update.assert_not_called()
            self.idle.return_value = 42
            u._activate_if_idle(self.home, backup)
            control.pause_gateway_for_update.assert_called_once_with(self.home, force=False)



if __name__ == "__main__":
    unittest.main()
