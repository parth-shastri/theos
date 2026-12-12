"""The rolling summary keeps the working view small and the raw history complete."""

import pytest

from harness import (
    Agent,
    AssistantMessage,
    Budget,
    CompactionConfig,
    ContextMemory,
    ContextOverflowError,
    Hooks,
    ModelRequest,
    RunContext,
    SystemMessage,
    ToolCall,
    ToolResultMessage,
    UserMessage,
    history_tools,
    tool,
)
from harness.compaction import (
    DEFAULT_SUMMARY_PROMPT,
    INITIAL_SUMMARY_PROMPT,
    SUMMARY_LABEL,
    TURN_PREFIX_LABEL,
    TURN_PREFIX_SUMMARY_PROMPT,
    UPDATE_SUMMARY_PROMPT,
    CompactingModel,
)
from harness.testing import FakeModel
from harness.types import ToolSpec, message_to_dict
from tests.context_fixtures import long_history


@pytest.mark.parametrize(
    "mode,kwargs",
    [
        ("Initial override", {"tier": 0}),
        ("Update override", {"tier": 0, "update": True}),
        ("Split override", {"tier": 0, "turn_prefix": True}),
        ("Shorten one", {"tier": 1}),
        ("Shorten two", {"tier": 2}),
        ("Shorten three", {"tier": 3}),
    ],
)
async def test_configured_operation_prompts_reach_the_summary_model(mode, kwargs):
    config = CompactionConfig(
        prompt="Shared override",
        initial_prompt="Initial override",
        update_prompt="Update override",
        turn_prefix_prompt="Split override",
        shortening_prompts=("Shorten one", "Shorten two", "Shorten three"),
        additional_instructions="Keep {{ literal }} evidence.",
    )
    model = FakeModel([AssistantMessage("A valid checkpoint.")])
    compacting = CompactingModel(model, 100_000, config, ContextMemory(), [], Budget(8))
    compacting._request = ModelRequest([SystemMessage("Original system.")])
    source = "Supplied evidence." if kwargs["tier"] else compacting._request
    await compacting._summarize(source, **kwargs)
    request = model.requests[0]
    separator = "\n" if kwargs["tier"] else "\n\n"
    assert request.messages[0].content == "Original system."
    assert request.messages[-1].content.startswith(
        f"Shared override{separator}{mode}\n\n# Additional Focus\n\n"
        "Additional focus: Keep {{ literal }} evidence."
    )
    if kwargs["tier"]:
        assert "Supplied evidence." in request.messages[-1].content
    assert not request.tools


@pytest.mark.parametrize("output_key", ["max_output_tokens", "max_tokens", "max_completion_tokens"])
async def test_truncated_summary_retries_with_a_higher_output_allowance(output_key):
    attempts = []

    async def record(message):
        attempts.append(message.stop_reason)

    model = FakeModel(
        [
            AssistantMessage("Unusable partial summary.", stop_reason="length"),
            AssistantMessage("Complete summary."),
        ]
    )
    config = CompactionConfig(options={output_key: 8192}, on_summary=record)
    compacting = CompactingModel(model, 100_000, config, ContextMemory(), [], Budget(8))

    compacting._request = ModelRequest([UserMessage("Evidence.")])
    assert await compacting._summarize(compacting._request, tier=0) == "Complete summary."
    assert [request.options[output_key] for request in model.requests] == [4096, 8192]
    assert model.requests[0].messages == model.requests[1].messages
    assert len(attempts) == 2 and attempts[0] == "length"


async def test_truncated_summary_does_not_retry_past_summary_call_budget():
    model = FakeModel([AssistantMessage("Partial.", stop_reason="length")])
    config = CompactionConfig(options={"max_output_tokens": 8192})
    compacting = CompactingModel(model, 100_000, config, ContextMemory(), [], Budget(1))

    compacting._request = ModelRequest([UserMessage("Evidence.")])
    assert await compacting._summarize(compacting._request, tier=0) == ""
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    "input_tokens,output_tokens,compacts",
    [(89_999, 1000, False), (90_000, 1000, True), (89_999, 12_288, True)],
)
async def test_default_trigger_is_ninety_percent_with_earlier_output_space_checks(
    input_tokens, output_tokens, compacts
):
    from harness.context_size import request_size

    history = [UserMessage("Original task."), AssistantMessage(""), UserMessage("Continue.")]
    request = ModelRequest(history, options={"max_tokens": output_tokens})
    history[1].text = "x" * (4 * (input_tokens - request_size(request)))
    assert request_size(request) == input_tokens
    model = FakeModel([AssistantMessage("Complete checkpoint.")])
    memory = ContextMemory()
    compacting = CompactingModel(model, 100_000, CompactionConfig(), memory, history, Budget(8))

    async def rebuild(messages):
        return ModelRequest(list(messages), options=request.options)

    prepared = [
        event
        async for event in compacting.prepare(request, rebuild=rebuild)
        if isinstance(event, ModelRequest)
    ]
    assert len(prepared) == 1
    assert bool(model.requests) == compacts
    assert bool(memory.summary) == compacts
    if compacts:
        assert model.requests[0].options["max_tokens"] == 4096
        assert prepared[0].options["max_tokens"] == output_tokens
    else:
        assert prepared[0] is request


