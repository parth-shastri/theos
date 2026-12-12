"""Browser owner isolation, profile recovery, and private login controls."""

import asyncio
import io
import json
import sqlite3
import tarfile
import time
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from theos.services.errors import ServiceError
from theos.services.sandbox import profile
from theos.services.sandbox.browser import ARCHIVE, PROFILE
from theos.services.sandbox.control import BrowserControl
from theos.transports.browser.app import create_app

from .conftest import call_tool


@pytest.fixture
def browser_boxes(runtime, monkeypatch):
    owners, commands = {}, []
    image = io.BytesIO()
    Image.new("RGB", (4, 3), "green").save(image, "PNG")

    class Box:
        def __init__(self, owner):
            self.id = owner + "-browser-1"
            self.data, self.tabs, self.active = {}, {}, None
            self.profile = False
            self.clock = None
            self.auth = {
                "cookies": [{"domain": ".login.example", "name": "session", "value": "secret"}],
                "origins": [{"origin": "https://other.example", "localStorage": []}],
            }
            self.commands = SimpleNamespace(run=self.run)
            self.files = SimpleNamespace(write_file=self.write, read_bytes=self.read)

        async def write(self, path, value):
            self.data[path] = value

        async def read(self, path, **kwargs):
            return self.data[path]

        async def run(self, command, **kwargs):
            import shlex

            commands.append((self.id, command))
            code, result = 0, {"success": True, "data": {}}
            if command.startswith("python -c 'import time;"):
                result = self.clock if self.clock is not None else time.time() * 1000
            elif command.startswith("test -d"):
                code = 0 if self.profile else 1
            elif command.endswith("profile.py restore"):
                assert self.data[ARCHIVE] == b"private profile cookies and IndexedDB"
                self.profile = True
            elif command.endswith("profile.py snapshot"):
                self.data[ARCHIVE] = b"private profile cookies and IndexedDB"
            elif command.startswith("python /tmp/theos-browser/site_data.py "):
                self.auth["cookies"] = []
            elif command.startswith("agent-browser "):
                args = shlex.split(command)[4:]
                if args[:2] == ["tab", "new"]:
                    self.active = args[3]
                    self.tabs[self.active] = "about:blank"
                elif args[0] == "tab":
                    if args[1] not in self.tabs:
                        code, result = 1, {"success": False, "error": "missing tab"}
                    else:
                        self.active = args[1]
                elif args[0] == "open":
                    self.profile = True
                    self.tabs[self.active] = args[1]
                elif args[0] == "get":
                    result["data"] = {"url": self.tabs.get(self.active, "about:blank")}
                elif args[:2] == ["state", "save"]:
                    self.data[PROFILE + "/.theos-auth.json"] = json.dumps(self.auth).encode()
                elif args[0] == "screenshot":
                    self.data[args[1]] = image.getvalue()
            return SimpleNamespace(
                error=None,
                exit_code=code,
                logs=SimpleNamespace(stdout=[SimpleNamespace(text=json.dumps(result))]),
            )

    async def get(owner, session):
        assert session == "persistent-browser"
        return owners.setdefault(owner, Box(owner))

    async def destroy(owner, session):
        owners.pop(owner, None)

    monkeypatch.setattr(runtime.browsers.boxes, "get", get)
    monkeypatch.setattr(runtime.browsers.boxes, "destroy", destroy)
    return owners, commands, Box


