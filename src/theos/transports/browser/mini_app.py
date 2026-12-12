"""Telegram-authenticated access to one private browser task."""

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from theos.transports.telegram.mini_app import issue_token, token_owner

from .auth import frontend_access, same_origin
from .managed_browser import register_managed_browser


class MiniAppLaunch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    init_data: SecretStr = Field(min_length=1, max_length=16384)
    session_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


def register_mini_app(app, settings, current):
    @app.post("/api/telegram-mini/auth")
    async def authenticate(request: Request):
        same_origin(request, settings)
        if not settings.sandbox.enabled:
            raise ValueError("The browser service is not configured.")
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > 20000:
                raise ValueError("Reopen the browser from Telegram.")
        try:
            launch = MiniAppLaunch.model_validate_json(data)
        except ValidationError:
            raise ValueError("Reopen the browser from Telegram.") from None
        return issue_token(current(request), launch.init_data.get_secret_value(), launch.session_id)

    async def identity(request: Request):
        frontend_access(request, settings)
        if request.method not in {"GET", "HEAD"}:
            same_origin(request, settings)
        value = request.headers.get("Authorization", "")
        token = value[7:] if value.startswith("Bearer ") else ""
        return token_owner(current(request), token, request.path_params.get("session_id"))

    register_managed_browser(app, current, identity, prefix="/api/telegram-mini", mini_app=True)
