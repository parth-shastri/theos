"""Owner-bound context and task projections, without prompt or tool payloads."""

import json
import time
from uuid import uuid4

from harness import AssistantMessage, PendingApproval, SystemMessage, ToolResultMessage, UserMessage
from harness.compaction import SUMMARY_LABEL
from harness.context_size import request_size
from harness.events import ContextCompaction, ModelCalled, ModelResponded, ToolFinished, ToolStarted
from harness.types import ModelRequest
from theos.storage.messages import display_metadata

from .usage import message_model

CONTEXT_KIND = "inspector_context"
TASK_KIND = "inspector_tasks"
FILE_KIND = "inspector_files"
MAX_TASKS = 32
MAX_FILES = 100
LIVE = {"queued", "running"}


def label(value, limit=100):
    """Bound human-readable labels and remove control characters."""
    return " ".join(str(value).split())[:limit]


def attachment_ids(message):
    """Use explicit application provenance, never parse paths from model text."""
    return display_attachment_ids(display_metadata(message))


def display_attachment_ids(display):
    ids = []
    for key in ("attachment_files", "workspace_files", "image_files"):
        values = display.get(key, [])
        if isinstance(values, list):
            ids.extend(value for value in values if isinstance(value, str))
    if isinstance(display.get("workspace_inspection"), str):
        ids.append(display["workspace_inspection"])
    return list(dict.fromkeys(ids))[:MAX_FILES]


def estimate(messages=(), tools=()):
    """Use the same conservative estimator as context fitting, excluding its base frame."""
    return request_size(ModelRequest(list(messages), list(tools))) - 128


