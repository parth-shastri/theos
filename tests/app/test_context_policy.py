"""Verify provider limits, complete context, reserved handoffs, and active answers."""

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from harness import (
    AssistantMessage,
    Budget,
    CompactionConfig,
    ContextMemory,
    ToolCall,
    ToolResultMessage,
    UserMessage,
    tool,
)
from harness.compaction import DEFAULT_SUMMARY_PROMPT
from harness.testing import FakeModel
from tests.context_fixtures import long_history
from theos.runtime import context, engine, hooks, recovery, tools
from theos.runtime import models as runtime_models
from theos.runtime.budgets import TurnBudget
from theos.settings import Settings

from .conftest import collect
from .test_recovery import delegate_call, install_read, read_call, session, use_models


@pytest.mark.parametrize(
    "provider,parameter,context_limit,output_limit",
    [
        ("openai", "max_output_tokens", 272_000, 128_000),
        ("gemini", "max_output_tokens", 1_048_576, 65_536),
        ("openrouter", "max_tokens", 1_050_000, 128_000),
        ("anthropic", "max_tokens", 1_000_000, 128_000),
    ],
)
async def test_known_capacity_sets_only_the_provider_output_parameter(
    runtime, provider, parameter, context_limit, output_limit
):
    runtime.settings.provider = provider
    runtime.settings.context_tokens = None
    model = (
        "gemini-3.8-flash"
        if provider == "gemini"
        else "claude-sonnet-5.5"
        if provider == "anthropic"
        else "gpt-6-luna"
    )
    calls = []

    def metadata(request):
        calls.append(request)
        if provider == "openrouter":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "openai/gpt-6-luna",
                            "context_length": context_limit + 50_000,
                            "top_provider": {
                                "context_length": context_limit,
                                "max_completion_tokens": output_limit,
                            },
                        }
                    ]
                },
            )
        if provider == "gemini":
            return httpx.Response(
                200,
                json={"inputTokenLimit": context_limit, "outputTokenLimit": output_limit},
            )
        if provider == "anthropic":
            return httpx.Response(
                200,
                json={"max_input_tokens": context_limit, "max_tokens": output_limit},
            )
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(metadata)) as client:
        runtime.http = client
        if provider in {"gemini", "anthropic"}:
            runtime.settings.api_key = SecretStr("test-key")
        if provider == "openai":
            # OpenAI model metadata does not report context limits. Use the
            # conservative cap without a network probe, even when no cap is set.
            runtime.settings.model_base_url = "https://openai-compatible.example/v1"
        row = runtime.db.create_session("alice", model, "default")
        limits = await context.capacity(runtime, row)
        assert limits.context == context_limit
        assert limits.output == output_limit
        if provider == "openai":
            assert limits.source == "openai_conservative"
            assert not calls
            runtime.settings.context_tokens = context_limit + 50_000
            capped = await context.capacity(runtime, row)
            assert capped.context == context_limit
            assert capped.source == "operator"
        else:
            assert limits.source == "provider"
            assert len(calls) == 1
            if provider == "gemini":
                assert calls[0].headers["x-goog-api-key"] == "test-key"
            if provider == "anthropic":
                assert calls[0].headers["x-api-key"] == "test-key"

        policy = context.compaction(runtime, row, limits)
        values = context.options(runtime, row, limits)
        assert values[parameter] == 8192
        assert policy.options[parameter] == values[parameter]
        assert policy.prompt == DEFAULT_SUMMARY_PROMPT == CompactionConfig().prompt
        assert policy.on_commit
        row["generation"] = json.dumps({"max_output_tokens": 5000})
        assert context.options(runtime, row, limits)[parameter] == 5000


