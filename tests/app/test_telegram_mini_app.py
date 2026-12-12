"""Signed Telegram launches, scoped browser access, and single-claim continuation."""

import asyncio
import hmac
import json
import time
from urllib.parse import urlencode

import httpx
import pytest
from pydantic import SecretStr

from harness import AssistantMessage
from theos.services.sandbox.continuations import KIND, BrowserContinuations
from theos.transports.browser.app import create_app
from theos.transports.telegram.mini_app import TOKEN_KIND, issue_token, verified_user
from theos.transports.telegram.polling import Telegram

from .conftest import collect
from .test_managed_browser import browser_boxes as browser_boxes
from .test_telegram_turn_activity import fake_messages

BOT_TOKEN = "123456789:isolated-mini-app-test-token"
HEADERS = {"X-Theos-Request": "1", "Origin": "https://theos.test"}


def signed(user_id=123, *, issued=None, **extra):
    fields = {
        "auth_date": str(int(time.time()) if issued is None else issued),
        "user": json.dumps({"id": user_id, "first_name": "Asha 🌿"}),
        "query_id": "isolated-launch",
        **extra,
    }
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.digest(b"WebAppData", BOT_TOKEN.encode(), "sha256")
    fields["hash"] = hmac.new(secret, check.encode(), "sha256").hexdigest()
    return urlencode(fields)


@pytest.fixture
def private_task(runtime):
    runtime.settings.telegram_token = SecretStr(BOT_TOKEN)
    runtime.settings.telegram_users = {123, 456}
    runtime.settings.web_url = "https://theos.test"
    runtime.settings.sandbox.enabled = True
    return runtime.db.create_session(
        "telegram:123", "gpt-6-luna", "none", "telegram-private", "123:0"
    )


def client(runtime):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="https://theos.test",
        headers=HEADERS,
    )


@pytest.mark.parametrize(
    "bad",
    [
        lambda: signed(issued=int(time.time()) - 301),
        lambda: signed(issued=int(time.time()) + 60),
        lambda: signed() + "&user=forged",
        lambda: signed().replace("isolated-launch", "changed"),
        lambda: signed(user=json.dumps({"id": "123"})),
        lambda: signed(user=json.dumps({"id": 123, "is_bot": True})),
        lambda: "user=123&hash=unsigned",
    ],
)
async def test_launch_rejects_untrusted_identity_without_storing_it(runtime, private_task, bad):
    async with client(runtime) as api:
        response = await api.post(
            "/api/telegram-mini/auth",
            json={
                "init_data": bad(),
                "session_id": private_task["id"],
            },
        )
    assert response.status_code == 403
    assert "hash=" not in response.text
    assert not runtime.db.records("telegram:123", TOKEN_KIND)


async def test_signed_identity_and_task_scoping_do_not_grant_workspace_access(
    runtime, private_task
):
    assert verified_user(runtime.settings, signed(signature="optional-signature")) == 123
    own_other = runtime.db.create_session(
        "telegram:123", "gpt-6-luna", "none", "telegram-private", "123:1"
    )
    foreign = runtime.db.create_session(
        "telegram:456", "gpt-6-luna", "none", "telegram-private", "456:0"
    )
    async with client(runtime) as api:
        response = await api.post(
            "/api/telegram-mini/auth",
            json={"init_data": signed(), "session_id": private_task["id"]},
        )
        assert response.status_code == 200
        token = response.json()["token"]
        assert not response.cookies
        auth = {"Authorization": "Bearer " + token}
        path = f"/api/telegram-mini/sessions/{private_task['id']}/browser"
        assert (await api.get(path, headers=auth)).status_code == 200
        for session in [own_other, foreign]:
            assert (
                await api.get(f"/api/telegram-mini/sessions/{session['id']}/browser", headers=auth)
            ).status_code == 403
        assert (await api.get("/api/sessions", headers=auth)).status_code == 401
        assert (
            await api.get(f"/api/sessions/{private_task['id']}/browser", headers=auth)
        ).status_code == 401
        assert (
            await api.get(path, headers={"Authorization": "Bearer " + "a" * 32})
        ).status_code == 403
        assert (
            await api.post(
                "/api/telegram-mini/auth", json={"init_data": signed(), "session_id": foreign["id"]}
            )
        ).status_code == 404
        runtime.settings.telegram_users = {456}
        assert (await api.get(path, headers=auth)).status_code == 403
    stored = runtime.db.records("telegram:123", TOKEN_KIND)
    assert token not in json.dumps(stored)
    assert BOT_TOKEN not in json.dumps(stored)


