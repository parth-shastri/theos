# Inspect conversation context

Open the context inspector from the right-panel button in the chat header.
It docks beside chat above 1,100 pixels and opens as a modal drawer at smaller widths.
The Context, Files, and Activity tabs support arrow-key navigation.
Escape closes the inspector and returns focus to its header button.

## Context

The runtime saves a bounded snapshot of the final fitted request when the harness emits `ModelCalled`.
This occurs after prompt assembly, attachment hydration, and context fitting.
The snapshot includes category estimates, effective context capacity, output reservation, and measurement time.
The latest parent response replaces the aggregate estimate with provider-reported input usage when available.
Category estimates do not become exact when the total becomes reported.
Cached input still occupies context. Repeated requests and delegate usage are not added to the context meter.

The inspector uses the existing conservative request estimator.
It makes no additional provider requests and adds no tokenizer dependency.
When a fallback response changes models, an unverified capacity remains unavailable.
An older conversation has no snapshot until its next model request.
The inspector does not reconstruct a past request from its complete transcript.

Instructions, conversation, loaded skills, retrieved Mem0 memory, tool definitions, images, and framing have separate categories.
Source labels describe retained messages, summaries, and tools without exposing their bodies.
Skill and memory attribution requires their exact rendered blocks to survive in the submitted request.
This feature does not implement the proposed Markdown wiki.

## Files

The Files tab lists attachments with explicit conversation provenance and generated response attachments.
It distinguishes images included in the request, file references, available attachments, and outputs.
A referenced file is not evidence that its complete contents were read.
Arbitrary shell output is not parsed to invent file provenance or token counts.
Unknown per-file token counts remain unavailable.
Downloads use the existing authenticated file route.

## Activity

Each turn and research delegate has its own stable task ID.
The runtime saves status and phase before transport display queues can discard events.
Other activity is restricted to the same authenticated owner.
Browser, Telegram, terminal, and scheduled turns retain their transport labels.
After restart, previously running work appears interrupted. Unexpired pending approvals retain their separate state.
Expired or resolved approvals leave the active list without changing approval decisions.
Live tasks take priority over finished history when the response reaches its display limit.
The inspector has no task-cancellation control because no separate child-cancellation API exists.

## Storage and transport

`src/theos/runtime/inspector.py` owns the application projection.
The generic harness retains its existing provider-neutral interfaces.
Owner-bound SQLite records retain the latest request snapshot and bounded task activity per conversation.
Reset removes that conversation's inspector records.

`GET /api/sessions/{session_id}/inspector` checks browser-session access before returning the snapshot.
It excludes prompt bodies, reasoning, provider state, raw tool arguments, and tool-result bodies.
The browser refreshes while the inspector is open, pauses when the page is hidden, and cancels obsolete requests.
Conversation and account changes hide the previous snapshot immediately.
A refresh failure shows a notice and preserves the last received snapshot for that same conversation.

## Verify

Run the focused Python contracts and frontend checks:

```sh
uv run pytest -q tests/app/test_inspector.py
npm --prefix web test
npm --prefix web run check
npm --prefix web run build
```

Run `web/tests/browser/inspector.spec.mjs` against separate isolated API and frontend processes.
The browser matrix covers 320, 390, 768, and 1,280 pixels in both themes.
Use the fake model provider for ordinary acceptance. No live account, Telegram message, or provider request is required.
