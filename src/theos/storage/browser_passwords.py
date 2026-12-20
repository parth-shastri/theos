"""Password strength, salted password hashes, and browser account binding."""

import hashlib
import hmac
import re
import secrets
from unicodedata import normalize

from zxcvbn.frequency_lists import FREQUENCY_LISTS

from . import browser_access

MIN_LENGTH = 12
MAX_LENGTH = 128
DUMMY_SALT = secrets.token_bytes(16)
COMMON_PASSWORDS = frozenset(FREQUENCY_LISTS["passwords"]) | {
    "passwordpassword",
    "123456789012345",
}


def derive(password, salt):
    """Use the OWASP scrypt profile with 32 MiB of working memory."""
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32
    )


def canonical(password):
    return normalize("NFC", password)


def create(password, confirmation, user_inputs):
    password = canonical(password)
    if password != canonical(confirmation):
        raise ValueError("The passwords do not match.")
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ValueError(f"Use {MIN_LENGTH} to {MAX_LENGTH} characters.")
    if any(ord(character) < 32 or 127 <= ord(character) <= 159 for character in password):
        raise ValueError("Use printable characters and spaces in your password.")
    if (
        len(set(password)) == 1
        or password.strip().casefold() in COMMON_PASSWORDS
        or password.casefold() in {value.casefold() for value in user_inputs if value}
    ):
        raise ValueError("This password is too common. Try a few words of your own.")
    salt = secrets.token_bytes(16)
    return salt, derive(password, salt)


def verify(password, row):
    password = canonical(password)
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        return False
    digest = derive(password, row["salt"] if row else DUMMY_SALT)
    return hmac.compare_digest(digest, row["digest"] if row else bytes(32)) and row is not None


def for_owner(settings, db, owner):
    row = db.one("SELECT * FROM browser_passwords WHERE owner=?", (owner,))
    if row is None:
        return None
    configured = settings.users.get(owner)
    if configured is not None:
        current = browser_access.fingerprint(configured.get_secret_value())
        return row if row["configured_token_hash"] == current else None
    if row["configured_token_hash"] is not None:
        return None
    try:
        browser_access.require_enrolled(settings, db, owner)
    except PermissionError:
        return None
    return row


def login_owner(settings, db, account):
    """Resolve an operator-assigned login alias without changing the account owner."""
    if account in settings.users or db.one("SELECT id FROM users WHERE id=?", (account,)):
        return account
    row = db.one("SELECT owner FROM browser_login_aliases WHERE alias=?", (account,))
    return row["owner"] if row else account


def login_account(db, owner):
    """Show the shorter login name when this owner has one."""
    row = db.one("SELECT alias FROM browser_login_aliases WHERE owner=?", (owner,))
    return row["alias"] if row else owner


def save_account(settings, db, owner, account):
    """Claim a case-insensitive login name without changing ownership of saved data."""
    if account is None:
        return
    if account == owner and not re.fullmatch(r"[A-Za-z0-9_]{3,64}", account):
        return
    account = account.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,64}", account):
        raise ValueError("Use 3 to 64 letters, numbers, or underscores for your username.")
    # A login alias must never shadow another alias, configured ID, or stored owner ID.
    ids = db.rows("SELECT id FROM users WHERE lower(id)=?", (account,))
    alias = db.one("SELECT owner FROM browser_login_aliases WHERE alias=?", (account,))
    if (
        any(row["id"] != owner for row in ids)
        or any(key.lower() == account and key != owner for key in settings.users)
        or (alias and alias["owner"] != owner)
    ):
        raise ValueError("That username is unavailable. Choose another.")
    db.execute(
        "INSERT INTO browser_login_aliases(alias,owner) VALUES (?,?) "
        "ON CONFLICT(owner) DO UPDATE SET alias=excluded.alias",
        (account, owner),
    )


def save(settings, db, owner, salt, digest):
    token = settings.users.get(owner)
    token_hash = browser_access.fingerprint(token.get_secret_value()) if token is not None else None
    db.execute(
        "INSERT INTO browser_passwords VALUES (?,?,?,?) ON CONFLICT(owner) DO UPDATE SET "
        "salt=excluded.salt, digest=excluded.digest, "
        "configured_token_hash=excluded.configured_token_hash",
        (owner, salt, digest, token_hash),
    )


def revoke_other_sessions(db, owner, session):
    db.execute(
        "DELETE FROM browser_credentials WHERE owner=? AND token_hash<>? AND token_hash IN "
        "(SELECT token_hash FROM browser_session_metadata WHERE password_login=1)",
        (owner, browser_access.fingerprint(session)),
    )