async def test_browser_reuses_owner_profile_and_keeps_conversation_tabs(runtime, browser_boxes):
    owners, commands, Box = browser_boxes
    runtime.db.ensure_user("alice")
    runtime.db.ensure_user("bob")
    browser = runtime.browsers
    await browser.execute("alice", "chat-1", ["open", "https://one.example"])
    await browser.execute("alice", "chat-2", ["open", "https://two.example"])
    await browser.execute("bob", "chat-3", ["open", "https://other.example"])
    one, two = await asyncio.gather(
        browser.execute("alice", "chat-1", ["get", "url"]),
        browser.execute("alice", "chat-2", ["get", "url"]),
    )
    assert one["data"]["url"] == "https://one.example"
    assert two["data"]["url"] == "https://two.example"
    assert len(owners) == 2
    row = runtime.db.one(
        "SELECT encrypted FROM credentials WHERE owner='alice' AND service='browser'"
    )
    assert "private profile" not in row["encrypted"]
    assert (
        browser.encryption().decrypt(row["encrypted"].encode())
        == b"private profile cookies and IndexedDB"
    )
    assert (runtime.settings.data_dir / "browser.key").stat().st_mode & 0o777 == 0o600
    replacement = Box("alice")
    replacement.id = "alice-browser-2"
    owners["alice"] = replacement
    await browser.execute("alice", "chat-1", ["open", "https://one.example"])
    assert replacement.data[ARCHIVE] == b"private profile cookies and IndexedDB"
    before = len(commands)
    for args in [
        ["open", "https://site", "--profile=/another"],
        ["state", "save", "/workspace/secret"],
        ["tab", "other"],
    ]:
        with pytest.raises(ValueError):
            await browser.execute("alice", "chat-1", args)
    assert len(commands) == before
    await browser.disconnect("alice")
    assert not browser.status("alice")["saved"]
    assert browser.status("bob")["saved"]
    assert "bob" in owners


@pytest.fixture
def browser_stream(runtime, browser_boxes, monkeypatch):
    streams = runtime.browsers.streams
    sent = []

    async def relay(sandbox):
        return "http://sandbox.invalid:9224", {"X-Theos-Browser-Relay": "private-relay-key"}

    async def send(viewer, events, client):
        sent.extend(events)

    monkeypatch.setattr(streams, "relay", relay)
    monkeypatch.setattr(streams, "send", send)
    return streams, sent


async def test_stream_filters_private_urls_cached_tabs_and_console_output(
    runtime, browser_boxes, browser_stream, monkeypatch
):
    streams, sent = browser_stream
    await runtime.browsers.execute(
        "alice", "chat", ["open", "https://login.example/path?token=secret"]
    )
    viewer = await streams.open("alice", "chat")

    async def source(viewer, client):
        for message in [
            {
                "type": "frame",
                "seq": 1,
                "data": "old-tab",
                "metadata": {"timestamp": viewer.since - 1},
            },
            {"type": "console", "text": "private browser log"},
            {"type": "url", "url": "https://user:password@login.example/path?token=secret#code"},
            {
                "type": "frame",
                "seq": 2,
                "data": "current-tab",
                "metadata": {"timestamp": viewer.since + 1},
            },
        ]:
            yield "data: " + json.dumps(message)

    monkeypatch.setattr(streams, "source", source)
    events = [event async for event in streams.events(viewer)]
    assert [event["data"] for event in events if event["type"] == "frame"] == ["current-tab"]
    assert sent == [{"type": "ack", "seq": 1}]
    assert {event["url"] for event in events if event["type"] == "url"} == {
        "https://login.example/path"
    }
    assert "secret" not in json.dumps(events)
    assert "password" not in json.dumps(events)
    assert "console" not in json.dumps(events)
    assert not streams.viewers


