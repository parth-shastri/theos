"""FastAPI entry point for private chat, approvals, files, and operations."""

import asyncio
import hashlib
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel, Field

from theos.operations.logging import configure_logging
from theos.runtime import Runtime
from theos.runtime.approvals import requires_approval
from theos.runtime.model_catalog import (
    GenerationConfig,
    generation_capabilities,
    model_choices,
)
from theos.runtime.scheduler import Scheduler
from theos.runtime.usage import usage_summary
from theos.services import conversation_settings, journeys
from theos.services.errors import ServiceError
from theos.services.illustrations.document import CSP as ILLUSTRATION_CSP
from theos.services.preferences.tools import preferences
from theos.settings import Settings
from theos.storage import browser_access
from theos.storage.database import Database
from theos.storage.messages import display_metadata, update_display_metadata
from theos.transports.browser.activity import activity_summary
from theos.transports.browser.auth import (
    SESSION_COOKIE,
    cookie_value,
    frontend_access,
    register_auth,
    same_origin,
)
from theos.transports.browser.openui import (
    OpenUIActionInput,
    action_message,
    clean_openui_state,
    validate_source,
)
from theos.transports.telegram.polling import Telegram


class NewSession(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=100)


class ChatInput(BaseModel):
    mode: Literal["normal", "deep_research"] = "normal"
    text: str = Field(default="", max_length=32000)
    files: list[str] = Field(default_factory=list, max_length=10)


class DecisionInput(BaseModel):
    approved: bool


class TranscriptionInput(BaseModel):
    file_id: str = Field(min_length=1, max_length=100)