@pytest.mark.parametrize(
    "ceiling,expected", [(6000, [4096, 6000]), (2048, [2048]), (50_000, [4096, 8192, 12_288])]
)
async def test_truncated_summary_stops_at_the_provider_output_limit(ceiling, expected):
    model = FakeModel([AssistantMessage("Partial.", stop_reason="max_tokens")] * 3)
    config = CompactionConfig(options={"max_tokens": 8192}, max_output_tokens=ceiling)
    compacting = CompactingModel(model, 100_000, config, ContextMemory(), [], Budget(8))
    compacting._request = ModelRequest([UserMessage("Evidence.")])
    with pytest.raises(ValueError, match="incomplete"):
        await compacting._summarize(compacting._request, tier=0)
    assert [r.options["max_tokens"] for r in model.requests] == expected


async def test_summary_retries_reserve_input_space_before_increasing_output():
    from harness.context_size import request_size

    model = FakeModel(
        [AssistantMessage("Partial.", stop_reason="length"), AssistantMessage("Complete.")]
    )
    config = CompactionConfig(options={"max_tokens": 8192})
    compacting = CompactingModel(model, 20_000, config, ContextMemory(), [], Budget(8))
    compacting._request = ModelRequest([SystemMessage("s" * 56_000), UserMessage("Evidence.")])
    assert await compacting._summarize(compacting._request, tier=0) == "Complete."
    retry = model.requests[-1]
    assert 4096 < retry.options["max_tokens"] < 8192
    assert request_size(retry) + retry.options["max_tokens"] == 20_000


@pytest.mark.parametrize("failure", ["truncated", "refusal", "tool_call"])
async def test_unusable_summary_never_replaces_memory_or_executes_tools(failure):
    executions = 0

    @tool
    async def touch():
        """A side effect that summary calls must never execute."""
        nonlocal executions
        executions += 1

    if failure == "truncated":
        script = [AssistantMessage("Partial.", stop_reason="length")] * 3
    elif failure == "refusal":
        script = [AssistantMessage("I cannot summarize this.", stop_reason="refusal")]
    else:
        script = [AssistantMessage(tool_calls=[ToolCall("unsafe", "touch", {})])]
    model = FakeModel([*script, AssistantMessage("Continue using the existing context.")])
    history = [*long_history(), UserMessage("Continue.")]
    original = list(history)
    memory = ContextMemory("Earlier checkpoint.", 2)
    saved = memory.to_dict()
    commits = []

    async def commit(*args):
        commits.append(args)

    await Agent(
        model,
        [touch],
        context_window=100_000,
        compaction=CompactionConfig(
            trigger_ratio=0.5, options={"max_tokens": 8192}, on_commit=commit
        ),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))
    assert memory.to_dict() == saved and not commits and executions == 0
    assert history[:-1] == original
    if failure == "truncated":
        limits = [r.options["max_tokens"] for r in model.requests[:-1]]
        assert limits == [4096, 8192, 12_288]


async def test_summary_prefix_preserves_images_tools_signed_state_and_hook_options():
    from harness.types import ImageInput, ToolSpec

    messages = [
        SystemMessage("Stable rules."),
        UserMessage("Inspect this image.", [ImageInput("https://example.org/image.png")]),
        AssistantMessage(
            "Confirmed progress.",
            reasoning="Saved reasoning.",
            provider_data={"provider": {"signature": "signed-state"}},
        ),
        UserMessage("Unanswered request stays raw."),
    ]
    tools = [ToolSpec("read", "Read evidence", {"type": "object"})]
    options = {
        "max_output_tokens": 8192,
        "reasoning": {"effort": "high"},
        "prompt_cache_key": "same-conversation",
    }
    parent = ModelRequest(messages, tools, options)
    model = FakeModel([AssistantMessage("Image and progress checkpoint.")])
    compacting = CompactingModel(
        model,
        100_000,
        CompactionConfig(options={"reasoning": {"effort": "low"}}),
        ContextMemory(),
        messages,
        Budget(8),
    )
    compacting._request = parent
    await compacting._summarize(compacting._summary_prefix(3), tier=0)
    summary = model.requests[0]
    assert summary.messages[:-1] == parent.messages[:3]
    assert summary.tools == parent.tools
    assert summary.options == {**parent.options, "max_output_tokens": 4096}
    assert parent.messages[-1] not in summary.messages
    assert parent.options == options and len(parent.messages) == 4


