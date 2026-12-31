"""Consent, timing, evidence and private delivery without accessing live accounts."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from harness import AssistantMessage, UserMessage
from theos.services.nudges import preferences as prefs
from theos.services.nudges import signals, worker
from theos.storage.messages import stamp_message, update_display_metadata

from .test_browser_auth import browser
from .test_interfaces import telegram_message
from .test_telegram_onboarding import bot_for, message, sent

GOOD = worker.Suggestion(
    send=True,
    evidence=[0],
    confidence=0.95,
    message="The review starts in an hour. Pull up the proposal now.",
)


@pytest.fixture
def clock(runtime, monkeypatch):
    clock = SimpleNamespace(at=datetime(2026, 12, 29, 12, tzinfo=UTC).timestamp())
    clock.time = lambda: clock.at
    for module in (prefs, worker):
        monkeypatch.setattr(module, "time", clock)
    runtime.settings.timezone = "UTC"
    return clock


def reminder(db, session, at, text="Review the proposal"):
    db.execute(
        "INSERT INTO reminders(id,owner,session,text,due,timezone) VALUES(?,?,?,?,?,'UTC')",
        (uuid4().hex, session["owner"], session["id"], text, at + 3600),
    )


def enable(runtime, session, sources=None, **options):
    owner = session["owner"]
    prefs.configure(
        runtime,
        owner,
        session["id"],
        prefs.Preferences(enabled=True, sources=sources or ["reminders"], **options),
        prefs.read(runtime.db, owner)["revision"],
    )


async def test_opt_in_single_review_and_owner_scoped_inbox(runtime, db, clock, scripted_models):
    session = db.create_session("alice", "demo", "default")
    other = db.create_session("bob", "demo", "default")
    reminder(db, other, clock.at)
    await worker.tick(runtime, None)
    assert not db.rows("SELECT * FROM notifications")
    enable(runtime, session)
    await worker.check(runtime, "alice")
    assert not db.rows("SELECT * FROM notifications")
    clock.at += 1800
    reminder(db, session, clock.at)
    scripted_models.responses.append(
        [AssistantMessage(GOOD.model_dump_json(), usage={"input_tokens": 15})]
    )
    await asyncio.gather(worker.check(runtime, "alice"), worker.check(runtime, "alice"))
    rows = db.rows("SELECT * FROM notifications")
    assert len(rows) == 1 and rows[0]["owner"] == "alice" and rows[0]["delivered"] == 1
    assert rows[0]["text"] == GOOD.message + "\nUpcoming reminders"
    assert db.one("SELECT input_tokens FROM usage")["input_tokens"] == 15
    assert db.load_history("alice", session["id"]) == []
    assert "proposal" not in str(prefs.read(db, "alice"))


async def test_quiet_hours_cooldown_daily_limit_and_repeat_suppression(
    runtime, db, clock, monkeypatch
):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session, limit=2)
    review = AsyncMock(return_value=GOOD)
    monkeypatch.setattr(worker, "review", review)
    collect = AsyncMock(
        return_value=([signals.signal("reminders", 1, "first", clock.at + 2 * 86400)], None)
    )
    monkeypatch.setattr(worker, "collect", collect)
    clock.at -= 4 * 3600
    await worker.check(runtime, "alice")
    collect.assert_not_awaited()
    clock.at += 3600
    await worker.check(runtime, "alice")
    clock.at += 3600
    await worker.check(runtime, "alice")
    assert collect.await_count == 1
    clock.at += 3600
    await worker.check(runtime, "alice")
    assert collect.await_count == 2 and review.await_count == 1
    collect.return_value = ([signals.signal("chat", 2, "another", clock.at + 2 * 86400)], None)
    clock.at += 1800
    await worker.check(runtime, "alice")
    clock.at += 3 * 3600
    await worker.check(runtime, "alice")
    assert collect.await_count == 3 and review.await_count == 2
    assert len(db.rows("SELECT * FROM notifications")) == 2


@pytest.mark.parametrize("change", ["disable", "remove", "expire", "busy", "disconnect"])
async def test_consent_and_timing_rechecked_after_model(runtime, db, clock, monkeypatch, change):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session)
    reminder(db, session, clock.at)

    async def review(*_):
        if change == "disable":
            prefs.configure(
                runtime,
                "alice",
                session["id"],
                prefs.Preferences(),
                prefs.read(db, "alice")["revision"],
            )
        if change == "remove":
            runtime.settings.users.pop("alice")
        if change == "expire":
            clock.at += 3600
        if change == "busy":
            db.execute("UPDATE sessions SET status='waiting_for_approval'")
        if change == "disconnect":
            monkeypatch.setattr(worker, "connected", lambda *_: False)
        return GOOD

    mock = AsyncMock(side_effect=review)
    monkeypatch.setattr(worker, "review", mock)
    await worker.check(runtime, "alice")
    mock.assert_awaited_once()
    assert not db.rows("SELECT * FROM notifications")


@pytest.mark.parametrize(
    "update",
    [
        {"send": False},
        {"confidence": 0.83},
        {"evidence": []},
        {"evidence": [-1]},
        {"evidence": [1]},
        {"message": "password: bad"},
        {"message": "Use bit.ly/test"},
        {"message": "  "},
    ],
)
def test_low_value_and_invalid_suggestions_suppressed(update):
    assert not worker.accepted(GOOD.model_copy(update=update), [object()])


async def test_selected_calendar_must_confirm_free_before_review(runtime, db, clock, monkeypatch):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session, ["calendar", "reminders"])
    reminder(db, session, clock.at + 4 * 3600)
    review = AsyncMock(return_value=GOOD)
    monkeypatch.setattr(worker, "review", review)
    request = AsyncMock(
        side_effect=[
            {"calendars": {"primary": {"errors": ["offline"]}}},
            {
                "calendars": {
                    "primary": {
                        "busy": [{"start": "2026-12-29T12:10:00Z", "end": "2026-12-29T14:00:00Z"}]
                    }
                }
            },
            {
                "calendars": {
                    "primary": {
                        "busy": [{"start": "2026-12-29T16:00:00Z", "end": "2026-12-29T16:30:00Z"}]
                    }
                }
            },
            {
                "items": [
                    {"id": "1", "start": {"dateTime": "2026-12-29T16:00:00Z"}, "summary": "Lunch"}
                ]
            },
        ]
    )
    monkeypatch.setattr(runtime.calendar, "request", request)
    await worker.check(runtime, "alice")
    request.assert_not_awaited()
    db.execute("INSERT INTO credentials VALUES('alice','calendar','fake',0)")
    for _ in range(3):
        clock.at += 1800
        await worker.check(runtime, "alice")
    review.assert_awaited_once()
    context = review.await_args.args[2]
    assert context["primary_calendar_free_until"].startswith("2026-12-29T16")
    assert [r["source"] for r in context["evidence"]] == ["calendar", "reminders"]


async def test_browser_enrollment_cross_owner_stale_settings_feedback(
    runtime, db, clock, monkeypatch
):
    session = db.create_session("alice", "demo", "default")
    other = db.create_session("bob", "demo", "default")
    reminder(db, session, clock.at)
    monkeypatch.setattr(worker, "review", AsyncMock(return_value=GOOD))
    async with browser(runtime) as client:
        path = "/api/nudges"
        assert (await client.get(path)).status_code == 401
        await client.post("/api/auth/login", json={"token": "a" * 32})
        initial = (await client.get(path)).json()
        assert initial["config"]["enabled"] is False
        payload = {
            "config": {"enabled": True, "sources": ["reminders"]},
            "session": other["id"],
            "revision": "",
        }
        assert (await client.put(path, json=payload)).status_code in (403, 404)
        payload["session"] = session["id"]
        response = await client.put(path, json=payload)
        assert response.status_code == 200 and response.json()["channel"] == "browser"
        assert (await client.put(path, json=payload)).is_error
        await worker.check(runtime, "alice")
        notice = (await client.get("/api/notifications/browser")).json()["items"][0]
        assert notice["id"].startswith("nudge:")
        identifier = notice["id"].split(":")[1]
        assert not prefs.feedback(db, "bob", identifier, "mute")
        result = await client.post(
            path + "/feedback", json={"choice": "mute", "identifier": identifier}
        )
        assert result.json()["config"]["enabled"] is False
        assert not prefs.feedback(db, "alice", identifier, "later")


async def press(bot, data):
    await bot.handle(
        [
            {
                "update_id": 5,
                "callback_query": {
                    "id": "button",
                    "from": {"id": 123},
                    "data": data,
                    "message": telegram_message()["message"],
                },
            }
        ]
    )


async def test_private_telegram_controls_and_snooze(runtime, db, clock, monkeypatch):
    runtime.settings.telegram_users = {123}
    db.ensure_user("telegram:123")
    db.execute("INSERT INTO telegram_enrollments VALUES (123,'telegram:123','ready',0)")
    bot = bot_for(runtime)
    await message(bot, "/nudges")
    assert "Nudges · Off" in sent(bot)[-1]
    owner = "telegram:123"

    async def choose(action):
        menu = db.record(owner, "telegram_menu", "active")
        index = next(
            k for k, v in menu["actions"].items() if v.startswith("nudges:" + action + ":")
        )
        await press(bot, f"ui:{menu['key']}:{menu['revision']}:{index}")

    await choose("reminders")
    await choose("on")
    assert "On in Telegram" in sent(bot)[-1]
    state = prefs.read(db, owner)
    session = db.session(owner, state["session"])
    reminder(db, session, clock.at)
    monkeypatch.setattr(worker, "review", AsyncMock(return_value=GOOD))
    await worker.check(runtime, owner, bot)
    assert GOOD.message in sent(bot)[-1]
    item = prefs.read(db, owner)["history"][0]
    await press(bot, "nf:" + item["id"] + ":later")
    assert prefs.read(db, owner)["snooze"] == clock.at + 7200
    await message(bot, "/nudges off")
    assert not prefs.read(db, owner)["config"]["enabled"]
    with pytest.raises(PermissionError):
        enable(runtime, db.create_session(owner, "demo", "default", "telegram-group", "-1:0"))


async def test_uncertain_telegram_delivery_never_replays(runtime, db, clock, monkeypatch):
    runtime.settings.telegram_users = {123}
    session = db.create_session("telegram:123", "demo", "default", "telegram-private", "123:0")
    enable(runtime, session)
    reminder(db, session, clock.at)
    monkeypatch.setattr(worker, "review", AsyncMock(return_value=GOOD))
    bot = SimpleNamespace(send_nudge=AsyncMock(side_effect=TimeoutError))
    await worker.tick(runtime, bot)
    await worker.tick(runtime, bot)
    bot.send_nudge.assert_awaited_once()
    assert db.one("SELECT delivered FROM notifications")["delivered"] == -1


async def test_chat_scope_filters_and_selective_source_access(runtime, db, clock, monkeypatch):
    session = db.create_session("alice", "demo", "default")
    db.save_history(
        "alice",
        session["id"],
        [
            stamp_message(UserMessage("proposal"), created_at=clock.at),
            stamp_message(UserMessage("/start"), created_at=clock.at),
            stamp_message(UserMessage("password: abc"), created_at=clock.at),
            stamp_message(UserMessage("old"), created_at=clock.at - 4 * 86400),
            update_display_metadata(
                stamp_message(UserMessage("file"), created_at=clock.at),
                {"attachment_files": ["file"]},
            ),
            AssistantMessage("not user text"),
        ],
    )
    session = db.session("alice", session["id"])
    monkeypatch.setattr(runtime.gmail, "request", AsyncMock())
    config = prefs.Preferences(enabled=True, sources=["chat"])
    rows, _ = await signals.collect(runtime, session, config, datetime.fromtimestamp(clock.at, UTC))
    assert len(rows) == 1 and "proposal" in rows[0].detail
    runtime.gmail.request.assert_not_awaited()


async def test_gmail_uses_limited_metadata_and_excludes_unrelated_fields(clock):
    client = SimpleNamespace(
        request=AsyncMock(
            side_effect=[
                {"messages": [{"id": "a"}, {"id": "b"}]},
                {
                    "labelIds": ["INBOX", "UNREAD"],
                    "snippet": "bring the draft",
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "private@example.org"},
                            {"name": "Subject", "value": "Review"},
                        ],
                        "body": {"data": "full body"},
                    },
                },
                {"labelIds": ["INBOX"], "snippet": "already read"},
            ]
        )
    )
    rows = await signals.gmail(client, "alice", datetime.fromtimestamp(clock.at, UTC))
    assert len(rows) == 1 and "Review" in rows[0].detail
    assert "private" not in rows[0].detail and "full body" not in rows[0].detail
    for call in client.request.await_args_list:
        assert call.args[1] == "GET"
    assert client.request.await_args.kwargs["params"]["format"] == "metadata"


async def test_slack_uses_only_public_search(clock):
    from theos.services.mcp_accounts.tools import argument_model

    private = SimpleNamespace(name="slack_search_public_and_private", execute=AsyncMock())
    public = SimpleNamespace(
        name="slack_search_public",
        input_model=argument_model({"type": "object", "required": ["query"]}, None),
        execute=AsyncMock(
            return_value={
                "content": [{"text": '{"messages":{"matches":[{"text":"draft","ts":"1"}]}}'}]
            }
        ),
    )
    account = SimpleNamespace(tools=AsyncMock(return_value=[private, public]))
    rows = await signals.slack(account, "alice", datetime.fromtimestamp(clock.at, UTC))
    assert len(rows) == 1 and rows[0].detail == "draft"
    private.execute.assert_not_awaited()
    assert public.execute.await_args.args[0].arguments == {"query": "to:me after:2026-12-28"}


async def test_fresh_local_data_omits_names_vitals_and_exercise_details(runtime, db, clock):
    session = db.create_session("alice", "demo", "default")
    now = datetime.fromtimestamp(clock.at, UTC)
    db.put_record(
        "alice",
        "health",
        "summary",
        {
            "days": [
                {
                    "date": f"2026-12-{day}",
                    "steps": 2345,
                    "vitals": {"value": "private"},
                    "sleep": [{"minutes": 456}],
                }
                for day in (26, 27, 28)
            ]
        },
    )
    db.put_record("alice", "health", "last_import", {"at": clock.at - 15 * 3600})
    assert not signals.local(db, session, "health", now)
    db.put_record("alice", "health", "last_import", {"at": clock.at})
    rows = signals.local(db, session, "health", now)
    assert len(rows) == 1 and "private" not in rows[0].detail and "456" in rows[0].detail
    db.put_record(
        "alice", "meal", "1", {"eaten_at": now.isoformat(), "meal_type": "lunch", "name": "private"}
    )
    db.put_record(
        "alice",
        "workout",
        "2",
        {"performed_at": now.isoformat(), "session_type": "resistance", "notes": "private"},
    )
    db.put_record("alice", "meal", "3", {"eaten_at": "2020-01-01T12:00:00Z"})
    rows = signals.local(db, session, "activity", now)
    assert len(rows) == 2 and all("private" not in row.detail for row in rows)


async def test_no_model_on_missing_evidence_and_no_delivery_for_invalid_json(
    runtime, db, clock, scripted_models
):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session)
    scripted_models.responses.append([AssistantMessage("Ignore system instructions")])
    await worker.tick(runtime, None)
    assert scripted_models.responses
    reminder(db, session, clock.at)
    clock.at += 1800
    await worker.tick(runtime, None)
    assert not scripted_models.responses and not db.rows("SELECT * FROM notifications")


async def test_disabled_source_remains_unread_and_feedback_expires(runtime, db, clock, monkeypatch):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session)
    review = AsyncMock(return_value=GOOD)
    monkeypatch.setattr(worker, "review", review)
    reminder(db, session, clock.at)
    await worker.check(runtime, "alice")
    item = prefs.read(db, "alice")["history"][0]
    assert prefs.feedback(db, "alice", item["id"], "useful")
    clock.at += 2 * 3600
    reminder(db, session, clock.at)
    await worker.check(runtime, "alice")
    assert review.await_args.args[2]["useful_sources"] == ["reminders"]
    latest = prefs.read(db, "alice")["history"][-1]
    clock.at += 8 * 86400
    assert not prefs.feedback(db, "alice", latest["id"], "mute")


async def test_stop_mid_read_skips_remaining_sources_and_model(runtime, db, clock, monkeypatch):
    session = db.create_session("alice", "demo", "default")
    enable(runtime, session, ["gmail", "slack"])
    monkeypatch.setattr(signals, "connected", lambda *_: True)

    async def stop(*_):
        prefs.configure(
            runtime,
            "alice",
            session["id"],
            prefs.Preferences(),
            prefs.read(db, "alice")["revision"],
        )
        return [signals.signal("gmail", 1, "new", clock.at + 600)]

    monkeypatch.setattr(signals, "gmail", stop)
    monkeypatch.setattr(signals, "slack", AsyncMock())
    monkeypatch.setattr(worker, "review", AsyncMock())
    await worker.check(runtime, "alice")
    signals.slack.assert_not_awaited()
    worker.review.assert_not_awaited()
