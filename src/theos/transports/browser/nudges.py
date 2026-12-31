"""Private browser settings and feedback. A model cannot enable background reads."""

import time
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, Field

from theos.services.nudges import preferences
from theos.services.nudges.signals import connected


class Update(BaseModel):
    config: preferences.Preferences
    session: str
    revision: str


class Response(BaseModel):
    identifier: str = Field(pattern=r"^[a-f0-9]{32}$")
    choice: preferences.Feedback


def settings(runtime, owner):
    state = preferences.read(runtime.db, owner)
    return {
        "config": state["config"],
        "revision": state["revision"],
        "channel": state.get("channel"),
        "timezone": str(preferences.timezone(runtime, owner)),
        "sources": [
            {"id": key, "name": label, "available": connected(runtime, owner, key)}
            for key, label in preferences.LABELS.items()
        ],
        "feedback": {
            item["id"]: {
                "source": preferences.LABELS[item["source"]],
                "choice": item.get("feedback"),
            }
            for item in state["history"]
            if item["at"] > time.time() - 7 * 86400
        },
    }


def register_nudges(app, current, identity, browser_session):
    @app.get("/api/nudges")
    async def get_preferences(request: Request, owner: Annotated[str, Depends(identity)]):
        return settings(current(request), owner)

    @app.put("/api/nudges")
    async def set_preferences(
        body: Update, request: Request, owner: Annotated[str, Depends(identity)]
    ):
        runtime = current(request)
        browser_session(request, owner, body.session)
        preferences.configure(runtime, owner, body.session, body.config, body.revision)
        return settings(runtime, owner)

    @app.post("/api/nudges/feedback")
    async def respond(body: Response, request: Request, owner: Annotated[str, Depends(identity)]):
        runtime = current(request)
        if not preferences.feedback(runtime.db, owner, body.identifier, body.choice):
            raise ValueError("This feedback is no longer active.")
        return settings(runtime, owner)