async def test_stream_input_requires_owner_human_control_and_current_revision(
    runtime, browser_stream
):
    streams, sent = browser_stream
    browser = runtime.browsers
    await browser.execute("alice", "chat", ["open", "https://login.example"])
    watching = await streams.open("alice", "chat")
    watching.sent = 5
    await streams.input("alice", "chat", watching.id, 0, [{"type": "ack", "seq": 5}])
    key = {"type": "input_keyboard", "eventType": "char", "text": "private-password"}
    with pytest.raises(ValueError):
        await streams.input("bob", "chat", watching.id, 0, [key])
    with pytest.raises(ValueError):
        await streams.input("alice", "chat", watching.id, 0, [key])
    await browser.control.take("alice", "chat", 0)
    with pytest.raises(ValueError):
        await streams.input("alice", "chat", watching.id, 0, [key])
    human = await streams.open("alice", "chat")
    await streams.input("alice", "chat", human.id, 1, [key])
    assert sent[-1] == key
    lock = browser.locks["alice"]
    await lock.acquire()
    resume = asyncio.create_task(browser.control.resume("alice", "chat", 1))
    await asyncio.sleep(0)
    queued = asyncio.create_task(streams.input("alice", "chat", human.id, 1, [key]))
    await asyncio.sleep(0)
    lock.release()
    await resume
    with pytest.raises(ValueError):
        await queued
    assert sent.count(key) == 1
    assert not runtime.db.rows("SELECT * FROM tool_runs")


async def test_stream_frame_fence_uses_the_sandbox_clock(runtime, browser_boxes, browser_stream):
    streams, _ = browser_stream
    browser = runtime.browsers
    await browser.execute("alice", "chat-1", ["open", "https://one.example"])
    box = browser_boxes[0]["alice"]
    box.clock = 1234567890000
    await browser.execute("alice", "chat-2", ["open", "https://two.example"])
    viewer = await streams.open("alice", "chat-2")
    assert viewer.since == box.clock


async def test_stream_stops_before_another_conversation_can_deliver_a_frame(
    runtime, browser_stream, monkeypatch
):
    streams, _ = browser_stream
    browser = runtime.browsers
    await browser.execute("alice", "chat-1", ["open", "https://one.example"])
    viewer = await streams.open("alice", "chat-1")

    async def source(viewer, client):
        await browser.execute("alice", "chat-2", ["open", "https://two.example"])
        yield 'data: {"type":"frame","seq":10,"data":"wrong-tab"}'

    monkeypatch.setattr(streams, "source", source)
    events = [event async for event in streams.events(viewer)]
    assert events[-1]["type"] == "control"
    assert "wrong-tab" not in json.dumps(events)
    with pytest.raises(ValueError, match="Another conversation"):
        await streams.open("alice", "chat-1")


async def test_browser_stream_api_authenticates_and_accepts_only_native_inputs(
    runtime, browser_stream, monkeypatch
):
    streams, sent = browser_stream
    runtime.settings.sandbox.enabled = True
    session = runtime.db.create_session("alice", "gpt-6-luna", "none")
    path = f"/api/sessions/{session['id']}/browser"
    await runtime.browsers.execute("alice", session["id"], ["open", "https://login.example"])
    headers = {"Authorization": "Bearer " + "a" * 32}

    async def source(viewer, client):
        yield ": heartbeat"

    monkeypatch.setattr(streams, "source", source)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="http://test",
    ) as client:
        assert (await client.get(path + "/stream")).status_code == 401
        assert (
            await client.get(path + "/stream", headers={"Authorization": "Bearer " + "b" * 32})
        ).status_code == 404
        response = await client.get(path + "/stream", headers=headers)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "private-relay-key" not in response.text
        await runtime.browsers.control.take("alice", session["id"], 0)
        viewer = await streams.open("alice", session["id"])
        body = {
            "revision": 1,
            "stream": viewer.id,
            "events": [{"type": "input_keyboard", "eventType": "char", "text": "private-password"}],
        }
        response = await client.post(path + "/input", headers=headers, json=body)
        assert response.json() == {"accepted": True}
        assert sent[-1]["text"] == "private-password"
        assert "private-password" not in response.text
        assert runtime.db.load_history("alice", session["id"]) == []
        body["events"] = [{"type": "command", "command": "eval secret"}]
        assert (await client.post(path + "/input", headers=headers, json=body)).status_code == 422