async def test_missing_provider_metadata_uses_small_fallback_and_respects_operator_limit(runtime):
    runtime.settings.provider = "gemini"
    runtime.settings.api_key = SecretStr("test-key")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    ) as client:
        runtime.http = client
        row = runtime.db.create_session("alice", "gemini-unknown", "default")
        assert await context.capacity(runtime, row) == context.ModelCapacity(
            24_000, None, "fallback"
        )
        runtime.settings.context_tokens = 100_000
        assert await context.capacity(runtime, row) == context.ModelCapacity(
            100_000, None, "operator"
        )


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-5.6-luna"])
async def test_direct_openai_luna_alias_uses_conservative_window(runtime, model):
    runtime.settings.provider = "openai"
    runtime.settings.context_tokens = None
    row = runtime.db.create_session("alice", model, "default")

    assert await context.capacity(runtime, row) == context.ModelCapacity(
        272_000, 128_000, "openai_conservative"
    )


async def test_provider_metadata_refresh_cache_and_operator_window(runtime):
    runtime.settings.provider = "openrouter"
    calls = []

    def catalog(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "qwen/qwen3.8-27b",
                        "context_length": 1_000_000,
                        "top_provider": {"context_length": 262144, "max_completion_tokens": 235929},
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(catalog)) as client:
        runtime.http = client
        row = runtime.db.create_session("alice", "qwen-3.8-27b", "default")
        limits = await context.capacity(runtime, row)
        assert limits == context.ModelCapacity(262144, 235929, "provider")
        assert await context.capacity(runtime, row) == limits
        assert len(calls) == 1
        runtime.settings.context_tokens = 4096
        assert (await context.capacity(runtime, row)).context == 4096
        runtime.settings.context_tokens = 1_000_000
        assert (await context.capacity(runtime, row)).context == 262144


async def test_parent_response_larger_than_old_byte_limit_is_preserved(runtime):
    text = "Complete finding. " * 70000 + "FINAL SOURCE https://example.org/full"
    parent = FakeModel([AssistantMessage(text)])
    use_models(runtime, parent)
    row = runtime.db.create_session("alice", "gpt-6-luna", "default")
    events = await collect(runtime.start("alice", row["id"], "Give the complete findings."))

    assert events[-1]["status"] == "completed"
    assert runtime.db.load_history("alice", row["id"])[-1].text == text
    assert next(e for e in events if e["type"] == "assistant_complete")["text"] == text
    assert parent.requests[0].options["max_output_tokens"] == 8192


@pytest.mark.parametrize("final_response", [False, True])
async def test_requested_output_is_reserved_before_parent_or_final_generation(
    runtime, final_response
):
    from harness.context_size import request_size

    runtime.settings.context_tokens = 100000

    async def no_tools(current):
        return []

    runtime.tools = no_tools
    row = runtime.db.create_session("alice", "gpt-6-luna", "default")
    runtime.db.execute(
        "UPDATE sessions SET generation=? WHERE id=?",
        (json.dumps({"max_output_tokens": 8000}), row["id"]),
    )
    row = runtime.session("alice", row["id"])
    earlier = long_history()
    original = list(earlier)
    main = FakeModel(
        [
            AssistantMessage("Preserve dates and exact values. Evidence retained."),
            AssistantMessage("Complete answer."),
        ]
    )
    use_models(runtime, main)
    if final_response:
        history = [*earlier, UserMessage("Make the report.")]
        answer = await recovery.response_call(
            runtime,
            row,
            history,
            ContextMemory(),
            Budget(1),
            "Preserve requirements.",
            "budget_limit",
            compact_budget=Budget(5),
        )
        assert answer.text == "Complete answer."
    else:
        runtime.db.save_history("alice", row["id"], earlier)
        events = await collect(runtime.start("alice", row["id"], "Make the report."))
        assert events[-1]["status"] == "completed"
    assert earlier == original and len(main.requests) == 2
    answer_request = main.requests[-1]
    assert answer_request.options["max_output_tokens"] == 8000
    assert request_size(answer_request) + 8000 <= 100000
    assert main.requests[0].options["max_output_tokens"] == int(100000 * 0.025)