async def test_launch_expiry_enrollment_and_nonprivate_tasks(runtime, private_task):
    other = runtime.db.create_session("telegram:123", "gpt-6-luna", "none")
    async with client(runtime) as api:
        assert (
            await api.post(
                "/api/telegram-mini/auth", json={"init_data": signed(), "session_id": other["id"]}
            )
        ).status_code == 403
        response = await api.post(
            "/api/telegram-mini/auth",
            json={"init_data": signed(), "session_id": private_task["id"]},
        )
        record = runtime.db.records("telegram:123", TOKEN_KIND)[0]
        runtime.db.put_record("telegram:123", TOKEN_KIND, record["id"], {**record, "expires": 0})
        auth = {"Authorization": "Bearer " + response.json()["token"]}
        assert (
            await api.get(f"/api/telegram-mini/sessions/{private_task['id']}/browser", headers=auth)
        ).status_code == 403
        runtime.settings.telegram_access_code = SecretStr("enrollment-required")
        assert (
            await api.post(
                "/api/telegram-mini/auth",
                json={"init_data": signed(), "session_id": private_task["id"]},
            )
        ).status_code == 403


async def test_launch_validation_never_echoes_signed_data(runtime, private_task):
    async with client(runtime) as api:
        response = await api.post(
            "/api/telegram-mini/auth", json={"init_data": "secret-launch-data", "session_id": "bad"}
        )
        assert response.status_code == 400
        assert "secret-launch-data" not in response.text
        assert (
            await api.post(
                "/api/telegram-mini/auth", headers={"Origin": "https://evil.test"}, json={}
            )
        ).status_code == 403


async def test_main_app_resolves_active_task_without_an_explicit_session(
    runtime, private_task, browser_boxes
):
    with pytest.raises(ValueError, match="Ask Theos"):
        issue_token(runtime, signed())
    await runtime.browsers.control.take("telegram:123", private_task["id"], 0)
    result = issue_token(runtime, signed())
    assert result["session_id"] == private_task["id"]


async def test_resume_survives_panel_close_and_delivers_once_to_the_same_chat(
    runtime, private_task, browser_boxes, scripted_models
):
    owner, session_id = "telegram:123", private_task["id"]
    await collect(runtime.start(owner, session_id, "Find my latest invoice."))
    await runtime.browsers.control.take(owner, session_id, 0, "Please sign in.")
    scripted_models.responses.append([AssistantMessage("Your latest invoice is paid.")])
    async with client(runtime) as api:
        response = await api.post(
            "/api/telegram-mini/auth", json={"init_data": signed(), "session_id": session_id}
        )
        auth = {"Authorization": "Bearer " + response.json()["token"]}
        path = f"/api/telegram-mini/sessions/{session_id}/browser/resume"
        first, duplicate = await asyncio.gather(
            *[api.post(path, headers=auth, json={"revision": 1}) for _ in range(2)]
        )
        assert first.status_code == duplicate.status_code == 200
        assert first.json()["continuation"] == duplicate.json()["continuation"] == "queued"
    # The HTTP client is closed before the scheduler starts delivery.
    bot = Telegram(runtime)
    messages, _ = fake_messages(bot)
    jobs = runtime.browsers.continuations
    jobs.tick(bot)
    await asyncio.gather(*jobs.workers)
    assert jobs.latest(owner, session_id)["status"] == "completed"
    assert any("Your latest invoice is paid." in item["text"] for item in messages.values())
    assert all(item["chat_id"] == 123 for item in messages.values())
    saved = runtime.db.session(owner, session_id)["history"]
    assert "isolated-launch" not in saved and BOT_TOKEN not in saved
    assert "Resume the browser task." in saved
    async with client(runtime) as api:
        again = await api.post(path, headers=auth, json={"revision": 1})
        assert again.json()["continuation"] == "completed"
    before = len(messages)
    jobs.tick(bot)
    assert not jobs.workers
    assert len(messages) == before
    assert runtime.db.one(
        "SELECT encrypted FROM credentials WHERE owner=? AND service='browser'", (owner,)
    )


@pytest.mark.parametrize("change", ["history", "control", "access", "restart"])
async def test_queued_resume_rechecks_history_control_access_and_restart(
    runtime, private_task, browser_boxes, change
):
    owner, session_id = "telegram:123", private_task["id"]
    await runtime.browsers.control.take(owner, session_id, 0)
    jobs = runtime.browsers.continuations
    await jobs.enqueue(owner, session_id, 1)
    if change == "history":
        await collect(runtime.start(owner, session_id, "A newer request."))
    elif change == "control":
        await runtime.browsers.control.take(owner, session_id, 2)
    elif change == "access":
        runtime.settings.telegram_users = {456}
    else:
        row = jobs.latest(owner, session_id)
        runtime.db.put_record(owner, KIND, row["id"], {**row, "status": "running"})
        jobs = BrowserContinuations(runtime.browsers)
    bot = Telegram(runtime)
    messages, _ = fake_messages(bot)
    jobs.tick(bot)
    await asyncio.gather(*jobs.workers)
    assert jobs.latest(owner, session_id)["status"] == {
        "access": "denied",
        "restart": "uncertain",
    }.get(change, "superseded")
    assert not messages