async def test_browser_screenshot_enters_workspace_without_profile_files(runtime, browser_boxes):
    owners, commands, Box = browser_boxes
    runtime.db.ensure_user("alice")
    data = {}

    async def run(*args, **kwargs):
        pass

    async def write(path, content):
        data[path] = content

    task = SimpleNamespace(
        commands=SimpleNamespace(run=run), files=SimpleNamespace(write_file=write)
    )
    result = await runtime.browsers.execute(
        "alice", "chat", ["screenshot", "/workspace/page.png"], task
    )
    assert result["data"] == {"path": "/workspace/page.png"}
    assert set(data) == {"/workspace/page.png"}
    Image.open(io.BytesIO(data["/workspace/page.png"])).verify()


async def test_private_chat_browser_checks_owner_and_keeps_input_out_of_history(
    runtime, browser_boxes
):
    runtime.settings.sandbox.enabled = True
    session = runtime.db.create_session("alice", "gpt-6-luna", "none")
    path = f"/api/sessions/{session['id']}/browser"
    headers = {"Authorization": "Bearer " + "a" * 32}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="http://test",
    ) as client:
        assert (await client.get(path)).status_code == 401
        assert (
            await client.get(path, headers={"Authorization": "Bearer " + "b" * 32})
        ).status_code == 404
        assert (await client.get(path, headers=headers)).json()["started"] is False
        assert not browser_boxes[0]  # Checking availability must not create a browser.
        assert (
            await client.post(
                path + "/action",
                headers=headers,
                json={"revision": 0, "action": "type", "text": "secret"},
            )
        ).status_code == 400
        result = await client.post(path + "/take-control", headers=headers, json={"revision": 0})
        assert result.status_code == 200
        revision = result.json()["revision"]
        result = await client.post(
            path + "/action",
            headers=headers,
            json={
                "revision": revision,
                "action": "open",
                "url": "https://login.example/path?token=secret#private",
            },
        )
        assert result.status_code == 200
        assert (await client.post(path + "/view", headers=headers)).status_code == 404
        result = await client.post(
            path + "/action",
            headers=headers,
            json={"revision": revision, "action": "type", "text": "private-password"},
        )
        assert result.status_code == 200
        assert "private-password" not in result.text
        assert not runtime.db.rows("SELECT * FROM tool_runs")
        assert not runtime.db.rows("SELECT * FROM traces")
        assert runtime.db.load_history("alice", session["id"]) == []
        result = await client.post(
            path + "/action",
            headers=headers,
            json={"revision": revision, "action": "open", "url": "file:///etc/passwd"},
        )
        assert result.status_code == 400
        result = await client.post(
            path + "/action",
            headers=headers,
            json={"revision": revision, "action": "reload", "owner": "bob"},
        )
        assert result.status_code == 422
        status = (await client.get("/api/connections/browser/status", headers=headers)).json()
        assert {site["host"] for site in status["sites"]} == {"login.example", "other.example"}
        assert "secret" not in json.dumps(status)
        result = await client.post(path + "/resume", headers=headers, json={"revision": revision})
        assert result.status_code == 200
        assert not result.json()["human"]
        assert (
            await client.post(
                path + "/action", headers=headers, json={"revision": revision, "action": "click"}
            )
        ).status_code == 400
        assert (
            await client.post(path + "/resume", headers=headers, json={"revision": revision})
        ).status_code == 400
        assert (
            await client.post("/api/connections/browser/disconnect", headers=headers)
        ).status_code == 200
        assert not runtime.browsers.status("alice")["saved"]
        assert not runtime.browsers.status("alice")["sites"]


