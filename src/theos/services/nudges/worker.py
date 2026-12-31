"""Review fresh evidence without tools. Claim a private delivery before sending."""

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from harness import ModelRequest, SystemMessage, UserMessage
from theos.prompts import render
from theos.runtime.model_catalog import generation_options, reasoning_choices
from theos.runtime.models import model_options
from theos.runtime.usage import message_model
from theos.services.memory.automation import SECRET

from .preferences import LABELS, Preferences, allowed, read, timezone
from .signals import collect, connected

logger = logging.getLogger("theos")
HOUR = 3600


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    send: bool
    evidence: list[int] = Field(max_length=4)
    confidence: float = Field(ge=0, le=1)
    message: str = Field(max_length=360)


async def review(runtime, session, context):
    """Use the deployment's default model without a harness turn or writable tools."""
    settings = runtime.settings
    choices = reasoning_choices(settings.provider, settings.model)
    effort = "none" if "none" in choices else "low" if "low" in choices else "default"
    options = model_options(settings.provider, effort)
    options.update(
        generation_options(settings.provider, settings.model, {"max_output_tokens": 1024})
    )
    options["json_schema"] = Suggestion.model_json_schema()
    request = ModelRequest(
        messages=[
            SystemMessage(render("nudges/review.md")),
            UserMessage(json.dumps(context, ensure_ascii=False)),
        ],
        options=options,
    )
    async with asyncio.timeout(30):
        async with runtime.models(settings, settings.model, effort) as model:
            response = await model.generate(request)
    if response.usage:
        runtime.record_usage(
            session, response.usage, model_id=message_model(response) or settings.model
        )
    if response.tool_calls or response.stop_reason in {
        "length",
        "max_tokens",
        "max_output_tokens",
        "incomplete",
    }:
        return None
    return Suggestion.model_validate_json(response.text or "")


def eligible(runtime, session, state, now):
    config = Preferences.model_validate(state["config"])
    if not config.enabled or runtime.closed or not allowed(runtime, session):
        return False
    if not config.start_hour <= now.hour < config.end_hour or now.timestamp() < state.get(
        "snooze", 0
    ):
        return False
    if (
        session["id"] in runtime.active
        or runtime.pending(session["owner"], session["id"])
        or session["status"]
        in {
            "waiting_for_approval",
            "budget_exhausted",
        }
    ):
        return False
    history = state["history"]
    today = sum(
        datetime.fromtimestamp(item["at"], now.tzinfo).date() == now.date() for item in history
    )
    return today < config.limit and all(
        now.timestamp() - item["at"] >= 2 * HOUR for item in history
    )


def accepted(suggestion, rows):
    if (
        not suggestion
        or not suggestion.send
        or suggestion.confidence < 0.85
        or not suggestion.evidence
    ):
        return False
    text = suggestion.message.strip()
    return (
        bool(text)
        and not SECRET.search(text)
        and not re.search(r"@|://|www\.|[\w-]+\.[a-zA-Z]{2,}\b|[\x00-\x1f]", text)
        and all(0 <= i < len(rows) for i in suggestion.evidence)
    )


async def check(runtime, owner, telegram=None):
    db = runtime.db
    state = read(db, owner)
    if not state["config"]["enabled"] or state.get("next_check", 0) > time.time():
        return
    session = db.session(owner, state["session"])
    if session["channel"] == "telegram-private" and telegram is None:
        return
    now = datetime.fromtimestamp(time.time(), timezone(runtime, owner))
    if not eligible(runtime, session, state, now):
        return
    config = Preferences.model_validate(state["config"])
    # Persist the polling boundary before I/O so a restart never replays missed checks.
    state["next_check"] = now.timestamp() + 1800
    history = state["history"] = [
        e for e in state["history"] if now.timestamp() - e["at"] < 7 * 86400
    ]
    db.put_record(owner, "nudges", "settings", state)

    def consent():
        return read(db, owner)["revision"] == state["revision"] and allowed(runtime, session)

    rows, free_until = await collect(runtime, session, config, now, still_allowed=consent)
    recent = {
        key
        for e in history
        if e.get("feedback") != "later" and now.timestamp() - e["at"] < 48 * HOUR
        for key in e["keys"]
    }
    rows = [r for r in rows if r.key not in recent and r.expires > time.time()]

    def current():
        fresh = read(db, owner)
        at = datetime.fromtimestamp(time.time(), timezone(runtime, owner))
        return (
            fresh["revision"] == state["revision"]
            and now.tzinfo == at.tzinfo
            and eligible(runtime, db.session(owner, session["id"]), fresh, at)
            and (free_until is None or free_until.timestamp() > at.timestamp() + 300)
            and all(
                connected(runtime, owner, source)
                for source in ({r.source for r in rows} | ({"calendar"} if free_until else set()))
            )
        )

    if not rows or not current() or runtime.semaphore.locked():
        return
    async with runtime.semaphore:
        suggestion = await review(
            runtime,
            session,
            {
                "now": now.isoformat(),
                "primary_calendar_free_until": free_until.isoformat() if free_until else None,
                "priority": config.priority,
                "useful_sources": [e["source"] for e in history if e.get("feedback") == "useful"],
                "recent_sources": [e["source"] for e in history if e.get("feedback") != "later"],
                "evidence": [
                    {"index": i, "source": row.source, "detail": row.detail}
                    for i, row in enumerate(rows)
                ],
            },
        )
    if not accepted(suggestion, rows) or not current():
        return
    selected = [rows[i] for i in suggestion.evidence]
    if any(r.expires <= time.time() for r in selected):
        return
    # Re-read consent after every slow phase. The claim and inbox insert have no awaits.
    identifier = uuid4().hex
    at = time.time()
    sources = list(dict.fromkeys(r.source for r in selected))
    origin = " + ".join(LABELS[s] for s in sources)
    text = suggestion.message.strip() + "\n" + origin
    send = session["channel"] == "telegram-private"
    history.append(
        {"id": identifier, "at": at, "keys": [r.key for r in selected], "source": sources[0]}
    )
    with db.transaction():
        db.put_record(owner, "nudges", "settings", state)
        db.execute(
            "INSERT INTO notifications(id,owner,session,text,created,delivered) VALUES (?,?,?,?,?,?)",
            ("nudge:" + identifier, owner, session["id"], text, at, 2 if send else 1),
        )
    if send:
        # A failed or interrupted Telegram send is uncertain. Never dispatch it again.
        delivered = -1
        try:
            await telegram.send_nudge(session, identifier, text, LABELS[sources[0]])
            delivered = 1
        finally:
            db.execute(
                "UPDATE notifications SET delivered=? WHERE id=? AND owner=?",
                (delivered, "nudge:" + identifier, owner),
            )


async def tick(runtime, telegram):
    """One sequential, bounded worker. Disabled accounts never perform external reads."""
    for row in runtime.db.rows(
        "SELECT owner FROM records WHERE kind='nudges' AND id='settings' AND json_extract(value,'$.config.enabled')=1"
    ):
        try:
            async with asyncio.timeout(60):
                await check(runtime, row["owner"], telegram)
        except Exception as error:
            logger.warning("nudge_check_failed", extra={"error_type": type(error).__name__})
