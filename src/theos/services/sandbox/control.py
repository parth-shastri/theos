"""Shared conversation tabs, private input, and durable human browser control."""

import asyncio

from theos.services.errors import ServiceError


class BrowserControl:
    def __init__(self, browser):
        self.browser = browser
        self.db = browser.runtime.db

    def state(self, owner):
        try:
            return self.db.record(owner, "browser_control", "active")
        except LookupError:
            return {"revision": 0, "human": False, "session": None, "reason": ""}

    def status(self, owner, session):
        state = self.state(owner)
        started = self.db.one(
            "SELECT id FROM records WHERE owner=? AND kind='browser_tabs' AND id=?",
            (owner, session),
        )
        return {
            "configured": self.browser.runtime.settings.sandbox.enabled,
            "started": bool(started),
            "revision": state["revision"],
            "human": state["human"] and state["session"] == session,
            "blocked": state["human"] and state["session"] != session,
            "reason": state["reason"] if state["session"] == session else "",
            "control_session": state["session"] if state["human"] else None,
            "running": session in self.browser.runtime.active,
        }

    def check_agent(self, owner, revision):
        state = self.state(owner)
        if state["human"] or revision != state["revision"]:
            raise ServiceError(
                "Browser control changed. This command did not start. Stop browser work and "
                "wait for the user to resume Theos. Do not retry in this turn."
            )

    def check_human(self, owner, session, revision):
        state = self.state(owner)
        if not state["human"] or state["session"] != session or state["revision"] != revision:
            raise ValueError("Browser control changed. Refresh the preview before continuing.")

    async def take(self, owner, session, revision, reason=""):
        state = self.state(owner)
        if state["revision"] != revision or (state["human"] and state["session"] != session):
            raise ValueError("Browser control changed. Refresh the preview before continuing.")
        # Claim before waiting: an action already in progress may finish, but queued
        # automation cannot start while the user is waiting to take control.
        self.db.put_record(
            owner,
            "browser_control",
            "active",
            {
                "revision": revision + 1,
                "human": True,
                "session": session,
                "reason": reason,
            },
        )
        async with self.browser.locks.setdefault(owner, asyncio.Lock()):
            self.check_human(owner, session, revision + 1)
            sandbox = await self.browser.prepare(owner)
            await self.browser.select(sandbox, session)
            self.db.put_record(owner, "browser_tabs", session, {})
        return self.status(owner, session)

    async def resume(self, owner, session, revision, *, on_release=None):
        async with self.browser.locks.setdefault(owner, asyncio.Lock()):
            self.check_human(owner, session, revision)
            if session in self.browser.runtime.active:
                raise ValueError("Wait for Theos to finish its current turn before resuming.")
            sandbox = await self.browser.prepare(owner)
            await self.browser.save(owner, sandbox)
            self.check_human(owner, session, revision)
            if session in self.browser.runtime.active:
                raise ValueError("Wait for Theos to finish its current turn before resuming.")
            with self.db.transaction():
                self.db.put_record(
                    owner,
                    "browser_control",
                    "active",
                    {
                        "revision": revision + 1,
                        "human": False,
                        "session": session,
                        "reason": "",
                    },
                )
                if on_release:
                    on_release()
        return self.status(owner, session)

    async def action(self, owner, session, revision, args):
        async with self.browser.locks.setdefault(owner, asyncio.Lock()):
            self.check_human(owner, session, revision)
            sandbox = await self.browser.prepare(owner)
            await self.browser.select(sandbox, session)
            try:
                for command in args:
                    result = await self.browser.cli(sandbox, command)
                    if not result.get("success"):
                        # A browser error can follow an external effect. Never replay input.
                        raise ServiceError(
                            "The browser action could not be confirmed. Check the page before acting again."
                        )
            finally:
                await self.browser.save(owner, sandbox)
        return self.status(owner, session)