async def test_handoff_keeps_same_tab_and_invalidates_calls_from_before_takeover(
    runtime, browser_boxes
):
    browser = runtime.browsers
    await browser.execute("alice", "chat", ["open", "https://task.example"])
    control = browser.control
    status = await control.take("alice", "chat", 0)
    assert browser.streams.selected[browser_boxes[0]["alice"].id][0] == "chat"
    assert control.status("alice", "other-chat")["blocked"]
    with pytest.raises(ValueError):
        await browser.streams.open("alice", "other-chat")
    before = len(browser_boxes[1])
    with pytest.raises(ServiceError, match="did not start"):
        await browser.execute("alice", "other-chat", ["click", "@e1"], revision=0)
    assert len(browser_boxes[1]) == before
    # A new service instance (application restart) must preserve the human's pause.
    assert BrowserControl(browser).status("alice", "chat")["human"]
    await control.action(
        "alice", "chat", status["revision"], [["open", "https://finished.example"]]
    )
    runtime.active["chat"] = object()
    with pytest.raises(ValueError, match="current turn"):
        await control.resume("alice", "chat", status["revision"])
    assert control.status("alice", "chat")["human"]
    runtime.active.pop("chat")
    status = await control.resume("alice", "chat", status["revision"])
    with pytest.raises(ServiceError):
        await browser.execute("alice", "chat", ["click", "@e1"], revision=0)
    result = await browser.execute("alice", "chat", ["get", "url"], revision=status["revision"])
    assert result["data"]["url"] == "https://finished.example"


async def test_queued_automation_cannot_slip_past_a_requested_handoff(runtime, browser_boxes):
    browser = runtime.browsers
    await browser.execute("alice", "chat", ["open", "https://task.example"])
    lock = browser.locks["alice"]
    await lock.acquire()
    queued = asyncio.create_task(browser.execute("alice", "chat", ["click", "@e1"], revision=0))
    await asyncio.sleep(0)
    takeover = asyncio.create_task(browser.control.take("alice", "chat", 0))
    await asyncio.sleep(0)
    lock.release()
    with pytest.raises(ServiceError):
        await queued
    assert (await takeover)["human"]
    assert not any("click @e1" in command for _, command in browser_boxes[1])


async def test_profile_deletion_does_not_let_a_queued_preview_recreate_the_browser(
    runtime, browser_boxes
):
    browser = runtime.browsers
    await browser.execute("alice", "chat", ["open", "https://task.example"])
    lock = browser.locks["alice"]
    await lock.acquire()
    deletion = asyncio.create_task(browser.disconnect("alice"))
    await asyncio.sleep(0)
    preview = asyncio.create_task(browser.streams.open("alice", "chat"))
    await asyncio.sleep(0)
    lock.release()
    await deletion
    with pytest.raises(ValueError):
        await preview
    assert "alice" not in browser_boxes[0]
    assert not browser.status("alice")["saved"]


async def test_model_can_request_sign_in_without_credentials_or_a_separate_tab(
    runtime, browser_boxes
):
    session = runtime.db.create_session("alice", "gpt-6-luna", "none")
    await runtime.browsers.execute("alice", session["id"], ["open", "https://login.example"])
    tools = runtime.sandboxes.tools("alice", session["id"])
    result = await call_tool(tools, "request_browser_control", reason="Please sign in to continue.")
    assert result["status"] == "waiting_for_user"
    assert result["browser"]["human"]
    result = await runtime.browsers.cli(browser_boxes[0]["alice"], ["get", "url"])
    assert result["data"]["url"] == "https://login.example"


async def test_saved_website_deletion_is_owner_scoped_and_preserves_other_sites(
    runtime, browser_boxes
):
    runtime.settings.sandbox.enabled = True
    await runtime.browsers.execute("alice", "chat", ["open", "https://login.example"])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="http://test",
    ) as client:
        path = "/api/connections/browser/sites/login.example"
        assert (
            await client.delete(path, headers={"Authorization": "Bearer " + "b" * 32})
        ).status_code == 404
        result = await client.delete(path, headers={"Authorization": "Bearer " + "a" * 32})
        assert result.status_code == 200
        status = runtime.browsers.status("alice")
        assert {site["host"] for site in status["sites"]} == {"other.example"}
        assert status["saved"]
        assert runtime.browsers.control.state("alice")["revision"] == 1