async def test_oversized_evidence_falls_back_without_altering_saved_messages_or_tool_pairing():
    from harness.context_size import request_size

    history = [
        SystemMessage("Stable rules."),
        UserMessage("Read the evidence."),
        AssistantMessage(tool_calls=[ToolCall("saved", "read", {})]),
        ToolResultMessage("saved", "read", "evidence " * 60_000),
    ]
    original = [message_to_dict(m) for m in history]
    model = FakeModel([AssistantMessage("The full evidence remains at history index 3.")])
    compacting = CompactingModel(
        model,
        32_000,
        CompactionConfig(options={"max_tokens": 8192}),
        ContextMemory(),
        history,
        Budget(8),
    )
    compacting._request = ModelRequest(history)
    await compacting._summarize(compacting._summary_prefix(4), tier=0)
    summary = model.requests[0]
    assert summary.messages[:3] == history[:3]
    assert summary.messages[3].call_id == "saved"
    assert "message_index=3" in summary.messages[3].content
    assert request_size(summary) + 4096 <= 32_000
    assert [message_to_dict(m) for m in history] == original


@pytest.mark.parametrize("prompts", [(), ("Only one",), "abc", ("One", "Two", "")])
def test_invalid_shortening_prompt_configuration_is_rejected(prompts):
    with pytest.raises(ValueError, match="three nonempty prompts"):
        CompactionConfig(shortening_prompts=prompts)


async def test_auto_compaction_uses_one_summary_and_preserves_verbatim_history():
    history = [*long_history(), UserMessage("Latest request: write the report.")]
    original = [message_to_dict(message) for message in history]
    memory = ContextMemory()
    model = FakeModel(
        [
            AssistantMessage("Keep the exact dates, values, and unresolved work."),
            AssistantMessage("Report complete."),
        ]
    )

    async def add_scratchpad(request, _ctx):
        request.messages.insert(1, AssistantMessage("SCRATCHPAD ONLY: saved source records"))
        return request

    result = await Agent(
        model,
        hooks=Hooks(before_model=add_scratchpad),
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig("Update the rolling summary.", trigger_ratio=0.5),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))

    assert result.message.text == "Report complete."
    assert len(model.requests) == 2
    summary_input = model.requests[0].messages[:-1]
    assert history[2] in summary_input and history[36] in summary_input
    assert history[len(original) - 1] not in summary_input
    assert any(
        isinstance(m, AssistantMessage) and "SCRATCHPAD ONLY" in (m.text or "")
        for m in summary_input
    )
    assert "Auxiliary context" in model.requests[0].messages[-1].content
    assert memory.summary == "Keep the exact dates, values, and unresolved work."
    assert memory.covered_messages == len(original) - 1
    assert history[:-1] == [
        __import__("harness").message_from_dict(message) for message in original
    ]
    assert any(
        isinstance(message, UserMessage) and message.content == "Latest request: write the report."
        for message in model.requests[1].messages
    )
    assert not any(
        isinstance(message, AssistantMessage)
        and "Finding 0: Evidence text." in (message.text or "")
        for message in model.requests[1].messages
    )


@pytest.mark.parametrize(
    "previous", ["", "Earlier verified result: USD 37.42. Still awaiting approval."]
)
async def test_summary_prompt_distinguishes_initial_checkpoint_from_incremental_update(previous):
    history = [*long_history(), UserMessage("Current request stays exact.")]
    current_request = history[-1]
    memory = ContextMemory(previous, 5 if previous else 0)
    model = FakeModel([AssistantMessage("Updated checkpoint."), AssistantMessage("Finished.")])

    await Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(
            trigger_ratio=0.5,
            additional_instructions="Retain the approval state and invoice amount.",
        ),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))

    summary_request, answer_request = model.requests
    instructions = summary_request.messages[-1].content
    source = summary_request.messages[:-1]
    assert instructions.startswith(DEFAULT_SUMMARY_PROMPT)
    assert (UPDATE_SUMMARY_PROMPT if previous else INITIAL_SUMMARY_PROMPT) in instructions
    assert (INITIAL_SUMMARY_PROMPT if previous else UPDATE_SUMMARY_PROMPT) not in instructions
    assert TURN_PREFIX_SUMMARY_PROMPT not in instructions
    assert "Additional focus: Retain the approval state and invoice amount." in instructions
    assert not summary_request.tools
    assert current_request not in source
    if previous:
        assert previous in source[0].content
        assert history[2] not in source
    else:
        assert history[2] in source
    assert current_request in answer_request.messages


