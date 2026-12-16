"""Exercise real runtime limits, bounded recovery, and preservation of completed work."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from harness import AssistantMessage, ToolCall, ToolResultMessage, tool
from harness.testing import FakeModel
from theos.runtime import checkpoints, hooks, tools
from theos.runtime.context import ResearchStopped

from .conftest import collect


def session(runtime):
    return runtime.db.create_session("alice", "test-model", "default")


def use_models(runtime, *models):
    remaining = iter(models)

    @asynccontextmanager
    async def factory(*args):
        yield next(remaining)

    runtime.models = factory


async def install_read(runtime, content="Verified finding: the park opens at 7 AM."):
    count = []

    @tool
    async def read_source():
        """Read the test source."""
        count.append(1)
        return content

    async def registry(current):
        return [runtime.journal_tool(read_source, current)]

    runtime.tools = registry
    return count


def read_call(identifier):
    return AssistantMessage(tool_calls=[ToolCall(identifier, "read_source", {})])


async def test_provider_failure_without_findings_returns_clear_failure(runtime):
    count = await install_read(runtime)
    research = FakeModel([RuntimeError("private provider credential")])
    use_models(runtime, research)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Create a reminder."))
    assert events[-1]["type"] == "done" and events[-1]["status"] == "failed"
    assert runtime.session("alice", row["id"])["status"] == "failed"
    answer = runtime.db.load_history("alice", row["id"])[-1].text
    assert "test model failed while generating" in answer
    assert not any(e["type"] == "text" for e in events)
    assert "Partial answer" not in answer
    assert "private provider credential" not in answer
    assert count == []
    assert len(research.requests) == 1


async def test_failed_recovery_without_findings_does_not_claim_partial_answer(runtime):
    runtime.settings.turn_timeout = 0.9
    count = await install_read(runtime)
    final = FakeModel([RuntimeError("unavailable")])
    use_models(runtime, WaitingModel([]), final)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Read the source."))
    assert events[-1]["status"] == "failed"
    assert runtime.db.load_history("alice", row["id"])[-1].text.startswith("I could not finish")
    assert count == []
    assert len(final.requests) == 1


def assert_partial(runtime, row, events, finding="7 AM"):
    assert events[-1]["type"] == "done" and events[-1]["status"] == "partial"
    assert not any(e["type"] == "error" for e in events)
    history = runtime.db.load_history("alice", row["id"])
    assert "Partial answer:" not in history[-1].text
    assert finding in history[-1].text
    assert runtime.session("alice", row["id"])["status"] == "partial"
    return history


async def test_budget_reserves_one_tool_free_answer_with_unchanged_instructions(runtime):
    runtime.settings.max_model_calls = 3
    runtime.settings.max_compaction_calls = 0
    count = await install_read(runtime)
    research = FakeModel([read_call("one"), read_call("two")])
    final = FakeModel([AssistantMessage("The park opens at 7 AM.", usage={"output_tokens": 9})])
    use_models(runtime, research, final)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Plan a morning walk."))
    assert_partial(runtime, row, events)
    assert count == [1, 1]
    assert len(research.requests) + len(final.requests) == 3
    request = final.requests[0]
    assert not request.tools
    assert request.messages[0].content.startswith(research.requests[0].messages[0].content)
    assert "Research has stopped" in request.messages[0].content
    assert any(isinstance(m, ToolResultMessage) and "7 AM" in m.content for m in request.messages)
    assert runtime.db.one("SELECT SUM(output_tokens) n FROM usage")["n"] == 9
    # A later user turn must work without replaying either completed tool call.
    use_models(runtime, FakeModel([AssistantMessage("You can walk there tomorrow.")]))
    assert (await collect(runtime.start("alice", row["id"], "What about tomorrow?")))[-1][
        "status"
    ] == "completed"
    assert count == [1, 1]


async def test_single_call_budget_reserves_the_response_without_starting_research(runtime):
    runtime.settings.max_model_calls = 1
    count = await install_read(runtime)
    research = FakeModel([])
    final = FakeModel([AssistantMessage("The opening time at 7 AM remains unverified.")])
    use_models(runtime, research, final)
    row = session(runtime)
    assert_partial(
        runtime, row, await collect(runtime.start("alice", row["id"], "Read the source."))
    )
    assert count == []
    assert len(research.requests) == 0
    assert len(final.requests) == 1
    assert not final.requests[0].tools


class WaitingModel(FakeModel):
    async def stream(self, request):
        if len(self.requests) >= len(self.script):
            self.requests.append(request)
            await asyncio.sleep(0.05)
            raise ResearchStopped("The research reached its time limit.")
        async for event in super().stream(request):
            yield event


async def test_turn_timeout_preserves_results_and_finishes_inside_deadline(runtime):
    # Allow the CI worker enough time to enter recovery after the real timeout.
    runtime.settings.turn_timeout = 0.9
    await install_read(runtime)
    research = WaitingModel([read_call("one")])
    final = FakeModel([AssistantMessage("The park opens at 7 AM.")])
    use_models(runtime, research, final)
    row = session(runtime)
    started = time.monotonic()
    events = await collect(runtime.start("alice", row["id"], "Read the opening time."))
    assert_partial(runtime, row, events)
    assert time.monotonic() - started < 1.5
    assert "time limit" in runtime.db.load_history("alice", row["id"])[-1].text
    assert len(final.requests) == 1
    assert not final.requests[0].tools


async def test_provider_stall_during_recovery_returns_failure_without_retry(runtime):
    runtime.settings.max_model_calls = 2
    count = await install_read(runtime)
    research, final = FakeModel([read_call("one")]), FakeModel([TimeoutError("connection stalled")])
    use_models(runtime, research, final)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Read the source."))
    assert events[-1]["status"] == "failed"
    answer = runtime.db.load_history("alice", row["id"])[-1].text
    assert "connection timed out" in answer
    assert "7 AM" not in answer
    assert len(final.requests) == 1
    assert count == [1]


@pytest.mark.parametrize("recovery_fits", [True, False])
async def test_context_limit_recovers_from_provider_rejection(runtime, recovery_fits):
    runtime.enforce_budgets = True
    runtime.settings.context_tokens = 20000
    runtime.settings.max_compaction_calls = 5
    content = "Verified opening time: 7 AM. " + "source text " * 1000
    count = await install_read(runtime, content)
    replies = [RuntimeError("maximum context length is 10000 tokens; input too long")]
    replies += (
        [
            AssistantMessage("The saved source is available in history."),
            AssistantMessage("The park opens at 7 AM."),
        ]
        if recovery_fits
        else [
            AssistantMessage("The saved source is available in history."),
            RuntimeError("maximum context length is 10000 tokens; input too long"),
        ]
    )
    research = FakeModel([read_call("one"), *replies])
    use_models(runtime, research)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Read the source."))
    history = runtime.db.load_history("alice", row["id"])
    assert events[-1]["status"] == ("completed" if recovery_fits else "failed")
    if recovery_fits:
        assert "7 AM" in history[-1].text
    assert next(m for m in history if isinstance(m, ToolResultMessage)).content == content
    assert count == [1]


async def test_large_results_are_preserved_for_model_and_storage(runtime):
    runtime.settings.context_tokens = 200000
    content = "Park opening time: 7 AM. " + "source material " * 5000
    await install_read(runtime, content)
    research = FakeModel([read_call("one"), AssistantMessage("It opens at 7 AM.")])
    use_models(runtime, research)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Read the source."))
    assert events[-1]["status"] == "completed"
    sent = next(m for m in research.requests[-1].messages if isinstance(m, ToolResultMessage))
    assert sent.content == content  # A small pending tool round remains intact.
    saved = next(
        m for m in runtime.db.load_history("alice", row["id"]) if isinstance(m, ToolResultMessage)
    )
    assert saved.content == content


async def test_final_model_failure_and_tool_request_do_not_expose_saved_findings(runtime):
    runtime.settings.max_model_calls = 2
    for response in (RuntimeError("private credential"), read_call("must-not-run")):
        count = await install_read(runtime)
        use_models(runtime, FakeModel([read_call("one")]), FakeModel([response]))
        row = session(runtime)
        events = await collect(runtime.start("alice", row["id"], "Read the source."))
        assert events[-1]["status"] == "failed"
        assert "7 AM" not in runtime.db.load_history("alice", row["id"])[-1].text
        assert "private credential" not in json.dumps(events)
        assert count == [1]


async def test_explicit_cancellation_does_not_start_recovery(runtime):
    research = WaitingModel([])
    use_models(runtime, research)
    row = session(runtime)
    turn = runtime.start("alice", row["id"], "Wait.")
    while not research.requests:
        await asyncio.sleep(0)
    turn.task.cancel()
    events = await collect(turn)
    assert events[-1]["status"] == "interrupted"
    assert len(research.requests) == 1
    assert not any(e["type"] == "text" for e in events)


def delegate_call():
    return AssistantMessage(
        tool_calls=[
            ToolCall(
                "delegates",
                "delegate_tasks",
                {
                    "tasks": [
                        {"name": "Park hours", "task": "Check park opening hours."},
                        {"name": "Museum hours", "task": "Check museum opening hours."},
                    ]
                },
            )
        ]
    )


async def test_one_delegate_timeout_preserves_sibling_answer(runtime, monkeypatch):
    # WaitingModel supplies the timeout; CI setup must not expire its healthy sibling.
    monkeypatch.setattr(tools, "time", SimpleNamespace(monotonic=lambda: 0.0))
    monkeypatch.setattr(tools, "DELEGATE_SECONDS", 0.2)
    parent = FakeModel(
        [
            delegate_call(),
            AssistantMessage("The park opens at 7 AM; museum hours remain unverified."),
        ]
    )
    fast, slow = FakeModel([AssistantMessage("Park opens at 7 AM.")]), WaitingModel([])
    use_models(runtime, parent, fast, slow)
    row = session(runtime)
    history = assert_partial(
        runtime, row, await collect(runtime.start("alice", row["id"], "Compare the opening times."))
    )
    result = next(
        m for m in history if isinstance(m, ToolResultMessage) and m.name == "delegate_tasks"
    )
    delegates = json.loads(result.content)
    assert delegates[0]["status"] == "completed"
    assert delegates[0]["answer"] == "Park opens at 7 AM."
    assert delegates[1]["status"] == "partial"
    assert delegates[1]["reason"] == "timeout"
    assert len(parent.requests) == 2


async def test_turn_timeout_during_delegation_preserves_completed_sibling(runtime, monkeypatch):
    # Advance only runtime deadline clocks after the sibling has returned its answer.
    # Keep the event loop's real clock intact and allow CI setup to take any duration.
    clock = [time.monotonic()]
    finished = asyncio.Event()
    monkeypatch.setattr(hooks, "monotonic", lambda: clock[0])
    monkeypatch.setattr(tools, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    class CompletedModel(FakeModel):
        async def stream(self, request):
            try:
                async for event in super().stream(request):
                    yield event
            finally:
                finished.set()

    class SlowWaitingModel(WaitingModel):
        async def stream(self, request):
            await asyncio.wait_for(finished.wait(), timeout=5)
            clock[0] = runtime.active[row["id"]].research_deadline + 1
            async for event in super().stream(request):
                yield event

    parent = FakeModel([delegate_call()])
    fast, slow = CompletedModel([AssistantMessage("Park opens at 7 AM.")]), SlowWaitingModel([])
    final = FakeModel([AssistantMessage("The park opens at 7 AM. Museum hours remain unverified.")])
    use_models(runtime, parent, fast, slow, final)
    row = session(runtime)
    history = assert_partial(
        runtime, row, await collect(runtime.start("alice", row["id"], "Compare the opening times."))
    )
    result = next(
        m for m in history if isinstance(m, ToolResultMessage) and m.name == "delegate_tasks"
    )
    assert result.status == "completed"
    by_name = {d["name"]: d for d in json.loads(result.content)}
    assert by_name["Park hours"]["answer"] == "Park opens at 7 AM."
    assert by_name["Museum hours"]["status"] == "partial"
    assert by_name["Museum hours"]["reason"] == "timeout"
    assert len(parent.requests) == len(final.requests) == 1
    assert (
        runtime.db.one("SELECT status FROM tool_runs WHERE call_id='delegates'")["status"]
        == "completed"
    )
    assert not final.requests[0].tools


async def test_timed_out_write_is_unknown_and_never_repeated(runtime, monkeypatch):
    runtime.settings.turn_timeout = 0.15
    attempts = []
    clock = [time.monotonic()]
    # Let the write start regardless of setup speed. Expire research only after it starts.
    monkeypatch.setattr(hooks, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        checkpoints,
        "time",
        SimpleNamespace(monotonic=lambda: runtime.active[row["id"]].research_deadline - 0.05),
    )

    @tool
    async def write_action():
        """Attempt a write."""
        attempts.append(1)
        clock[0] = runtime.active[row["id"]].research_deadline + 1
        await asyncio.Event().wait()

    async def registry(current):
        # Reproduce CI setup that outlasts the nominal research deadline.
        await asyncio.sleep(0.2)
        return [runtime.journal_tool(write_action, current)]

    runtime.tools = registry
    # Use an unprotected test name to exercise checkpoint uncertainty directly.
    parent = FakeModel([AssistantMessage(tool_calls=[ToolCall("write", "write_action", {})])])
    final = FakeModel(
        [AssistantMessage("The action outcome is unknown. Check the external service.")]
    )
    use_models(runtime, parent, final)
    row = session(runtime)
    history = assert_partial(
        runtime,
        row,
        await collect(runtime.start("alice", row["id"], "Attempt the action.")),
        "unknown",
    )
    assert next(m for m in history if isinstance(m, ToolResultMessage)).status == "unknown"
    assert attempts == [1]
    clock[0] = time.monotonic()
    use_models(runtime, FakeModel([AssistantMessage("Please check the service first.")]))
    await collect(runtime.start("alice", row["id"], "What happened?"))
    assert attempts == [1]


async def test_output_limit_returns_explicit_partial_answer(runtime):
    parent = FakeModel([AssistantMessage("Park opens at 7 AM. More details", stop_reason="length")])
    final = FakeModel([AssistantMessage("Park opens at 7 AM; other details remain unverified.")])
    use_models(runtime, parent, final)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Plan a walk."))
    history = assert_partial(runtime, row, events)
    assert "Park opens at 7 AM. More details" in history[-1].text
    assert "provider stopped generation" in history[-1].text
    assert not final.requests
    assert history[-2]._theos_display["superseded"]
    replacement = next(e for e in events if e["type"] == "answer_replace")
    assert replacement["text"] == history[-1].text


@pytest.mark.parametrize("max_calls", [6, 12])
@pytest.mark.parametrize("delegate_calls", [2, 4, 6])
async def test_delegate_iterations_are_enforced_and_parent_can_answer(
    runtime, monkeypatch, max_calls, delegate_calls
):
    runtime.settings.max_model_calls = max_calls
    runtime.settings.max_compaction_calls = 0
    runtime.settings.delegate_max_model_calls = delegate_calls

    @tool
    async def read_reference():
        """Read a reference."""
        return "Park opens at 7 AM."

    monkeypatch.setattr(tools, "information_tools", lambda *args: [read_reference])
    parent = FakeModel(
        [delegate_call(), AssistantMessage("Park opens at 7 AM; research is incomplete.")]
    )
    children = [
        FakeModel(
            [
                AssistantMessage(tool_calls=[ToolCall(f"child-{i}-{j}", "read_reference", {})])
                for j in range(10)
            ]
        )
        for i in range(2)
    ]
    final = FakeModel([AssistantMessage("Park opens at 7 AM; more research is needed.")])
    use_models(runtime, parent, *children, final)
    row = session(runtime)
    assert_partial(
        runtime, row, await collect(runtime.start("alice", row["id"], "Compare the opening times."))
    )
    assert len(parent.requests) in {1, 2}
    assert all(len(child.requests) <= delegate_calls for child in children)
    assert sum(len(m.requests) for m in [parent, *children, final]) <= max_calls
    if max_calls >= 2 * delegate_calls + 3:
        assert all(len(child.requests) == delegate_calls for child in children)


@pytest.fixture(autouse=True)
def use_bounded_harness_for_limit_contracts(runtime):
    """Retain checks for the optional bounded harness, not Theos defaults."""
    runtime.enforce_budgets = True
