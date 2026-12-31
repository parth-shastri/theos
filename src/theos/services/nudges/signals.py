"""Read bounded evidence. No service write, general tool loop or conversation export."""

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from harness import RunContext
from theos.services.gmail.client import resource_id
from theos.services.gmail.content import message_summary
from theos.services.memory.automation import SECRET

logger = logging.getLogger("theos")
REMOTE = {"gmail", "calendar", "slack", "github", "health"}


@dataclass(frozen=True)
class Signal:
    source: str
    key: str
    detail: str
    expires: float


def signal(source, key, detail, expires):
    # Retain the fingerprint, not the underlying account data, for repeat suppression.
    digest = hashlib.sha256(f"{source}:{key}".encode()).hexdigest()
    return Signal(source, digest, str(detail)[:600], expires)


def connected(runtime, owner, source):
    if source == "github":
        subscription = runtime.github_events.subscription(owner) or {}
        return bool(subscription.get("enabled")) and runtime.github.connected(owner)
    if source == "slack":
        return runtime.slack.connected(owner)
    if source in REMOTE:
        return bool(
            runtime.db.one("SELECT 1 FROM credentials WHERE owner=? AND service=?", (owner, source))
        )
    return True


async def calendar(client, owner, now):
    """Free/busy is authoritative. Failure or a current meeting defers the whole check."""
    end = now + timedelta(hours=6)
    bounds = {"timeMin": now.isoformat(), "timeMax": end.isoformat(), "timeZone": str(now.tzinfo)}
    result = await client.request(
        owner, "POST", "freeBusy", json={**bounds, "items": [{"id": "primary"}]}
    )
    calendars = result.get("calendars", {})
    if len(calendars) != 1:
        return None
    data = next(iter(calendars.values()))
    if data.get("errors") or not isinstance(data.get("busy"), list):
        return None
    intervals = sorted(
        (datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"]))
        for row in data["busy"]
    )
    for start, stop in intervals:
        if stop <= start or start <= now < stop or now < start <= now + timedelta(minutes=5):
            return None
    gap_end = min([end] + [start.astimezone(now.tzinfo) for start, _ in intervals if start > now])
    events = await client.request(
        owner,
        "GET",
        "calendars/primary/events",
        params={
            **bounds,
            "maxResults": 8,
            "singleEvents": "true",
            "orderBy": "startTime",
            "fields": "items(id,status,summary,start,end,transparency)",
        },
    )
    rows = []
    for event in events.get("items", []):
        if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
            continue
        start = event.get("start", {}).get("dateTime")
        if start and datetime.fromisoformat(start) > now:
            rows.append(
                signal(
                    "calendar",
                    event["id"] + start,
                    {"event": event.get("summary", "Busy")[:140], "start": start},
                    datetime.fromisoformat(start).timestamp(),
                )
            )
    return rows, gap_end


async def gmail(client, owner, now):
    page = await client.request(
        owner,
        "GET",
        "messages",
        params={
            "q": "in:inbox is:unread newer_than:2d -category:promotions -in:spam -in:trash",
            "maxResults": 5,
        },
    )
    rows = []
    for message in page.get("messages", [])[:5]:
        identifier = resource_id(message["id"])
        item = await client.request(
            owner,
            "GET",
            "messages/" + identifier,
            params={"format": "metadata", "metadataHeaders": ["Subject", "Date"]},
        )
        labels = set(item.get("labelIds", []))
        if not {"INBOX", "UNREAD"} <= labels or {"SPAM", "TRASH"} & labels:
            continue
        summary = message_summary(item)
        detail = {
            key: summary[key][:200] for key in ("subject", "date", "snippet") if key in summary
        }
        if detail:
            rows.append(signal("gmail", identifier, detail, now.timestamp() + 600))
    return rows


async def slack(account, owner, now):
    # Use the connector's vetted, schema-validated public search only.
    tools = await account.tools(owner)
    search = next((tool for tool in tools if tool.name == "slack_search_public"), None)
    if not search:
        return []
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    args = search.input_model.model_validate({"arguments": {"query": "to:me after:" + yesterday}})
    result = await search.execute(args, RunContext(deps=None))
    rows = []
    for item in result.get("content", [])[:3]:
        value = item.get("text", "").strip()
        if not value:
            continue
        # Do not turn a search status or an empty result into an attention event.
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            messages = parsed.get("messages", parsed.get("matches", []))
            if isinstance(messages, dict):
                messages = messages.get("matches", [])
            for message in messages[:3]:
                if isinstance(message, dict) and message.get("text"):
                    rows.append(
                        signal(
                            "slack",
                            message.get("ts") or message["text"],
                            message["text"],
                            now.timestamp() + 600,
                        )
                    )
        elif len(value) > 40:
            rows.append(signal("slack", value[:600], value, now.timestamp() + 600))
    return rows


def local(db, session, source, now):
    owner = session["owner"]
    at = now.timestamp()
    if source == "reminders":
        rows = db.rows(
            "SELECT id,text,due FROM reminders WHERE owner=? AND status='pending' "
            "AND due BETWEEN ? AND ? ORDER BY due LIMIT 8",
            (owner, at + 900, at + 6 * 3600),
        )
        return [
            signal(
                source,
                (r["id"], r["due"]),
                {
                    "due": datetime.fromtimestamp(r["due"], now.tzinfo).isoformat(),
                    "text": r["text"][:240],
                },
                r["due"],
            )
            for r in rows
        ]
    if source == "chat" and session["updated"] >= at - 3 * 86400:
        rows = []
        for message in json.loads(session["history"])[-24:]:
            display = message.get("display", {})
            created = display.get("created_at", 0)
            text = message.get("content", "")
            if (
                message["type"] != "user"
                or not at - 3 * 86400 <= created <= at
                or message.get("images")
                or display.keys()
                & {"attachment_files", "image_files", "workspace_files", "user_text"}
                or not text.strip()
                or text.lstrip().startswith(("Scheduled task:", "/"))
            ):
                continue
            rows.append(
                signal(
                    source,
                    text,
                    {
                        "at": datetime.fromtimestamp(created, now.tzinfo).isoformat(),
                        "text": text[:320],
                    },
                    created + 3 * 86400,
                )
            )
        return rows[-4:]
    if source == "github":
        # No webhook text, payloads, repository names or URLs in model input.
        row = db.one(
            "SELECT COUNT(*) AS n, MAX(created) AS latest FROM github_notifications "
            "WHERE owner=? AND read=0 AND browser_dismissal IS NULL AND created>?",
            (owner, at - 86400),
        )
        if row["n"]:
            return [
                signal(
                    source,
                    row["latest"],
                    f"{row['n']} unread GitHub alerts from the past day",
                    at + 600,
                )
            ]
    if source == "health":
        imported = db.record(owner, "health", "last_import")["at"]
        if not 0 <= at - imported <= 14 * 3600:
            return []
        days = db.record(owner, "health", "summary")["days"]
        readings = []
        for day in days[-7:]:
            if (
                not (now.date() - timedelta(days=7)).isoformat()
                <= day["date"]
                < now.date().isoformat()
            ):
                continue
            row = {"date": day["date"]}
            if "steps" in day:
                row["steps"] = day["steps"]
            if day.get("sleep"):
                row["sleep_minutes"] = sum(part["minutes"] for part in day["sleep"])
            if len(row) > 1:
                readings.append(row)
        if (
            len(readings) >= 3
            and readings[-1]["date"] >= (now.date() - timedelta(days=2)).isoformat()
        ):
            return [signal(source, readings[-1]["date"], readings, imported + 14 * 3600)]
    if source == "activity":
        rows = db.rows(
            "SELECT id,kind,value FROM records WHERE owner=? AND kind IN ('workout','meal') "
            "AND updated>=? ORDER BY updated DESC LIMIT 6",
            (owner, at - 3 * 86400),
        )
        recent = []
        for row in rows:
            value = json.loads(row["value"])
            when = value.get("performed_at") or value.get("eaten_at")
            if not when:
                continue
            event_time = datetime.fromisoformat(when).timestamp()
            if not at - 3 * 86400 <= event_time <= at:
                continue
            keys = {"session_type", "completion_status", "performed_at", "meal_type", "eaten_at"}
            recent.append(
                signal(
                    source,
                    row["id"],
                    {k: v for k, v in value.items() if k in keys},
                    event_time + 3 * 86400,
                )
            )
        return recent
    return []


async def collect(runtime, session, config, now, *, still_allowed=None):
    """Skip unavailable optional sources. Never infer availability from a partial calendar."""
    owner = session["owner"]
    evidence = []
    free_until = None
    # Run the optional busy check before requesting any other account data.
    for source in sorted(config.sources, key=lambda name: name != "calendar"):
        if still_allowed is not None and not still_allowed():
            return [], None
        try:
            if not connected(runtime, owner, source):
                if source == "calendar":
                    return [], None
                continue
            async with asyncio.timeout(12):
                if source == "calendar":
                    result = await calendar(runtime.calendar, owner, now)
                    if result is None:
                        return [], None
                    rows, free_until = result
                elif source == "gmail":
                    rows = await gmail(runtime.gmail, owner, now)
                elif source == "slack":
                    rows = await slack(runtime.slack, owner, now)
                else:
                    rows = local(runtime.db, session, source, now)
            evidence.extend(r for r in rows if not SECRET.search(r.detail))
        except Exception as error:
            logger.warning(
                "nudge_read_failed", extra={"source": source, "error_type": type(error).__name__}
            )
            if source == "calendar":
                return [], None
    return evidence, free_until
