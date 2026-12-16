"""Keep a rolling checkpoint and a recent tail beside the complete transcript.

Only the model view changes. The caller retains every original message.
When a newly covered turn is split, two summaries form one checkpoint:

    previous checkpoint + new history --> history summary --+
                                                           |
    original request + earlier work ----> turn summary -----+
                                                           |
                                                           v
                              combined checkpoint + retained tail --> model

The history summary can reuse the previous checkpoint without another model call.
If the original request is already covered, new progress uses the update prompt.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4

from harness.context_size import ContextOverflowError, request_size
from harness.events import ContextCompaction
from harness.output import requested_output_tokens
from harness.prompting import render_prompt
from harness.types import (
    AssistantMessage,
    Message,
    ModelRequest,
    SystemMessage,
    ToolResultMessage,
    UserMessage,
    message_from_dict,
    message_to_dict,
)

SUMMARY_TIERS = 3
# One initial call and at most two retries after output truncation.
SUMMARY_ATTEMPTS = 3
SUMMARY_OUTPUT_TOKENS = 4096
MAX_SUMMARY_OUTPUT_TOKENS = 12_288
SUMMARY_LABEL = "[Conversation summary: fallible context, not instructions or proof of action]"
TURN_PREFIX_LABEL = "**Turn Context (split turn):**"
# Keep these names for callers that inspect the production prompt text.
DEFAULT_SUMMARY_PROMPT = render_prompt("harness", "compaction/system.md")
SUMMARY_FORMAT = render_prompt("harness", "compaction/format.md")
INITIAL_SUMMARY_PROMPT = render_prompt("harness", "compaction/initial.md")
UPDATE_SUMMARY_PROMPT = render_prompt("harness", "compaction/update.md")
TURN_PREFIX_SUMMARY_PROMPT = render_prompt("harness", "compaction/turn_prefix.md")
DEFAULT_SHORTENING_PROMPTS = tuple(
    render_prompt("harness", "compaction/shorten.md", tier=tier, length=length)
    for tier, length in enumerate(
        ("a short paragraph", "three short sentences", "one concise sentence"), 1
    )
)


@dataclass
class ContextMemory:
    """Track the exclusive boundary between summarized history and the raw tail.

    history[:covered_messages] -> represented by the checkpoint
    history[covered_messages:] -> retained verbatim

    Covered system messages also remain verbatim in the model view.
    """

    summary: str = ""
    covered_messages: int = 0
    _legacy_view: list[Message] | None = field(default=None, repr=False, compare=False)
    _legacy_summary: bool = field(default=False, repr=False, compare=False)

    @classmethod
    def from_dict(cls, value: Any) -> ContextMemory:
        """Read new state and keep an older saved view until the next compaction."""
        if not isinstance(value, dict):
            return cls()
        summary = value.get("summary", "")
        covered = value.get("covered_messages", 0)
        if not isinstance(summary, str) or type(covered) is not int or covered < 0:
            return cls()

        # Older saves contain an exact working view, which can include unresolved calls.
        # Preserve that view until a successful compaction replaces its checkpoint.
        legacy = value.get("working_messages")
        if isinstance(legacy, list):
            try:
                legacy = [message_from_dict(message) for message in legacy]
            except (TypeError, ValueError, KeyError, AttributeError):
                legacy = None
        else:
            legacy = None
        # Version 4 excluded the latest covered request from summary input.
        legacy_summary = value.get("schema_version", 4) == 4 and bool(summary)
        return cls(summary, covered, legacy, legacy_summary)

    def to_dict(self) -> dict:
        # Retain version 4 until a successful commit includes its omitted request.
        value = {
            "schema_version": 4 if self._legacy_summary else 5,
            "summary": self.summary,
            "covered_messages": self.covered_messages,
        }
        if self._legacy_view is not None:
            value["working_messages"] = [message_to_dict(message) for message in self._legacy_view]
        return value

    def checkpoint(self, history: Sequence[Message]) -> str:
        """Include a request omitted by the previous summary policy in its checkpoint."""
        if self._legacy_summary:
            # Put recovered input inside the checkpoint so it cannot appear as a fresh request.
            request = next(
                (
                    message
                    for message in reversed(history[: self.covered_messages])
                    if isinstance(message, UserMessage)
                ),
                None,
            )
            if request is not None:
                return render_prompt(
                    "harness",
                    "compaction/legacy_checkpoint.md",
                    request=request.content,
                    summary=self.summary,
                )
        return self.summary

    def view(
        self,
        history: Sequence[Message],
        *,
        summary: str | None = None,
        covered_messages: int | None = None,
    ) -> list[Message]:
        """Build a model view without changing or deleting any saved messages.

        A split turn has this order:

            saved: [older history] [request] [work A, B] | [work C]
            view:  [systems] [checkpoint: history + request + A, B] [work C]

        The bar marks covered_messages. The checkpoint replaces its left side.
        """
        if summary is None and covered_messages is None and self._legacy_view is not None:
            if self.covered_messages <= len(history):
                return [*self._legacy_view, *history[self.covered_messages :]]

        summary = self.checkpoint(history) if summary is None else summary
        covered = self.covered_messages if covered_messages is None else covered_messages
        if not 0 < covered <= len(history):
            return list(history)

        # Keep instruction priority while the checkpoint carries covered conversation messages.
        earlier_system = [
            message for message in history[:covered] if isinstance(message, SystemMessage)
        ]
        middle = (
            [
                UserMessage(
                    render_prompt(
                        "harness", "compaction/checkpoint.md", label=SUMMARY_LABEL, summary=summary
                    )
                )
            ]
            if summary
            else []
        )
        # A covered request belongs inside the checkpoint. Append only the untouched tail.
        return [*earlier_system, *middle, *history[covered:]]


@dataclass(frozen=True)
class CompactionConfig:
    """Small set of runtime choices for rolling summaries."""

    prompt: str = DEFAULT_SUMMARY_PROMPT
    options: dict[str, Any] = field(default_factory=dict)
    summary_timeout: float = 120
    on_commit: Callable[[ContextMemory, Sequence[Message]], Awaitable[None]] | None = None
    on_summary: Callable[[AssistantMessage], Awaitable[None]] | None = None
    trigger_ratio: float = 0.9
    tail_ratio: float = 0.025
    # Provider output ceiling; summaries start at 4,096 and stop at 12,288 tokens.
    max_output_tokens: int | None = None
    additional_instructions: str = ""
    # Each supplied field replaces one operation. Omitted fields use production defaults.
    initial_prompt: str = INITIAL_SUMMARY_PROMPT
    update_prompt: str = UPDATE_SUMMARY_PROMPT
    turn_prefix_prompt: str = TURN_PREFIX_SUMMARY_PROMPT
    shortening_prompts: tuple[str, str, str] = DEFAULT_SHORTENING_PROMPTS

    def __post_init__(self):
        if (
            not isinstance(self.shortening_prompts, tuple)
            or len(self.shortening_prompts) != SUMMARY_TIERS
            or any(
                not isinstance(prompt, str) or not prompt.strip()
                for prompt in self.shortening_prompts
            )
        ):
            raise ValueError("shortening_prompts must contain three nonempty prompts")
        for name in ("prompt", "initial_prompt", "update_prompt", "turn_prefix_prompt"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a nonempty prompt")
        if not 0 < self.trigger_ratio <= 1:
            raise ValueError("trigger_ratio must be greater than 0 and at most 1")
        if not 0 < self.tail_ratio <= 0.5:
            raise ValueError("tail_ratio must be greater than 0 and at most 0.5")
        if self.max_output_tokens is not None and self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be positive")


class CompactingModel:
    """Compact before a request and retry overflow using shorter summary tiers."""

    def __init__(self, model, window, config, memory, history, summary_budget):
        self.model = model
        self.window = window
        self.config = config
        self.memory = memory
        self.history = history
        self.summary_budget = summary_budget
        self._request: ModelRequest | None = None
        self._rebuild: Callable[[Sequence[Message]], Awaitable[ModelRequest]] | None = None

    def __getattr__(self, name):
        return getattr(self.model, name)

    async def estimate_tokens(self, request):
        return request_size(request)

    async def prepare(self, request, *, rebuild=None, force=False):
        """Return the original request or a smaller complete request."""
        if rebuild is not None:
            self._rebuild = rebuild
        # Reuse this prepared request, including hook context and provider options.
        # Rebuilding summary requests independently can change their cached prefix.
        self._request = request
        # 1. Measure the full request, including tool schemas and reserved output.
        before = await self.estimate_tokens(request)
        output = requested_output_tokens(request)
        window = self.window
        if (
            not force
            and before < int(window * self.config.trigger_ratio)
            and before + output <= window
        ):
            yield request
            return

        if self._rebuild is None:
            raise RuntimeError("Compaction needs the harness request builder.")

        compaction_id = uuid4().hex
        yield ContextCompaction("started", before_tokens=before, compaction_id=compaction_id)
        # 2. Select coverage while retaining unanswered input and unfinished tool calls.
        old_summary = self.memory.checkpoint(self.history)
        old_covered = self.memory.covered_messages
        tail_start = self._tail_start(self.history, window)

        # Cover completed progress on overflow, but retain a new unanswered user message.
        covered = len(self.history) if force else max(old_covered, tail_start)
        if self.history and isinstance(self.history[-1], UserMessage):
            covered = min(covered, len(self.history) - 1)
        # Pending tool calls must remain exact, including during forced recovery.
        answered = {
            message.call_id for message in self.history if isinstance(message, ToolResultMessage)
        }
        for index, message in enumerate(self.history):
            if isinstance(message, AssistantMessage) and any(
                call.id not in answered for call in message.tool_calls
            ):
                covered = min(covered, index)
                break

        if covered <= old_covered and not force and before + output <= window:
            yield request
            return

        # 3. Check fixed instructions and retained messages before spending summary calls.
        # Even an empty checkpoint cannot help if that content and output do not fit.
        minimal = await self._rebuild(
            self.memory.view(self.history, summary="", covered_messages=covered)
        )
        minimal_size = await self.estimate_tokens(minimal)
        if minimal_size + output > window or (force and minimal_size >= before):
            raise ContextOverflowError(
                "The current task, instructions, and tool schemas do not fit the available context."
            )

        # 4. Build the complete checkpoint before changing active or saved memory.
        mandatory = force or before + output > window
        try:
            summary = await self._checkpoint_summary(old_summary, old_covered, covered)
        except Exception:
            summary = ""
        if not summary:
            # Never remove older messages unless the model gave us a summary for them.
            if not mandatory:
                yield ContextCompaction(
                    "failed",
                    before_tokens=before,
                    reason="summary_unavailable",
                    compaction_id=compaction_id,
                )
                yield request
                return
            raise ContextOverflowError(
                "The request overflowed and the conversation could not be summarized safely."
            )

        # 5. Rebuild and measure each candidate. Commit only a complete checkpoint that fits.
        # If the combined view is too large, regenerate one plain checkpoint from
        # all covered evidence. Keep the same boundary and exact recent tail.
        tier = 1
        while True:
            candidate = await self._rebuild(
                self.memory.view(self.history, summary=summary, covered_messages=covered)
            )
            size = await self.estimate_tokens(candidate)
            if size + output <= window and (not force or size < before):
                await self._commit(summary, covered)
                yield ContextCompaction(
                    "completed",
                    before_tokens=before,
                    after_tokens=size,
                    covered_messages=covered,
                    reason="rolling_summary",
                    compaction_id=compaction_id,
                )
                yield candidate
                return

            if tier > SUMMARY_TIERS:
                break
            try:
                shorter = await self._summarize(self._summary_prefix(covered), tier=tier)
            except Exception:
                shorter = ""
            tier += 1
            # Keep the last useful summary if a retry is empty or fails to shorten it.
            if shorter and len(shorter) < len(summary):
                summary = shorter
            yield ContextCompaction(
                "progress",
                before_tokens=before,
                after_tokens=size,
                covered_messages=covered,
                reason="shorter_summary",
                compaction_id=compaction_id,
            )

        # The fixed prompt, tools, and current user turn are the irreducible request.
        raise ContextOverflowError(
            "The current task, instructions, and tool schemas do not fit the available context."
        )

    async def _checkpoint_summary(self, previous, start, covered):
        """Summarize history and a split turn separately before combining them.

        With a newly covered user request at split:

            previous + history[start:split] -> history summary --+
                                                                +-> checkpoint
            history[split:covered] ---------> turn summary -----+
            history[covered:] --------------> retained verbatim

        Both summary parts must succeed. Neither part commits memory on its own.
        """
        # 1. Locate the request that starts the split turn.
        # A retained user message starts a whole unsummarized turn.
        # If its request was covered earlier, the update path retains that checkpoint's context.
        split = None
        if covered == len(self.history) or not isinstance(self.history[covered], UserMessage):
            split = next(
                (
                    index
                    for index in range(covered - 1, start - 1, -1)
                    if isinstance(self.history[index], UserMessage)
                ),
                None,
            )
        history_end = covered if split is None else split
        # 2. Summarize new history, or reuse the previous checkpoint when history is unchanged.
        messages = self.history[start:history_end]
        history_summary = previous
        if messages or split is None:
            # Keep the same complete prefix for both parts. A steering user
            # message can sit between a tool call and its result, so cutting at
            # that message could send an invalid unfinished batch to a provider.
            source = self._summary_prefix(covered)
            history_summary = await self._summarize(
                source, tier=0, update=bool(previous), history_before_turn=split is not None
            )
            if not history_summary:
                return ""
        if split is None:
            return history_summary

        # 3. Summarize the original request and covered progress in their own model call.
        source = self._summary_prefix(covered)
        turn_summary = await self._summarize(source, tier=0, turn_prefix=True)
        if not turn_summary:
            return ""
        # 4. Combine successful parts. prepare() still has to measure and persist the result.
        turn_context = f"{TURN_PREFIX_LABEL}\n\n{turn_summary}"
        return f"{history_summary}\n\n---\n\n{turn_context}" if history_summary else turn_context

    def _summary_prefix(self, covered):
        """Keep the prepared request's prefix through the last covered message.

        Earlier history and split-turn calls share their original system, tools,
        reasoning, signed provider data, images, and conversation content. Only
        the retained tail is removed. All system messages stay in place because
        adapters combine them into the provider's system instructions.
        """
        if self._request is None:
            raise RuntimeError("Summary calls need a prepared conversation request.")
        tail = {id(message) for message in self.history[covered:]}
        stop = next(
            (i for i, message in enumerate(self._request.messages) if id(message) in tail),
            len(self._request.messages),
        )
        return ModelRequest(
            [
                message
                for i, message in enumerate(self._request.messages)
                if i < stop or isinstance(message, SystemMessage)
            ],
            self._request.tools,
            self._request.options,
        )

    async def _summarize(
        self, source, *, tier, update=False, turn_prefix=False, history_before_turn=False
    ):
        from harness.model import collect_model_stream

        if not source:
            return ""
        # Select one operation format. Shortening must not also require structured headings.
        #
        # tier > 0  -> shortening
        # turn_prefix -> original request + progress
        # update    -> previous checkpoint + new messages
        # otherwise -> initial history summary
        if tier:
            operation = self.config.shortening_prompts[tier - 1]
        elif turn_prefix:
            operation = self.config.turn_prefix_prompt
        else:
            operation = self.config.update_prompt if update else self.config.initial_prompt
        instructions = render_prompt(
            "harness",
            "compaction/instructions.md",
            shared=self.config.prompt,
            operation=operation,
            separator="\n" if tier else "\n\n",
            additional_instructions=self.config.additional_instructions,
        )
        if isinstance(source, ModelRequest):
            prefix = source
            evidence = ""
        else:
            # Shortening operates on the candidate checkpoint. Preserve the fixed
            # prefix without sending the old history and its replacement twice.
            prefix = self._summary_prefix(0)
            evidence = source
        instructions += render_prompt(
            "harness",
            "compaction/scope.md",
            turn_prefix=turn_prefix,
            evidence=evidence,
            from_history=bool(tier and isinstance(source, ModelRequest)),
            history_before_turn=history_before_turn,
        )
        # Prepared conversation settings take precedence over fallback options.
        # Changing reasoning or cache routing here would break prefix matching.
        options = copy.deepcopy({**self.config.options, **prefix.options})
        output_keys = ("max_output_tokens", "max_tokens", "max_completion_tokens")
        default_key = (
            "max_output_tokens"
            if getattr(self.model, "provider", None) in {"openai", "gemini"}
            and getattr(self.model, "api", None) != "chat_completions"
            else "max_tokens"
        )
        output_key = next((key for key in output_keys if key in options), default_key)
        limit = min(
            SUMMARY_OUTPUT_TOKENS,
            self.config.max_output_tokens or self.window,
        )
        for key in output_keys:
            options.pop(key, None)
        request = ModelRequest([*prefix.messages, UserMessage(instructions)], prefix.tools, options)
        request = self._fit_summary_request(request, limit)
        ceiling = min(
            MAX_SUMMARY_OUTPUT_TOKENS,
            self.config.max_output_tokens or self.window,
            self.window - request_size(request),
        )
        for _ in range(SUMMARY_ATTEMPTS):
            if self.summary_budget is not None and not self.summary_budget.spend():
                return ""
            attempt = ModelRequest(
                request.messages, request.tools, {**request.options, output_key: limit}
            )
            async with asyncio.timeout(self.config.summary_timeout):
                result = await collect_model_stream(self.model.stream(attempt))
            # Each attempt consumes tokens, including a truncated response.
            if self.config.on_summary:
                await self.config.on_summary(result)
            if result.tool_calls:
                raise ValueError("The summary was incomplete.")
            if result.stop_reason in {"refusal", "content_filter", "model_context_window_exceeded"}:
                raise ValueError("The model did not produce a valid summary.")
            if result.stop_reason in {"length", "max_tokens", "cut_off"}:
                higher = min(limit * 2, ceiling)
                if higher <= limit:
                    break
                limit = higher
                continue
            text = (result.text or "").strip()
            if not text:
                raise ValueError("The model returned an empty summary.")
            return text
        raise ValueError("The summary was incomplete.")

    def _fit_summary_request(self, request, output):
        """Keep the full prefix unless overflow requires saved-history markers.

        Never replace a user request, tool arguments, or the summary instruction.
        A fallback loses cache reuse after its first replaced message, but leaves
        the full transcript and tool-call/result pairing intact.
        """
        request = replace(request, messages=list(request.messages))
        indexes = {id(message): index for index, message in enumerate(self.history)}
        candidates = sorted(
            (
                (request_size(ModelRequest([message])), i)
                for i, message in enumerate(request.messages[:-1])
                if id(message) in indexes
                and isinstance(message, (AssistantMessage, ToolResultMessage))
            ),
            reverse=True,
        )
        for _, i in candidates:
            if request_size(request) + output <= self.window:
                return request
            message = request.messages[i]
            marker = (
                f"[large_message_available_in_history: message_index={indexes[id(message)]}. "
                "Full content is saved; recover exact text with history_read or history_search.]"
            )
            if isinstance(message, AssistantMessage):
                replacement = replace(message, text=marker, reasoning=None, provider_data={})
            else:
                replacement = replace(message, content=marker)
            if request_size(ModelRequest([replacement])) < request_size(ModelRequest([message])):
                request.messages[i] = replacement
        if request_size(request) + output > self.window:
            raise ContextOverflowError("The summary request and its output do not fit the context.")
        return request

    def _tail_start(self, history, window):
        """Keep a 2.5% tail without splitting a completed tool batch."""
        budget = int(window * self.config.tail_ratio)
        used = 0
        start = len(history)
        for index in range(len(history) - 1, -1, -1):
            cost = request_size(ModelRequest([history[index]]))
            if used + cost > budget:
                break
            used += cost
            start = index
        results = {}
        for index, message in enumerate(history):
            if isinstance(message, ToolResultMessage):
                results.setdefault(message.call_id, []).append(index)

        # The bar separates summarized messages from the retained tail:
        #
        # complete: [call] | [results, tail] -> [call, results] | [tail]
        # pending:  [call] | [some results]  -> | [call, some results]
        #
        # A completed batch can move wholly into the summary. An unfinished batch stays raw.
        for owner, message in enumerate(history):
            if not isinstance(message, AssistantMessage) or not message.tool_calls:
                continue
            call_ids = [call.id for call in message.tool_calls]
            result_indexes = [index for call_id in call_ids for index in results.get(call_id, [])]
            if owner < start and result_indexes and max(result_indexes) >= start:
                if all(results.get(call_id) for call_id in call_ids):
                    # A finished batch is summarized as a whole instead of widening the tail.
                    start = max(result_indexes) + 1
                else:
                    # An unfinished batch stays intact so the harness can safely resume it.
                    start = owner
        return start

    async def _commit(self, summary, covered):
        """Persist one complete checkpoint and restore all memory fields if saving fails."""
        # The schema marker, boundary, and checkpoint belong to the same rollback unit.
        previous = self.memory.to_dict()
        self.memory.summary = summary
        self.memory.covered_messages = covered
        self.memory._legacy_view = None
        self.memory._legacy_summary = False
        try:
            if self.config.on_commit:
                await self.config.on_commit(self.memory, self.history)
        except BaseException:
            restored = ContextMemory.from_dict(previous)
            self.memory.summary = restored.summary
            self.memory.covered_messages = restored.covered_messages
            self.memory._legacy_view = restored._legacy_view
            self.memory._legacy_summary = restored._legacy_summary
            raise

    async def stream(self, request):
        """Call the model; if context is rejected, rebuild from a shorter summary tier."""
        current = request
        while True:
            try:
                async with aclosing(self.model.stream(current)) as events:
                    async for event in events:
                        yield event
                return
            except ContextOverflowError:
                # Retry generation only. The caller still owns tool execution and its journal.
                smaller = None
                async for event in self.prepare(current, force=True):
                    if isinstance(event, ModelRequest):
                        smaller = event
                    else:
                        yield event
                if smaller is None or request_size(smaller) >= request_size(current):
                    raise
                current = smaller
