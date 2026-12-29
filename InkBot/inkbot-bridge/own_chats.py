"""Lets a Nous sign-in delete, archive and rename the chats it made (Hermes 0.22.5, and main as of 2026-10-24).

``hermes serve`` stamps each chat it creates with the login that made it, as ``nous:<user>``: the issuer is dropped
(``tui_gateway/session_transports.py``). An edit from that same login reaches the gateway as
``auth:v1:["nous", "<portal>", "<user>"]``, and ``hermes_state_mutation_binding._login_label`` maps only an
issuer-less login to its stamp, so every chat the InkBot app made answered ``permission_denied`` (2026-10-24).

The Nous dashboard provider accepts only access tokens whose ``iss`` is its configured portal, so on this computer a
``nous:<user>`` stamp can only have come from that issuer. ``install`` wraps ``_login_label`` to map exactly that
issuer as well. Every other login (another issuer, another provider, another user) gets Hermes's own answer,
unchanged. When Hermes already maps it (fixed upstream), or the function is gone (a reworked Hermes), ``install``
leaves Hermes alone.

Chats made under the old dashboard password login are stamped ``basic:<username>`` (0.9.3). Only that password login
owns them, so once the password login is turned off (``dashboard.basic_auth.username`` empty), nothing can delete,
archive or rename them. A Nous login can't simply be mapped to them: the label says nothing about which person typed
the password, and on a shared gateway every Nous user Portal lets in would then own them. So nothing changes unless
the computer's owner names the one login that takes them over, in config.yaml (``inkbot.password_chats_owner``)
or ``INKBOT_PASSWORD_CHATS_OWNER``, e.g. ``nous:<user id>``. Whoever can write that file can already rewrite
state.db, so naming a login hands over nothing they couldn't take. ``install_password_chats`` then lets exactly that
login past Hermes's owner check on unclaimed ``basic:`` chats, and Hermes's own rules (routes, sources, an earlier
claim, ``session:create``) still apply. The first edit claims the chat for that login, as Hermes does for every
cold chat, so afterwards Hermes alone decides.

The desktop app couldn't open a chat the app made: "Resume failed: not_found" (0.9.11, tester report 2026-10-29). The
gateway opens an older chat only after ``hermes_state_local_migration.validate_legacy_row`` passes, and that refuses
any login stamp but the opener's own, answering ``not_found``. The desktop on this computer opens as the computer's
user (``uid:<n>``), so it met every ``basic:<username>`` chat, and every ``nous:<user>`` chat the app made before it
named itself a desktop client (those are ``tui``), as someone else's. ``install_desktop_opens`` lets two openers past
a dashboard login's stamp, and only the stamp: Hermes's own check runs again with the stamp left out, so its other rules (sources,
routes, the bot the chat belongs to) still decide. The openers are the computer's own user, who can already read and
rewrite state.db, and the very login that made the chat (Hermes allows that only on ``desktop`` chats). Opening
the chat makes it the opener's, as Hermes does for every older chat it opens.
"""
import logging
import os

log = logging.getLogger("inkbot-bridge")

DEFAULT_PORTAL = "https://portal.nousresearch.com"
MARK = "_inkbot_own_chats"
PASSWORD_MARK = "_inkbot_password_chats"
PASSWORD_PREFIX = "basic:"
DESKTOP_MARK = "_inkbot_desktop_opens"
# The dashboard logins the app signs in with (plugins/dashboard_auth): the stamps serve writes on the chats it makes.
LOGIN_PROVIDERS = ("nous", "basic", "self-hosted")


def portal() -> str:
    """The issuer Hermes verifies Nous logins against: ``HERMES_DASHBOARD_PORTAL_URL``, else
    ``dashboard.oauth.portal_url``, else the Nous portal (``plugins/dashboard_auth/nous``). A different
    answer here than Hermes's only means no login maps; it can never let a login Hermes didn't verify in."""
    value = os.environ.get("HERMES_DASHBOARD_PORTAL_URL", "").strip()
    if not value:
        try:
            from hermes_cli.config import load_config
            dashboard = (load_config() or {}).get("dashboard") or {}
            oauth = dashboard.get("oauth") if isinstance(dashboard, dict) else None
            value = str((oauth or {}).get("portal_url") or "").strip() if isinstance(oauth, dict) else ""
        except Exception:
            value = ""
    return (value or DEFAULT_PORTAL).rstrip("/")