class SpeechInput(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    session_id: str | None = None


class SessionSettings(BaseModel):
    model: str
    reasoning: Literal["default", "none", "low", "medium", "high", "xhigh", "max"] = "default"
    generation: GenerationConfig | None = None


class OpenUIStateInput(BaseModel):
    message_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    state: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = Field(default=None, max_length=4000)


class OpenUIIssueInput(BaseModel):
    library_version: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")
    codes: list[
        Literal[
            "unknown-component",
            "missing-required",
            "null-required",
            "type-mismatch",
            "excess-args",
            "inline-reserved",
            "unknown-function",
            "no-root",
            "tool-not-found",
            "tool-error",
            "mcp-error",
            "parse-failed",
            "parse-exception",
            "runtime-error",
            "render-error",
            "library-version-mismatch",
            "incomplete",
            "unresolved",
            "orphaned",
            "missing-summary",
            "other",
        ]
    ] = Field(default_factory=list, max_length=16)
    component_count: int = Field(default=0, ge=0, le=100)
    unresolved_count: int = Field(default=0, ge=0, le=100)
    orphaned_count: int = Field(default=0, ge=0, le=100)


class BodyLimit:
    """Reject large request bodies before multipart parsing writes temporary files."""

    def __init__(self, app, limit):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = 0

        async def bounded_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > self.limit:
                raise HTTPException(413, "The request exceeds the upload limit.")
            return message

        await self.app(scope, bounded_receive, send)


def create_app(settings=None, runtime=None):
    """Build the application. Tests can supply a runtime with mocked providers."""
    settings = settings or Settings()
    owned = runtime is None

    @asynccontextmanager
    async def lifespan(app):
        handler = configure_logging(settings.data_dir / "logs")
        current = runtime or Runtime(settings, Database(settings.data_dir))
        app.state.runtime = current
        telegram = Telegram(current) if settings.telegram_token.get_secret_value() else None
        scheduler = Scheduler(current, telegram)
        app.state.scheduler = scheduler
        tasks = [asyncio.create_task(scheduler.run())]
        if telegram:
            tasks.append(asyncio.create_task(telegram.run()))
        logging.getLogger("theos").info("started")
        try:
            yield
        finally:
            # Stop workers before their shared database and HTTP client close.
            scheduler.stopping.set()
            if telegram:
                await telegram.close()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await scheduler.close()
            await current.close()
            if owned:
                current.db.close()
            handler.close()

    app = FastAPI(
        title=settings.name,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    if runtime:
        app.state.runtime = runtime
    app.add_middleware(BodyLimit, limit=settings.max_upload_bytes + 65536)

    @app.middleware("http")
    async def security_headers(request, call_next):
        request.state.received_at = time.monotonic()
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.url.path.startswith("/api/illustrations/") and request.url.path.endswith(
            "/frame"
        ):
            response.headers["Content-Security-Policy"] = (
                ILLUSTRATION_CSP + "; frame-ancestors 'self'; sandbox allow-scripts"
            )
        return response

    async def identity(request: Request):
        authorization = request.headers.get("Authorization", "")
        token = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        db = request.app.state.runtime.db
        owner = browser_access.token_owner(settings, db, token)
        session = cookie_value(request, SESSION_COOKIE, settings)
        if not authorization and session:
            frontend_access(request, settings)
            owner = browser_access.credential_owner(settings, db, session, "session")
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                same_origin(request, settings)
        if not owner:
            raise HTTPException(401, "Supply your private browser token.")
        request.app.state.runtime.db.ensure_user(owner)
        return owner

    async def administrator(owner=Depends(identity)):
        if owner not in settings.admins:
            raise HTTPException(403, "Administrator access is required.")
        return owner

    def current(request):
        return request.app.state.runtime

    register_auth(app, settings, current)
    from .connections import register_connections
    from .managed_browser import register_managed_browser

    # Specific browser paths precede the generic account-service paths.
    register_managed_browser(app, current, identity)
    from .mini_app import register_mini_app

    register_mini_app(app, settings, current)
    register_connections(app, settings, current, identity)

    def browser_session(request, owner, session_id):
        row = current(request).session(owner, session_id)
        if row["channel"] != "browser":
            raise PermissionError("This conversation belongs to another transport.")
        return row

    from theos.transports.terminal.routes import register_terminal

    register_terminal(app, settings, current, identity, browser_session)

    @app.exception_handler(LookupError)
    async def not_found(request, error):
        return JSONResponse({"detail": "The requested record was not found."}, status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    @app.exception_handler(PermissionError)
    async def forbidden(request, error):
        return JSONResponse({"detail": str(error)}, status_code=403)

    @app.exception_handler(ServiceError)
    async def service_error(request, error):
        return JSONResponse({"detail": str(error)}, status_code=502)

    @app.get("/live")
    async def live():
        return {"status": "alive"}

    @app.get("/ready")
    async def ready(request: Request):
        if request.headers.get("X-Theos-Frontend-Secret"):
            frontend_access(request, settings)
        active = current(request)
        active.db.one("SELECT 1")
        configured = (
            settings.provider == "fake"
            or settings.provider == "llama"
            or bool(settings.api_key.get_secret_value())
        )
        if active.closed or not configured:
            return JSONResponse({"status": "not_ready"}, status_code=503)
        return {"status": "ready"}

    @app.get("/health")
    async def health(request: Request):
        return await ready(request)

    @app.get("/api/me")
    async def me(request: Request, owner=Depends(identity)):
        user_preferences = preferences(current(request).db, owner, settings.timezone)
        return {
            "id": owner,
            "display_name": user_preferences.get("display_name", ""),
            "timezone": user_preferences.get("timezone", settings.timezone),
            "journey": journeys.state(settings, current(request).db, owner),
            "admin": owner in settings.admins,
            "models": model_choices(settings),
            "generation_capabilities": {
                model: generation_capabilities(settings.provider, model)
                for model in model_choices(settings)
            },
            "model": settings.model,
            "reasoning": settings.reasoning,
            "browser": settings.sandbox.enabled,
            "default_max_output_tokens": settings.max_output_tokens,
            "voice": {
                "transcription": bool(settings.transcription_url),
                "tts": bool(settings.kokoro_url),
                "max_upload_bytes": settings.max_upload_bytes,
            },
        }

    @app.get("/api/sessions")
    async def sessions(request: Request, owner=Depends(identity)):
        return current(request).db.rows(
            "SELECT id,title,model,reasoning,status,updated FROM sessions WHERE owner=? AND "
            "channel='browser' ORDER BY updated DESC LIMIT 100",
            (owner,),
        )

    @app.post("/api/sessions")
    async def new_session(body: NewSession, request: Request, owner=Depends(identity)):
        return current(request).db.create_session(
            owner, settings.model, settings.reasoning, title=body.title
        )

    @app.get("/api/sessions/{session_id}")
    async def session(session_id: str, request: Request, owner=Depends(identity)):
        row = browser_session(request, owner, session_id)
        row["history"] = await current(request).files.display_history(owner, session_id)
        row["generation"] = json.loads(row["generation"])
        row["approvals"] = current(request).pending(owner, session_id)
        row["usage"] = usage_summary(current(request).db, owner=owner, session=session_id)
        return row

    @app.get("/api/sessions/{session_id}/inspector")
    async def inspector(session_id: str, request: Request, owner=Depends(identity)):
        return current(request).inspector.snapshot(owner, session_id, browser_only=True)

    @app.get("/api/sessions/{session_id}/research")
    async def research_runs(session_id: str, request: Request, owner=Depends(identity)):
        browser_session(request, owner, session_id)
        return current(request).research.runs(owner, session_id)

    @app.get("/api/sessions/{session_id}/research/{run_id}")
    async def research_run(session_id: str, run_id: str, request: Request, owner=Depends(identity)):
        browser_session(request, owner, session_id)
        store = current(request).research
        row = store.get(owner, session_id, run_id)
        row["history"] = json.loads(row["history"])
        row["memory"] = json.loads(row["memory"])
        row["scratchpad"] = store.scratchpad(owner, session_id, run_id, family=True)
        row["checkpoints"] = current(request).db.rows(
            "SELECT id,history,memory,created FROM research_checkpoints WHERE run=? ORDER BY id",
            (run_id,),
        )
        return row

    @app.get("/api/usage")
    async def usage(request: Request, owner=Depends(identity)):
        return usage_summary(current(request).db, owner=owner)

    @app.get("/api/sessions/{session_id}/tools")
    async def tools(session_id: str, request: Request, owner=Depends(identity)):
        row = browser_session(request, owner, session_id)
        registered = await current(request).tools(row)
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.spec.parameters,
                "requires_approval": requires_approval(tool.name),
            }
            for tool in sorted(registered, key=lambda tool: tool.name)
        ]

    @app.patch("/api/sessions/{session_id}")
    async def update_session(
        session_id: str, body: SessionSettings, request: Request, owner=Depends(identity)
    ):
        browser_session(request, owner, session_id)
        return conversation_settings.save(
            current(request),
            owner,
            session_id,
            model=body.model,
            reasoning=body.reasoning,
            generation=body.generation.model_dump(exclude_none=True)
            if body.generation is not None
            else None,
        )

    @app.post("/api/sessions/{session_id}/reset")
    async def reset(session_id: str, request: Request, owner=Depends(identity)):
        browser_session(request, owner, session_id)
        await current(request).reset(owner, session_id)
        return {"reset": True}

    def stream(turn, *, approvals=None):
        async def events():
            if approvals is not None:
                yield "data: " + json.dumps({"type": "approvals", "items": approvals}) + "\n\n"
            async for event in turn.events():
                yield "data: " + json.dumps(event) + "\n\n"

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.post("/api/sessions/{session_id}/turn")
    async def turn(session_id: str, body: ChatInput, request: Request, owner=Depends(identity)):
        browser_session(request, owner, session_id)
        if not body.text.strip() and not body.files:
            raise ValueError("Enter a message or attach a file.")
        return stream(
            current(request).start(
                owner,
                session_id,
                body.text,
                body.files,
                mode=body.mode,
                browser_ui=True,
                received_at=request.state.received_at,
            )
        )

    @app.post("/api/sessions/{session_id}/resume")
    async def resume(session_id: str, request: Request, owner=Depends(identity)):
        browser_session(request, owner, session_id)
        return stream(
            current(request).start(
                owner, session_id, browser_ui=True, received_at=request.state.received_at
            )
        )

    @app.post("/api/sessions/{session_id}/openui-actions")
    async def openui_action(
        session_id: str,
        body: OpenUIActionInput,
        request: Request,
        owner=Depends(identity),
    ):
        browser_session(request, owner, session_id)
        source = validate_source(current(request), owner, session_id, body.message_id)
        text, browser_ui, text_recovery, display_text = action_message(
            current(request), owner, body, source
        )
        turn = current(request).start(
            owner,
            session_id,
            text,
            browser_ui=browser_ui,
            tools_disabled=text_recovery,
            text_recovery=text_recovery,
            display_text=display_text,
            received_at=request.state.received_at,
        )
        return stream(turn)

    @app.put("/api/sessions/{session_id}/openui-state")
    async def openui_state(
        session_id: str,
        body: OpenUIStateInput,
        request: Request,
        owner=Depends(identity),
    ):
        browser_session(request, owner, session_id)
        runtime = current(request)
        if session_id in runtime.active:
            raise ValueError("Wait for the current turn before saving the interface draft.")
        state = clean_openui_state(body.state)
        history = runtime.db.load_history(owner, session_id)
        message = validate_source(runtime, owner, session_id, body.message_id, history)
        display = display_metadata(message)
        display["openui_state"] = state
        if body.summary is not None:
            display["openui_summary"] = body.summary.strip()
        update_display_metadata(message, display)
        runtime.db.save_history(owner, session_id, history)
        return {"saved": True}

    @app.post("/api/openui/issues")
    async def openui_issue(body: OpenUIIssueInput, owner=Depends(identity)):
        logging.getLogger("theos").warning(
            "openui_render_issue",
            extra={"openui_issue": body.model_dump()},
        )
        return {"recorded": True}

    @app.post("/api/sessions/{session_id}/approvals/{approval_id}")
    async def approve(
        session_id: str,
        approval_id: str,
        body: DecisionInput,
        request: Request,
        owner=Depends(identity),
    ):
        browser_session(request, owner, session_id)
        runtime = current(request)
        turn = runtime.start(
            owner,
            session_id,
            approval=(approval_id, body.approved),
            browser_ui=True,
            received_at=request.state.received_at,
        )
        return stream(turn, approvals=runtime.pending(owner, session_id))

    @app.post("/api/files")
    async def upload(request: Request, file: UploadFile, owner=Depends(identity)):
        data = await file.read(settings.max_upload_bytes + 1)
        row = current(request).files.save(
            owner, file.filename or "upload", file.content_type or "application/octet-stream", data
        )
        return {k: row[k] for k in ("id", "name", "media_type", "size")}

    @app.get("/api/files/{file_id}")
    async def download(file_id: str, request: Request, owner=Depends(identity)):
        row = current(request).files.get(owner, file_id)
        from urllib.parse import quote

        return Response(
            await current(request).files.read(owner, file_id),
            media_type="application/octet-stream",
            headers={"Content-Disposition": "attachment; filename*=utf-8''" + quote(row["name"])},
        )

    @app.get("/api/illustrations/{file_id}")
    async def illustration(file_id: str, request: Request, owner=Depends(identity)):
        active = current(request)
        review = active.db.record(owner, "illustration_review", file_id)
        if not review.get("published"):
            raise LookupError("This illustration has not been published.")
        content = await active.files.read(owner, file_id)
        if hashlib.sha256(content).hexdigest() != review["digest"]:
            raise ValueError("This illustration's saved version could not be verified.")
        return JSONResponse(
            {
                "title": review["title"],
                "description": review["description"],
            },
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/illustrations/{file_id}/frame")
    async def illustration_frame(file_id: str, request: Request, owner=Depends(identity)):
        active = current(request)
        review = active.db.record(owner, "illustration_review", file_id)
        if not review.get("published"):
            raise LookupError("This illustration has not been published.")
        content = await active.files.read(owner, file_id)
        if hashlib.sha256(content).hexdigest() != review["digest"]:
            raise ValueError("This illustration's saved version could not be verified.")
        return HTMLResponse(content)

    @app.post("/api/audio/transcribe")
    async def transcribe(body: TranscriptionInput, request: Request, owner=Depends(identity)):
        active = current(request)
        row = active.files.get(owner, body.file_id)
        if not row["media_type"].split(";", 1)[0].startswith("audio/"):
            raise ValueError("Select an audio file for transcription.")
        return {"text": await active.files.transcribe(owner, body.file_id)}

    @app.post("/api/audio/speech")
    async def speech(body: SpeechInput, request: Request, owner=Depends(identity)):
        active = current(request)
        if body.session_id:
            active.session(owner, body.session_id)
            row = await active.files.speech(owner, body.text, session_id=body.session_id)
        else:
            row = await active.files.speech(owner, body.text)
        return {"file_id": row["id"], "name": row["name"], "media_type": row["media_type"]}

    @app.get("/api/audio/phone-call/{token}.mp3")
    async def phone_call_audio(token: str, request: Request):
        """Serve one short-lived speech clip through the public frontend."""
        frontend_access(request, settings)
        audio = current(request).phone_calls.audio(token)
        return Response(audio, media_type="audio/mpeg")

    from .github_events import register_github_events
    from .notifications import register_notifications
    from .nudges import register_nudges

    register_nudges(app, current, identity, browser_session)

    register_github_events(app, current, identity)
    register_notifications(app, current, identity)

    @app.get("/api/notifications")
    async def notifications(request: Request, owner=Depends(identity)):
        active = current(request)
        reminders = active.db.rows(
            "SELECT id,session,text,created,delivered FROM notifications WHERE owner=? ORDER BY created DESC LIMIT 50",
            (owner,),
        )
        github = [
            dict(item, source="github", session=None, delivered=0)
            for item in active.github_events.inbox(owner, unread=True)
        ]
        return sorted(reminders + github, key=lambda item: item["created"], reverse=True)[:50]

    @app.get("/api/activity")
    async def personal_activity(
        request: Request, days: Literal["7", "30", "90"] = "30", owner=Depends(identity)
    ):
        db = current(request).db
        # The authenticated token owns every aggregate, including administrator tokens.
        return {
            "activity": activity_summary(db, int(days), owner=owner),
            "totals": {
                **usage_summary(db, owner=owner),
                "conversations": db.one(
                    "SELECT COUNT(*) AS count FROM sessions WHERE owner=?", (owner,)
                )["count"],
            },
            "cost_per_conversation": db.rows(
                "SELECT s.id,s.owner,s.channel,COUNT(g.id) AS requests,SUM(g.cost) AS cost, "
                "COUNT(g.id)-COUNT(g.cost) AS unpriced_requests FROM sessions s "
                "LEFT JOIN usage g ON g.session=s.id AND g.owner=s.owner "
                "WHERE s.owner=? GROUP BY s.id ORDER BY s.updated DESC",
                (owner,),
            ),
            "usage": db.rows(
                "SELECT owner,model,COUNT(*) AS requests,COUNT(*)-COUNT(cost) AS unpriced_requests,"
                "SUM(input_tokens) AS input_tokens,SUM(output_tokens) AS output_tokens,"
                "SUM(cache_tokens) AS cache_tokens,SUM(cost) AS cost FROM usage "
                "WHERE owner=? GROUP BY owner,model",
                (owner,),
            ),
        }

    @app.get("/api/dashboard")
    async def dashboard(
        request: Request, days: Literal["7", "30", "90"] = "30", owner=Depends(administrator)
    ):
        db = current(request).db
        return {
            "activity": activity_summary(db, int(days)),
            "totals": {
                **usage_summary(db),
                "users": db.one("SELECT COUNT(*) AS count FROM users")["count"],
                "conversations": db.one("SELECT COUNT(*) AS count FROM sessions")["count"],
            },
            "cost_per_user": db.rows(
                "SELECT u.id AS owner, COUNT(g.id) AS requests, SUM(g.cost) AS cost, "
                "COALESCE(SUM(g.input_tokens),0) AS input_tokens, "
                "COALESCE(SUM(g.output_tokens),0) AS output_tokens, "
                "COALESCE(SUM(g.cache_tokens),0) AS cache_tokens, "
                "COUNT(g.id)-COUNT(g.cost) AS unpriced_requests FROM users u "
                "LEFT JOIN usage g ON g.owner=u.id GROUP BY u.id ORDER BY u.id"
            ),
            "cost_per_conversation": db.rows(
                "SELECT s.id,s.owner,s.channel,COUNT(g.id) AS requests,SUM(g.cost) AS cost, "
                "COUNT(g.id)-COUNT(g.cost) AS unpriced_requests FROM sessions s "
                "LEFT JOIN usage g ON g.session=s.id AND g.owner=s.owner "
                "GROUP BY s.id ORDER BY s.updated DESC"
            ),
            "users": db.rows("SELECT id,created FROM users"),
            "sessions": db.rows(
                "SELECT id,owner,channel,model,status,updated FROM sessions ORDER BY updated DESC LIMIT 100"
            ),
            "usage": db.rows(
                "SELECT owner,model,COUNT(*) AS requests,COUNT(*)-COUNT(cost) AS unpriced_requests,"
                "SUM(input_tokens) AS input_tokens,SUM(output_tokens) AS output_tokens,"
                "SUM(cache_tokens) AS cache_tokens,SUM(cost) AS cost FROM usage GROUP BY owner,model"
            ),
            "traces": db.rows(
                "SELECT id,owner,session,event,tool,status,created FROM traces ORDER BY id DESC LIMIT 100"
            ),
            "jobs": db.rows(
                "SELECT id,owner,kind,status,attempts,updated FROM jobs ORDER BY rowid DESC LIMIT 100"
            ),
            "scheduler_last_tick": getattr(
                getattr(request.app.state, "scheduler", None), "last_tick", None
            ),
        }

    @app.get("/api/logs")
    async def logs(owner=Depends(administrator)):
        path = settings.data_dir / "logs" / "theos.log"
        if not path.exists():
            return []
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 64000))
            lines = stream.read().decode(errors="replace").splitlines()
        result = []
        for line in lines[-100:]:
            try:
                result.append(json.loads(line))
            except ValueError:
                continue
        return result

    @app.get("/oauth/{service}/callback")
    async def callback(service: str, state: str, request: Request, code: str = ""):
        if service not in {"gmail", "calendar", "health", "zepto", "slack", "github"}:
            raise HTTPException(404, "Unknown account service.")
        active = current(request)
        state_row = active.db.one(
            "SELECT owner FROM oauth_states WHERE digest=? AND service=?",
            (hashlib.sha256(state.encode()).hexdigest(), service),
        )
        flow = active.zepto.pending_by_state.get(state) if service == "zepto" else None
        origin_owner = state_row["owner"] if state_row else flow.owner if flow else None
        origin = (
            journeys.authorization_return(active.db, origin_owner, service, state)
            if origin_owner
            else {"destination": "/?connections=1"}
        )
        try:
            if service in {"github", "slack"}:
                owner = await getattr(active, service).callback(
                    state, code, request.query_params.get("error", "")
                )
                if service == "github":
                    active.github_events.disable(owner)
            elif service == "zepto":
                flow = active.zepto.pending_by_state.get(state)
                await active.zepto.finish_from_browser(
                    state, code, request.query_params.get("error", "")
                )
                owner = flow.owner if flow else None
            else:
                owner = await active.oauth.callback(
                    service, state, code, request.query_params.get("error", "")
                )
                if owner.startswith("telegram:") and settings.telegram_token.get_secret_value():
                    try:
                        label = {
                            "gmail": "Gmail",
                            "calendar": "Google Calendar",
                            "health": "Google Health",
                        }[service]
                        await Telegram(active).send(
                            int(owner[9:]),
                            f"{label} is connected. You can continue here or in the web workspace.",
                        )
                    except ServiceError:
                        pass
        except (ValueError, ServiceError, PermissionError) as error:
            from html import escape

            return HTMLResponse(
                '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
                "<title>Sign-in needs attention</title><h1>Sign-in needs attention</h1>"
                f'<p>{escape(str(error))}</p><p><a href="{escape(origin["destination"], quote=True)}">Return to your conversation or accounts</a></p>'
                "<p>You can also return to your private Telegram chat to try again.</p>",
                status_code=403 if isinstance(error, PermissionError) else 400,
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
            )
        if origin.get("source") == "telegram":
            return HTMLResponse(
                '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
                "<title>Return to Telegram</title><h1>Return to your Theos chat</h1>"
                "<p>Sign-in received. Return to Telegram to check the connection and continue your task. You can close this tab.</p>",
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
            )
        destination = origin["destination"]
        return RedirectResponse(destination, status_code=303, headers={"Cache-Control": "no-store"})

    return app