def split_turn_history():
    return [
        SystemMessage("Keep saved rules."),
        UserMessage("Earlier task."),
        AssistantMessage("Earlier task completed."),
        UserMessage("Compare papers A, B, and C."),
        AssistantMessage(
            tool_calls=[
                ToolCall("paper-a", "read_paper", {"paper": "A"}),
                ToolCall("paper-b", "read_paper", {"paper": "B"}),
            ]
        ),
        ToolResultMessage("paper-a", "read_paper", "Paper A finding."),
        ToolResultMessage("paper-b", "read_paper", "Evidence B. " * 20_000),
        AssistantMessage(tool_calls=[ToolCall("paper-c", "read_paper", {"paper": "C"})]),
        ToolResultMessage("paper-c", "read_paper", "Paper C finding."),
    ]


async def test_split_turn_has_separate_summaries_and_resumes_with_only_the_retained_tail():
    history = split_turn_history()
    original = list(history)
    task = history[3].content
    turn_summary = f"## Original Request\n{task}\n\n## Progress So Far\nPaper A reviewed. Paper B evidence saved."
    model = FakeModel(
        [
            AssistantMessage("Earlier task completed."),
            AssistantMessage(turn_summary),
            AssistantMessage("Comparison complete."),
        ]
    )
    recorded = []

    async def record_summary(message):
        recorded.append(message.text)

    memory = ContextMemory()
    agent = Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(trigger_ratio=0.5, on_summary=record_summary),
    )
    await agent.run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))

    old_request, prefix_request, answer = model.requests
    assert INITIAL_SUMMARY_PROMPT in old_request.messages[-1].content
    assert TURN_PREFIX_SUMMARY_PROMPT not in old_request.messages[-1].content
    assert old_request.messages[:-1] == original[:7]
    assert "before the last user turn" in old_request.messages[-1].content
    assert TURN_PREFIX_SUMMARY_PROMPT in prefix_request.messages[-1].content
    assert INITIAL_SUMMARY_PROMPT not in prefix_request.messages[-1].content
    assert UPDATE_SUMMARY_PROMPT not in prefix_request.messages[-1].content
    assert prefix_request.messages[:-1] == original[:7]
    assert "Summarize only the last user turn" in prefix_request.messages[-1].content
    assert not old_request.tools and not prefix_request.tools
    assert recorded == ["Earlier task completed.", turn_summary]
    assert memory.covered_messages == 7
    assert (
        memory.summary == f"Earlier task completed.\n\n---\n\n{TURN_PREFIX_LABEL}\n\n{turn_summary}"
    )
    assert answer.messages[0] == original[0]
    assert isinstance(answer.messages[1], UserMessage)
    assert memory.summary in answer.messages[1].content
    assert answer.messages[2:] == original[7:]
    assert original[3] not in answer.messages
    assert history[:-1] == original

    # A later compaction updates the checkpoint instead of repeating its request.
    previous_summary = memory.summary
    history.extend(
        [AssistantMessage("Further evidence. " * 20_000), AssistantMessage("Latest progress.")]
    )
    next_model = FakeModel(
        [
            AssistantMessage(f"## Goal\n{task}\n\n## Progress\nPapers A, B, and C reviewed."),
            AssistantMessage("Updated comparison."),
        ]
    )
    await Agent(
        next_model,
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(trigger_ratio=0.5),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))
    assert len(next_model.requests) == 2
    update, continuation = next_model.requests
    assert UPDATE_SUMMARY_PROMPT in update.messages[-1].content
    assert previous_summary in update.messages[1].content
    assert original[3] not in update.messages[:-1]
    assert not any(
        isinstance(message, UserMessage) and message.content == task
        for message in continuation.messages
    )


async def test_split_summary_keeps_tool_pairs_when_a_user_steers_between_call_and_result():
    history = [
        UserMessage("Earlier task."),
        AssistantMessage("Earlier task completed."),
        UserMessage("Read this source."),
        AssistantMessage(tool_calls=[ToolCall("source", "read", {})]),
        UserMessage("Also keep the exact dates."),
        ToolResultMessage("source", "read", "Verified dates."),
    ]
    model = FakeModel(
        [
            AssistantMessage("Earlier task and source-read request."),
            AssistantMessage("Also keep exact dates. Verified dates returned."),
        ]
    )
    compacting = CompactingModel(
        model, 100_000, CompactionConfig(), ContextMemory(), history, Budget(8)
    )
    compacting._request = ModelRequest(history)
    checkpoint = await compacting._checkpoint_summary("", 0, len(history))
    assert "Verified dates returned." in checkpoint
    older, turn = model.requests
    assert older.messages[:-1] == turn.messages[:-1] == history
    assert "before the last user turn" in older.messages[-1].content
    assert "Summarize only the last user turn" in turn.messages[-1].content


