# InkBot-Screen fork modified 2026-12-16 under GPL-3.0. See NOTICE.md.
"""Mounted by ``hermes serve`` (``/api/plugins/inkbot-screen``): installs the Bot Screen backend in
the process that answers ``display.*`` and bridges ``/api/display/ws``, and runs the repaint /
orphaned-lease loop (watch.py)."""
import importlib.util
import json
import logging
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter

log = logging.getLogger("inkbot-screen")
_ROOT = Path(__file__).parents[1]


def _load(name, *, refresh=False):
    key = f"inkbot_screen_{name}"
    if key not in sys.modules or refresh:
        spec = importlib.util.spec_from_file_location(key, _ROOT / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[key] = module
    return sys.modules[key]


def _adapter():
    current = _load("adapter")
    # A failed compatibility check leaves an inert module cached across dashboard
    # remounts. Reload only this case. A patched backend must stay until restart.
    if not current.installed():
        try:
            version = json.loads((_ROOT / "dashboard/manifest.json").read_bytes())["version"]
        except (OSError, ValueError, KeyError, TypeError):
            return current
        if getattr(current, "LOADED_VERSION", None) != version:
            return _load("adapter", refresh=True)
    return current


helper = _load("helper")
adapter = _adapter()
# Hermes can remount dashboard routes without unloading the patched runtime.
# Do not replace the lease hooks or spawn a second watcher during a live session.
_watching = any(t.name == "inkbot-screen-watch" and t.is_alive() for t in threading.enumerate())
installed = sys.platform == "darwin" and (
    adapter.installed() if _watching else adapter.install_serve_side(helper))
router = APIRouter()


def _served_homes():
    server = sys.modules.get("tui_gateway.server")
    homes = {Path(helper.root())}
    if server is not None:
        homes |= {Path(p) for p in getattr(server, "_served_profile_homes", set())}
    return sorted(homes)


def _broadcast(event, payload):
    server = sys.modules.get("tui_gateway.server")
    send = getattr(server, "_broadcast_global_event", None) if server else None
    if send:
        send(event, payload)


def _snapshot(home):
    server = sys.modules.get("tui_gateway.server")
    snapshot = getattr(server, "_display_snapshot", None) if server else None
    if snapshot is None:
        return None
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override
    token = set_hermes_home_override(home)
    try:
        return snapshot()
    except Exception:  # noqa: BLE001
        return None
    finally:
        reset_hermes_home_override(token)


def _loop():
    watcher = _load("watch").Watcher(helper, homes=_served_homes, broadcast=_broadcast, snapshot=_snapshot,
                                     mirror=adapter.mirror_lease)
    try:  # codesign takes seconds once per helper build: warm it here, never inside a Screen's RPC
        helper.signature_problem()
    except Exception:  # noqa: BLE001
        log.debug("inkbot-screen signature warm-up failed", exc_info=True)
    routed = False
    while True:
        try:
            routed = routed or adapter.route_display_off_the_socket()
            watcher.tick()
        except Exception:  # noqa: BLE001 - the loop must outlive a torn read
            log.debug("inkbot-screen watch tick failed", exc_info=True)
        time.sleep(1.0)


if installed and not _watching:
    threading.Thread(target=_loop, name="inkbot-screen-watch", daemon=True).start()


@router.get("/health")
def health(profile: str = "default"):
    """Report the loaded backend separately from sharing consent, without launching a helper."""
    current = helper.settings()
    allowed = helper.profile_allowed(profile, current)
    enabled = bool(current.get("enabled"))
    drift = [] if installed or sys.platform != "darwin" else adapter.verify_shapes()
    live = helper.helper_status() if installed and allowed and enabled else None
    blocker = None
    if sys.platform != "darwin":
        state = "unsupported"
    elif not installed:
        state = "incompatible" if drift else "unavailable"
    else:
        blocker = helper.blocker(current, status=live, profile=profile)
        state = {
            helper.BLOCK_DISABLED: "off",
            helper.BLOCK_PROFILE: "restricted",
            helper.BLOCK_TCC: "needs_permission",
            helper.BLOCK_PAUSED: "paused",
            helper.BLOCK_MISSING: "needs_setup",
            helper.BLOCK_UNSIGNED: "needs_setup",
            None: "ready",
        }.get(blocker, "unavailable")
    return {"ok": True, "installed": bool(installed), "platform": sys.platform,
            "version": getattr(adapter, "LOADED_VERSION", None), "state": state, "profileAllowed": allowed,
            "drift": drift, "enabled": enabled, "control": bool(current.get("allow_control")),
            "profiles": current.get("profiles"), "blocker": blocker, "helper": live, "plugin": "inkbot-screen"}
