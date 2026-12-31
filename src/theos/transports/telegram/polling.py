"""Telegram's boundary: receive updates, identify users, then hand work to Theos.

This module does not run the model loop itself. It turns Telegram-shaped updates into
Theos conversations and hands the resulting turn back to the Telegram renderer.
"""

import asyncio
import json
import logging
import time

import httpx

from theos.services.errors import ServiceError
from theos.services.zepto.auth import prepare_telegram_update as prepare_zepto_update
from theos.storage.telegram_access import prepare_update as prepare_access_update

from . import (
    approval_messages,
    client,
    commands,
    connections,
    media,
    menus,
    nudges,
    onboarding,
    rendering,
    web_access,
)
from . import (
    settings as settings_ui,
)

logger = logging.getLogger("theos")


def prepare_update(settings, update, db=None):
    """Redact one-time account credentials before the durable Telegram inbox."""
    # Telegram updates can contain one-time access or account-return secrets. Remove them
    # before the raw update is stored, so a restartable inbox is not also a secret store.
    return prepare_zepto_update(
        settings,
        prepare_access_update(settings, update),
        return_prompt=connections.is_return_reply(db, update),
    )


class Telegram:
    """Keep transport access checks outside model-controlled tool arguments."""

    def __init__(self, runtime):
        # Reuse the application's database, HTTP client, configuration, and service layer;
        # the transport should not create a second copy of those long-lived resources.
        self.runtime = runtime
        self.settings = runtime.settings
        self.db = runtime.db
        self.http = runtime.http
        self.base = "https://api.telegram.org/bot" + self.settings.telegram_token.get_secret_value()
        self.stopping = asyncio.Event()
        self.tasks = set()
        self.chat_locks = {}

    async def api(self, method, payload=None, files=None):
        """Use the Telegram client workflow."""
        return await client.api(self, method, payload, files)

    async def send(self, chat, text, topic=None, markup=None):
        """Use the Telegram client workflow."""
        return await client.send(self, chat, text, topic, markup)

    def identity(self, message, sender=None):
        """Authenticate the sender and derive an isolated owner identity."""
        # A callback button has its own sender field, while a normal message keeps it
        # under "from". Both forms must pass the same checks before reaching user data.
        sender = sender or message.get("from", {})
        user_id = sender.get("id")
        chat = message.get("chat", {})
        chat_id, kind = chat.get("id"), chat.get("type")
        if type(user_id) is not int or user_id <= 0 or sender.get("is_bot"):
            raise PermissionError("This Telegram sender is not a user.")
        # An optional configured allowlist is an early gate, before creating a session.
        if self.settings.telegram_users and user_id not in self.settings.telegram_users:
            raise PermissionError("This Telegram user is not allowed.")
        if kind == "private":
            # In a private chat, Telegram's chat ID must match the person ID. This gives
            # the conversation the same stable owner key used by personal services.
            if chat_id != user_id:
                raise PermissionError("The private chat identity does not match its sender.")
            owner, channel = f"telegram:{user_id}", "telegram-private"
        elif kind in {"group", "supergroup"} and chat_id in self.settings.telegram_chats:
            # Group conversations cannot access the sender's private records or accounts.
            # Include both group and topic IDs so separate topics do not share history.
            owner, channel = (
                f"telegram-group:{chat_id}:{message.get('message_thread_id', 0)}:{user_id}",
                "telegram-group",
            )
        else:
            raise PermissionError("This Telegram chat is not allowed.")
        topic = message.get("message_thread_id", 0)
        return owner, channel, f"{chat_id}:{topic}", chat_id, topic or None

    def session(self, owner, channel, address):
        """Find or create the conversation for this owner and chat address."""
        # Stable owner/channel/address keys make a Telegram chat resume its history after
        # restart, while keeping private, group, and topic conversations separate.
        row = self.db.one(
            "SELECT * FROM sessions WHERE owner=? AND channel=? AND address=?",
            (owner, channel, address),
        )
        return row or self.db.create_session(
            owner,
            self.settings.model,
            self.settings.reasoning,
            channel,
            address,
            "Telegram conversation",
        )

    async def send_nudge(self, session, identifier, text, source):
        await nudges.deliver(self, session, identifier, text, source)

    async def download(self, file_id, name, media_type, owner):
        """Use the Telegram media workflow."""
        return await media.download(self, file_id, name, media_type, owner)

    async def media(self, message, owner):
        """Use the Telegram media workflow."""
        return await media.media(self, message, owner)

    async def deliver_file(self, owner, chat, topic, file_id):
        """Use the Telegram media workflow."""
        return await media.deliver_file(self, owner, chat, topic, file_id)

    async def render(self, turn, chat, topic):
        """Use the Telegram rendering workflow."""
        return await rendering.render(self, turn, chat, topic)

    async def command(self, session, command, argument, chat, topic):
        """Use the Telegram commands workflow."""
        return await commands.command(self, session, command, argument, chat, topic)

    async def handle(self, updates, *, received_at=None):
        """Route an authenticated update group to a command, approval, or turn."""
        received_at = time.monotonic() if received_at is None else received_at
        # Redact again at the routing boundary too: callers may supply an update group
        # that did not come through this poller's normal save path.
        updates = [prepare_update(self.settings, update, self.db) for update in updates]
        first = updates[0]
        # Telegram puts button presses in callback_query and chat messages in message.
        # Both need the associated chat message to find the owner and destination.
        callback = first.get("callback_query")
        message = (callback or {}).get("message") or first.get("message")
        if not message:
            return
        sensitive_return = "_theos_zepto_return" in message or message.get(
            "_theos_zepto_return_invalid"
        )
        if (sensitive_return or message.get("_theos_password_argument")) and not callback:
            # Remove the visible credential message when possible. The inbox copy was redacted.
            try:
                await self.api(
                    "deleteMessage",
                    {"chat_id": message["chat"]["id"], "message_id": message["message_id"]},
                )
            except Exception:
                # Inbox redaction protects the code when Telegram cannot delete the message.
                pass
        owner, channel, address, chat, topic = self.identity(
            message, callback.get("from") if callback else None
        )
        # Downloads and routing can await network calls. Serialize each conversation so
        # two quick messages do not race while creating sessions or ordering history.
        async with self.chat_locks.setdefault((owner, address), asyncio.Lock()):
            menus.interaction.set(None)
            if callback:
                callback = await menus.resolve(self, owner, chat, message, callback)
                if callback is None:
                    return
                if callback.get("data") == "help":
                    await self.api(
                        "answerCallbackQuery", {"callback_query_id": callback["id"], "text": ""}
                    )
                    await commands.help_menu(self, owner, chat, topic)
                    return
            # Setup and browser-access callbacks are deterministic account flows, not
            # requests for the model. Each handler returns True when it consumed the update.
            if await onboarding.handle(self, message, owner, channel, chat, topic, callback):
                return
            if await web_access.handle(self, message, owner, channel, chat, topic, callback):
                return
            if await settings_ui.handle(self, message, owner, channel, chat, topic, callback):
                return
            if await connections.handle(self, message, owner, channel, chat, topic, callback):
                return
            if sensitive_return:
                # This handoff carries a short-lived encrypted URL from the account
                # connection flow. Accept it only in the owner's private chat.
                if callback or channel != "telegram-private":
                    await self.send(chat, "Finish Zepto setup in a private Telegram chat.", topic)
                    return
                await connections.accept_return(self, message, owner, chat, topic)
                return
            session = self.session(owner, channel, address)
            if callback:
                # Approval buttons contain only a decision marker and saved approval ID.
                # Runtime rechecks the saved action and resumes the waiting conversation.
                data = callback.get("data", "")
                if data.startswith("nudges:"):
                    await nudges.show(self, session, chat, topic, callback=callback)
                    return
                if data.startswith("nf:"):
                    await nudges.respond(self, session, callback)
                    return
                if not data.startswith(("a:", "d:")):
                    raise ValueError("Unknown approval response.")
                turn = self.runtime.start(
                    owner,
                    session["id"],
                    approval=(data[2:], data.startswith("a:")),
                    received_at=received_at,
                )
                await approval_messages.remove_resolved(self, owner, session["id"])
                await self.api(
                    "answerCallbackQuery",
                    {"callback_query_id": callback["id"], "text": "Decision saved."},
                )
                await self.render(turn, chat, topic)
                return
            text = message.get("text", "")
            if text.startswith("/"):
                # Slash commands are parsed by Theos so help/settings/connection commands
                # do not consume a model call or become ordinary chat text.
                command, _, argument = text.partition(" ")
                await self.command(session, command.split("@")[0], argument.strip(), chat, topic)
                return
            texts, files = [], []
            for update in updates:
                item = update["message"]
                # Telegram albums arrive as multiple updates. Refuse to combine parts from
                # different people or topics into one model turn.
                if self.identity(item)[:3] != (owner, channel, address):
                    raise PermissionError("An album contains messages from different identities.")
                attached, transcript = await self.media(item, owner)
                files.extend(attached)
                texts.append(item.get("text") or item.get("caption") or transcript)
            # The runtime checks file ownership and builds the model's UserMessage.
            # Rendering is started here while the runtime produces events in the background.
            turn = self.runtime.start(
                owner,
                session["id"],
                "\n".join(t for t in texts if t) or "Please examine the attached files.",
                files,
                received_at=received_at,
            )
            await self.render(turn, chat, topic)

    async def process(self, updates):
        """Record the outcome of one accepted update group."""
        received_at = time.monotonic()
        ids = [u["update_id"] for u in updates]
        # Mark the group before awaiting the handler so another poll cannot claim it.
        for update_id in ids:
            self.db.execute("UPDATE telegram_updates SET status='running' WHERE id=?", (update_id,))
        status = "completed"
        try:
            await self.handle(updates, received_at=received_at)
        except asyncio.CancelledError:
            # Shutdown can interrupt a reply after an external write succeeds.
            # Keep this distinct from a clean failure: repeating the user request may repeat an action.
            status = "uncertain"
            raise
        except PermissionError:
            # A rejected sender is a known denial, not a transport or model failure.
            status = "denied"
        except Exception as error:
            # Delivery or an external tool may have succeeded before an exception surfaced.
            # Tell the user to review the external service instead of silently replaying it.
            status = "uncertain"
            logger.error("telegram_update_failed", extra={"error_type": type(error).__name__})
            callback = updates[0].get("callback_query")
            message = (callback or {}).get("message") or updates[0].get("message")
            if message:
                try:
                    _, _, _, chat, topic = self.identity(message, (callback or {}).get("from"))
                    if callback:
                        await self.api(
                            "answerCallbackQuery",
                            {
                                "callback_query_id": callback["id"],
                                "text": "This action could not finish. Open the latest menu.",
                            },
                        )
                    await self.send(
                        chat,
                        "This request failed. Use /help for available actions. Review any external action before trying again.",
                        topic,
                    )
                except (PermissionError, ServiceError):
                    pass
        finally:
            for update_id in ids:
                update = next((item for item in updates if item["update_id"] == update_id), None)
                if update:
                    message = update.get("message", {})
                    # Never leave a one-time account URL in the inbox after processing it.
                    # Replace the stored payload with a harmless marker for restart recovery.
                    if "_theos_zepto_return" in message or message.get(
                        "_theos_zepto_return_invalid"
                    ):
                        message.pop("_theos_zepto_return", None)
                        message.pop("_theos_zepto_return_invalid", None)
                        message["text"] = "/zepto_finish"
                        self.db.execute(
                            "UPDATE telegram_updates SET payload=? WHERE id=?",
                            (json.dumps(update), update_id),
                        )
                self.db.execute(
                    "UPDATE telegram_updates SET status=? WHERE id=?", (status, update_id)
                )

    async def receive_updates(self):
        """Poll from the last offset committed with the inbox records."""
        # Telegram uses offset as its acknowledgement: the next poll starts after every
        # update already committed to our local inbox.
        saved = self.db.one("SELECT value FROM application_state WHERE key='telegram_offset'")
        offset = int(saved["value"]) if saved else 0
        return await self.api(
            "getUpdates",
            {"offset": offset, "timeout": 1, "allowed_updates": ["message", "callback_query"]},
        )

    def save_updates(self, updates):
        """Commit the inbox and offset together before the next poll."""
        # A crash must not leave an acknowledged update outside the durable inbox.
        # Save both pieces in one transaction so Telegram cannot advance past an update
        # that Theos failed to record.
        with self.db.transaction():
            for update in updates:
                self.db.execute(
                    "INSERT OR IGNORE INTO telegram_updates(id,payload,received) VALUES (?,?,?)",
                    (
                        update["update_id"],
                        json.dumps(prepare_update(self.settings, update, self.db)),
                        time.time(),
                    ),
                )
            if updates:
                next_offset = max(update["update_id"] for update in updates) + 1
                self.db.execute(
                    "INSERT OR REPLACE INTO application_state VALUES ('telegram_offset',?)",
                    (str(next_offset),),
                )

    def pending_groups(self):
        """Group pending album parts without including uncertain updates."""
        # Only pending rows are eligible for a new handler. Running, completed, denied,
        # and uncertain rows must not be replayed as new user requests.
        pending = self.db.rows(
            "SELECT payload,received FROM telegram_updates "
            "WHERE status='pending' ORDER BY id LIMIT 100"
        )
        groups = {}
        for row in pending:
            update = json.loads(row["payload"])
            message = update.get("message", {})
            key = (
                message.get("chat", {}).get("id"),
                message.get("media_group_id") or str(update["update_id"]),
            )
            groups.setdefault(key, []).append((update, row["received"]))
        return groups.values()

    def dispatch_updates(self):
        """Reserve pending work before its task can yield control."""
        for entries in self.pending_groups():
            updates = [entry[0] for entry in entries]
            is_album = updates[0].get("message", {}).get("media_group_id")
            last_received = max(entry[1] for entry in entries)
            # Telegram sends album parts separately. Wait for a short quiet interval.
            if is_album and time.time() - last_received < 1.5:
                continue
            if len(self.tasks) >= self.settings.max_concurrent_turns:
                # Bound simultaneous Telegram work to the same configured runtime capacity.
                break
            # Claim before scheduling so the next poll cannot start the same update twice.
            for update in updates:
                self.db.execute(
                    "UPDATE telegram_updates SET status='running' WHERE id=?",
                    (update["update_id"],),
                )
            task = asyncio.create_task(self.process(updates))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def run(self):
        """Poll, persist, and dispatch updates until shutdown."""
        last_cleanup = float("-inf")
        while not self.stopping.is_set():
            try:
                # 1. Read from the saved offset so a restart can recover accepted messages.
                updates = await self.receive_updates()
                # 2. Save before acknowledgment. The next poll acknowledges this offset.
                self.save_updates(updates)
                # 3. Start bounded work from the inbox, including messages saved before restart.
                self.dispatch_updates()
                # Resolved approval cards can linger when a decision came from another client;
                # periodically remove those old Telegram messages as a cleanup pass.
                if time.monotonic() - last_cleanup >= 10:
                    last_cleanup = time.monotonic()
                    await approval_messages.cleanup(self)
            except (ServiceError, httpx.HTTPError):
                # Delay connection retries without repeating an uncertain tool or reply.
                await asyncio.sleep(2)

    async def close(self):
        """Stop polling and await cancellation of active handlers."""
        # Wait for cancelled handlers so the application closes its shared database and
        # HTTP client only after Telegram work has stopped using them.
        self.stopping.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
