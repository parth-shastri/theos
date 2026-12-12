"""Inspector truthfulness, ownership, provenance, and independent task lifecycles."""

import io
import json
import time
from contextlib import asynccontextmanager

import httpx
import pytest
from PIL import Image

from harness import (
    AssistantMessage,
    PendingApproval,
    SystemMessage,
    ToolCall,
    ToolResultMessage,
    UserMessage,
)
from harness.context_size import request_size
from harness.events import ModelCalled, ModelResponded, ToolFinished, ToolStarted
from harness.testing import FakeModel
from harness.types import ModelRequest
from theos.runtime.context import ModelCapacity
from theos.runtime.events import publish_event
from theos.runtime.inspector import CONTEXT_KIND, MAX_TASKS, TASK_KIND, Inspector
from theos.runtime.turn import Turn
from theos.server import create_app
from theos.storage.messages import update_display_metadata

from .conftest import collect


def turn_for(runtime, owner="alice", channel="browser", scheduled=False):
    session = runtime.db.create_session(owner, runtime.settings.model, "default", channel=channel)
    turn = Turn(owner, session["id"])
    runtime.inspector.start_turn(turn, session, scheduled=scheduled)
    return session, turn


def test_active_other_conversation_precedes_recent_finished_activity(runtime):
    running_session, running_turn = turn_for(runtime, channel="telegram-private")
    runtime.active[running_session["id"]] = running_turn
    try:
        for _ in range(21):
            session, turn = turn_for(runtime)
            runtime.inspector.finish_task(turn, turn.inspector_id, "completed")
        snapshot = runtime.inspector.snapshot("alice", session["id"])
        assert any(task["id"] == running_turn.inspector_id for task in snapshot["tasks"])
    finally:
        runtime.active.pop(running_session["id"])


def test_snapshot_uses_submitted_request_and_reconciles_only_aggregate_usage(runtime):
    session, turn = turn_for(runtime)
    runtime.db.save_history("alice", session["id"], [UserMessage("old history " * 1000)])
    turn.inspector_capacity = ModelCapacity(272000, 8192, "openai_conservative")
    turn.inspector_sections = [
        {"id": "memory", "label": "Mem0", "text": "private memory"},
        {"id": "skills", "label": "Installed skills", "text": "private skill"},
    ]
    request = ModelRequest(
        [
            SystemMessage("secret instructions\nprivate memory\nprivate skill"),
            UserMessage("short retained message"),
            ToolResultMessage("read-1", "run_command", "secret result"),
        ],
        [],
        {"max_output_tokens": 8192},
    )
    publish_event(runtime, turn, ModelCalled(request), "running")
    before = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert before["input_tokens"] == request_size(request)
    assert before["capacity"] == 272000
    assert before["reserved_output"] == 8192
    assert before["count_method"] == "estimated"
    assert sum(row["tokens"] for row in before["categories"]) == before["input_tokens"]
    categories = {row["id"]: row for row in before["categories"]}
    assert categories["memory"]["tokens"] > 0
    assert categories["skills"]["tokens"] > 0
    assert categories["other"]["tokens"] > 128
    stored = runtime.db.record("alice", CONTEXT_KIND, session["id"])
    assert "secret" not in json.dumps(stored)
    assert "private memory" not in json.dumps(stored)
    publish_event(
        runtime,
        turn,
        ModelResponded(
            AssistantMessage("private response", usage={"input_tokens": 127, "output_tokens": 20})
        ),
        "running",
    )
    after = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert after["input_tokens"] == 127
    assert after["count_method"] == "reported"
    assert after["categories"] == before["categories"]
    # A later request gets its own estimate; accumulated session usage must not leak in.
    runtime.inspector.observe(turn, ModelCalled(ModelRequest([UserMessage("next")], [])))
    next_context = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert next_context["id"] != after["id"]
    assert next_context["count_method"] == "estimated"


def test_missing_usage_retains_estimate_and_fallback_does_not_claim_primary_capacity(runtime):
    session, turn = turn_for(runtime)
    turn.inspector_capacity = ModelCapacity(272000, 8192, "openai_conservative")
    runtime.inspector.observe(turn, ModelCalled(ModelRequest([UserMessage("request")], [])))
    runtime.inspector.observe(turn, ModelResponded(AssistantMessage("No usage")))
    value = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert value["input_tokens"] > 0
    assert value["count_method"] == "estimated"
    runtime.inspector.observe(
        turn,
        ModelResponded(
            AssistantMessage(
                "Fallback",
                usage={"input_tokens": 33},
                provider_data={"theos": {"model": "alternate"}},
            )
        ),
    )
    value = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert value["model"] == "alternate"
    assert value["capacity"] is None
    assert value["count_method"] == "reported"