async def test_queued_resume_survives_restart_but_uncertain_delivery_is_not_replayed(
    runtime, private_task, browser_boxes
):
    owner, session_id = "telegram:123", private_task["id"]
    await runtime.browsers.control.take(owner, session_id, 0)
    await runtime.browsers.continuations.enqueue(owner, session_id, 1)
    jobs = BrowserContinuations(runtime.browsers)
    bot = Telegram(runtime)

    async def fail(*args):
        raise RuntimeError("Uncertain Telegram delivery")

    bot.render = fail
    jobs.tick(bot)
    await asyncio.gather(*jobs.workers)
    assert jobs.latest(owner, session_id)["status"] == "uncertain"
    jobs = BrowserContinuations(runtime.browsers)
    jobs.tick(bot)
    assert not jobs.workers


async def test_failed_enqueue_keeps_human_control(
    runtime, private_task, browser_boxes, monkeypatch
):
    owner, session_id = "telegram:123", private_task["id"]
    await runtime.browsers.control.take(owner, session_id, 0)
    original = runtime.db.put_record

    def fail(owner, kind, key, value):
        if kind == KIND:
            raise RuntimeError("Storage failed")
        return original(owner, kind, key, value)

    monkeypatch.setattr(runtime.db, "put_record", fail)
    with pytest.raises(RuntimeError, match="Storage failed"):
        await runtime.browsers.continuations.enqueue(owner, session_id, 1)
    assert runtime.browsers.control.status(owner, session_id)["human"]
    assert runtime.browsers.control.status(owner, session_id)["revision"] == 1


async def test_telegram_renderer_adds_a_task_specific_web_app_button(runtime, private_task):
    bot = Telegram(runtime)
    messages, _ = fake_messages(bot)

    async def events():
        yield {
            "type": "tool",
            "name": "request_browser_control",
            "call_id": "login",
            "status": "completed",
        }
        yield {"type": "assistant_complete", "text": "Please sign in."}

    from types import SimpleNamespace

    await bot.render(
        SimpleNamespace(owner="telegram:123", session_id=private_task["id"], events=events),
        123,
        None,
    )
    button = next(
        item["reply_markup"]["inline_keyboard"][0][0]
        for item in messages.values()
        if "reply_markup" in item
    )
    assert (
        button["web_app"]["url"] == "https://theos.test/mini/browser?session=" + private_task["id"]
    )


async def test_new_takeover_during_profile_save_cannot_be_released_by_old_resume(
    runtime, private_task, browser_boxes, monkeypatch
):
    owner, session_id = "telegram:123", private_task["id"]
    await runtime.browsers.control.take(owner, session_id, 0)
    saving, finish = asyncio.Event(), asyncio.Event()
    original = runtime.browsers.save

    async def save(*args):
        saving.set()
        await finish.wait()
        await original(*args)

    monkeypatch.setattr(runtime.browsers, "save", save)
    resume = asyncio.create_task(runtime.browsers.continuations.enqueue(owner, session_id, 1))
    await saving.wait()
    takeover = asyncio.create_task(runtime.browsers.control.take(owner, session_id, 1))
    await asyncio.sleep(0)
    finish.set()
    with pytest.raises(ValueError, match="control changed"):
        await resume
    await takeover
    assert runtime.browsers.control.status(owner, session_id)["human"]
    assert not runtime.browsers.continuations.latest(owner, session_id)


async def test_current_resume_status_survives_a_late_older_delivery(runtime, private_task):
    owner, session_id = "telegram:123", private_task["id"]
    runtime.db.put_record(
        owner,
        "browser_control",
        "active",
        {"revision": 4, "human": False, "session": session_id, "reason": ""},
    )
    runtime.db.put_record(
        owner,
        KIND,
        session_id + ":3",
        {"session": session_id, "revision": 4, "status": "queued", "history": "current"},
    )
    runtime.db.put_record(
        owner,
        KIND,
        session_id + ":1",
        {"session": session_id, "revision": 2, "status": "completed", "history": "older"},
    )
    token = issue_token(runtime, signed(), session_id)["token"]
    async with client(runtime) as api:
        response = await api.get(
            f"/api/telegram-mini/sessions/{session_id}/browser",
            headers={"Authorization": "Bearer " + token},
        )
    assert response.json()["continuation"] == "queued"