async def test_unfit_output_reservation_keeps_evidence_private_without_lowering_limit(runtime):
    runtime.settings.context_tokens = 200000
    runtime.settings.max_compaction_calls = 5
    runtime.settings.max_output_tokens = 128000
    row = runtime.db.create_session("alice", "gpt-6-luna", "default")
    model, final = (
        FakeModel(
            [
                read_call("saved"),
                AssistantMessage("The source contains the complete saved evidence."),
                AssistantMessage("The saved evidence identifies the full source."),
            ]
        ),
        FakeModel([]),
    )
    use_models(runtime, model, final)
    evidence = "Complete saved evidence. " * 15000 + "LAST SOURCE https://example.org/full"
    await install_read(runtime, evidence)
    events = await collect(runtime.start("alice", row["id"], "Give the complete findings."))
    from harness.context_size import request_size

    assert events[-1]["status"] == "completed", (
        events[-1],
        [request_size(request) for request in model.requests],
        [request.messages[0].content[:80] for request in model.requests],
    )
    assert len(model.requests) == 3
    assert model.requests[0].options["max_output_tokens"] == 128000
    assert model.requests[1].options["max_output_tokens"] == int(200000 * 0.025)
    assert model.requests[2].options["max_output_tokens"] == 128000
    assert not final.requests
    history = runtime.db.load_history("alice", row["id"])
    assert evidence not in history[-1].text
    assert any(isinstance(m, ToolResultMessage) and m.content == evidence for m in history)


async def test_researcher_reserves_the_configured_output_before_generation(runtime, monkeypatch):
    from harness import RunContext
    from harness.model import default_estimate_tokens
    from harness.tools import execute_tool

    runtime.settings.context_tokens = 20000
    runtime.settings.max_compaction_calls = 5
    monkeypatch.setattr(tools, "information_tools", lambda *args: [])
    row = runtime.db.create_session("alice", "gpt-6-luna", "default")
    row["generation"] = json.dumps({"max_output_tokens": 8000})
    history = [
        UserMessage("Preserve the source dates."),
        AssistantMessage("x" * 6600),
        UserMessage("Keep the original requirements. " + "q" * 2000),
    ]
    model = FakeModel([AssistantMessage("Complete research.")])
    use_models(runtime, model)
    delegate = next(t for t in await tools.build_tools(runtime, row) if t.name == "delegate_tasks")
    call = ToolCall(
        "research",
        "delegate_tasks",
        {
            "tasks": [
                {
                    "name": "sources",
                    "task": "Compare the sources.",
                    "context": "x" * 6600,
                    "requirements": ["Preserve the source dates."],
                }
            ]
        },
    )
    returned = await execute_tool(
        call,
        [delegate],
        ctx=RunContext(deps=None, history=history, budget=TurnBudget(runtime.settings).research),
    )
    result = json.loads(returned.content)
    assert result[0]["status"] == "completed" and result[0]["answer"] == "Complete research."
    assert len(model.requests) == 1
    for request in model.requests:
        assert request.options["max_output_tokens"] == 8000
        assert default_estimate_tokens(request) + 8000 <= 20000


class SlowModel(FakeModel):
    async def stream(self, request):
        await asyncio.sleep(0.3)
        async for event in super().stream(request):
            yield event


async def test_started_main_answer_can_finish_after_research_deadline(runtime, monkeypatch):
    runtime.settings.turn_timeout = 0.15
    clock = [time.monotonic()]
    monkeypatch.setattr(engine, "time", SimpleNamespace(time=time.time, monotonic=lambda: clock[0]))
    monkeypatch.setattr(hooks, "monotonic", lambda: clock[0])

    class AnswerModel(SlowModel):
        async def stream(self, request):
            deadline = runtime.active[row["id"]].research_deadline
            assert clock[0] < deadline
            # Startup speed must not decide whether this answer started in time.
            # Advance past the deadline only after the provider request begins.
            clock[0] = deadline + 1
            async for event in super().stream(request):
                yield event

    model = AnswerModel([AssistantMessage("The complete answer survives the deadline.")])
    use_models(runtime, model)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Answer the question."))
    assert events[-1]["status"] == "completed"
    assert len(model.requests) == 1
    assert (
        runtime.db.load_history("alice", row["id"])[-1].text
        == "The complete answer survives the deadline."
    )