def test_sections_not_present_after_fitting_have_no_attribution(runtime):
    session, turn = turn_for(runtime)
    turn.inspector_sections = [{"id": "memory", "label": "Mem0", "text": "removed memory"}]
    runtime.inspector.capture(turn, ModelRequest([SystemMessage("remaining instructions")], []))
    categories = runtime.inspector.snapshot("alice", session["id"])["context"]["categories"]
    assert next(row for row in categories if row["id"] == "memory")["tokens"] == 0


def test_files_use_session_provenance_not_shell_text_or_owner_catalog(runtime):
    session, turn = turn_for(runtime)
    attached = runtime.files.save("alice", "attached.txt", "text/plain", b"attached private bytes")
    output = runtime.files.save("alice", "result.txt", "text/plain", b"result private bytes")
    other = runtime.files.save("alice", "unrelated.txt", "text/plain", b"unrelated bytes")
    foreign = runtime.files.save("bob", "foreign.txt", "text/plain", b"bob bytes")
    message = update_display_metadata(
        UserMessage("attachment reference"), {"attachment_files": [attached["id"], foreign["id"]]}
    )
    runtime.db.save_history(
        "alice",
        session["id"],
        [
            message,
            ToolResultMessage(
                "shell",
                "run_command",
                json.dumps({"file_id": other["id"], "path": "unrelated.txt"}),
            ),
        ],
    )
    runtime.db.put_record(
        "alice",
        "response_attachment",
        session["id"] + ":" + output["id"],
        {"session": session["id"], "file": {"id": output["id"]}, "source_id": "private storage id"},
    )
    runtime.inspector.capture(turn, ModelRequest([message], []))
    files = runtime.inspector.snapshot("alice", session["id"])["files"]
    assert {file["id"] for file in files} == {attached["id"], output["id"]}
    assert (
        next(file for file in files if file["id"] == attached["id"])["representation"]
        == "reference"
    )
    assert next(file for file in files if file["id"] == output["id"])["representation"] == "output"
    assert all(file["tokens"] is None and file["url"].startswith("/api/files/") for file in files)
    runtime.inspector.capture(turn, ModelRequest([UserMessage("compacted")], []))
    files = runtime.inspector.snapshot("alice", session["id"])["files"]
    assert (
        next(file for file in files if file["id"] == attached["id"])["representation"]
        == "available"
    )
    assert "private storage" not in json.dumps(files)
    assert "bytes" not in json.dumps(files)


def test_child_identity_is_independent_of_shared_harness_parent_scope(runtime):
    session, turn = turn_for(runtime)
    first = runtime.inspector.start_child(turn, "First researcher")
    second = runtime.inspector.start_child(turn, "Second researcher")
    assert first != second
    # Both children can share the same coordinator call and even reuse a tool call ID.
    event = ToolStarted(
        ToolCall("same-id", "search_web", {"query": "private query"}),
        parent_call_id="shared-parent",
    )
    runtime.inspector.observe_child(turn, first, event)
    runtime.inspector.finish_task(turn, first, "completed")
    runtime.inspector.observe_child(
        turn,
        second,
        ModelCalled(
            ModelRequest([UserMessage("private child prompt")], []), parent_call_id="shared-parent"
        ),
    )
    tasks = {
        task["id"]: task for task in runtime.inspector.snapshot("alice", session["id"])["tasks"]
    }
    assert tasks[first]["status"] == "completed"
    assert tasks[second]["status"] == "running"
    assert tasks[second]["phase"] == "Generating"
    assert tasks[first]["parent_id"] == tasks[second]["parent_id"] == turn.inspector_id
    assert "private" not in json.dumps(tasks)
    assert runtime.inspector.snapshot("alice", session["id"])["context"] is None