@pytest.mark.parametrize("failure", ["budget", "truncated"])
@pytest.mark.parametrize("mandatory", [False, True])
async def test_split_turn_failure_never_commits_only_the_history_summary(failure, mandatory):
    history = split_turn_history()
    if mandatory:
        history[6] = ToolResultMessage("paper-b", "read_paper", "Evidence B. " * 40_000)
    original = list(history)
    script = [AssistantMessage("Earlier task completed.")]
    if failure == "truncated":
        script.extend([AssistantMessage("Incomplete turn summary.", stop_reason="length")] * 3)
    script.append(AssistantMessage("Continue with the full history."))
    model = FakeModel(script)
    memory = ContextMemory()
    agent = Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(trigger_ratio=0.5),
    )
    kwargs = dict(
        memory=memory, budget=Budget(8), compaction_budget=Budget(1 if failure == "budget" else 8)
    )
    if mandatory:
        with pytest.raises(ContextOverflowError, match="could not be summarized safely"):
            await agent.run(history, **kwargs)
        assert history == original
    else:
        result = await agent.run(history, **kwargs)
        assert result.message.text == "Continue with the full history."
        assert model.requests[-1].messages == original
        assert history[:-1] == original
    assert memory.summary == "" and memory.covered_messages == 0


async def test_forced_compaction_keeps_an_unfinished_tool_batch_in_the_retained_tail():
    history = [
        UserMessage("Compare papers and preserve their differences. " * 1000),
        AssistantMessage(
            tool_calls=[
                ToolCall("paper-a", "read_paper", {"paper": "A"}),
                ToolCall("paper-b", "read_paper", {"paper": "B"}),
            ]
        ),
        ToolResultMessage("paper-a", "read_paper", "Paper A finding."),
    ]
    original = list(history)
    memory = ContextMemory()
    model = FakeModel(
        [AssistantMessage("Original request: compare papers and preserve their differences.")]
    )
    compacting = CompactingModel(model, 100_000, CompactionConfig(), memory, history, Budget(8))

    async def rebuild(messages):
        return ModelRequest(list(messages))

    prepared = [
        event
        async for event in compacting.prepare(ModelRequest(history), rebuild=rebuild, force=True)
        if isinstance(event, ModelRequest)
    ]
    assert len(prepared) == 1
    assert memory.covered_messages == 1
    assert history[0] not in prepared[0].messages
    assert prepared[0].messages[1:] == original[1:]
    assert history == original


@pytest.mark.parametrize("previous", ["", "Earlier requirement: approval is still pending."])
async def test_tool_batch_compacts_before_next_answer_and_never_runs_twice(previous):
    calls = 0

    @tool
    async def read_once():
        """Read one saved source."""
        nonlocal calls
        calls += 1
        return "Saved fact: 42. " + "source text " * 50_000

    class Model(FakeModel):
        async def stream(self, request):
            self.requests.append(request)
            has_summary = any(
                isinstance(message, UserMessage)
                and "Summary contains saved fact 42." in message.content
                for message in request.messages
            )
            if "Source and Execution Boundaries" in getattr(request.messages[-1], "content", ""):
                item = AssistantMessage("Summary contains saved fact 42.")
            elif has_summary:
                item = AssistantMessage("The saved fact is 42.")
            elif request.tools:
                item = AssistantMessage(tool_calls=[ToolCall("read", "read_once", {})])
            else:
                item = AssistantMessage("The saved fact is 42.")
            yield __import__("harness.events", fromlist=["GenerationComplete"]).GenerationComplete(
                item
            )

    model = Model([])
    earlier = (
        [UserMessage("Earlier task."), AssistantMessage("Approval is pending.")] if previous else []
    )
    history = [*earlier, UserMessage("Read the source and report its key fact.")]
    memory = ContextMemory(previous, len(earlier))
    result = await Agent(
        model,
        [read_once],
        context_window=200_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(trigger_ratio=0.5),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))

    assert result.message.text == "The saved fact is 42."
    assert calls == 1
    assert len(model.requests) == 3  # tool call, rolling summary, next assistant response
    summary_request, answer_request = model.requests[1:]
    assert INITIAL_SUMMARY_PROMPT not in summary_request.messages[-1].content
    assert UPDATE_SUMMARY_PROMPT not in summary_request.messages[-1].content
    assert TURN_PREFIX_SUMMARY_PROMPT in summary_request.messages[-1].content
    assert history[len(earlier)] in summary_request.messages[:-1]
    assert summary_request.tools == model.requests[0].tools
    if previous:
        assert memory.summary.startswith(previous)
    # This source fits in context, so even its large result retains its exact prefix.
    assert history[len(earlier) + 2] in summary_request.messages[:-1]
    assert memory.summary.endswith(f"{TURN_PREFIX_LABEL}\n\nSummary contains saved fact 42.")
    assert not any(
        isinstance(message, UserMessage) and message.content.startswith("Read the source")
        for message in answer_request.messages
    )
    assert not any(isinstance(message, ToolResultMessage) for message in answer_request.messages)
    assert any(
        isinstance(message, ToolResultMessage) and "source text" in message.content
        for message in history
    )