async def test_reserved_parent_response_can_finish_after_deadline(runtime):
    runtime.settings.max_model_calls = 2
    runtime.settings.turn_timeout = 0.15
    await install_read(runtime)
    research = FakeModel([read_call("source")])
    final = SlowModel([AssistantMessage("Verified opening time: 7 AM.")])
    use_models(runtime, research, final)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Check the opening time."))
    assert events[-1]["status"] == "partial"
    assert len(final.requests) == 1 and not final.requests[0].tools
    assert "7 AM" in runtime.db.load_history("alice", row["id"])[-1].text


async def test_gemini_has_idle_timeouts_without_a_server_generation_deadline(settings, monkeypatch):
    pytest.importorskip("google.genai")
    settings.provider = "gemini"
    settings.api_key = SecretStr("local-test-key")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": "Complete answer"}]},
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        runtime_models.httpx,
        "AsyncClient",
        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(respond)),
    )
    async with runtime_models.model_client(settings, "gemini-3.8-flash", "default") as model:
        result = await model.client.aio.models.generate_content(
            model="gemini-3.8-flash", contents="Hello"
        )
    assert result.text == "Complete answer"
    assert len(requests) == 1
    assert "X-Server-Timeout" not in requests[0].headers
    assert requests[0].extensions["timeout"]["read"] == 60
    assert requests[0].extensions["timeout"]["connect"] == 10