def _labels():
    try:
        from session_rules import legacy_local
        return legacy_local, "login_label"
    except ImportError:
        import hermes_state_mutation_binding
        return hermes_state_mutation_binding, "_login_label"


def install() -> str:
    """Wrap ``_login_label`` once per process. Returns "installed", "not needed" or "absent"."""
    try:
        labels, name = _labels()
        from gateway.session_identity import authenticated_subject, parse_authenticated_subject
    except Exception:
        return "absent"
    original = getattr(labels, name, None)
    if not callable(original):
        return "absent"
    if getattr(original, MARK, False):
        return "installed"
    pinned = portal()
    try:
        if original(authenticated_subject({"provider": "nous", "issuer": pinned, "user_id": "probe"})) == "nous:probe":
            return "not needed"
    except Exception:
        return "absent"

    def _login_label(subject):
        label = original(subject)
        if label is not None:
            return label
        parts = parse_authenticated_subject(subject)
        if parts is None:
            return None
        provider, issuer, user = parts
        if provider != "nous" or issuer != pinned or not user.strip():
            return None
        return f"nous:{user.strip()}"

    _login_label.__doc__ = original.__doc__
    _login_label.__wrapped__ = original
    setattr(_login_label, MARK, True)
    setattr(labels, name, _login_label)
    return "installed"


def password_chats_owner() -> str | None:
    """The login named to take over the old password login's chats: ``INKBOT_PASSWORD_CHATS_OWNER``, else
    ``inkbot.password_chats_owner`` in config.yaml; a ``<provider>:<user>`` label as Hermes stamps chats
    (``nous:<user id>``), else None. Unset, empty or malformed means nobody: Hermes's answer stands."""
    value = os.environ.get("INKBOT_PASSWORD_CHATS_OWNER", "").strip()
    if not value:
        try:
            from hermes_cli.config import load_config
            section = (load_config() or {}).get("inkbot") or {}
            value = str(section.get("password_chats_owner") or "").strip() if isinstance(section, dict) else ""
        except Exception:
            value = ""
    provider, colon, user = value.partition(":")
    if not colon or not provider.strip() or not user.strip() or value.startswith("auth:"):
        return None
    return f"{provider.strip()}:{user.strip()}"


def install_password_chats() -> str:
    """Wrap ``authorize_history`` once per process so the named login owns unclaimed ``basic:`` chats.
    Returns "installed", "off" (no login named) or "absent" (a reworked Hermes)."""
    owner = password_chats_owner()
    if owner is None:
        return "off"
    try:
        import json
        labels, name = _labels()
        if name == "login_label":
            from persistence.sqlite.authority import _binding_history as binding
            from persistence.core.errors import AuthorityRefusal as RuntimeStoreError
        else:
            import hermes_state_mutation_binding as binding
            from hermes_state_runtime import RuntimeStoreError
    except Exception:
        return "absent"
    original = getattr(binding, "authorize_history", None)
    sources = getattr(binding, "_history_sources", None)
    history_row = getattr(binding, "_history_row", None)
    prefix = getattr(binding, "BINDING_PREFIX", None)
    if not callable(original) or not (callable(sources) or callable(history_row)) or not callable(getattr(labels, name, None)) \
            or not isinstance(prefix, str):
        return "absent"
    if getattr(original, PASSWORD_MARK, False):
        return "installed"

    def handed_over(conn, actor, session_id, rule) -> bool:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            return False
        stamp = row["user_id"]
        if not isinstance(stamp, str) or not stamp.startswith(PASSWORD_PREFIX) or not stamp[len(PASSWORD_PREFIX):].strip():
            return False
        if row["session_key"] or row["chat_id"] or row["origin_json"]:
            return False
        if not (history_row(row, rule) if history_row else row["source"] in sources()):
            return False
        if conn.execute("SELECT 1 FROM state_meta WHERE key=?", (prefix + session_id,)).fetchone() is not None:
            return False   # claimed already: Hermes's binding decides
        if not (actor.may_create if history_row else "session:create" in actor.capabilities):
            return False
        # Through the module, so a Nous login maps as install() taught it.
        return getattr(labels, name)(actor.subject) == owner

    def authorize_history(conn, actor, session_id, *, claim=False, **kwargs):
        rule = kwargs.get("owner")
        try:
            return original(conn, actor, session_id, claim=claim, **kwargs)
        except RuntimeStoreError as refused:
            if refused.reason != "permission_denied" or not handed_over(conn, actor, session_id, rule):
                raise
        if claim:
            conn.execute("INSERT INTO state_meta(key,value) VALUES(?,?)", (
                prefix + session_id, json.dumps([actor.profile_id, actor.subject], separators=(",", ":"))))
        return True

    authorize_history.__doc__ = original.__doc__
    authorize_history.__wrapped__ = original
    setattr(authorize_history, PASSWORD_MARK, True)
    binding.authorize_history = authorize_history
    return "installed"


