"""Authenticated conversation previews and private browser handoffs."""

import json
from contextlib import aclosing
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from theos.storage.account_access import browser_account_access
from theos.storage.telegram_access import account_access as telegram_access


class BrowserControlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)


class BrowserAction(BrowserControlInput):
    action: Literal["open", "reload", "back", "forward", "click", "type", "press", "scroll"]
    url: str = Field(default="", max_length=4000)
    text: SecretStr = SecretStr("")
    key: Literal[
        "Enter",
        "Tab",
        "Shift+Tab",
        "Backspace",
        "Delete",
        "Escape",
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Home",
        "End",
        "Control+a",
        "Control+c",
        "Control+v",
    ] = "Enter"
    x: int = Field(default=0, ge=0, le=10000)
    y: int = Field(default=0, ge=0, le=10000)
    direction: Literal["up", "down"] = "down"


class StreamAck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ack"]
    seq: int = Field(ge=0)


class StreamMouse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["input_mouse"]
    eventType: Literal["mousePressed", "mouseReleased", "mouseMoved", "mouseWheel"]
    x: float = Field(ge=0, le=10000, allow_inf_nan=False)
    y: float = Field(ge=0, le=10000, allow_inf_nan=False)
    button: Literal["left", "right", "middle", "none"] = "left"
    clickCount: int = Field(default=1, ge=0, le=3)
    deltaX: float = Field(default=0, ge=-10000, le=10000, allow_inf_nan=False)
    deltaY: float = Field(default=0, ge=-10000, le=10000, allow_inf_nan=False)
    modifiers: int = Field(default=0, ge=0, le=15)


class StreamKeyboard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["input_keyboard"]
    eventType: Literal["keyDown", "keyUp", "char"]
    key: str = Field(default="", max_length=40)
    code: str = Field(default="", max_length=40)
    text: SecretStr = SecretStr("")
    modifiers: int = Field(default=0, ge=0, le=15)


class TouchPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: float = Field(ge=0, le=10000, allow_inf_nan=False)
    y: float = Field(ge=0, le=10000, allow_inf_nan=False)
    id: int = Field(default=0, ge=0, le=9)


class StreamTouch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["input_touch"]
    eventType: Literal["touchStart", "touchMove", "touchEnd", "touchCancel"]
    touchPoints: list[TouchPoint] = Field(max_length=10)


class BrowserStreamInput(BrowserControlInput):
    stream: str = Field(pattern=r"^[a-f0-9]{32}$")
    events: list[
        Annotated[
            StreamAck | StreamMouse | StreamKeyboard | StreamTouch, Field(discriminator="type")
        ]
    ] = Field(min_length=1, max_length=32)

    def native_events(self):
        events = []
        for event in self.events:
            data = event.model_dump(exclude_unset=True)
            if isinstance(event, StreamKeyboard):
                text = event.text.get_secret_value()
                if len(text) > 4000:
                    raise ValueError("The input exceeds 4,000 characters.")
                data["text"] = text
                if event.eventType != "char":
                    codes = {
                        "Backspace": 8,
                        "Tab": 9,
                        "Enter": 13,
                        "Escape": 27,
                        "Home": 36,
                        "End": 35,
                        "ArrowLeft": 37,
                        "ArrowUp": 38,
                        "ArrowRight": 39,
                        "ArrowDown": 40,
                        "Delete": 46,
                    }
                    data["windowsVirtualKeyCode"] = codes.get(
                        event.key,
                        ord(event.key.upper())
                        if len(event.key) == 1 and event.key.isascii()
                        else 0,
                    )
                    if len(event.key) == 1 and event.key.isascii() and event.key.isalpha():
                        data["code"] = "Key" + event.key.upper()
                    if event.eventType == "keyDown" and event.key == "Enter":
                        data["text"] = "\r"
                    elif "text" not in event.model_fields_set:
                        data.pop("text", None)
            events.append(data)
        return events


def action_commands(body):
    if body.action == "open":
        uri = urlsplit(body.url)
        if uri.scheme not in {"http", "https"} or not uri.hostname or uri.username or uri.password:
            raise ValueError("Use an HTTP or HTTPS page URL without credentials.")
        return [["open", body.url]]
    if body.action == "click":
        return [
            ["mouse", "move", str(body.x), str(body.y)],
            ["mouse", "down", "left"],
            ["mouse", "up", "left"],
        ]
    if body.action == "type":
        text = body.text.get_secret_value()
        if len(text) > 4000:
            raise ValueError("The input exceeds 4,000 characters.")
        return [["keyboard", "inserttext", text]]
    if body.action == "press":
        return [["press", body.key]]
    if body.action == "scroll":
        return [["scroll", body.direction, "500"]]
    return [[body.action]]