async def test_shortening_passes_replace_structured_format_and_preserve_focus():
    history = [*long_history(), UserMessage("Continue the task.")]
    memory = ContextMemory()
    summaries = ["a" * 30_000, "b" * 29_000, "c" * 28_000]
    model = FakeModel(
        [
            *(AssistantMessage(summary) for summary in summaries),
            AssistantMessage("The invoice amount is verified and approval is pending."),
            AssistantMessage("Ready for the next step."),
        ]
    )
    await Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=8192,
        instructions="Fixed instructions. " * 17_800,
        compaction=CompactionConfig(
            trigger_ratio=0.5, additional_instructions="Preserve the pending approval."
        ),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))

    assert len(model.requests) == 5
    assert INITIAL_SUMMARY_PROMPT in model.requests[0].messages[-1].content
    lengths = ["a short paragraph", "three short sentences", "one concise sentence"]
    for tier, (request, length) in enumerate(zip(model.requests[1:4], lengths, strict=True), 1):
        instructions = request.messages[-1].content
        assert f"Shortening pass {tier}: produce a checkpoint of {length}" in instructions
        assert "Omit the structured headings" in instructions
        assert INITIAL_SUMMARY_PROMPT not in instructions
        assert UPDATE_SUMMARY_PROMPT not in instructions
        assert TURN_PREFIX_SUMMARY_PROMPT not in instructions
        assert "Additional focus: Preserve the pending approval." in instructions
        assert "directly from the covered conversation" in request.messages[-1].content
        assert not request.tools
    assert memory.summary == "The invoice amount is verified and approval is pending."


def fallback_context():
    history = [
        SystemMessage("Keep the fixed rules. " + "s" * 88_000),
        UserMessage("Original task: preserve exact invoice values."),
        AssistantMessage("Earlier work completed."),
        UserMessage("Verify the invoice. Do not send payment."),
        AssistantMessage("New earlier evidence. " + "e" * 20_000),
        UserMessage("Compare sources A and B. Preserve the pending approval."),
        AssistantMessage(tool_calls=[ToolCall("source-a", "read", {"source": "A"})]),
        ToolResultMessage("source-a", "read", "Verified source A. " + "v" * 20_000),
        AssistantMessage(tool_calls=[ToolCall("source-b", "read", {"source": "B"})]),
        ToolResultMessage("source-b", "read", "Source B: approval is still pending."),
    ]
    memory = ContextMemory("Previous checkpoint: preserve exact invoice values.", 3)
    request = ModelRequest(
        memory.view(history),
        tools=[ToolSpec("read", "Read a source.", {})],
        options={"max_tokens": 8192, "reasoning_effort": "low"},
    )
    return history, memory, request


@pytest.mark.parametrize("truncated_first", [False, True])
async def test_large_combined_view_regenerates_one_checkpoint_from_the_same_covered_prefix(
    truncated_first,
):
    from harness.context_size import request_size

    history, memory, request = fallback_context()
    original = [message_to_dict(message) for message in history]
    script = [AssistantMessage("h" * 20_000), AssistantMessage("t" * 20_000)]
    if truncated_first:
        script.append(AssistantMessage("Incomplete checkpoint.", stop_reason="length"))
    script.append(
        AssistantMessage("Invoice verified; compare A and B. Do not pay; approval pending.")
    )
    model = FakeModel(script)
    saved = []
    usage = []

    async def commit(state, transcript):
        saved.append((state.to_dict(), list(transcript)))

    async def record(message):
        usage.append(message.text)

    compacting = CompactingModel(
        model,
        40_000,
        CompactionConfig(on_commit=commit, on_summary=record),
        memory,
        history,
        Budget(8),
    )

    async def rebuild(messages):
        return ModelRequest(list(messages), request.tools, request.options)

    prepared = [
        event
        async for event in compacting.prepare(request, rebuild=rebuild)
        if isinstance(event, ModelRequest)
    ]
    earlier, turn, *fallbacks = model.requests
    assert UPDATE_SUMMARY_PROMPT in earlier.messages[-1].content
    assert TURN_PREFIX_SUMMARY_PROMPT in turn.messages[-1].content
    assert earlier.messages[:-1] == turn.messages[:-1]
    for fallback in fallbacks:
        assert fallback.messages[:-1] == earlier.messages[:-1] == request.messages[:-2]
        assert fallback.tools == request.tools
        assert fallback.options == {**request.options, "max_tokens": fallback.options["max_tokens"]}
    assert fallbacks[0].options["max_tokens"] == 4096
    if truncated_first:
        assert fallbacks[0].messages == fallbacks[1].messages
        assert 4096 < fallbacks[1].options["max_tokens"] <= 12_288
    instructions = fallbacks[-1].messages[-1].content
    assert "directly from the covered conversation" in instructions
    assert "<candidate_checkpoint>" not in instructions
    assert "a short paragraph" in instructions
    assert INITIAL_SUMMARY_PROMPT not in instructions
    assert UPDATE_SUMMARY_PROMPT not in instructions
    assert TURN_PREFIX_SUMMARY_PROMPT not in instructions
    assert len(usage) == 3 + truncated_first
    assert memory.summary == usage[-1]
    assert TURN_PREFIX_LABEL not in memory.summary
    assert memory.covered_messages == 8
    assert saved == [(memory.to_dict(), history)]
    assert prepared[0].messages[-2:] == history[-2:]
    assert request_size(prepared[0]) + 8192 <= 40_000
    assert [message_to_dict(message) for message in history] == original


