"""Relay native agent-browser screencasts without exposing its command server."""

import asyncio
import json
import secrets
import time
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from theos.services.errors import ServiceError


def private_address(url):
    uri = urlsplit(url)
    return urlunsplit((uri.scheme, uri.netloc.rsplit("@", 1)[-1], uri.path, "", ""))


@dataclass
class Viewer:
    owner: str
    session: str
    sandbox: str
    revision: int
    id: str
    url: str
    headers: dict
    since: float
    valid: bool = True
    sent: int = -1
    address: str = ""


class BrowserStreams:
    def __init__(self, browser):
        self.browser = browser
        self.viewers = {}
        self.selected = {}
        self.relays = {}
        self.http = None

    def client(self):
        if self.http is None:
            self.http = httpx.AsyncClient(timeout=httpx.Timeout(20, read=20))
        return self.http

    async def close(self):
        for viewer in self.viewers.values():
            viewer.valid = False
        if self.http:
            await self.http.aclose()

    def select(self, sandbox, session):
        old = self.selected.get(sandbox)
        if old and old[0] == session and old[1] != float("inf"):
            return False
        # Invalidate before the tab command yields. No old stream can display a
        # frame from another conversation, including frames queued by a proxy.
        self.invalidate(sandbox)
        self.selected[sandbox] = (session, float("inf"))
        return True

    async def fence(self, sandbox, session):
        # Frame timestamps use the sandbox clock. The API host can have a
        # different clock, so its wall time cannot fence a remote tab switch.
        result = await sandbox.commands.run("python -c 'import time; print(time.time() * 1000)'")
        try:
            stamp = float("".join(item.text for item in result.logs.stdout))
        except (ValueError, AttributeError):
            raise ServiceError("The browser stream could not establish its current page.") from None
        self.selected[sandbox.id] = (session, stamp)

    def invalidate(self, sandbox):
        if sandbox in self.selected:
            self.selected[sandbox] = (self.selected[sandbox][0], float("inf"))
        for viewer in self.viewers.values():
            if viewer.sandbox == sandbox:
                viewer.valid = False

    async def relay(self, sandbox):
        if sandbox.id in self.relays:
            return self.relays[sandbox.id]
        result = await self.browser.cli(sandbox, ["stream", "status"])
        data = result.get("data", {})
        if not result.get("success") or not data.get("enabled"):
            result = await self.browser.cli(sandbox, ["stream", "enable"])
            if not result.get("success"):
                raise ServiceError("The browser stream could not be started.")
            data = (await self.browser.cli(sandbox, ["stream", "status"])).get("data", {})
        port = data.get("port")
        if not isinstance(port, int) or not 0 < port < 65536:
            raise ServiceError("The browser stream port is unavailable.")
        root = "/tmp/theos-browser/"
        secret = secrets.token_hex(32)
        await sandbox.files.write_file(
            root + "stream-relay.mjs", Path(__file__).with_name("stream-relay.mjs").read_text()
        )
        await sandbox.files.write_file(
            root + "stream-relay.json", json.dumps({"port": port, "secret": secret})
        )
        await sandbox.commands.run(
            "chmod 600 /tmp/theos-browser/stream-relay.json; "
            "nohup node /tmp/theos-browser/stream-relay.mjs "
            "/tmp/theos-browser/stream-relay.json "
            ">/tmp/theos-browser/stream-relay.log 2>&1 </dev/null &"
        )
        endpoint = await sandbox.get_endpoint(9224)
        connection = self.browser.boxes.connection()
        headers = endpoint.build_request_headers(connection)
        headers["X-Theos-Browser-Relay"] = secret
        url = f"{connection.protocol}://{endpoint.endpoint}".rstrip("/")
        client = self.client()
        for attempt in range(10):
            try:
                response = await client.get(url + "/health", headers=headers, timeout=5)
                response.raise_for_status()
                break
            except httpx.HTTPError:
                if attempt == 9:
                    raise ServiceError(
                        "The browser stream is unavailable. Reconnect to try again."
                    ) from None
                await asyncio.sleep(0.1)
        self.relays[sandbox.id] = (url, headers)
        return url, headers

    async def open(self, owner, session):
        async with self.browser.locks.setdefault(owner, asyncio.Lock()):
            status = self.browser.control.status(owner, session)
            if status["blocked"] or not status["started"]:
                raise ValueError("Open this conversation's browser before watching it.")
            sandbox = await self.browser.prepare(owner)
            selected = self.selected.get(sandbox.id)
            if selected and selected[0] != session:
                raise ValueError(
                    "Another conversation is using the browser. Take control to return here."
                )
            if sum(v.owner == owner for v in self.viewers.values()) >= 4:
                raise ValueError("Close another browser viewer before opening this one.")
            await self.browser.select(sandbox, session)
            url, headers = await self.relay(sandbox)
            viewer = Viewer(
                owner,
                session,
                sandbox.id,
                status["revision"],
                secrets.token_hex(16),
                url,
                headers,
                self.selected[sandbox.id][1],
            )
            result = await self.browser.cli(sandbox, ["get", "url"])
            viewer.address = private_address(result.get("data", {}).get("url", ""))
            self.viewers[viewer.id] = viewer
            return viewer

    def current(self, viewer):
        return (
            viewer.valid and self.browser.control.state(viewer.owner)["revision"] == viewer.revision
        )

    async def events(self, viewer):
        try:
            yield {"type": "ready", "stream": viewer.id}
            yield {"type": "url", "url": viewer.address}
            deadline = time.monotonic() + 60
            client = self.client()
            async with aclosing(self.source(viewer, client)) as source:
                async for line in source:
                    if time.monotonic() >= deadline:
                        return  # Reconnect through authentication at least once a minute.
                    if not self.current(viewer):
                        yield {
                            "type": "control",
                            **self.browser.control.status(viewer.owner, viewer.session),
                        }
                        return
                    if not line.startswith("data: "):
                        continue
                    if len(line) > 2 * 1024 * 1024:
                        raise ValueError("oversized frame")
                    message = json.loads(line[6:])
                    kind = message.get("type")
                    if kind == "frame":
                        # Native connections can begin with the previous tab's cached frame.
                        if message.get("metadata", {}).get("timestamp", 0) < viewer.since:
                            await self.send(
                                viewer, [{"type": "ack", "seq": message["seq"]}], client
                            )
                            continue
                        viewer.sent = message["seq"]
                        yield message
                    elif kind == "url":
                        yield {"type": "url", "url": private_address(message.get("url", ""))}
                    elif kind == "status":
                        yield {
                            "type": "status",
                            "connected": bool(message.get("connected")),
                            "screencasting": bool(message.get("screencasting")),
                        }
        except (httpx.HTTPError, ValueError, KeyError, ServiceError):
            self.relays.pop(viewer.sandbox, None)
            yield {
                "type": "error",
                "message": "The browser stream disconnected. Reconnect to continue watching.",
            }
        finally:
            self.viewers.pop(viewer.id, None)

    async def source(self, viewer, client):
        async with client.stream(
            "GET", viewer.url + "/stream", params={"id": viewer.id}, headers=viewer.headers
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                yield line

    async def send(self, viewer, events, client):
        response = await client.post(
            viewer.url + "/input", headers=viewer.headers, json={"id": viewer.id, "events": events}
        )
        if response.status_code != 204:
            raise ServiceError(
                "Browser input could not be confirmed. Check the page before repeating it."
            )

    async def input(self, owner, session, stream, revision, events):
        viewer = self.viewers.get(stream)
        if not viewer or (viewer.owner, viewer.session, viewer.revision) != (
            owner,
            session,
            revision,
        ):
            raise ValueError("Reconnect to the browser before continuing.")

        async def dispatch():
            if not self.current(viewer):
                raise ValueError("Browser control changed. Reconnect before continuing.")
            if any(event["type"] != "ack" for event in events):
                self.browser.control.check_human(owner, session, revision)
            if any(event["type"] == "ack" and event["seq"] > viewer.sent for event in events):
                raise ValueError("The browser frame is no longer current.")
            try:
                await self.send(viewer, events, self.client())
            except httpx.HTTPError:
                raise ServiceError(
                    "Browser input could not be confirmed. Check the page before repeating it."
                ) from None

        if all(event["type"] == "ack" for event in events):
            # Watching must remain live while an agent command holds the owner lock.
            await dispatch()
        else:
            async with self.browser.locks.setdefault(owner, asyncio.Lock()):
                await dispatch()