async def test_delegate_deadline_stops_new_tools_but_allows_its_final_response(
    runtime, monkeypatch
):
    monkeypatch.setattr(tools, "DELEGATE_SECONDS", 0.15)
    clock = [0.0]
    monkeypatch.setattr(tools, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    attempts = []

    @tool
    async def read_reference():
        """Read a source."""
        attempts.append(1)
        return "This tool must not start after the deadline."

    monkeypatch.setattr(tools, "information_tools", lambda *args: [read_reference])
    parent = FakeModel([delegate_call(), AssistantMessage("Park time needs verification.")])
    fast = FakeModel([AssistantMessage("Park opens at 7 AM.")])

    class DeadlineModel(FakeModel):
        async def stream(self, request):
            async for event in super().stream(request):
                clock[0] = 1.0
                yield event

    slow = DeadlineModel(
        [
            AssistantMessage(tool_calls=[ToolCall("late", "read_reference", {})]),
            AssistantMessage("Museum hours remain unverified. FULL HANDOFF END"),
        ]
    )
    use_models(runtime, parent, fast, slow)
    row = session(runtime)
    events = await collect(runtime.start("alice", row["id"], "Compare opening times."))
    assert events[-1]["status"] == "partial"
    assert len(slow.requests) == 2 and not slow.requests[1].tools
    assert "time limit" in slow.requests[1].messages[0].content
    assert attempts == []
    result = next(
        m
        for m in parent.requests[1].messages
        if isinstance(m, ToolResultMessage) and m.name == "delegate_tasks"
    )
    assert json.loads(result.content)[1]["answer"].endswith("FULL HANDOFF END")


async def test_each_delegate_reserves_a_full_handoff_and_receives_user_corrections(
    runtime, monkeypatch
):
    runtime.settings.max_model_calls = 7
    runtime.settings.max_compaction_calls = 0
    runtime.settings.delegate_max_model_calls = 2
    runtime.settings.context_tokens = 200000
    evidence = "Exact source evidence " * 2000 + "EVIDENCE END"

    @tool
    async def read_reference():
        """Read source evidence."""
        return evidence

    monkeypatch.setattr(tools, "information_tools", lambda *args: [read_reference])
    assignment = delegate_call()
    for task in assignment.tool_calls[0].arguments["tasks"]:
        task["requirements"] = [
            "Only primary sources published this year.",
            "Correction: include the publication date and opposing views.",
        ]
        task["context"] = "Earlier verified source https://example.org/earlier"
    parent = FakeModel([assignment, AssistantMessage("Comparison from both handoffs.")])
    answers = ["Research details " * 2000 + f"FINAL URL https://example.org/{i}" for i in range(2)]
    children = [
        FakeModel(
            [
                AssistantMessage(tool_calls=[ToolCall(f"source-{i}", "read_reference", {})]),
                AssistantMessage(answers[i]),
            ]
        )
        for i in range(2)
    ]
    use_models(runtime, parent, *children)
    row = session(runtime)
    earlier = [
        UserMessage("Only primary sources published this year."),
        AssistantMessage("Understood."),
        UserMessage("Correction: include the publication date and opposing views."),
        AssistantMessage(tool_calls=[ToolCall("old", "read_reference", {})]),
        ToolResultMessage(
            "old", "read_reference", "Earlier verified source https://example.org/earlier"
        ),
    ]
    runtime.db.save_history("alice", row["id"], earlier)
    events = await collect(runtime.start("alice", row["id"], "Compare the opening times."))
    assert events[-1]["status"] == "partial"
    for child in children:
        assert len(child.requests) == 2
        first, handoff = child.requests
        assert first.tools and not handoff.tools
        assert "model-call limit" in handoff.messages[0].content
        assert any(
            isinstance(m, UserMessage) and "Only primary" in m.content for m in first.messages
        )
        assert any(
            isinstance(m, UserMessage) and "Correction:" in m.content for m in handoff.messages
        )
        assert any(isinstance(m, AssistantMessage) and "/earlier" in m.text for m in first.messages)
        assert (
            "EVIDENCE END"
            in next(m for m in handoff.messages if isinstance(m, ToolResultMessage)).content
        )
    handed = next(
        m
        for m in parent.requests[1].messages
        if isinstance(m, ToolResultMessage) and m.name == "delegate_tasks"
    )
    assert [d["answer"] for d in json.loads(handed.content)] == answers
    saved_handoff = next(
        m
        for m in runtime.db.load_history("alice", row["id"])
        if isinstance(m, ToolResultMessage) and m.name == "delegate_tasks"
    )
    assert [d["answer"] for d in json.loads(saved_handoff.content)] == answers
    assert len(parent.requests) + sum(len(c.requests) for c in children) == 6


def test_held_delegate_calls_survive_shared_research_exhaustion(settings):
    allowance = TurnBudget(settings).research
    reserved = [allowance.reserve(), allowance.reserve()]
    while allowance.spend():
        pass
    assert all(response.spend() for response in reserved)
    assert allowance.used == allowance.max_model_calls
    assert not allowance.spend()
    assert not any(response.spend() for response in reserved)


def test_environment_defaults_and_overrides(monkeypatch):
    monkeypatch.delenv("AGENT_MAX_OUTPUT_TOKENS", raising=False)
    monkeypatch.delenv("AGENT_COMPACTION_MODEL", raising=False)
    monkeypatch.delenv("AGENT_COMPACTION_TRIGGER_RATIO", raising=False)
    monkeypatch.delenv("AGENT_COMPACTION_TAIL_RATIO", raising=False)
    settings = Settings(_env_file=None)
    assert settings.max_output_tokens == 8192
    assert settings.compaction_model is None
    assert settings.compaction_trigger_ratio == 0.5
    assert settings.compaction_tail_ratio == 0.025
    monkeypatch.setenv("AGENT_MAX_OUTPUT_TOKENS", "4096")
    monkeypatch.setenv("AGENT_CONTEXT_TOKENS", "100000")
    monkeypatch.setenv("AGENT_COMPACTION_MODEL", "gpt-6-luna")
    monkeypatch.setenv("AGENT_COMPACTION_TRIGGER_RATIO", "0.65")
    monkeypatch.setenv("AGENT_COMPACTION_TAIL_RATIO", "0.04")
    settings = Settings(_env_file=None)
    assert settings.max_output_tokens == 4096 and settings.context_tokens == 100000
    assert settings.compaction_model == "gpt-6-luna"
    assert settings.compaction_trigger_ratio == 0.65
    assert settings.compaction_tail_ratio == 0.04


@pytest.fixture(autouse=True)
def use_bounded_harness_for_limit_contracts(runtime):
    """Retain checks for the optional bounded harness, not Theos defaults."""
    runtime.enforce_budgets = True