def test_restart_preserves_snapshot_and_marks_running_tasks_interrupted(runtime):
    session, turn = turn_for(runtime)
    runtime.inspector.capture(turn, ModelRequest([UserMessage("private request")], []))
    child = runtime.inspector.start_child(turn, "Research")
    waiting_session, waiting_turn = turn_for(runtime)
    runtime.inspector.finish_task(waiting_turn, waiting_turn.inspector_id, "waiting_for_approval")
    restarted = Inspector(runtime)
    snapshot = restarted.snapshot("alice", session["id"])
    relevant = {task["id"]: task for task in snapshot["tasks"]}
    assert relevant[turn.inspector_id]["status"] == relevant[child]["status"] == "interrupted"
    assert relevant[child]["finished_at"] is not None
    assert relevant[waiting_turn.inspector_id]["status"] == "waiting_for_approval"
    assert snapshot["context"]["input_tokens"] > 0
    assert restarted.snapshot("alice", waiting_session["id"])["active"] is False


def test_activity_is_owner_wide_and_storage_is_bounded_per_session(runtime):
    session, turn = turn_for(runtime)
    telegram, telegram_turn = turn_for(runtime, channel="telegram-private", scheduled=True)
    _, bob = turn_for(runtime, owner="bob")
    for index in range(MAX_TASKS * 2):
        child = runtime.inspector.start_child(turn, f"Task {index}")
        runtime.inspector.finish_task(turn, child, "completed")
    stored = runtime.db.record("alice", TASK_KIND, session["id"])
    assert len(stored["tasks"]) == MAX_TASKS
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    assert telegram_turn.inspector_id in {task["id"] for task in snapshot["tasks"]}
    assert bob.inspector_id not in {task["id"] for task in snapshot["tasks"]}
    assert (
        next(task for task in snapshot["tasks"] if task["id"] == telegram_turn.inspector_id)["kind"]
        == "scheduled"
    )
    assert telegram["id"] != session["id"]


async def test_api_checks_owner_and_excludes_private_payloads(runtime):
    session, turn = turn_for(runtime)
    foreign, _ = turn_for(runtime, owner="bob")
    runtime.inspector.capture(turn, ModelRequest([UserMessage("private prompt")], []))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="http://test",
    ) as client:
        path = f"/api/sessions/{session['id']}/inspector"
        assert (await client.get(path)).status_code == 401
        response = await client.get(path, headers={"Authorization": "Bearer " + "a" * 32})
        assert response.status_code == 200
        assert "private prompt" not in response.text
        assert (
            await client.get(
                f"/api/sessions/{foreign['id']}/inspector",
                headers={"Authorization": "Bearer " + "a" * 32},
            )
        ).status_code == 404


async def test_real_turn_and_reset_keep_inspector_in_sync(runtime, scripted_models):
    session = runtime.db.create_session("alice", runtime.settings.model, "default")
    file = runtime.files.save("alice", "note.txt", "text/plain", b"private note")
    scripted_models.responses.append([AssistantMessage("Done", usage={"input_tokens": 123})])
    turn = runtime.start("alice", session["id"], "Hello", [file["id"]])
    await collect(turn)
    await turn.task
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    assert snapshot["active"] is False
    assert snapshot["context"]["input_tokens"] == 123
    assert snapshot["context"]["count_method"] == "reported"
    assert snapshot["tasks"][0]["status"] == "completed"
    assert snapshot["files"][0]["representation"] == "reference"
    await runtime.reset("alice", session["id"])
    reset = runtime.inspector.snapshot("alice", session["id"])
    assert reset["context"] is None
    assert reset["files"] == []
    assert reset["tasks"] == []


def test_snapshot_rejects_cross_owner_without_transport(runtime):
    session, _ = turn_for(runtime, owner="bob")
    with pytest.raises(LookupError):
        runtime.inspector.snapshot("alice", session["id"])


async def test_compaction_projects_the_fitted_request_and_not_removed_history(runtime):
    session, _ = turn_for(runtime)
    runtime.settings.compaction_model = "summary-model"
    runtime.settings.compaction_trigger_ratio = 0.01
    runtime.settings.context_tokens = 16000
    runtime.settings.max_output_tokens = 512
    old = "Old private detail. " * 1500
    runtime.db.save_history(
        "alice", session["id"], [UserMessage("Old question"), AssistantMessage(old)]
    )
    main = FakeModel([AssistantMessage("Current answer")])
    summary = FakeModel([AssistantMessage("Old facts summarized")])

    @asynccontextmanager
    async def models(_settings, model_id, _reasoning):
        yield summary if model_id == "summary-model" else main

    runtime.models = models
    turn = runtime.start("alice", session["id"], "New question")
    await collect(turn)
    await turn.task
    assert len(summary.requests) >= 1
    context = runtime.inspector.snapshot("alice", session["id"])["context"]
    assert context["input_tokens"] == request_size(main.requests[-1])
    assert any(
        source["representation"] == "summary"
        for category in context["categories"]
        for source in category["sources"]
    )
    assert old in runtime.db.load_history("alice", session["id"])[1].text
    assert "Old private detail" not in json.dumps(context)


