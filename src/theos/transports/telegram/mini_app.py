"""Verify Telegram launch data and issue browser-task capabilities."""

import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import parse_qsl

from theos.storage.telegram_access import account_access

AUTH_WINDOW = 300
TOKEN_LIFETIME = 1800
TOKEN_KIND = "telegram_browser_tokens"


def verified_user(settings, init_data, *, now=None):
    """Authenticate all fields before reading user IDs. Never return raw launch data."""
    now = time.time() if now is None else now
    token = settings.telegram_token.get_secret_value()
    try:
        if not token or not isinstance(init_data, str) or len(init_data) > 16384:
            raise ValueError
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError
        supplied = fields.pop("hash")
        secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
        check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
        expected = hmac.new(secret, check.encode(), "sha256").hexdigest()
        if not hmac.compare_digest(expected, supplied):
            raise ValueError
        issued = int(fields["auth_date"])
        if not now - AUTH_WINDOW <= issued <= now + 30:
            raise ValueError
        user = json.loads(fields["user"])
        if type(user.get("id")) is not int or user["id"] <= 0 or user.get("is_bot"):
            raise ValueError
        return user["id"]
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeError):
        raise PermissionError("Reopen the browser from your private Telegram chat.") from None


def private_task(runtime, owner, session_id):
    if not account_access(runtime.settings, runtime.db, owner):
        raise PermissionError("Complete Theos setup in your private Telegram chat first.")
    if not session_id:
        state = runtime.browsers.control.state(owner)
        session_id = state.get("session")
        if not session_id:
            row = runtime.db.one(
                "SELECT s.id FROM sessions s JOIN records r ON r.owner=s.owner "
                "AND r.id=s.id AND r.kind='browser_tabs' WHERE s.owner=? "
                "AND s.channel='telegram-private' ORDER BY r.updated DESC LIMIT 1",
                (owner,),
            )
            session_id = row["id"] if row else None
    if not session_id:
        raise ValueError("Ask Theos for a browser task in your private Telegram chat first.")
    session = runtime.session(owner, session_id)
    if session["channel"] != "telegram-private":
        raise PermissionError("This browser belongs to another conversation.")
    chat, topic = session["address"].split(":")
    if chat != owner.removeprefix("telegram:") or not topic.isdigit():
        raise PermissionError("The private Telegram conversation address is invalid.")
    return session


def issue_token(runtime, init_data, session_id=None):
    owner = f"telegram:{verified_user(runtime.settings, init_data)}"
    session = private_task(runtime, owner, session_id)
    now = time.time()
    for row in runtime.db.records(owner, TOKEN_KIND):
        if row["expires"] <= now:
            runtime.db.delete_record(owner, TOKEN_KIND, row["id"])
    remaining = runtime.db.records(owner, TOKEN_KIND)
    for row in remaining[7:]:
        runtime.db.delete_record(owner, TOKEN_KIND, row["id"])
    token = secrets.token_urlsafe(32)
    runtime.db.put_record(
        owner,
        TOKEN_KIND,
        hashlib.sha256(token.encode()).hexdigest(),
        {
            "session": session["id"],
            "expires": now + TOKEN_LIFETIME,
        },
    )
    return {"token": token, "session_id": session["id"], "expires": now + TOKEN_LIFETIME}


def token_owner(runtime, token, session_id):
    if not token or len(token) > 128:
        raise PermissionError("Reopen the browser from your private Telegram chat.")
    row = runtime.db.one(
        "SELECT owner,value FROM records WHERE kind=? AND id=?",
        (TOKEN_KIND, hashlib.sha256(token.encode()).hexdigest()),
    )
    if not row:
        raise PermissionError("Reopen the browser from your private Telegram chat.")
    value = json.loads(row["value"])
    if value["expires"] <= time.time() or value["session"] != session_id:
        raise PermissionError("This browser link has expired or belongs to another task.")
    private_task(runtime, row["owner"], session_id)
    return row["owner"]
