"""Explicit per-owner consent and bounded feedback for private nudges."""

import time
from typing import Literal, get_args
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from theos.services.memory.automation import SECRET
from theos.services.preferences.tools import preferences
from theos.storage.account_access import browser_task_access
from theos.storage.telegram_access import account_access

Source = Literal["calendar", "gmail", "slack", "github", "reminders", "chat", "health", "activity"]
LABELS = {
    "calendar": "Primary calendar",
    "gmail": "Unread Gmail",
    "slack": "Public Slack mentions",
    "github": "GitHub alert count",
    "reminders": "Upcoming reminders",
    "chat": "Recent messages in this chat",
    "health": "Sleep and steps",
    "activity": "Meals and workouts",
}
Feedback = Literal["useful", "later", "mute"]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    sources: list[Source] = Field(default_factory=list, max_length=len(get_args(Source)))
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=21, ge=1, le=24)
    limit: int = Field(default=3, ge=1, le=3)
    priority: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def validate_choices(self):
        if SECRET.search(self.priority):
            raise ValueError("Leave credentials out of your priority.")
        if self.start_hour >= self.end_hour:
            raise ValueError("Choose a daytime window with an end later than the start.")
        if self.enabled and not self.sources:
            raise ValueError("Select at least one source.")
        if len(set(self.sources)) != len(self.sources):
            raise ValueError("Choose each source once.")
        return self


def allowed(runtime, session):
    owner = session["owner"]
    if session["channel"] == "browser":
        return browser_task_access(runtime.settings, runtime.db, owner)
    return (
        session["channel"] == "telegram-private"
        and owner == "telegram:" + session["address"].partition(":")[0]
        and account_access(runtime.settings, runtime.db, owner)
    )


def timezone(runtime, owner):
    return ZoneInfo(preferences(runtime.db, owner, runtime.settings.timezone)["timezone"])


def read(db, owner):
    try:
        return db.record(owner, "nudges", "settings")
    except LookupError:
        return {"config": Preferences().model_dump(), "history": [], "revision": ""}


def save(db, owner, state):
    state["revision"] = uuid4().hex
    db.put_record(owner, "nudges", "settings", state)


def configure(runtime, owner, session_id, config, revision):
    # Never bind a private check to a client-supplied address or a group.
    session = runtime.db.session(owner, session_id)
    if not allowed(runtime, session):
        raise PermissionError("Use a private conversation with current access.")
    state = read(runtime.db, owner)
    if revision != state["revision"]:
        raise ValueError("Nudge settings changed. Reopen the settings.")
    state.update(
        config=config.model_dump(), session=session_id, channel=session["channel"], next_check=0
    )
    save(runtime.db, owner, state)


def feedback(db, owner, identifier, choice: Feedback):
    state = read(db, owner)
    for entry in state["history"]:
        if (
            entry["id"] != identifier
            or entry.get("feedback")
            or entry["at"] < time.time() - 7 * 86400
        ):
            continue
        entry["feedback"] = choice
        if choice == "later":
            # Reassess fresh evidence after snooze. Never resend stale advice.
            state["snooze"] = time.time() + 2 * 3600
        if choice == "mute":
            config = state["config"]
            config["sources"] = [s for s in config["sources"] if s != entry["source"]]
            if not config["sources"]:
                config["enabled"] = False
        save(db, owner, state)
        return True
    return False
