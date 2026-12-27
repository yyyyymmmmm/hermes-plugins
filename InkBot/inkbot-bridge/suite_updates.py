"""Official InkBot suite upgrades. No shell, git, client-provided URLs or service restarts.

The HTTP side accepts only the exact version and commit the owner saw. The installer
preserves profile data outside plugins/, local edits block it, and only a subsequent
runtime check can promote a verified disk installation to current.
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import io
import json
import os
import plistlib
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
import urllib.request
import uuid
import zipfile

COMPONENTS = ("inkbot-browser", "inkbot-proactive", "inkbot-screen", "inkbot-bridge")
RELEASE = "https://github.com/yyyyymmmmm/hermes-plugins/releases/"
VER = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")
COMMIT = re.compile(r"[a-f0-9]{40}")
SHA = re.compile(r"[a-f0-9]{64}")
LIMIT = 32 * 1024 * 1024
_WORKERS = {}
_LOCK = threading.Lock()


class Refused(Exception):
    """Stable reason code only. Paths, host output and diagnostics stay on the host."""


def _check(ok, reason="integrity"):
    if not ok:
        raise Refused(reason)


def _version(value):
    _check(isinstance(value, str) and VER.fullmatch(value))
    return tuple(map(int, value.split(".")))


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _manifest(data, remote=True):
    _check(isinstance(data, dict) and data.get("schema") == 1)
    v = data.get("suiteVersion")
    _version(v)
    _check(data.get("archive") == f"InkBot-Hermes-Plugins-{v}.zip")
    _check(SHA.fullmatch(str(data.get("sha256"))))
    if remote:
        _check(data.get("tag") == "inkbot-plugins-v" + v and COMMIT.fullmatch(str(data.get("commit"))))
    rows = data.get("plugins")
    _check(isinstance(rows, dict) and set(rows) == set(COMPONENTS))
    for row in rows.values():
        _check(isinstance(row, dict) and row.get("version") == v and SHA.fullmatch(str(row.get("sha256"))))
    return data


def _tree(root):
    """Match build_catalog.files. Unknown files are user changes, never deleted."""
    _check(root.is_dir() and not root.is_symlink(), "modified")
    result = {}
    for current, dirs, files in os.walk(root, onerror=lambda error: (_ for _ in ()).throw(error)):
        base = Path(current)
        dirs[:] = [d for d in dirs if d not in (".build", "__pycache__", ".pytest_cache")]
        _check(all(not (base / d).is_symlink() for d in dirs), "modified")
        for name in files:
            file = base / name
            _check(file.is_file() and not file.is_symlink(), "modified")
            if file.suffix == ".pyc" or name == ".DS_Store":
                continue
            _check(file.stat().st_size <= LIMIT, "modified")
            result[file.relative_to(root).as_posix()] = _sha(file.read_bytes())
    return _sha(json.dumps(result, sort_keys=True).encode())


def _installed(home):
    plugins = home / "plugins"
    _check(plugins.is_dir() and not plugins.is_symlink(), "modified")
    found = {}
    for name in COMPONENTS:
        base = plugins / name
        if not base.exists() and not base.is_symlink():
            continue
        panel = base / "dashboard" / "manifest.json"
        _check(base.is_dir() and panel.is_file() and panel.resolve() == panel, "modified")
        doc = json.loads(panel.read_bytes())
        _check(doc.get("name") == name, "modified")
        _version(doc.get("version"))
        found[name] = doc["version"]
    _check("inkbot-bridge" in found, "missing")
    return found


def _idle(home):
    """Check the actual gateway and durable admission/worker ledgers, not the phone's view."""
    try:
        from gateway.control_socket import query_gateway_control
        status = query_gateway_control(home, "status", timeout=2)
        if not status or status.get("gateway_state") != "running" or status.get("restart_requested"):
            return False
        if status.get("active_agents") != 0 or not status.get("pid"):
            return False
        active = query_gateway_control(home, "active-work", timeout=2)
        if not active or active.get("active_agents") != 0 or active.get("active_work") != []:
            return False
        if active.get("pid") != status["pid"] or status.get("answering_pid", status["pid"]) != status["pid"]:
            return False
        profiles = home / "profiles"
        homes = [home] + ([p for p in profiles.iterdir() if p.is_dir()] if profiles.exists() else [])
        for base in homes:
            path = base / "state.db"
            if base != home and not path.exists():
                continue
            with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
                for sql in ("SELECT 1 FROM session_admissions WHERE status != 'terminal' LIMIT 1",
                            "SELECT 1 FROM session_turn_leases WHERE expires_at > unixepoch() LIMIT 1",
                            "SELECT 1 FROM worker_executions WHERE status NOT IN "
                            "('terminal','completed','failed','cancelled','finished') LIMIT 1"):
                    if db.execute(sql).fetchone():
                        return False
        return status["pid"]
    except Exception:
        return False


