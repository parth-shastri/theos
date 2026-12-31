"""Account access for authenticated browser and private Telegram identities."""

import time

from .telegram_access import account_access as telegram_account_access

RESERVED_PREFIXES = ("telegram:", "telegram-group:", "terminal:")


def browser_account_access(settings, owner, db=None):
    """Allow configured accounts or ready Telegram owners with browser credentials."""
    if owner in settings.users and not owner.startswith(RESERVED_PREFIXES):
        return True
    return bool(
        db is not None
        and telegram_account_access(settings, db, owner)
        and db.one(
            "SELECT 1 FROM browser_credentials WHERE owner=? "
            "AND (expires IS NULL OR expires>?) LIMIT 1",
            (owner, time.time()),
        )
    )


def browser_task_access(settings, db, owner):
    """Recheck browser authority without refreshing a device's inactivity timer."""
    from . import browser_access, browser_passwords

    if browser_account_access(settings, owner):
        return True
    if not owner.startswith("telegram:"):
        return False
    try:
        browser_access.require_enrolled(settings, db, owner)
    except PermissionError:
        return False
    # A retained password or personal token survives signing out of a device.
    if browser_passwords.for_owner(settings, db, owner) is not None:
        return True
    now = time.time()
    return bool(
        db.one(
            "SELECT 1 FROM browser_credentials c LEFT JOIN browser_session_metadata m "
            "ON m.token_hash=c.token_hash WHERE c.owner=? AND (c.expires IS NULL OR c.expires>?) "
            "AND (c.kind='token' OR (c.kind='session' AND m.credential_hash IS NULL AND m.last_used>=?)) LIMIT 1",
            (owner, now, now - browser_access.SESSION_IDLE_SECONDS),
        )
    )


def account_access(settings, db, owner):
    """Keep browser credentials separate from Telegram and terminal credentials."""
    return browser_account_access(settings, owner) or telegram_account_access(settings, db, owner)