def host_subject() -> str | None:
    """The subject the gateway gives the desktop app on this computer: ``uid:<this user>`` (gateway/control_socket.py).
    None where there is no such user (Windows)."""
    getuid = getattr(os, "getuid", None)
    return f"uid:{getuid()}" if callable(getuid) else None


def install_desktop_opens() -> str:
    """Wrap ``validate_legacy_row`` once per process so the desktop app can open the chats the app made.
    Returns "installed", "not needed" (Hermes already opens them) or "absent" (a reworked Hermes)."""
    host = host_subject()
    try:
        labels, name = _labels()
        if name == "login_label":
            migration = labels
            from persistence.sqlite.authority import _local_migration as sqlite_migration
            from persistence.core.errors import AuthorityRefusal as RuntimeStoreError
        else:
            import hermes_state_local_migration as migration
            from hermes_state_runtime import RuntimeStoreError
            sqlite_migration = None
    except Exception:
        return "absent"
    original = getattr(migration, "validate_legacy_row", None)
    if host is None or not callable(original) or not callable(getattr(labels, name, None)):
        return "absent"
    if getattr(original, DESKTOP_MARK, False):
        return "installed"

    class _Probe:
        def _own_profile_name(self):
            return None
    try:
        original(_Probe(), {"source": "desktop", "user_id": "basic:probe", "profile_name": None}, subject=host)
        return "not needed"
    except RuntimeStoreError:
        pass
    except Exception:
        return "absent"

    def opener_may(row, subject) -> bool:
        stamp = row.get("user_id")
        if not isinstance(stamp, str) or not subject:
            return False
        provider, colon, user = stamp.partition(":")
        if not colon or not user.strip():
            return False
        if subject == host:
            # A dashboard login's stamp only: never another computer user's ``uid:`` or a messaging account.
            return provider in LOGIN_PROVIDERS
        # Through the module, so a Nous login maps as install() taught it.
        return getattr(labels, name)(subject) == stamp

    def validate_legacy_row(db, row, *, subject=None, **kwargs):
        try:
            return original(db, row, subject=subject, **kwargs)
        except RuntimeStoreError as refused:
            if refused.reason != "not_found" or not opener_may(row, subject):
                raise
        # Hermes's own check once more without the stamp: anything else it refuses stays refused.
        return original(db, {**row, "user_id": None}, subject=subject, **kwargs)

    validate_legacy_row.__doc__ = original.__doc__
    validate_legacy_row.__wrapped__ = original
    setattr(validate_legacy_row, DESKTOP_MARK, True)
    # The SQLite adoption transaction also checks the row via a captured import.
    if getattr(sqlite_migration, "validate_legacy_row", None) is original:
        sqlite_migration.validate_legacy_row = validate_legacy_row
    migration.validate_legacy_row = validate_legacy_row
    return "installed"