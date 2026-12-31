"""Optional, single-use recovery phrases for the existing browser owner."""

import re
import secrets
from functools import lru_cache
from importlib.resources import files

from . import browser_passwords

WORD_COUNT = 8


@lru_cache(maxsize=1)
def words():
    # EFF Short Wordlist #1, bundled with attribution; no network access at runtime.
    return tuple(
        line.split()[1]
        for line in files("theos.storage")
        .joinpath("eff_short_wordlist_1.txt")
        .read_text()
        .splitlines()
        if "-" not in line.split()[1]
    )


def create():
    phrase = "-".join(secrets.choice(words()) for _ in range(WORD_COUNT))
    salt = secrets.token_bytes(16)
    return phrase, salt, browser_passwords.derive(phrase, salt)


def canonical(phrase):
    # Hyphens or whitespace are interchangeable for manual entry and pasted backups.
    return "-".join(re.split(r"[-\s]+", phrase.strip().lower()))


def verify(phrase, row):
    return browser_passwords.verify(canonical(phrase), row)


def for_owner(settings, db, owner):
    password = browser_passwords.for_owner(settings, db, owner)
    row = db.one("SELECT * FROM browser_recovery_phrases WHERE owner=?", (owner,))
    if not password or not row or row["configured_token_hash"] != password["configured_token_hash"]:
        return None
    return row


def save(settings, db, owner, salt, digest):
    password = browser_passwords.for_owner(settings, db, owner)
    if not password:
        raise ValueError("Set a password before adding a recovery phrase.")
    db.execute(
        "INSERT INTO browser_recovery_phrases VALUES (?,?,?,?) "
        "ON CONFLICT(owner) DO UPDATE SET salt=excluded.salt, digest=excluded.digest, "
        "configured_token_hash=excluded.configured_token_hash",
        (owner, salt, digest, password["configured_token_hash"]),
    )