@pytest.mark.parametrize(
    "failure",
    [
        "budget",
        "truncated",
        "empty",
        "refusal",
        "tool_call",
        "provider",
        "timeout",
        "large",
        "save",
    ],
)
async def test_auto_compaction_fallback_failures_preserve_the_checkpoint_and_exact_history(failure):
    history, memory, request = fallback_context()
    original = [message_to_dict(message) for message in history]
    previous = memory.to_dict()
    failures = {
        "budget": AssistantMessage("Unused."),
        "truncated": AssistantMessage("Partial.", stop_reason="length"),
        "empty": AssistantMessage(""),
        "refusal": AssistantMessage("Refused.", stop_reason="refusal"),
        "tool_call": AssistantMessage(tool_calls=[ToolCall("unsafe", "read", {})]),
        "provider": RuntimeError("Provider unavailable."),
        "timeout": TimeoutError("Summary timed out."),
        "large": AssistantMessage("Still too large. " * 4000),
        "save": AssistantMessage("Compact checkpoint: do not pay; approval pending."),
    }
    model = FakeModel(
        [AssistantMessage("h" * 20_000), AssistantMessage("t" * 20_000)] + [failures[failure]] * 9
    )
    saves = []

    async def commit(state, transcript):
        saves.append(state.to_dict())
        raise OSError("Checkpoint save failed.")

    compacting = CompactingModel(
        model,
        40_000,
        CompactionConfig(on_commit=commit),
        memory,
        history,
        Budget(2 if failure == "budget" else 20),
    )

    async def rebuild(messages):
        return ModelRequest(list(messages), request.tools, request.options)

    with pytest.raises(OSError if failure == "save" else ContextOverflowError):
        _ = [event async for event in compacting.prepare(request, rebuild=rebuild)]
    assert memory.to_dict() == previous
    assert [message_to_dict(message) for message in history] == original
    assert len(saves) == (1 if failure == "save" else 0)
    assert len(model.requests) <= 11
    if failure == "budget":
        assert len(model.requests) == 2
    for fallback in model.requests[2:]:
        assert fallback.messages[:-1] == request.messages[:-2]
        assert "directly from the covered conversation" in fallback.messages[-1].content


async def test_overflow_resends_shorten_summary_and_keep_completed_tool_batch_once():
    calls = 0

    @tool
    async def read_once():
        """Read a saved source."""
        nonlocal calls
        calls += 1
        return "Verified value 42. " + "detail " * 80_000

    model = FakeModel(
        [
            AssistantMessage(tool_calls=[ToolCall("read", "read_once", {})]),
            AssistantMessage("Summary tier one. " * 2000),
            ContextOverflowError("The request exceeds the context window."),
            AssistantMessage("Summary tier two. " * 700),
            ContextOverflowError("The request exceeds the context window."),
            AssistantMessage("Summary tier three."),
            AssistantMessage("The verified value is 42."),
        ]
    )
    history = [UserMessage("Read the source and report the verified value.")]
    memory = ContextMemory()
    result = await Agent(
        model,
        [read_once],
        context_window=200_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig("Update the rolling summary.", trigger_ratio=0.5),
    ).run(history, memory=memory, budget=Budget(20), compaction_budget=Budget(20))

    assert result.message.text == "The verified value is 42."
    assert calls == 1
    assert len(model.requests) == 7
    attempts = [model.requests[index] for index in (2, 4, 6)]
    from harness.context_size import request_size

    assert all(
        request_size(left) > request_size(right)
        for left, right in zip(attempts, attempts[1:], strict=False)
    )
    assert [message.name for message in history if isinstance(message, ToolResultMessage)] == [
        "read_once"
    ]
    assert not any(
        isinstance(message, AssistantMessage) and message.tool_calls
        for message in attempts[-1].messages
    )