async def test_telegram_handoff_opens_only_the_private_owners_tab(runtime, browser_boxes):
    runtime.settings.sandbox.enabled = True
    runtime.settings.web_url = "https://theos.example"
    session = runtime.db.create_session("alice", "gpt-6-luna", "none", channel="telegram-private")
    tools = runtime.sandboxes.tools("alice", session["id"])
    result = await call_tool(tools, "request_browser_control", reason="Please finish signing in.")
    assert result["url"] == "https://theos.example/mini/browser?session=" + session["id"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="http://test",
    ) as client:
        path = f"/api/sessions/{session['id']}/browser"
        assert (
            await client.get(path, headers={"Authorization": "Bearer " + "b" * 32})
        ).status_code == 404
        assert (await client.get(path, headers={"Authorization": "Bearer " + "a" * 32})).json()[
            "channel"
        ] == "telegram-private"
    group = runtime.db.create_session("alice", "gpt-6-luna", "none", channel="telegram-group")
    with pytest.raises(PermissionError):
        await call_tool(
            runtime.sandboxes.tools("alice", group["id"]),
            "request_browser_control",
            reason="Sign in",
        )


def test_profile_snapshot_preserves_sqlite_wal_and_rejects_unsafe_archives(tmp_path, monkeypatch):
    root, archive = tmp_path / "profile", tmp_path / "profile.tar.gz"
    root.mkdir()
    monkeypatch.setattr(profile, "PROFILE", root)
    monkeypatch.setattr(profile, "ARCHIVE", archive)
    (root / "Cache").mkdir()
    (root / "Cache" / "noise").write_bytes(b"cache")
    (root / "Preferences").write_text('{"setting": true}')
    (root / "SingletonLock").symlink_to("/does/not/exist")
    with sqlite3.connect(root / "Cookies") as database:
        database.execute("PRAGMA journal_mode=WAL")
        database.execute("CREATE TABLE cookies (value TEXT)")
        database.execute("INSERT INTO cookies VALUES ('session')")
        database.commit()
        profile.snapshot()
    with tarfile.open(archive) as content:
        assert {"Preferences", "Cookies"} <= set(content.getnames())
        assert "Cache/noise" not in content.getnames()
        assert "Cookies-shm" not in content.getnames()
    destination = tmp_path / "restored"
    monkeypatch.setattr(profile, "PROFILE", destination)
    profile.restore()
    with sqlite3.connect(destination / "Cookies") as database:
        assert database.execute("SELECT value FROM cookies").fetchone() == ("session",)
    with tarfile.open(archive, "w:gz") as content:
        entry = tarfile.TarInfo("../escape")
        entry.size = 3
        content.addfile(entry, io.BytesIO(b"bad"))
    with pytest.raises(ValueError, match="invalid entry"):
        profile.restore()
    assert not (tmp_path / "escape").exists()


def test_profile_watchdog_resumes_browser_after_snapshot_process_dies(tmp_path):
    import subprocess
    import sys
    import time

    root, heartbeat = tmp_path / "profile", tmp_path / "heartbeat"
    root.mkdir()
    worker = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); "
            "exec('while True:\\n p.write_text(str(time.time()))\\n time.sleep(0.02)')",
            str(heartbeat),
            "--user-data-dir=" + str(root),
        ]
    )
    try:
        deadline = time.monotonic() + 5
        while not heartbeat.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert heartbeat.exists()
        script = (
            "import os,sys; from pathlib import Path; "
            "from theos.services.sandbox import profile; profile.PROFILE=Path(sys.argv[1]); "
            "exec('with profile.paused_browser():\\n os._exit(0)')"
        )
        subprocess.run([sys.executable, "-c", script, str(root)], check=True, timeout=5)
        previous = heartbeat.read_text()
        deadline = time.monotonic() + 3
        while heartbeat.read_text() == previous and time.monotonic() < deadline:
            time.sleep(0.02)
        assert heartbeat.read_text() != previous
    finally:
        worker.kill()
        worker.wait(timeout=5)