def register_managed_browser(app, current, identity, *, prefix="/api", mini_app=False):
    def authorized(request, owner, session_id=None):
        runtime = current(request)
        allowed = (
            telegram_access(runtime.settings, runtime.db, owner)
            if mini_app
            else browser_account_access(runtime.settings, owner, runtime.db)
        )
        if not allowed:
            raise PermissionError("Browser account access is required.")
        if session_id:
            session = runtime.session(owner, session_id)
            if session["channel"] not in {"browser", "telegram-private"}:
                raise PermissionError("Open browser control from a browser conversation.")
        return runtime.browsers

    def configured(browser):
        if not browser.runtime.settings.sandbox.enabled:
            raise ValueError("The browser service is not configured.")
        return browser

    if not mini_app:

        @app.get("/api/connections/browser/status")
        async def status(request: Request, owner: Annotated[str, Depends(identity)]):
            return authorized(request, owner).status(owner)

        @app.delete("/api/connections/browser/sites/{host}")
        async def forget_site(
            host: str, request: Request, owner: Annotated[str, Depends(identity)]
        ):
            await configured(authorized(request, owner)).forget_site(owner, host)
            return {"forgotten": host}

        @app.post("/api/connections/browser/disconnect")
        async def disconnect(request: Request, owner: Annotated[str, Depends(identity)]):
            await authorized(request, owner).disconnect(owner)
            return {"disconnected": True}

    @app.get(f"{prefix}/sessions/{{session_id}}/browser")
    async def browser_status(
        session_id: str, request: Request, owner: Annotated[str, Depends(identity)]
    ):
        browser = authorized(request, owner, session_id)
        result = {
            **browser.control.status(owner, session_id),
            "channel": browser.runtime.session(owner, session_id)["channel"],
        }
        if mini_app:
            job = browser.continuations.latest(owner, session_id, result["revision"])
            result["continuation"] = (
                job["status"]
                if job and job["revision"] == result["revision"] and not result["human"]
                else None
            )
        return result

    @app.get(f"{prefix}/sessions/{{session_id}}/browser/stream")
    async def stream(session_id: str, request: Request, owner: Annotated[str, Depends(identity)]):
        browser = configured(authorized(request, owner, session_id))
        viewer = await browser.streams.open(owner, session_id)

        async def frames():
            async with aclosing(browser.streams.events(viewer)) as events:
                async for event in events:
                    if await request.is_disconnected():
                        break
                    yield "data: " + json.dumps(event, separators=(",", ":")) + "\n\n"

        return StreamingResponse(
            frames(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.post(f"{prefix}/sessions/{{session_id}}/browser/input")
    async def stream_input(
        session_id: str,
        body: BrowserStreamInput,
        request: Request,
        owner: Annotated[str, Depends(identity)],
    ):
        browser = configured(authorized(request, owner, session_id))
        await browser.streams.input(
            owner, session_id, body.stream, body.revision, body.native_events()
        )
        return {"accepted": True}

    @app.post(f"{prefix}/sessions/{{session_id}}/browser/take-control")
    async def take_control(
        session_id: str,
        body: BrowserControlInput,
        request: Request,
        owner: Annotated[str, Depends(identity)],
    ):
        browser = configured(authorized(request, owner, session_id))
        return await browser.control.take(owner, session_id, body.revision)

    @app.post(f"{prefix}/sessions/{{session_id}}/browser/resume")
    async def resume(
        session_id: str,
        body: BrowserControlInput,
        request: Request,
        owner: Annotated[str, Depends(identity)],
    ):
        browser = configured(authorized(request, owner, session_id))
        if mini_app:
            return await browser.continuations.enqueue(owner, session_id, body.revision)
        return await browser.control.resume(owner, session_id, body.revision)

    @app.post(f"{prefix}/sessions/{{session_id}}/browser/action")
    async def action(
        session_id: str,
        body: BrowserAction,
        request: Request,
        owner: Annotated[str, Depends(identity)],
    ):
        browser = configured(authorized(request, owner, session_id))
        return await browser.control.action(owner, session_id, body.revision, action_commands(body))