class Inspector:
    """Keep one bounded snapshot and one bounded activity record per conversation."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.db = runtime.db
        # A new runtime cannot resume old asyncio tasks. Preserve their recorded outcome
        # as interrupted, independently of whether a browser ever opens the inspector.
        for row in self.db.rows("SELECT owner,id,value FROM records WHERE kind=?", (TASK_KIND,)):
            value = json.loads(row["value"])
            changed = False
            for task in value.get("tasks", []):
                if task["status"] in LIVE:
                    task.update(status="interrupted", phase="Interrupted", finished_at=time.time())
                    task["updated_at"] = task["finished_at"]
                    changed = True
            if changed:
                self.db.put_record(row["owner"], TASK_KIND, row["id"], value)

    def tasks(self, turn):
        try:
            value = self.db.record(turn.owner, TASK_KIND, turn.session_id)
        except LookupError:
            return {"turn_id": turn.inspector_id, "tasks": []}
        return (
            value
            if value.get("turn_id") == turn.inspector_id
            else {"turn_id": turn.inspector_id, "tasks": []}
        )

    def update_task(self, turn, task_id, **values):
        record = self.tasks(turn)
        task = next((item for item in record["tasks"] if item["id"] == task_id), None)
        if task is None:
            return
        task.update(values, updated_at=time.time())
        self.db.put_record(turn.owner, TASK_KIND, turn.session_id, record)

    def start_turn(self, turn, session, *, scheduled=False, message=None):
        self.remember_files(turn.owner, turn.session_id, [message] if message else [])
        now = time.time()
        self.db.put_record(
            turn.owner,
            TASK_KIND,
            turn.session_id,
            {
                "turn_id": turn.inspector_id,
                "tasks": [
                    {
                        "id": turn.inspector_id,
                        "parent_id": None,
                        "session_id": turn.session_id,
                        "name": "Scheduled task" if scheduled else "Conversation",
                        "kind": "scheduled" if scheduled else "conversation",
                        "status": "queued",
                        "phase": "Waiting for a runtime slot",
                        "started_at": now,
                        "updated_at": now,
                        "finished_at": None,
                        "channel": session["channel"],
                    }
                ],
            },
        )

    def start_child(self, turn, name):
        record = self.tasks(turn)
        task_id = uuid4().hex
        now = time.time()
        root = record["tasks"][0]
        # Keep the root plus recent children; active siblings must never be evicted.
        removable = [task for task in record["tasks"][1:] if task["status"] not in LIVE]
        if len(record["tasks"]) >= MAX_TASKS and removable:
            record["tasks"].remove(removable[0])
        record["tasks"].append(
            {
                "id": task_id,
                "parent_id": turn.inspector_id,
                "session_id": turn.session_id,
                "name": label(name, 80),
                "kind": "delegate",
                "status": "running",
                "phase": "Preparing research",
                "started_at": now,
                "updated_at": now,
                "finished_at": None,
                "channel": root["channel"],
            }
        )
        self.db.put_record(turn.owner, TASK_KIND, turn.session_id, record)
        return task_id

    def finish_task(self, turn, task_id, status):
        self.update_task(
            turn,
            task_id,
            status=status,
            phase=status.replace("_", " ").capitalize(),
            finished_at=None if status == "waiting_for_approval" else time.time(),
        )

    def finish_turn(self, turn):
        self.finish_task(turn, turn.inspector_id, turn.final_status)
        for task in self.tasks(turn)["tasks"]:
            if task["id"] != turn.inspector_id and task["status"] in LIVE:
                self.finish_task(turn, task["id"], "interrupted")

    def observe_child(self, turn, task_id, event):
        self._progress(turn, task_id, event)

    def _progress(self, turn, task_id, event):
        if isinstance(event, ModelCalled):
            self.update_task(turn, task_id, status="running", phase="Generating")
        elif isinstance(event, ToolStarted):
            self.update_task(turn, task_id, phase="Using " + label(event.call.name))
        elif isinstance(event, ToolFinished):
            pending = isinstance(event.result, PendingApproval)
            self.update_task(
                turn,
                task_id,
                status="waiting_for_approval" if pending else "running",
                phase="Waiting for approval" if pending else "Continuing",
            )
            if pending:
                record = self.tasks(turn)
                record["approval_calls"] = list(
                    dict.fromkeys([*record.get("approval_calls", []), event.result.call.id])
                )[-128:]
                self.db.put_record(turn.owner, TASK_KIND, turn.session_id, record)
        elif isinstance(event, ContextCompaction):
            self.update_task(
                turn,
                task_id,
                phase="Organizing context"
                if event.status in {"started", "progress"}
                else "Continuing",
            )

    def observe(self, turn, event):
        # Child streams are observed at their application wrapper, where sibling identity
        # is known. The harness parent_call_id identifies their shared coordinator call.
        if getattr(event, "parent_call_id", None) is not None:
            return
        self._progress(turn, turn.inspector_id, event)
        if isinstance(event, ModelCalled) and isinstance(event.request, ModelRequest):
            self.capture(turn, event.request)
        elif isinstance(event, ModelResponded):
            try:
                value = self.db.record(turn.owner, CONTEXT_KIND, turn.session_id)
            except LookupError:
                return
            incoming = event.message.usage.get("input_tokens")
            # Missing provider usage is normalized to zero by the harness. A populated
            # request cannot use zero input tokens; retain its estimate in that case.
            if type(incoming) is int and incoming > 0:
                value.update(input_tokens=incoming, count_method="reported")
            actual_model = message_model(event.message)
            if actual_model and actual_model != value["model"]:
                value["model"] = actual_model
                # The request snapshot used the primary model's fitting policy. Its cap
                # cannot be presented as verified capacity for an alternate model.
                value.update(capacity=None, capacity_source="fallback_unknown")
            self.db.put_record(turn.owner, CONTEXT_KIND, turn.session_id, value)

    def capture(self, turn, request):
        session = self.db.one(
            "SELECT model FROM sessions WHERE owner=? AND id=?", (turn.owner, turn.session_id)
        )
        self.remember_files(turn.owner, turn.session_id, request.messages)
        categories = {
            key: {"id": key, "label": title, "tokens": 0, "method": "estimated", "sources": []}
            for key, title in (
                ("system", "Instructions"),
                ("messages", "Conversation"),
                ("skills", "Skills"),
                ("memory", "Retrieved memory"),
                ("tools", "Tool definitions"),
                ("files", "Images"),
                ("other", "Tool results and request framing"),
            )
        }
        categories["other"]["tokens"] = 128
        included_files = {}
        sections = list(turn.inspector_sections)
        for index, message in enumerate(request.messages):
            category = "messages"
            name = "Assistant message" if isinstance(message, AssistantMessage) else "User message"
            representation = "message"
            if isinstance(message, SystemMessage):
                category = "system"
                name = "Application and harness instructions"
                representation = "instructions"
            elif isinstance(message, ToolResultMessage):
                category = "skills" if message.name == "load_skill" else "other"
                name = "Tool result: " + label(message.name)
                representation = "tool_result"
            elif isinstance(message, UserMessage) and message.content.startswith(SUMMARY_LABEL):
                name = "Earlier conversation summary"
                representation = "summary"
            tokens = estimate([message])
            if isinstance(message, UserMessage) and message.images:
                image_tokens = 4096 * len(message.images)
                categories["files"]["tokens"] += image_tokens
                tokens -= image_tokens
                if len(categories["files"]["sources"]) < MAX_FILES:
                    categories["files"]["sources"].append(
                        {
                            "id": f"images-{index}",
                            "label": f"Message {index + 1} images",
                            "tokens": image_tokens,
                            "method": "estimated",
                            "representation": "image",
                            "detail": "Conservative image allowance, not an exact per-file count.",
                        }
                    )
            categories[category]["tokens"] += tokens
            if isinstance(message, SystemMessage):
                remaining = message.content
                for section in sections[:]:
                    text = section["text"]
                    if text and text in remaining:
                        # Only move a category out of instructions when its exact rendered
                        # text survived into this final fitted request.
                        allocation = min(tokens, estimate([SystemMessage(text)]) - 16)
                        categories["system"]["tokens"] -= allocation
                        categories[section["id"]]["tokens"] += allocation
                        categories[section["id"]]["sources"].append(
                            {
                                "id": section["id"],
                                "label": section["label"],
                                "tokens": allocation,
                                "method": "estimated",
                                "representation": "instructions"
                                if section["id"] == "skills"
                                else "retrieved",
                                "detail": "Included in the submitted instructions; token count is estimated.",
                            }
                        )
                        tokens -= allocation
                        remaining = remaining.replace(text, "", 1)
                        sections.remove(section)
            if len(categories[category]["sources"]) < MAX_FILES:
                categories[category]["sources"].append(
                    {
                        "id": f"message-{index}",
                        "label": name,
                        "tokens": tokens,
                        "method": "estimated",
                        "representation": representation,
                        "detail": "Included in the submitted request; token count is estimated.",
                    }
                )
            for file_id in attachment_ids(message):
                try:
                    file = self.runtime.files.get(turn.owner, file_id)
                except LookupError:
                    continue
                representation = (
                    "image"
                    if (
                        isinstance(message, UserMessage)
                        and message.images
                        and file["media_type"].startswith("image/")
                    )
                    else "reference"
                )
                if included_files.get(file_id) != "image":
                    included_files[file_id] = representation
        categories["tools"]["tokens"] = estimate(tools=request.tools)
        categories["tools"]["sources"] = [
            {
                "id": f"tool-{index}",
                "label": label(spec.name),
                "tokens": estimate(tools=[spec]),
                "method": "estimated",
                "representation": "schema",
                "detail": "Tool definition included in the submitted request; count is estimated.",
            }
            for index, spec in enumerate(request.tools[:MAX_FILES])
        ]
        limits = turn.inspector_capacity
        reserved = next(
            (
                request.options[key]
                for key in ("max_output_tokens", "max_tokens", "max_completion_tokens")
                if type(request.options.get(key)) is int
            ),
            None,
        )
        self.db.put_record(
            turn.owner,
            CONTEXT_KIND,
            turn.session_id,
            {
                "id": uuid4().hex,
                "model": session["model"],
                "created_at": time.time(),
                "capacity": limits.context if limits else None,
                "capacity_source": limits.source if limits else "unknown",
                "reserved_output": reserved,
                "input_tokens": request_size(request),
                "count_method": "estimated",
                "categories": list(categories.values()),
                "included_files": dict(list(included_files.items())[-MAX_FILES:]),
            },
        )

    def remember_files(self, owner, session_id, messages=()):
        """Index explicit attachment metadata once, then maintain it at runtime boundaries."""
        try:
            ids = self.db.record(owner, FILE_KIND, session_id)["ids"]
            existed = True
        except LookupError:
            # Legacy transcripts predate this index. Scan their display metadata once,
            # without restoring typed messages or decoding image bytes on every poll.
            row = self.db.one(
                "SELECT history FROM sessions WHERE owner=? AND id=?", (owner, session_id)
            )
            ids = []
            for message in json.loads(row["history"]):
                ids.extend(display_attachment_ids(message.get("display", {})))
            existed = False
        updated = list(
            dict.fromkeys(
                ids + [file_id for message in messages for file_id in attachment_ids(message)]
            )
        )[-MAX_FILES:]
        if not existed or updated != ids:
            self.db.put_record(owner, FILE_KIND, session_id, {"ids": updated})
        return updated

    def files(self, owner, session_id, context):
        linked = {file_id: "available" for file_id in self.remember_files(owner, session_id)}
        # Response attachments have an explicit session-owned record. File IDs inside
        # arbitrary tool JSON or shell output do not establish attachment provenance.
        for row in self.db.rows(
            "SELECT value FROM records WHERE owner=? AND kind='response_attachment' "
            "AND id LIKE ? ORDER BY updated DESC LIMIT ?",
            (owner, session_id + ":%", MAX_FILES),
        ):
            value = json.loads(row["value"])
            if value.get("session") == session_id:
                linked[value["file"]["id"]] = "output"
        linked.update(context.get("included_files", {}) if context else {})
        result = []
        for file_id, representation in list(linked.items())[-MAX_FILES:]:
            try:
                file = self.runtime.files.get(owner, file_id)
            except LookupError:
                continue
            details = {
                "available": "Attached to this conversation; content is not in the last submitted request.",
                "output": "Generated response attachment; its contents are not automatically included.",
                "reference": "Attachment reference included; file contents have not been verified in this request.",
                "image": "Image included in the last submitted request; per-file token count is unavailable.",
            }
            result.append(
                {
                    "id": file_id,
                    "name": label(file["name"], 200),
                    "media_type": file["media_type"],
                    "size": file["size"],
                    "url": "/api/files/" + file_id,
                    "representation": representation,
                    "tokens": None,
                    "detail": details[representation],
                }
            )
        return result

    def reconcile_waiting(self, owner, session_id, record, session_status):
        """Retire expired approval displays without changing saved approval decisions."""
        waiting = [
            task for task in record.get("tasks", []) if task["status"] == "waiting_for_approval"
        ]
        if not waiting or session_id in self.runtime.active:
            return record
        now = time.time()
        approvals = self.db.rows(
            "SELECT call_id,status,created,expires FROM approvals WHERE session=?", (session_id,)
        )
        # An unresolved member of a batch keeps the conversation paused, even when
        # another member expired or was approved. Never infer resolution from task age.
        if any(row["status"] == "pending" and row["expires"] > now for row in approvals):
            return record
        calls = set(record.get("approval_calls", []))
        relevant = [
            row
            for row in approvals
            if (row["call_id"] in calls if calls else row["created"] >= waiting[0]["started_at"])
        ]
        terminal = {
            "completed",
            "failed",
            "interrupted",
            "partial",
            "budget_exhausted",
            "uncertain",
        }
        status = session_status if session_status in terminal else None
        phase = status.replace("_", " ").capitalize() if status else None
        finished = now
        expired = [
            row
            for row in relevant
            if row["status"] == "expired" or (row["status"] == "pending" and row["expires"] <= now)
        ]
        if status is None and expired:
            status, phase = "expired", "Approval expired"
            finished = min(now, max(row["expires"] for row in expired))
        elif (
            status is None
            and relevant
            and all(
                row["status"] in {"approved", "denied", "changed", "not_required"}
                for row in relevant
            )
        ):
            status, phase = "interrupted", "Approval resolved; resume conversation"
        if status is not None:
            for task in waiting:
                task.update(status=status, phase=phase, finished_at=finished, updated_at=now)
            self.db.put_record(owner, TASK_KIND, session_id, record)
        return record

    def snapshot(self, owner, session_id, *, browser_only=False):
        session = self.db.one(
            "SELECT id,channel FROM sessions WHERE owner=? AND id=?", (owner, session_id)
        )
        if session is None:
            raise LookupError("Conversation not found.")
        if browser_only and session["channel"] != "browser":
            raise PermissionError("This conversation belongs to another transport.")
        try:
            context = self.db.record(owner, CONTEXT_KIND, session_id)
        except LookupError:
            context = None
        tasks = []
        active_ids = [
            key
            for key, turn in self.runtime.active.items()
            if getattr(turn, "owner", None) == owner
        ][:100]
        active_order = (
            "(r.id IN (" + ",".join("?" for _ in active_ids) + ")) DESC," if active_ids else ""
        )
        # Include owner-wide browser, Telegram, terminal, and scheduled activity. Join
        # sessions as an additional ownership boundary and omit deleted conversations.
        rows = self.db.rows(
            "SELECT r.id,r.value,s.status AS session_status FROM records r "
            "JOIN sessions s ON s.id=r.id AND s.owner=r.owner "
            "WHERE r.owner=? AND r.kind=? ORDER BY (r.id=?) DESC,"
            + active_order
            + "r.updated DESC LIMIT ?",
            (owner, TASK_KIND, session_id, *active_ids, 20 + len(active_ids)),
        )
        for row in rows:
            record = self.reconcile_waiting(
                owner, row["id"], json.loads(row["value"]), row["session_status"]
            )
            tasks.extend(record.get("tasks", []))
        # Cap the response after selecting live tasks across every included conversation.
        # Finished children from a long run must not hide another run's active siblings.
        active_set = set(active_ids)
        tasks.sort(
            key=lambda task: (
                task["status"] not in LIVE | {"waiting_for_approval"},
                task["session_id"] != session_id,
                task["session_id"] not in active_set,
            )
        )
        files = self.files(owner, session_id, context)
        if context:
            context.pop("included_files", None)
        return {
            "context": context,
            "files": files,
            "tasks": tasks[:100],
            "active": session_id in self.runtime.active,
        }