async def test_named_delegate_lifecycles_are_captured_through_real_runtime(
    runtime, scripted_models
):
    session, _ = turn_for(runtime)
    scripted_models.responses.extend(
        [
            [
                AssistantMessage(
                    tool_calls=[
                        ToolCall(
                            "group",
                            "delegate_tasks",
                            {
                                "tasks": [
                                    {"name": "Sources", "task": "Find sources"},
                                    {"name": "Dates", "task": "Find dates"},
                                ]
                            },
                        )
                    ]
                ),
                AssistantMessage("Combined answer", usage={"input_tokens": 321}),
            ],
            [AssistantMessage("Sources found", usage={"input_tokens": 111})],
            [AssistantMessage("Dates found", usage={"input_tokens": 222})],
        ]
    )
    turn = runtime.start("alice", session["id"], "Research the sources and dates")
    await collect(turn)
    await turn.task
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    children = [task for task in snapshot["tasks"] if task["kind"] == "delegate"]
    assert {task["name"] for task in children} == {"Sources", "Dates"}
    assert len({task["id"] for task in children}) == 2
    assert all(task["status"] == "completed" and task["finished_at"] for task in children)
    assert snapshot["context"]["input_tokens"] == 321
    assert (
        snapshot["context"]["input_tokens"]
        != runtime.db.one("SELECT SUM(input_tokens) n FROM usage")["n"]
    )


async def test_recovery_response_updates_the_context_snapshot(runtime):
    from .test_recovery import install_read, read_call, use_models

    session, _ = turn_for(runtime)
    runtime.enforce_budgets = True
    runtime.settings.max_model_calls = 3
    runtime.settings.max_compaction_calls = 0
    await install_read(runtime)
    main = FakeModel([read_call("one"), read_call("two")])
    final = FakeModel([AssistantMessage("The park opens at 7 AM", usage={"input_tokens": 654})])
    use_models(runtime, main, final)
    turn = runtime.start("alice", session["id"], "Plan a morning walk")
    await collect(turn)
    await turn.task
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    assert final.requests
    assert snapshot["context"]["input_tokens"] == 654
    assert snapshot["context"]["count_method"] == "reported"
    assert (
        next(
            category for category in snapshot["context"]["categories"] if category["id"] == "tools"
        )["tokens"]
        == 0
    )


def test_images_are_included_only_while_present_in_the_fitted_request(runtime):
    session, turn = turn_for(runtime)
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "green").save(buffer, format="PNG")
    file = runtime.files.save("alice", "image.png", "image/png", buffer.getvalue())
    message = runtime.input_message("alice", "Look", [file["id"]])
    runtime.db.save_history("alice", session["id"], [message])
    runtime.inspector.capture(turn, ModelRequest([message], []))
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    assert snapshot["files"][0]["representation"] == "image"
    assert snapshot["files"][0]["tokens"] is None
    images = next(row for row in snapshot["context"]["categories"] if row["id"] == "files")
    assert images["tokens"] == 4096
    assert images["method"] == "estimated"
    reference = update_display_metadata(
        UserMessage("Same attachment reference"), {"attachment_files": [file["id"]]}
    )
    runtime.inspector.capture(turn, ModelRequest([message, reference], []))
    assert (
        runtime.inspector.snapshot("alice", session["id"])["files"][0]["representation"] == "image"
    )
    runtime.inspector.capture(turn, ModelRequest([UserMessage("Compacted")], []))
    assert (
        runtime.inspector.snapshot("alice", session["id"])["files"][0]["representation"]
        == "available"
    )


def test_legacy_attachment_index_scans_history_once_and_polls_without_history_reads(
    runtime, monkeypatch
):
    session = runtime.db.create_session("alice", runtime.settings.model, "default")
    file = runtime.files.save("alice", "legacy.txt", "text/plain", b"old attachment")
    message = update_display_metadata(
        UserMessage("Old reference"), {"workspace_files": [file["id"]]}
    )
    runtime.db.save_history("alice", session["id"], [message])
    queries = []
    execute = runtime.db.execute

    def track(sql, parameters=()):
        queries.append(sql)
        return execute(sql, parameters)

    monkeypatch.setattr(runtime.db, "execute", track)
    assert runtime.inspector.snapshot("alice", session["id"])["files"][0]["id"] == file["id"]
    assert sum("SELECT history FROM sessions" in query for query in queries) == 1
    queries.clear()
    assert runtime.inspector.snapshot("alice", session["id"])["files"][0]["id"] == file["id"]
    assert not any("history" in query or "SELECT * FROM sessions" in query for query in queries)


