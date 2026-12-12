"""Durable, single-claim browser resumptions delivered through Telegram."""

import asyncio
import hashlib
import json
import logging

from theos.storage.telegram_access import account_access

logger = logging.getLogger("theos")
KIND = "browser_continuations"


class BrowserContinuations:
    def __init__(self, browser):
        self.browser = browser
        self.runtime = browser.runtime
        self.db = self.runtime.db
        self.workers = set()
        # A model or Telegram send may have happened before shutdown. Never replay it.
        for row in self.db.rows("SELECT owner,id,value FROM records WHERE kind=?", (KIND,)):
            value = json.loads(row["value"])
            if value["status"] == "running":
                self.db.put_record(row["owner"], KIND, row["id"], {**value, "status": "uncertain"})

    def fingerprint(self, session):
        return hashlib.sha256(session["history"].encode()).hexdigest()

    def latest(self, owner, session_id, revision=None):
        query = "SELECT id,value FROM records WHERE owner=? AND kind=? AND json_extract(value,'$.session')=?"
        parameters = [owner, KIND, session_id]
        if revision is not None:
            query += " AND json_extract(value,'$.revision')=?"
            parameters.append(revision)
        row = self.db.one(query + " ORDER BY updated DESC LIMIT 1", parameters)
        return {"id": row["id"], **json.loads(row["value"])} if row else None

    async def enqueue(self, owner, session_id, revision):
        key = f"{session_id}:{revision}"

        def existing():
            try:
                return self.db.record(owner, KIND, key)
            except LookupError:
                return None

        if row := existing():
            return self.result(owner, session_id, row)
        session = self.runtime.session(owner, session_id)
        if session["channel"] != "telegram-private" or not account_access(
            self.runtime.settings, self.db, owner
        ):
            raise PermissionError("Resume this task from your private Telegram chat.")
        if self.runtime.pending(owner, session_id):
            raise ValueError("Resolve the pending approval in Telegram before resuming.")

        def save():
            current = self.runtime.session(owner, session_id)
            if self.runtime.pending(owner, session_id):
                raise ValueError("Resolve the pending approval in Telegram before resuming.")
            self.db.put_record(
                owner,
                KIND,
                key,
                {
                    "session": session_id,
                    "revision": revision + 1,
                    "status": "queued",
                    "history": self.fingerprint(current),
                },
            )

        try:
            await self.browser.control.resume(owner, session_id, revision, on_release=save)
        except ValueError:
            if not existing():
                raise
        return self.result(owner, session_id, existing())

    def result(self, owner, session_id, row):
        return {
            **self.browser.control.status(owner, session_id),
            "channel": "telegram-private",
            "continuation": row["status"],
        }

    def tick(self, telegram):
        if telegram is None or self.runtime.closed:
            return
        for saved in self.db.rows(
            "SELECT owner,id,value FROM records WHERE kind=? "
            "AND json_extract(value,'$.status')='queued' ORDER BY updated LIMIT 100",
            (KIND,),
        ):
            if len(self.workers) >= self.runtime.settings.max_concurrent_turns:
                break
            row = json.loads(saved["value"])
            self.db.put_record(saved["owner"], KIND, saved["id"], {**row, "status": "running"})
            task = asyncio.create_task(self.deliver(telegram, saved["owner"], saved["id"], row))
            self.workers.add(task)
            task.add_done_callback(self.workers.discard)

    async def deliver(self, telegram, owner, key, row):
        turn = None
        status = "uncertain"
        try:
            session = self.runtime.session(owner, row["session"])
            async with telegram.chat_locks.setdefault((owner, session["address"]), asyncio.Lock()):
                session = self.runtime.session(owner, row["session"])
                control = self.browser.control.state(owner)
                if not account_access(self.runtime.settings, self.db, owner):
                    status = "denied"
                    return
                if (
                    control["human"]
                    or control["revision"] != row["revision"]
                    or self.fingerprint(session) != row["history"]
                    or row["session"] in self.runtime.active
                    or self.runtime.pending(owner, row["session"])
                ):
                    status = "superseded"
                    return
                turn = self.runtime.start(
                    owner,
                    row["session"],
                    "The user finished interacting with the browser and selected Resume. "
                    "Continue their task from the current page. Inspect it again before acting.",
                    display_text="Resume the browser task.",
                )
                chat, topic = session["address"].split(":")
                await telegram.render(turn, int(chat), int(topic) or None)
                await asyncio.shield(turn.task)
                status = "completed"
        except asyncio.CancelledError:
            if turn and turn.task:
                turn.task.cancel()
            raise
        except Exception as error:
            logger.warning(
                "browser_continuation_uncertain", extra={"error_type": type(error).__name__}
            )
            if turn and turn.task:
                await asyncio.shield(turn.task)
        finally:
            self.db.put_record(owner, KIND, key, {**row, "status": status})

    async def close(self):
        workers = list(self.workers)
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