async def test_trigger_and_tail_do_not_change_the_summary_output_allowance():
    history = [*long_history(), UserMessage("Latest request.")]
    model = FakeModel([AssistantMessage("Compact facts."), AssistantMessage("Finished.")])
    memory = ContextMemory()
    await Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=2048,
        compaction=CompactionConfig(
            options={"max_tokens": 2000}, trigger_ratio=0.01, tail_ratio=0.1
        ),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))
    assert len(model.requests) == 2
    assert model.requests[0].options["max_tokens"] == 4096
    assert memory.summary == "Compact facts."


async def test_irreducible_current_request_stays_unchanged_and_stops_before_provider():
    history = [UserMessage("Do not omit this task. " * 20_000)]
    memory = ContextMemory("Previous summary.", 0)
    model = FakeModel([])
    with pytest.raises(ContextOverflowError, match="current task"):
        await Agent(
            model,
            context_window=16_000,
            reserved_output_tokens=8192,
            compaction=CompactionConfig("Summarize older messages.", trigger_ratio=0.5),
        ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))
    assert model.requests == []
    assert memory.summary == "Previous summary." and memory.covered_messages == 0
    assert history == [UserMessage("Do not omit this task. " * 20_000)]


def test_memory_view_places_checkpoint_before_tail_without_repeating_the_covered_request():
    history = [
        SystemMessage("Saved system rule."),
        UserMessage("Original task."),
        AssistantMessage("Older answer."),
        UserMessage("Current task, exactly as written."),
        AssistantMessage("Current tool result summary."),
    ]
    original = [message_to_dict(message) for message in history]
    memory = ContextMemory("Earlier facts.", 4)
    view = memory.view(history)
    assert view[0] == history[0]
    assert isinstance(view[1], UserMessage)
    assert view[1].content.startswith(SUMMARY_LABEL)
    assert "Earlier facts." in view[1].content
    assert history[3] not in view
    assert len(view) == 3
    assert view[-1] == history[4]
    assert ContextMemory.from_dict(memory.to_dict()) == memory
    assert [message_to_dict(message) for message in history] == original


async def test_version_four_checkpoint_carries_its_omitted_request_through_restart_and_update():
    history = [
        UserMessage("Compare papers A, B, and C."),
        AssistantMessage("Paper A reviewed."),
        AssistantMessage("Paper B reviewed."),
        AssistantMessage("Further evidence. " * 20_000),
        AssistantMessage("Latest progress."),
    ]
    memory = ContextMemory.from_dict(
        {
            "schema_version": 4,
            "summary": "Papers A and B reviewed.",
            "covered_messages": 3,
        }
    )
    saved = memory.to_dict()
    view = memory.view(history)
    assert history[0].content in view[0].content
    assert history[0] not in view
    assert view[1:] == history[3:]
    assert ContextMemory.from_dict(saved).view(history) == view
    model = FakeModel(
        [
            AssistantMessage("Compare papers A, B, and C. Papers A and B reviewed."),
            AssistantMessage("Comparison complete."),
        ]
    )
    await Agent(
        model,
        context_window=100_000,
        reserved_output_tokens=8192,
        compaction=CompactionConfig(trigger_ratio=0.5),
    ).run(history, memory=memory, budget=Budget(8), compaction_budget=Budget(8))
    assert UPDATE_SUMMARY_PROMPT in model.requests[0].messages[-1].content
    assert history[0].content in model.requests[0].messages[0].content
    assert memory.to_dict()["schema_version"] == 5
    assert history[0] not in model.requests[-1].messages
    assert ContextMemory.from_dict(memory.to_dict()).view(history) == memory.view(history)


async def test_history_tools_return_verbatim_pages_and_search_the_raw_transcript():
    history = [
        UserMessage("Task"),
        ToolResultMessage("call-1", "mail_read", "Invoice Straße total USD 37.42."),
    ]
    tools_by_name = {item.name: item for item in history_tools()}
    ctx = RunContext(None, history=history)
    read = tools_by_name["history_read"]
    result = await read.execute(
        read.input_model.model_validate({"call_id": "call-1", "offset": 8, "limit": 13}), ctx
    )
    assert result["content"] == history[1].content[8:21]
    assert result["next_offset"] == 21

    search = tools_by_name["history_search"]
    found = await search.execute(search.input_model.model_validate({"query": "strasse"}), ctx)
    assert found["matches"][0]["message_index"] == 1
    assert "Straße" in found["matches"][0]["snippet"]
    assert history[1].content == "Invoice Straße total USD 37.42."