def approval_row(runtime, session_id, call_id, *, expires, status="pending"):
    runtime.db.execute(
        "INSERT INTO approvals(id,session,call_id,tool,arguments,preview,status,created,expires) "
        "VALUES (?,?,?,'gmail_send_draft','{}','{}',?,?,?)",
        (call_id, session_id, call_id, status, time.time(), expires),
    )


@pytest.mark.parametrize("saved_status", ["pending", "expired"])
def test_approval_expiry_retires_waiting_task_without_exposing_saved_review(runtime, saved_status):
    session, turn = turn_for(runtime)
    runtime.inspector.observe(
        turn,
        ToolFinished(
            PendingApproval(
                ToolCall("private-call", "gmail_send_draft", {}), None, "private review"
            )
        ),
    )
    runtime.inspector.finish_task(turn, turn.inspector_id, "waiting_for_approval")
    runtime.db.save_history("alice", session["id"], [], status="waiting_for_approval")
    approval_row(
        runtime, session["id"], "private-call", expires=time.time() - 10, status=saved_status
    )
    snapshot = runtime.inspector.snapshot("alice", session["id"])
    root = snapshot["tasks"][0]
    assert root["status"] == "expired"
    assert root["phase"] == "Approval expired"
    assert root["finished_at"] is not None
    assert "private-call" not in json.dumps(snapshot)
    assert "private review" not in json.dumps(snapshot)
    # Display reconciliation must not change an approval decision or session behavior.
    assert (
        runtime.db.one("SELECT status FROM approvals WHERE id='private-call'")["status"]
        == saved_status
    )
    assert runtime.db.session("alice", session["id"])["status"] == "waiting_for_approval"
    assert Inspector(runtime).snapshot("alice", session["id"])["tasks"][0]["status"] == "expired"


def test_future_pending_batch_member_keeps_waiting_task_through_restart(runtime):
    session, turn = turn_for(runtime)
    runtime.inspector.finish_task(turn, turn.inspector_id, "waiting_for_approval")
    runtime.db.save_history("alice", session["id"], [], status="waiting_for_approval")
    approval_row(
        runtime, session["id"], "expired-member", expires=time.time() - 1, status="expired"
    )
    approval_row(runtime, session["id"], "future-member", expires=time.time() + 600)
    root = Inspector(runtime).snapshot("alice", session["id"])["tasks"][0]
    assert root["status"] == "waiting_for_approval"
    assert root["finished_at"] is None


def test_resolved_current_approval_ignores_older_expired_calls(runtime):
    session, turn = turn_for(runtime)
    runtime.inspector.observe(
        turn,
        ToolFinished(
            PendingApproval(ToolCall("current-call", "gmail_send_draft", {}), None, "review")
        ),
    )
    runtime.db.save_history("alice", session["id"], [], status="waiting_for_approval")
    approval_row(runtime, session["id"], "old-call", expires=time.time() - 1, status="expired")
    approval_row(
        runtime, session["id"], "current-call", expires=time.time() + 600, status="approved"
    )
    root = runtime.inspector.snapshot("alice", session["id"])["tasks"][0]
    assert root["status"] == "interrupted"
    assert root["phase"] == "Approval resolved; resume conversation"


def test_live_children_across_long_running_sessions_precede_completed_history(runtime):
    sessions, active_ids = [], set()
    for index in range(4):
        session, turn = turn_for(runtime)
        runtime.active[session["id"]] = turn
        sessions.append(session)
        active_ids.add(turn.inspector_id)
        for ordinal in range(MAX_TASKS - 2):
            child = runtime.inspector.start_child(turn, f"Finished {index}-{ordinal}")
            runtime.inspector.finish_task(turn, child, "completed")
        active_ids.add(runtime.inspector.start_child(turn, f"Still running {index}"))
    snapshot = runtime.inspector.snapshot("alice", sessions[-1]["id"])
    assert len(snapshot["tasks"]) == 100
    assert active_ids <= {task["id"] for task in snapshot["tasks"]}
    assert all(task["status"] in {"queued", "running"} for task in snapshot["tasks"][:8])
    assert snapshot["tasks"][0]["session_id"] == sessions[-1]["id"]