def _root(home):
    path = home
    for folder in ("plugin-data", "inkbot-bridge", "suite"):
        path = path / folder
        _check(not path.is_symlink(), "modified")
        path.mkdir(exist_ok=True, mode=0o700)
    return path


@contextlib.contextmanager
def _exclusive(root):
    import fcntl
    fd = os.open(root / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("busy") from None
        yield
    finally:
        os.close(fd)


def _store(file, data):
    fd, name = tempfile.mkstemp(dir=file.parent)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(data, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, file)
    finally:
        Path(name).unlink(missing_ok=True)


def _read(file):
    _check(not file.is_symlink(), "modified")
    return json.loads(file.read_bytes()) if file.exists() else {}


def _swap(left, right):
    """One atomic directory exchange. Never temporarily remove a live plugin."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        code = libc.renamex_np(os.fsencode(left), os.fsencode(right), 2)
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        code = libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2)
    else:
        raise Refused("unsupported")
    if code:
        raise OSError(ctypes.get_errno(), "Directory exchange failed")


def _unpack(data, manifest, dest, names):
    _check(len(data) <= LIMIT and _sha(data) == manifest["sha256"])
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        _check(len(files) <= 8192 and sum(f.file_size for f in files) <= 4 * LIMIT)
        _check(len(set(f.filename for f in files)) == len(files))
        catalog = json.loads(z.read("InkBot/catalog.json"))
        _check(all(catalog.get(k) == manifest[k] for k in ("schema", "suiteVersion", "plugins")))
        for f in files:
            parts = f.filename.split("/")
            _check(all(p and not p.startswith(".") and "\\" not in p for p in parts))
            _check(not stat.S_ISLNK(f.external_attr >> 16))
            if len(parts) < 3 or parts[0] != "InkBot" or parts[1] not in names:
                continue
            out = dest.joinpath(*parts[1:])
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("xb") as stream:
                stream.write(z.read(f))
            out.chmod(0o755 if f.external_attr >> 16 & 0o111 else 0o644)
    for name in names:
        base = dest / name
        _check(_tree(base) == manifest["plugins"][name]["sha256"])
        panel = _read(base / "dashboard" / "manifest.json")
        _check(panel.get("version") == manifest["suiteVersion"] and panel.get("name") == name)
        for path in base.rglob("*.py"):
            compile(path.read_bytes(), path.name, "exec", dont_inherit=True)


def _permissions(before, after):
    """Refuse new package, tool and capability declarations without a separate host review."""
    import yaml
    old, new = (yaml.safe_load((base / "plugin.yaml").read_bytes()) for base in (before, after))
    _check(new.get("name") == after.name and old.get("name") == after.name)
    _check(new.get("version") == _read(after / "dashboard" / "manifest.json")["version"])
    for key in set(old) | set(new):
        if key in ("label", "display_name", "description", "description_en", "description_zh", "version", "tags"):
            continue
        _check(old.get(key) == new.get(key), "review")


def _apply(home, root, manifest, data, previous):
    target = manifest["suiteVersion"]
    names = _installed(home)
    _check(all(_version(v) < _version(target) for v in names.values()), "version")
    pid = _idle(home)
    _check(pid, "busy")
    backups = root / "backups"
    _check(not backups.is_symlink(), "modified")
    backups.mkdir(mode=0o700, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="update-", dir=backups))
    original = _read(root / "installed.json")
    before = previous["plugins"]
    changed = []
    try:
        _unpack(data, manifest, folder, names)
        for name, version in names.items():
            old, new = home / "plugins" / name, folder / name
            _check(version == before[name]["version"] and _tree(old) == before[name]["sha256"], "modified")
            _permissions(old, new)
            if name == "inkbot-screen":
                # Keep helper binaries and Swift build products outside the release digest.
                for relative in (".build", "macos/InkBotScreen/.build"):
                    cache = old / relative
                    _check(not cache.is_symlink(), "modified")
                    if cache.is_dir():
                        shutil.copytree(cache, new / relative, symlinks=True)
            new.chmod(stat.S_IMODE(old.stat().st_mode) & 0o755)
        journal = dict(previous=previous, manifest=manifest, names=list(names), original=original,
                       pid=pid, server=os.getpid(), created=time.time())
        _store(folder / "transaction.json", journal)
        _check(_idle(home) == pid, "busy")
        for name in names:
            old, new = home / "plugins" / name, folder / name
            _check(_tree(old) == before[name]["sha256"], "modified")
            _swap(old, new)
            changed.append(name)
        _verify_trees(home, folder, journal)
        _check(_idle(home) == pid, "busy")
        _store(root / "installed.json", dict(backup=folder.name, version=target, state="pendingRestart"))
        return folder
    except BaseException:
        for name in reversed(changed):
            _swap(home / "plugins" / name, folder / name)
        if changed:
            for name in changed:
                _check(_tree(home / "plugins" / name) == before[name]["sha256"], "rollback")
        shutil.rmtree(folder)
        raise


def _verify_trees(home, folder, journal):
    for name in journal["names"]:
        _check(name in COMPONENTS)
        _check(_tree(home / "plugins" / name) == journal["manifest"]["plugins"][name]["sha256"], "modified")
        _check(_tree(folder / name) == journal["previous"]["plugins"][name]["sha256"], "backup")


def install_local(home: Path, manifest: dict, archive: Path, *, previous: dict) -> Path:
    """Administrator-only offline installer. Neither paths nor these inputs are accepted over HTTP."""
    home = Path(home).resolve(strict=True)
    root = _root(home)
    with _exclusive(root):
        _check(archive.is_file() and not archive.is_symlink() and archive.stat().st_size <= LIMIT)
        return _apply(home, root, _manifest(manifest, remote=False), archive.read_bytes(), previous)


def _journal(root, backup):
    current = _read(root / "installed.json")
    _check(current.get("backup") == backup.name and backup.parent == root / "backups"
           and backup.resolve() == backup, "backup")
    return _read(backup / "transaction.json")


def confirm_local(home: Path, backup: Path):
    """Use after separate runtime readback. Never called merely because the zip was installed."""
    root = _root(home)
    with _exclusive(root):
        journal = _journal(root, backup)
        _verify_trees(home, backup, journal)
        _store(root / "installed.json", dict(backup=backup.name, version=journal["manifest"]["suiteVersion"], state="current"))


def rollback_local(home: Path, backup: Path):
    root = _root(home)
    with _exclusive(root):
        journal = _journal(root, backup)
        _verify_trees(home, backup, journal)
        _check(_idle(home), "busy")
        done = []
        try:
            for name in reversed(journal["names"]):
                _swap(home / "plugins" / name, backup / name)
                done.append(name)
            for name in done:
                _check(_tree(home / "plugins" / name) == journal["previous"]["plugins"][name]["sha256"], "rollback")
            _store(root / "installed.json", journal["original"])
        except BaseException:
            for name in reversed(done):
                _swap(home / "plugins" / name, backup / name)
            raise


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        _check(target.scheme == "https" and target.netloc in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
        }, "source")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(path, limit):
    # Only fixed, server-constructed GitHub URLs. Never attach a dashboard credential.
    opener = urllib.request.build_opener(_ReleaseRedirect())
    with opener.open(RELEASE + path, timeout=20) as response:
        _check(response.status == 200, "source")
        data = response.read(limit + 1)
        _check(len(data) <= limit, "source")
        return data


def _previous(home, root):
    saved = _read(root / "installed.json")
    if saved:
        return _journal(root, root / "backups" / saved["backup"])["manifest"]
    # Fresh installations have no receipt. Only adopt byte-identical official components.
    known, plugins = {}, {}
    for name, v in _installed(home).items():
        if v not in known:
            doc = _manifest(json.loads(_download(f"download/inkbot-plugins-v{v}/InkBot-Release.json", 256000)))
            _check(doc["suiteVersion"] == v, "source")
            known[v] = doc["plugins"]
        plugins[name] = known[v][name]
    return {"plugins": plugins}


def _remote(home, job):
    doc = _manifest(json.loads(_download("latest/download/InkBot-Release.json", 256000)))
    _check(doc["suiteVersion"] == job["target"] and doc["commit"] == job["commit"], "changed")
    previous = _previous(home, _root(home))
    data = _download(f'download/{doc["tag"]}/{doc["archive"]}', LIMIT)
    return doc, data, previous


def _owned_by(job_pid, pid):
    """The official macOS service may supervise a short wrapper chain."""
    import subprocess
    if type(job_pid) is not int or job_pid <= 1:
        return False
    for _ in range(5):
        if type(pid) is not int or pid <= 1:
            return False
        if pid == job_pid:
            return True
        try:
            line = subprocess.check_output(
                ["/bin/ps", "-p", str(pid), "-o", "ppid=,uid="],
                text=True, timeout=2, stderr=subprocess.DEVNULL)
            pid, uid = map(int, line.split())
        except (ValueError, OSError, subprocess.SubprocessError):
            return False
        if uid != os.getuid():
            return False
    return False


def _managed_launchd(home, pid):
    from hermes_cli.update_cmd_posix_pause import _discover_launchd
    for job in _discover_launchd():
        if not job.get("home") or Path(job["home"]).resolve() != home or not _owned_by(job.get("pid"), pid):
            continue
        plist = plistlib.loads(Path(job["plist"]).read_bytes())
        if not job.get("label") or plist.get("Label") != job["label"]:
            return False
        policy = plist.get("KeepAlive")
        # Hermes' official restart exits 75; a clean manual stop must stay stopped.
        return policy is True or (isinstance(policy, dict) and policy.get("SuccessfulExit") is False)
    return False


def _activate_if_idle(home, folder):
    """At most one managed, non-forced activation. On doubt leave the verified install pending."""
    try:
        from gateway.control_socket import query_gateway_control, pause_gateway_for_update
        pid = _read(folder / "transaction.json")["pid"]
        identity = query_gateway_control(home, "identify", timeout=2)
        if (not identity or identity.get("pid") != pid or identity.get("supervisor") != "launchd"
                or not _managed_launchd(home, pid) or _idle(home) != pid):
            return
        # The owner atomically checks live work during admission. Never force, send
        # signals or retry: another request could arrive between our check and theirs.
        pause_gateway_for_update(home, force=False)
    except Exception:
        return


def _worker(home, root, key):
    path = root / "job.json"
    while True:
        try:
            job = _read(path)
            if job.get("id") != key or job.get("state") != "queued":
                return
            if time.time() > job["expires"]:
                raise Refused("expired")
            if not _idle(home):
                if job["whenIdle"]:
                    time.sleep(15)
                    continue
                raise Refused("busy")
            with _exclusive(root):
                if _read(path).get("id") != key:
                    return
                _store(path, dict(job, state="checking"))
            doc, data, previous = _remote(home, job)
            with _exclusive(root):
                if _read(path).get("id") != key:
                    return
                _store(path, dict(job, state="applying"))
                folder = _apply(home, root, doc, data, previous)
                # installed.json is now authoritative until a verified restart.
                path.unlink(missing_ok=True)
            _activate_if_idle(home, folder)
            return
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Refused) else "unavailable"
            if reason == "busy" and job.get("whenIdle"):
                new = dict(job, state="queued")
            else:
                new = dict(job, state="blocked" if isinstance(exc, Refused) else "failed", reason=reason)
            try:
                with _exclusive(root):
                    if _read(path).get("id") != key:
                        return
                    _store(path, new)
            except Refused:
                time.sleep(1)
                continue
            if new["state"] != "queued":
                return
            time.sleep(15)


def _launch(home, root, key):
    with _LOCK:
        for old, thread in list(_WORKERS.items()):
            if not thread.is_alive():
                _WORKERS.pop(old)
        if key in _WORKERS:
            return
        thread = threading.Thread(target=_worker, args=(home, root, key), name="InkBot update", daemon=True)
        _WORKERS[key] = thread
        thread.start()


def _runtime_ready(home, root, saved, running, pid):
    if not pid or saved.get("version") != running:
        return False
    journal = _journal(root, root / "backups" / saved["backup"])
    # Never certify a new installation just from a disk manifest. Require a new
    # serving process and gateway, plus the actual loaded plugin constants.
    if os.getpid() == journal["server"] or pid == journal["pid"]:
        return False
    expected = {"inkbot-proactive": "BETA_VERSION", "inkbot-browser": "VERSION",
                "inkbot-screen": "LOADED_VERSION", "inkbot-bridge": "PLUGIN_VERSION"}
    try:
        from hermes_cli.plugins_cmd import _get_disabled_set, _get_enabled_set
        needed = (set(journal["names"]) & set(_get_enabled_set())) - set(_get_disabled_set())
    except Exception:
        return False
    needed.add("inkbot-bridge")
    seen = set()
    namespaces = [vars(m) for m in list(sys.modules.values()) if isinstance(m, type(sys))]
    # Some routers are not registered in sys.modules. Inspect only their loaded
    # globals, never the version files on disk as a substitute for a running version.
    server = sys.modules.get("hermes_cli.web_server")
    router = getattr(getattr(server, "app", None), "router", None)
    for route in getattr(router, "routes", ()):
        if getattr(route, "path", "").startswith("/api/plugins/inkbot-"):
            namespaces.append(getattr(getattr(route, "endpoint", None), "__globals__", {}))
    for namespace in namespaces:
        source = namespace.get("__file__")
        if not isinstance(source, str) or not source.startswith(str(home / "plugins") + os.sep):
            continue
        plugin = Path(source).relative_to(home / "plugins").parts[0]
        if plugin in needed and expected[plugin] in namespace:
            if namespace[expected[plugin]] != running:
                return False
            seen.add(plugin)
    return needed <= seen and all(v == running for v in _installed(home).values())


def status(home, running):
    root = _root(home)
    job = _read(root / "job.json")
    saved = _read(root / "installed.json")
    pid = _idle(home)
    if saved.get("state") == "pendingRestart" and _runtime_ready(home, root, saved, running, pid):
        confirm_local(home, root / "backups" / saved["backup"])
        saved = _read(root / "installed.json")
    if job.get("state") == "queued":
        _launch(home, root, job["id"])
    if job.get("state") in ("applying", "checking") and job.get("server") != os.getpid():
        job = dict(job, state="failed", reason="interrupted")
    if saved.get("state") == "pendingRestart":
        job = dict(state="pendingRestart", target=saved["version"])
    if not job and saved.get("version") and saved["version"] != running:
        job = dict(state="pendingRestart", target=saved["version"])
    return dict(supported=True, busy=not bool(pid), version=saved.get("version", running),
                state=job.get("state", "current"), target=job.get("target"),
                commit=job.get("commit"), reason=job.get("reason"))


def request_update(home, running, body, *, cancel=False):
    _check(isinstance(body, dict) and body.get("profile") == "default" and
           set(body) <= {"profile", "version", "commit", "whenIdle"} and
           isinstance(body.get("commit"), str) and COMMIT.fullmatch(body["commit"]) and
           isinstance(body.get("whenIdle", False), bool), "invalid")
    version = body.get("version")
    _version(version)
    root = _root(home)
    path = root / "job.json"
    with _exclusive(root):
        job = _read(path)
        saved = _read(root / "installed.json")
        if cancel:
            _check(job.get("state") == "queued" and job.get("target") == version
                   and job.get("commit") == body["commit"], "changed")
            path.unlink()
        else:
            _check(saved.get("state") != "pendingRestart" and saved.get("version", running) == running, "pendingRestart")
            _check(job.get("state") != "queued" and not (
                job.get("state") in ("checking", "applying") and job.get("server") == os.getpid()), "busy")
            _check(all(_version(v) < _version(version) for v in _installed(home).values()), "version")
            when_idle = body.get("whenIdle", False)
            _check(when_idle or _idle(home), "busy")
            _store(path, dict(id=uuid.uuid4().hex, state="queued", server=os.getpid(), target=version,
                              commit=body["commit"], whenIdle=when_idle, expires=time.time() + 86400))
    return status(home, running)
