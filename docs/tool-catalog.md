# Implemented tool catalog

## Browser context inspector

`GET /api/sessions/{session_id}/inspector` returns an owner-bound snapshot of the latest submitted context, conversation files, and scoped runtime activity.
This is a browser read endpoint, not a model-callable tool.
It uses existing SQLite records, FastAPI authentication, the harness request estimator, React, and Lucide.
The panel uses existing glass surfaces and native dialog behavior.
No provider counting request, tokenizer, external service, or package dependency is added.
Category estimates and unavailable per-file counts remain explicit.
See [context inspector](runtime/context-inspector.md) for provenance and recovery behavior.

## Shared harness and prompt dependencies

Context compaction keeps one rolling summary beside the full transcript.
The harness registers `history_read` and `history_search` as ordinary tools for exact history retrieval.
The Deep Research evidence scratchpad stays separate and keeps its existing service behavior.
Prompt templates use Jinja2 as a core dependency, with MarkupSafe as its transitive dependency.
The shared renderer loads Markdown files from installed packages and fails on missing template variables.
Theos can override harness production compaction prompts through configuration.
See [prompt templates](runtime/prompts.md) for the resource directories, section structure, and override fields.
Theos chat and speech preparation share one persona fragment. Research delegates and harness summaries keep factual task roles.

Test audits can use Coverage.py through `uv run --with coverage` for source-line and branch comparisons.
Coverage.py remains an optional audit tool outside the locked project dependencies.
See [test selection](runtime/testing.md) for the retained-case policy and commands.

Tool responses can contain more than 16 calls. The harness processes valid calls in ordered batches of at most 16.
It preserves call IDs, approval checks, and completed results. Only tools declared safe may overlap.
The model receives batching guidance and explicit feedback after oversized groups.
Invalid arguments and unknown tools receive `not_started` results before execution, with correction instructions.
Executed failures retain `failed`. Uncertain actions retain `unknown` and cannot repeat automatically.
Trace metadata retains the complete generated call count even when content capture includes only the first 16 calls.

The runtime binds tools to the authenticated owner and conversation.
A model cannot supply another owner ID through tool arguments.
Optional account tools appear only after configuration and transport checks.
Read the [service setup guide](services.md) for endpoints and credentials.
The [configuration reference](base-infra/environment-variables.md) lists every environment setting.
Use the [documentation map](documentation-map.md) to find each service guide.

![Framework tool design](architecture/theos-tools.png)

This diagram shows how tool groups fit into the framework.
It preserves earlier design names and planned delivery phases.
The tables below describe the current implementation.
Read the [runtime diagram](architecture.md#current-implementation) for service ownership.

Gmail and Calendar reads, Health summaries and export status, and Slack and GitHub MCP reads keep normalized results below 8 KiB inline. Larger results up to 1 MiB are staged under `/tmp/theos-results` and returned with a short summary and path. These files are temporary and are not copied into durable `/workspace` checkpoints. If staging is unavailable, the tool returns a bounded preview and asks for a narrower read. Use `run_command` with `cat`, `grep`, or `sed` to inspect selected sections.

The `truncated` field describes the returned response only. A complete staged response can still require provider pagination or further content ranges. Account tool descriptions explain continuation parameters and page-size limits. General agent instructions govern evidence coverage for the requested task.

## Technical illustrations

`illustrate` creates custom HTML/SVG visuals through the existing task sandbox. Request `design="visual"` for the visual reference guide and interactive comparison starter. Omit it for technical drawings. Both use the same checked publication path.
A call without arguments supplies its design guide. Preparation accepts a workspace path, title, and text description.
It runs the bundled layout checker with the sandbox's existing Python Playwright 1.64.0 and Chromium.
Four renders cover desktop and phone widths in both themes. The tool returns detected layout errors and queues screenshot inputs for model inspection.
Publication accepts only a review ID whose four images reached that conversation's model history. It delivers the exact checked document.
Browser chat uses an authenticated isolated frame. Telegram receives a PNG and a private browser link when configured.
The private catalog and attachment checkpoints retain the document, images, and review metadata.
There is no new dependency, database migration, separate model, or provider credential.
See [technical illustrations](runtime/technical-illustrations.md) for layout checks and their limits.

## CI coverage selection

`scripts/ci_policy.py` uses Git and the Python standard library to select container architectures.
It reads the GitHub event file and writes the matrix to `GITHUB_OUTPUT`.
Dev runs check build and deployment changes. Main runs check five architectures. Pi runs check ARM64.
Manual extended runs add IBM Z and RISC-V.
Missing Git comparison history retains ARM64 checks. The tagged release tests its image in a separate job.
This script adds no package dependency or model tool.

Source: [CI policy](../scripts/ci_policy.py) and [workflow](../.github/workflows/theos.yml).

## Pi activation recovery

`python3 scripts/deploy_rpi.py --recover --deploy-dir <directory>` recovers the existing activation journal under the deployment lock.
The release workflow calls it after failure or cancellation so recovery can finish independently of the interrupted activation process.
It leaves committed releases alone and uses the saved image pair and original volume for rollback.
Registry publication retries each unchanged local image at most three times before failing.
These operations use the existing Python standard library, Docker CLI, and GitHub Actions runner.

## Pi Docker image retention

`scripts/image_retention.py` observes Docker Compose containers every ten seconds.
It records project image IDs and service names in `~/.local/state/theos-image-retention/state.json`.
After all known services have remained healthy for two minutes, it removes replaced images that no container uses.
A service without a Docker health check must remain running for that window.
Theos also requires its deployment lock, committed image manifest, and absence of a pending activation.
FreshRSS and other Compose projects use the same observer without a deployment wrapper.
Unobserved candidate images, data volumes, backups, and installed application environments remain outside this policy.

Run `sh scripts/install_image_retention.sh` as the Docker operator to install and enable the user service.
The implementation uses Python's standard library, the Docker CLI, and systemd. It adds no package dependency or model tool.
Inspect the service with `systemctl --user status theos-image-retention.service` and its user journal.

## Telegram reply formatting

Telegram reply formatting uses `markdown-it-py` 4.x from the `server` extra.
The renderer converts Markdown into text and explicit Telegram message entities.
It uses UTF-16 offsets and splits long replies while retaining formatting.
Raw HTML remains literal text. Only HTTP, HTTPS, mail, and Telegram links become link entities.
Commands remain literal text. Approval reviews use labeled fields, formatted prose, and literal code.
Telegram uses one editable status per tool call and per compaction, with readable action names and tool icons.
Finished activities disappear. A final message shows elapsed time, call count, failed or uncertain outcomes, and successfully loaded skills.
The runtime counts parent and delegate activity before display queues can discard events.
Approval cards notify once and stay visible until a decision or expiry. Saved message references survive restarts.
Telegram decisions remove complete reviews immediately. Polling also removes reviews resolved elsewhere and retries failed cleanup every ten seconds.
If deletion fails, cleanup removes approval buttons while retaining references for another attempt.
SQLite retains approval snapshots, decisions, tool results, and conversation history.
Expandable quotes retain exact identifiers and raw price units. Long reviews retain complete details in splits or a file.
Zepto cart reviews show paise prices in rupees, while approval snapshots retain the original values.
This renderer adds no model tool.

Source: [Telegram formatter](../src/theos/transports/telegram/formatting.py).

## Telegram release check

`python -m theos.operations.telegram_check` uses HTTPX and the Python standard library.
The optional `--env-file` argument uses python-dotenv, already installed through Pydantic Settings.
The check calls Telegram's read-only `getMe` and `getWebhookInfo` methods with ten-second request timeouts.
It checks bot authentication and rejects active webhooks that prevent polling.
It sends no messages, reads no updates, and prints no credentials or remote error bodies.
The Pi release runs the check before stopping the worker and after activating the candidate.
An empty bot token disables the check. This operation adds no model tool or package dependency.

Source: [connection check](../src/theos/operations/telegram_check.py) and [release activation](../scripts/deploy_rpi.py).

## Terminal transport

The installed `theos` command uses the owned renderer, Rich, and Textual.
The `terminal` extra installs standalone application dependencies.
The smaller `client` extra installs HTTPX, Pydantic Settings, Rich, and Textual for deployed workspace access.
Connected mode reads only the server URL and token. Model SDKs and account credential encryption stay on the server.
Connected mode authenticates with the browser token and uses the deployment's shared conversations, tools, settings, usage, and approvals.
HTTP Server-Sent Events carry display events with nested delegate scope. They omit provider state and harness run results.
The client uses native Textual settings and usage dialogs and supported model and reasoning option menus.
It starts no local runtime, SQLite connection, scheduler, or Telegram poller.
Disconnects leave server work running. Requests and approval decisions have no automatic retry.
Standalone mode saves transcripts and metadata under a local `terminal:` owner.
That mode uses the existing file catalog, runtime tools, approval policy, and scheduler.
It adds no model tools.
Read the [terminal guide](terminal.md) for installation and controls.

Source: [terminal adapter](../src/theos/transports/terminal/session.py), [remote client](../src/theos/transports/terminal/remote.py), [authenticated routes](../src/theos/transports/terminal/routes.py), and [command lifecycle](../src/theos/transports/terminal/cli.py).

## Browser tools view

The browser frontend uses Next.js 16.4.2, React 19.3.1, and React DOM 19.3.1 on Node.js 24.18.0.
Its OpenUI renderer uses `@openuidev/react-lang` 1.0.1 and Zod 4.6.7. `web/src/openui/library.js` defines the component schema and React renderers. `npm run openui:generate` writes the matching system prompt, JSON schema, and version manifest to `src/theos/prompts/openui/`. CI checks that these files match the library.
The `server-only` 0.0.1 marker prevents private proxy code from entering a client component.
FastAPI runs as a separate API service. Native HTML details controls retain the existing tools view.
React components define the page structure. Browser modules retain streaming, charts, menus, voice, and glass effects.
Focus uses the existing React controls, theme tokens, and SVG icon set. The notification inbox uses SQLite and the authenticated browser API.
Browser chat turns use the generated OpenUI prompt and library. `TheosAnswer` requires a visible `AnswerSummary`; optional components show summary facts, evidence, status notes, and a reminder draft. The renderer never displays raw OpenUI source. It enables actions only after a complete parse with no errors, unresolved references, or orphaned statements. Invalid output retains a complete summary when available. The user can request a text explanation of the selected answer without replaying tools.
The reminder form submits only after a user action. The server validates the fields and sends them to the existing `schedule_reminder` tool through the normal runtime and approval policy. OpenUI adds no model tool and performs no write during rendering.
The mounted controller releases requests, event listeners, observers, timers, and audio resources on unmount.
The Next.js server uses Undici 8.12.3 to forward authenticated API requests without buffering streamed replies.
Its upstream client disables header and body idle timeouts for long model calls and retains disconnect cancellation.
API routes bypass Next.js Proxy body cloning, so multipart uploads retain the API's configured size limit.
It validates mutation origins and never forwards browser Authorization headers or unrelated cookies.
Cookie sign-ins require the private frontend service credential when configured.
The service uses revocable session fingerprints, absolute and idle expiry, token-rotation invalidation, and persistent login throttling.
The frontend adds a per-response CSP nonce without permitting arbitrary inline scripts.
It reads the current conversation's runtime registry without executing tools.
The view shows tool descriptions, input schemas, and approval requirements.
Chat shows collapsible tool calls and model reasoning summaries when available.
SQLite usage records supply owner totals and administrator cost breakdowns.
`/api/activity` uses the browser token to scope charts and totals to one owner.
`/api/dashboard` requires administrator access and includes all users and transports.
Administrator usage responses exclude conversation titles and message history.
Message footers use provider output-token usage, streaming estimates, and elapsed generation time.
The application saves UTC timestamps and durations in history JSON through `storage/messages.py`.
Native browser timers and Intl formatters supply live updates and local timestamps.

Next.js bundles [Marked](https://marked.js.org/) 18.1.0 and [DOMPurify](https://github.com/cure53/DOMPurify) 3.4.18 into locally served chunks.
The npm lockfile records package integrity. The [vendor manifest](browser-vendor-provenance.json) retains dependency sources and earlier asset hashes.
Prettier 3.6.2 and Playwright 1.64.1 are development dependencies. They add no model tools.

The browser uses Tailwind CSS 4.3.5 through `@tailwindcss/postcss` 4.3.5 and PostCSS 8.5.33 for new shared controls.
The Tailwind import omits Preflight so existing layouts keep their browser defaults.
The [shadcn/ui](https://ui.shadcn.com/docs/installation/next) CLI 4.23.0 generated local Button and Select components.
They use Radix Select 2.4.1, Radix Slot 1.5.0, and class-variance-authority 0.7.1.
Their class helper uses clsx 2.1.1 and tailwind-merge 3.7.0.
Lucide React 0.575.0 supplies browser control icons. Motion 14.14.0 animates the notification undo message.
Existing theme tokens, glass optics, and native dialogs remain in the browser UI.

The shared viewport hook uses native `VisualViewport` events and animation frames to fit the iPhone keyboard area.
The application frame follows viewport height and vertical offset. Native dialogs use the same bounds in the browser top layer.
Source: [viewport hook](../web/src/hooks/useVisualViewport.js) and [layout styles](../web/src/app/globals.css).

Library version 7 adds optional editorial treatments to `AnswerSummary`, `ChartFocus` for measured observations and named comparison lines, and `CompositionChart` to inspect totals and their additive components. Saved earlier versions remain readable.
OpenUI visual components use React, native SVG, the existing theme tokens, and the shared glass picker. They add no chart dependency or service.
OpenUI evidence cards use search-provided thumbnails and logos. The authenticated Next.js image route uses the existing Undici client and Node DNS.
It discovers source icons, validates public socket addresses and redirects, and bounds downloads and its memory cache. No image service or dependency is added.
The registered library includes metric grids, bar and line charts, donut charts, progress rings, tables, evidence, notices, and reminder forms.
`web/src/openui/library.js` generates the model prompt and schema. `web/src/openui/visuals.js` supplies the registered visual components.
Library version 3 adds `CalendarAgenda`, `CalendarEventCard`, and `CalendarAvailability`. Versions 1 and 2 remain renderable.
`CalendarEvent`, `CalendarInterval`, and `CalendarBusyCalendar` supply their source data through the same registered schema.
`web/src/openui/calendar.js` renders these views. `calendar-data.js` uses native `Intl` and date functions for grouping and interval calculations.
The components add no dependency, model tool, form action, or database migration.
Availability comes from `calendar_free_busy`. Failed reads stay unknown. All-day dates retain their exclusive end and timed events retain explicit offsets.
Calendar event reads include source-provided meeting links and video conference entry points. The browser rejects unsafe link protocols and embedded credentials.
The renderer treats raw HTML as text and removes unsafe links from generated markup.

Library version 4 adds `TrendCard`, `ComparisonCard`, `StatusBreakdown`, `CardRow`, `ProcessDiagram`, and `LeverExplainer`.
The compact `CalendarAvailability` layout shows the longest confirmed free block within the checked range.
`web/src/openui/rich-cards.js` uses React, native range inputs, and SVG. Process stages use four new local SVG icons and native buttons.
Chart selection and lesson controls run in the browser. These cards add no dependency or model tool.

Library version 5 adds `RelationshipDiagram` for labeled connections and `ScenarioExplorer` for calculated cases.
`web/src/openui/explainers.js` uses React state and native buttons for selection.
The browser accepts only built-in icons. An unknown icon uses a default.

Native SVG, ResizeObserver, and HTML data tables supply responsive dashboard charts.
`transports/browser/activity.py` aggregates usage and tool-start records for bounded UTC periods.
Personal queries use the authenticated owner. Administrator queries cover the workspace.

Web Audio MediaStreamAudioSourceNode and AnalyserNode measure microphone RMS volume for the accent recording glow.
The same smoothed level controls the height and opacity of three SVG waves along the bottom edge.
CSS supplies their alternating motion. Recording cleanup stops motion and clears both visual meters.
Reduced motion retains static feedback. Unsupported audio analyzers retain the recording animation without volume modulation.
These UI features add no Python dependency or model tool.

Browser commands use the existing authenticated conversation APIs.
Native HTML dialogs supply Settings, command help, and usage cards. Native SVG supplies the settings and sidebar icons.
These controls add no runtime dependency. Settings saves model, reasoning, generation, and voice choices together.
The owned `selects.js` module presents model, reasoning, and chart-period choices through keyboard-controlled glass listboxes.
The Popover API places these menus above the dialog's scroll frame, with bounded height and matching field widths.
Native select elements retain values, model-specific reasoning choices, and validation. Browsers without popovers retain native menus.
All dropdowns separate option rows by 4px and draw focus rings inside each row.
Picker focus scrolls only the option list, without moving the settings pane.
The composer uses native HTML, CSS Grid, and SVG for its plus menu and expanding input.
An eight-second browser timer rotates idle placeholders without changing drafts or focused fields.
Voice activity takes priority over idle prompts. The composer keeps accessible status feedback inside its frame.
CSS backdrop filters and translucent theme tokens supply frosted surfaces with solid fallbacks.
The visual treatment follows [Apple's Liquid Glass guidance](https://developer.apple.com/videos/play/wwdc2025/219/) for quiet content and floating navigation surfaces.
The owned `glass.js` module separates the optical layer from text and controls.
The composer, dialogs, and workspace services use this material.
Dynamic panel refreshes release detached optical filters and observers.
Desktop mouse movement controls the hover tint. Touch input retains press feedback.
Canvas creates a cached rounded-edge displacement map when a pane changes size.
Chromium applies this map through SVG `feImage`, `feDisplacementMap`, and CSS backdrop filters.
Other browsers retain CSS blur, transparent fills, inset edges, and shadows.
CSS animates edge highlights on entry. Pointer events update the local light position through requestAnimationFrame.
Dialog content scrolls inside a fixed optical frame.
Child controls use simple fills instead of additional glass layers.
The mode picker uses an upward CSS animation, adjacent SVG icons, and keyboard-controlled listbox options.
ResizeObserver reserves scroll space for the floating composer and approval cards.
It also bounds command and plus menus to the available screen height.
Safe-area insets and the VisualViewport resize event keep controls within the available screen.
The browser skips viewport sizing during pinch zoom and respects reduced-motion and reduced-transparency preferences.
These changes add no package dependency or model tool.
The owned `charts.js` module renders request bars, cost lines, and model and tool rankings through SVG and HTML.
Arrow keys, Home, and End select UTC days. Tap and hover update the visible value panel.
Cost paths stop at unknown prices. Data disclosures retain exact source values and all ranking rows.
Generation controls use Pydantic validation and SQLite migration 006.
Automatic titles use bounded, tool-free requests to the selected model and SQLite migration 007.
Their token usage is included in the conversation cost.
OpenRouter aliases and parameter support live in [the model catalog](../src/theos/runtime/model_catalog.py).
Microphone input uses browser MediaRecorder and the existing transcription client.
Speech playback uses the existing Kokoro client and authenticated file catalog.
The [OpenRouter adapter](../src/theos/runtime/openrouter.py) retains streamed reasoning, signed reasoning blocks, and provider-reported costs.
Runtime settings prefer low latency and minimum throughput among eligible endpoints.
Endpoint preferences apply to all model paths and preserve explicit request constraints.
`scripts/check_provider_latency.py` compares routes with synthetic records and a tool schema that never executes.
The probe uses existing OpenAI, HTTPX, and tracing dependencies. It writes no production conversation records.
It enforces `provider.zdr=true` for every OpenRouter request, including delegated research, compaction, and titles.
This uses the existing OpenAI SDK and adds no dependency or model tool.

Source: [browser API](../src/theos/transports/browser/app.py), [React workspace state](../web/src/state/WorkspaceContext.jsx), and [message components](../web/src/components/Messages.jsx).

## Browser password authentication

FastAPI accepts passwords only through browser authentication routes.
`zxcvbn` supplies its bundled common-password list; no strength score is required.
Python `hashlib.scrypt` derives salted password and recovery-phrase hashes.
AnyIO runs one password check at a time outside the API event loop.
SQLite migration 017 adds password hashes and browser session metadata.
Migration 022 supplies case-insensitive usernames; owners and saved data remain unchanged.
Migration 025 adds optional, hashed recovery phrases.
Python `secrets.choice` selects eight words from the bundled EFF Short Wordlist #1, excluding its hyphenated entry.
The source file is unchanged; attribution and its CC BY 4.0 license are in `storage/eff-wordlist-attribution.md`.
No network or model call is used to generate or verify a phrase.
`POST /api/auth/recovery` and `DELETE /api/auth/recovery` require an authenticated browser and its current password.
`POST /api/auth/recovery/reset` verifies the phrase, replaces the password and phrase atomically,
and revokes every browser session for that owner. It does not issue a session.
Recovery and password sign-in share persistent limits by source and resolved account.
Telegram `/password` reuses the existing browser confirmation flow.

## Browser connections

Native HTML controls in chat and Connections, plus authenticated FastAPI routes, expose account consent, setup status, cancellation, and disconnection.
OAuth return destinations bind to the exact consent state and originating owner and conversation.
Telegram authorization ends with instructions to return to the private chat.
Google uses the existing HTTPX OAuth client, PKCE, and encrypted SQLite credentials.
Zepto uses the existing MCP OAuth client and owner-bound return handoff.
The view also reports optional service configuration without secrets.
Composer `@` suggestions use these same owner-bound connection statuses.
Mentions remain user text and do not grant tool access or approve actions.
Provider icons are local assets. The [provider manifest](browser-provider-provenance.json) records their sources and hashes.
These controls add no Python dependency. The `connect_account` tool offers the configured accounts in a private conversation before authorization.
It returns native setup guidance or a first-party link to the originating browser conversation. Authorization begins only when the user selects Connect.
Configured sandbox tools work in browser conversations without execution approval prompts.

Source: [connection routes](../src/theos/transports/browser/connections.py), [account access](../src/theos/storage/account_access.py), and [React connection controls](../web/src/components/Connections.jsx).

## Preferences

SQLite. The timezone uses the Python zoneinfo database.
Telegram `/start` and browser chat offer optional name and timezone questions.
Profile changes require confirmation. City selection uses Python `zoneinfo`; ambiguous choices remain explicit.
`GET /api/journey` and revision-checked `POST /api/journey` share owner-scoped SQLite progress and pending requests.
Telegram `/settings`, `/model`, and `/reasoning` expose editable menus. Their saved actions bind to owner, message, flow, revision, and expiry.
Menu state uses SQLite records and Python `contextvars`, `time`, and `uuid`. No new dependency is required.
The saved display name enters owner-scoped model context on each turn.
`/skip` defers the current profile question. Start chatting defers the remaining setup. Saved profile values remain available.
The transport uses SQLite enrollment records to enforce a maximum of 50 Telegram users.
An optional `AGENT_TELEGRAM_ACCESS_CODE` protects registration and later access through SQL authorization records.
The transport uses Python hashlib and hmac to verify codes and store fingerprints.
Completed users can connect private accounts without a manual sender allowlist.
This setup uses no model tool or additional service dependency.

Source: [service tools](../src/theos/services/preferences/tools.py), [journey state](../src/theos/services/journeys.py), and [Telegram menus](../src/theos/transports/telegram/menus.py).
See [Telegram onboarding](telegram-setup.md#user-onboarding-and-limit) for the transport flow.

Telegram-confirmed browser access uses existing FastAPI, HTTPX, SQLite, hashlib, and secrets dependencies.
`AGENT_WEB_URL` supplies the validated deployment origin.
Private Telegram approval binds a single-use invitation to a browser cookie before credential issuance.
SQLite stores only credential hashes. Session cookies are HttpOnly and SameSite Strict, with Secure enabled on HTTPS.
Cookie mutations require a custom same-origin request header and reject foreign origins.
Personal access tokens retain the existing bearer-token login interface.
This flow adds no model tool and makes no encryption decision.

Source: [credential storage](../src/theos/storage/browser_access.py), [browser sign-in](../src/theos/transports/browser/auth.py), and [Telegram web access](../src/theos/transports/telegram/web_access.py).
The cookie controls follow [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

| Callable | Action |
| --- | --- |
| `set_preference` | Set your timezone, calorie goal, display name, or instruction override. |
| `get_preferences` | Read your preferences and instruction override. |
| `connect_account` | Offer native setup for a configured account in the current private conversation. It does not accept an owner or credentials. |

## Private nudges

[Owner controls and source limits](nudges.md) use the [nudge service](../src/theos/services/nudges/), SQLite, asyncio, zoneinfo, Pydantic, the configured runtime model and existing calendar, Gmail, Slack, GitHub, Health and personal records integrations.
The scheduler runs one bounded review worker with no agent tools. Slack uses only `slack_search_public`. Calendar uses primary free/busy and events. Gmail uses list and metadata reads.
The authenticated browser uses `GET` and `PUT /api/nudges` and `POST /api/nudges/feedback`. Telegram uses `/nudges` and private feedback buttons.
No model tool can enable the worker or add sources.

## Reminders

SQLite and croniter. The application scheduler delivers saved occurrences.

Source: [service tools](../src/theos/services/reminders/tools.py).

| Callable | Action |
| --- | --- |
| `schedule_reminder` | Schedule a reminder. Recurrence uses five-field cron in your timezone. Opted-in users can request phone delivery. |
| `list_reminders` | List your pending reminders and their delivery status. |
| `cancel_reminder` | Cancel one of your reminders. |

### Immediate calls

`call_user(message)` queues a call to the current owner's configured recipient and plays up to 360 characters.
Only complete, enabled calling configuration and a verified, activated private account expose this tool.
Users connect their Telegram account and confirm a test call during optional onboarding.
The operator's existing explicit recipient mappings remain supported.
No caller number, recipient ID, or service credential appears in the tool input.
Without calling configuration, reminder discovery offers only message delivery.
Missing calling values leave ordinary tools available. Invalid provided values remain configuration errors.
The worker rechecks access, preserves a written notification, and never redials uncertain attempts.

### Direct phone calls

HTTPX sends bounded MP3 audio to the separate private Telegram calling gateway.
The gateway uses Telethon 1.46.0, PyTgCalls 3.0.1, NTgCalls 3.0.7, and host FFmpeg.
A dedicated regular Telegram account starts private calls. The existing bot continues message delivery.
The gateway retains the private account session and call IDs outside the assistant container.
It rejects incoming calls and never opens the host's microphone or camera.

SQLite migrations 019 and 020 save one call attempt with its source reminder or approval and selected provider.
Migration 021 saves each owner's verified recipient, test call, and reminder and approval choices.
The scheduler rechecks the owner and source before dialing. Approval calls wait two minutes and use a generic alert by default.
Only activated private accounts can request call delivery. Users who enable reminder calls receive phone delivery by default.
All other reminders retain message delivery. Disconnection and preference changes stop queued calls before dialing.
The immediate call tool and due reminders use the same worker. Read the [Telegram setup guide](../calling/README.md).

The optional Twilio adapter calls Programmable Voice and serves expiring media through the existing frontend.
Enable only one provider. Provider changes do not redirect already queued calls.
Read the [carrier setup guide](files-and-voice.md#direct-phone-calls).

Source: [call delivery](../src/theos/services/phone_calls.py), [calling gateway](../calling/src/theos_calling/server.py),
[Telegram calls](https://core.telegram.org/api/calls), [PyTgCalls](https://github.com/pytgcalls/pytgcalls),
and [Twilio call API](https://www.twilio.com/docs/voice/api/call-resource).

### Freeform two-way calls

Two-way calling is disabled by default. Release 1.6.7 includes this conversation flow.
The application flag is `AGENT_TELEGRAM_CALLS__TWO_WAY`. The native gateway flag is `AGENT_CALLING_TWO_WAY`.
The earlier `SPOKEN_APPROVALS` flags enable the same loop for compatibility.
The existing transcription endpoint must also be configured. No new tool or provider credential is required.
Production uses the persistent Pi user service `theos-calling.service` at `http://100.68.21.29:8882`.
Telegram bot messaging stays inside the main Theos API container on the Pi.

All call kinds accept freeform voice, follow-up questions, and multiple replies on the existing Telegram call.
The configured model routes natural intent through OpenAI Responses. It has no tools during intent classification.
Ordinary requests use the normal Theos runtime and tools, with `call_user` removed to prevent nested calls.
Pending approval questions use only the saved review. Other tasks and changes wait until that request is resolved.
An explicit decision requires the complete spoken review and a verbatim whole-utterance authorization quote.
The review prompt must fit 600 characters. Long, HTML, or opaque reviews retain the application review path.
Silence, questions, conditions, unrelated words, and ending the call leave the approval pending.

The call lasts up to five minutes and twenty responses. Each utterance lasts up to thirty seconds.
Thirty seconds without speech ends the call. Capture starts after playback and stops before transcription.
Incoming mono, 48 kHz, signed 16-bit PCM stays in memory and reaches only the authenticated application.
Raw response audio never enters the file catalog, R2, or model history.
Migration 023 stores private utterance transcripts, replies, digests, intent, and exact approval bindings.
Normal voice requests also enter the existing conversation history.

The application rechecks ownership, access, recipient, provider preview, saved action fields, and expiry before resuming the existing tool call.
The decision, voice outcome, and written notice commit together. Existing execution-time approval checks still apply.
Changed or expired actions cannot use the spoken grant. Duplicate responses never repeat an action.
Feedback continues the existing call or ends it when requested. A missing call cannot reconnect for feedback.
Interrupted processing remains uncertain and is never replayed automatically.

Source: [call conversations](../src/theos/services/call_conversations.py), [intent classification](../src/theos/services/call_intent.py),
[approval binding](../src/theos/services/spoken_approvals.py), and [incoming audio](../calling/src/theos_calling/audio_input.py).

## Meals

SQLite and Pydantic. Connected Google Health accounts receive durable export jobs.

Source: [service tools](../src/theos/services/meals/tools.py).

| Callable | Action |
| --- | --- |
| `log_meal` | Save a meal with calories, nutrients, and the time you ate it. |
| `edit_meal` | Replace a saved meal and queue its nutrition export. |
| `delete_meal` | Delete a meal and queue deletion of its exported nutrition record. |
| `get_calorie_summary` | List meals and nutrient totals for a day in your timezone. |

## Training

SQLite and Pydantic. Program versions preserve the meaning of past workouts.

Source: [service tools](../src/theos/services/training/tools.py).

| Callable | Action |
| --- | --- |
| `set_training_program` | Save a rotating program with resistance, cardio, recovery, and rest days. |
| `get_todays_training` | Read today's prescription, deload state, and last comparable workout. |
| `advance_training_cycle` | Advance the training program by one day, including its week counter. |
| `log_training` | Save training results, per-set details, metrics, and completion status. |
| `get_training_history` | List comparable workouts by cycle day, session type, or exercise. |
| `delete_workout` | Delete one of your saved workouts. |
| `update_training_metrics` | Record a training metric with an explicit unit and measurement time. |
| `get_training_metrics` | List your training metrics and measurement history. |

## Custom Tables

A separate SQLite database per owner. Queries use bound parameters and an authorizer.

Source: [service tools](../src/theos/services/custom_tables/tools.py).

| Callable | Action |
| --- | --- |
| `create_custom_table` | Create a table in your private database. |
| `delete_custom_table` | Delete a table and its rows after confirmation. |
| `create_query_template` | Save one SELECT, INSERT, UPDATE, or DELETE statement with named parameters. |
| `execute_query_template` | Run a saved query with bound parameters in your private database. |
| `list_custom_tables_and_templates` | List your tables and saved query templates. |

## Memory

HTTPX and the configured Mem0 OSS REST endpoint. Mem0 Platform needs an adapter.
Returned records require matching owner metadata. The OSS API key does not bind `user_id` to its dashboard user.

Source: [service tools](../src/theos/services/memory/tools.py).

| Callable | Action |
| --- | --- |
| `save_memory` | Save information that the user explicitly wants to remember. |
| `search_memory` | Search your saved memories. |
| `get_all_memories` | List your saved memories. |
| `get_memory` | Read one of your saved memories. |
| `update_memory` | Replace one of your saved memories. |
| `delete_memory` | Delete one of your saved memories. |

## Search

HTTPX with Exa, then Brave when configured. At least one search key is required.

Source: [service tools](../src/theos/services/search/tools.py).

| Callable | Action |
| --- | --- |
| `web_search` | Search with Exa. Use Brave if Exa fails or is not configured. |

## Weather

HTTPX with the Open-Meteo geocoding and forecast APIs.

Source: [service tools](../src/theos/services/weather/tools.py).

| Callable | Action |
| --- | --- |
| `get_weather` | Get current weather and a daily forecast for a place. |

## Skills

An operator-controlled directory. Resource reads cannot escape the selected skill directory.

Source: [service tools](../src/theos/services/skills/tools.py).

| Callable | Action |
| --- | --- |
| `list_skills` | List the skill instructions installed by the operator. |
| `load_skill` | Read a skill or a resource inside its directory. |

The Pi uses `/home/neuron/.agents/skills` as its shared skill directory.
Theos mounts that same directory read-only at `/skills` with `AGENT_SKILLS_DIR=/skills`.
The operator sets `THEOS_SHARED_SKILLS_DIR=/home/neuron/.agents/skills` and installs `compose.skills.yaml` in the deployment directory.
The deployment script retains this mount during release and rollback.
Manual Compose commands must include the shared-skills file explicitly.
Host skill updates appear without a copy or application restart.
The runtime includes installed skill descriptions and requires purpose-based skill selection before work.
It supplies report-style and format instructions automatically for document requests, with explicit user formats taking precedence.
The [skills.sh CLI](https://skills.sh/docs) installed code review, Papers with Code, arXiv, Hugging Face papers, DOCX, XLSX, and PDF skills.
It runs through a temporary Node 22 runtime because the Pi's system Node 20 is incompatible with `skills@1.7.2`.
Source licenses, installation metadata, hashes, and local corrections remain with the installation.

The local [report style](../skills/report-style/SKILL.md) supplies the default appearance for new PDF and DOCX reports.
The [style updater](../scripts/apply_skill_styles.py) adds its policy to the upstream DOCX and PDF instructions.
The policy preserves explicit user styles and existing document formats during edits.
See [shared skill maintenance](../skills/README.md) for installation and updates.

| Report helper | Dependencies |
| --- | --- |
| `theos-report` / `build_doc.py` | Python 3.14, Markdown, Chrome or Chromium, bundled Space Grotesk and local DejaVu Sans Mono fonts |
| `build_docx.py` | python-docx, Markdown, Beautiful Soup, Playwright, Chrome or Chromium |
| Numeric report charts | Matplotlib with headless Agg, bundled Space Grotesk, SVG text paths, and embedded TrueType fonts in PDF |
| PDF and OCR skills | pypdf, pdfplumber, reportlab, pdf2image, pytesseract, Poppler, and Tesseract |
| DOCX and XLSX skills | npm `docx`, Pandoc, openpyxl, pandas, markitdown, and LibreOffice Writer/Calc |
| Paper skills | `arxiv` Python package and the pinned `pwc` command |
| Browser tool | Node.js 24, `agent-browser`, and Chromium |

The shared runtime image installs these dependencies and contains the report style files at `/opt/theos/report-style`.
Other skills still supply their own scripts and text resources when loaded.

Paper research uses the official `pwc-cli` skill first, with arXiv and Hugging Face as supplemental sources.
The Pi has `pwc 0.4.3` in an isolated Python environment.
Live search and metadata retrieval passed against the public catalog.
The shared runtime image also installs the pinned `pwc` CLI for remote research work.

On 2026-10-11, the Pi's deployed loader listed eight skills and read every instruction file.
A temporary host-file change appeared through `load_skill` without a restart.
The container mount is read-only.
It also read the report scripts, stylesheet, JavaScript, and diagram references.
Local PDF and DOCX samples rendered successfully and passed page inspection.
Those samples do not verify remote document execution or transport delivery.

## Files

The runtime owns the private catalog, input transfers, workspace checkpoints, and R2 replication.
The model uses ordinary paths under `/workspace`. Shell commands list, read, write, and delete task files.
Selected uploads and Gmail attachments enter the conversation workspace automatically.
Changed files receive immutable checkpoint versions. Replication runs in the background and retries without repeating commands.
The same worker uploads catalog files and verifies remote checksums before removing local file contents.
Completed file reads use R2 without a persistent disk cache. Pending transfers remain local.
New image history stores catalog references. Model and browser reads resolve the images in memory.
The collector uses a small local checkpoint reference index after snapshot contents leave the host.
Deleting a workspace file removes it from the current manifest. Retained checkpoints and response attachments preserve their recorded versions.
The runtime keeps three recent recovery checkpoints per session by default. It also protects the current workspace, both recovery pointers, and uncertain remote publications.
A periodic collector retires unreferenced workspace versions, orphaned attachment snapshots, and superseded checkpoints after a one-hour grace period.
New checkpoints list current file sources rather than every historical workspace version. Legacy checkpoints keep their original references until retention releases them.
Helper copies from `delegate_tasks` follow the same count, three per session by default. Each helper save retires older copies at once.
Checkpoints do not keep helper copies, including legacy checkpoints that list them.
Deletion records survive restarts and partial R2 failures. A recreated blob waits for an old deletion before its replacement upload.
Local-only deployments run the same retention policy. Active turns and sessions awaiting remote-recovery review defer collection.
Research evidence, browser credentials, and uploaded-file catalog entries remain outside this collector.
The [storage settings](base-infra/environment-variables.md) configure the checkpoint count, scan interval, and grace period.

`attach_file(path)` captures a file version and emits a response attachment through the existing transport adapters.
Its bytes and metadata enter the session checkpoint journal. Remote recovery restores the same attachment ID.
Image inspection through `run_command.inspect_images` supplies model image inputs without sending an attachment to the user.
The internal catalog retains owner checks. The model has no archive, restore, transfer, or catalog-management tools.

Source: [workspace hooks](../src/theos/services/sandbox/workspace.py), [file catalog](../src/theos/services/files/catalog.py), [checkpoints](../src/theos/services/files/checkpoints.py), and [retention](../src/theos/services/files/retention.py).

Full backups use the existing Boto3 dependency to include indexed remote objects through temporary staging.
Pi deployment uploads completed archives to R2 and verifies their contents before removing local archives.
No new dependency or private configuration value is required.

## Voice

HTTPX with configured transcription and Kokoro endpoints. Generated audio enters the private file catalog.

The [speech hosting guide](speech-hosting.md) covers separate Docker and native deployments.
Docker uses Speaches with faster-whisper and Kokoro-FastAPI CPU images.
Native Apple Silicon uses MLX Whisper and Kokoro-FastAPI through PyTorch MPS, with uv, FFmpeg, and espeak-ng.
Hosted transcription uses a compatible multipart API with bearer authentication.
The speech client fixes the model to `kokoro` and sends the configured voice and speed.
Its defaults are 70% Michael, 30% George, and speed `0.9`.
It sends an optional bearer key from `AGENT_KOKORO_KEY`.
The separate [speech gateway](../speech/README.md) applies the selected subtle robotic effect with
Pedalboard, NumPy, SciPy, SoundFile, pyloudnorm, and FFmpeg.
FastAPI and HTTPX serve its authenticated endpoint. Its own `uv.lock` pins Python dependencies.
These dependencies are not installed in the assistant or Pi image.
The separate [MLX transcription service](../transcription/README.md) uses `mlx-whisper==0.4.3`, MLX Metal, NumPy, FFmpeg, FastAPI, and Uvicorn.
Its `uv.lock` pins Python dependencies. The selected Large v3 Turbo model revision is `a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb`.
It requires a bearer key and loads the model before readiness. The native login agent uses port `8002`.
Generic hosted speech APIs still require a compatible adapter.
Before synthesis, the runtime makes one tool-free model call to prepare expressive spoken wording.
It retains normal provider privacy controls, usage accounting, owner checks, and the original displayed reply.
Preparation failure stops synthesis instead of returning a plain-text fallback.

Source: [service tools](../src/theos/services/voice/tools.py).

| Callable | Action |
| --- | --- |
| `send_text_to_speech` | Generate speech with Kokoro and deliver it as a file. |
| `transcribe_file` | Transcribe an uploaded audio file. |

## Sandbox

The OpenSandbox Python SDK executes commands. Browser commands require `agent-browser` and Chromium inside the remote image.

The Mac mini uses OpenSandbox server `1.1.1` with configuration and state on the external SSD.
It uses the `code-interpreter:v1.1.0` and `execd:v1.1.0` images from the `opensandbox` registry namespace.
The interpreter requires `/opt/code-interpreter/code-interpreter.sh` as its entrypoint.
Theos supplies this entrypoint when creating a sandbox. See [sandbox deployment](sandbox.md#operator-deployment).

Source: [service tools](../src/theos/services/sandbox/tools.py).

`AGENT_SANDBOX__USE_SERVER_PROXY=true` routes SDK execution and file requests through the OpenSandbox server.
This uses the existing SDK and lets remote clients connect without access to container ports.

| Callable | Action |
| --- | --- |
| `run_command(command?, timeout=60, inspect_images?)` | Execute shell or Python commands, inspect files, or run standalone browser commands. Image paths supply pixels to the next model request. |
| `attach_file(path)` | Attach the current file version to the response. |
| `request_browser_control(reason)` | Pause browser automation and ask the user to sign in or interact with the current page. |

An image-only command call can omit `command`. Inspection errors remain separate from a completed command result.
`history_read` and `history_search` retain their existing behavior.
The runtime does not register the previous file, Python-kernel, image-view, or browser-wrapper tools.

Standalone `agent-browser` commands route to a separate sandbox for the authenticated owner.
Conversations use distinct tabs. An owner lock serializes browser commands and manual sign-in actions.
Screenshots, PDFs, and explicit downloads copy to the requested task workspace path.
Browser uploads read a selected workspace file. Profile and connection flags remain runtime-owned.
Shell pipes and compound browser commands require separate calls.

The chat browser panel uses agent-browser 0.38.1's native WebSocket screencast and input protocol.
`services/sandbox/stream-relay.mjs` runs in the owner sandbox using Node's built-in HTTP server and WebSocket client.
`services/sandbox/streaming.py` uses existing HTTPX and the OpenSandbox endpoint headers to receive frames and send input.
The authenticated frontend proxy carries SSE frames and private input POST requests. Browser command endpoints remain internal.
The viewer returns native frame acknowledgements after rendering, with a 15 FPS cap and one frame in flight.
Viewing permits acknowledgements only. Native mouse, keyboard, and touch input require current human control.
CDP character events carry one Unicode character each. The relay splits pasted text, and the API supplies virtual key codes for navigation keys.
Tab changes invalidate existing viewers and discard cached frames from before selection. Displayed URLs omit credentials, query parameters, and fragments.
The owner has at most four viewers. Each stream renews authentication at least once a minute.
Take control waits for an active browser action and prevents queued automation from starting.
An owner-scoped control revision persists in the existing records table. It rejects stale inputs and previously planned model commands after a handoff.
Resume Theos saves the profile and starts a fresh turn that must inspect the current page.
Private input and streamed frames stay outside model tool traces and conversation history.
Closing the panel retains human control. Hidden pages disconnect their stream.
A private Telegram task receives an **Open browser** Mini App button for its tab. **Resume Theos** queues continuation and delivery to the same Telegram chat.
Owner and private-channel checks apply to every preview and control request.

The Telegram Mini App reuses this stream on `/mini/browser`. It loads the official `https://telegram.org/js/telegram-web-app.js` SDK on that page only.
Launch verification uses Python's standard `hmac`, `hashlib`, and query parsing. No extra package is added.
The dedicated Mini App API issues hashed, expiring task capabilities and rechecks existing Telegram enrollment.
`BrowserContinuations` stores single-claim resume jobs in existing owner records and delivers through the normal Telegram renderer.
The website profile and encrypted cookie backup remain in the existing sandbox browser service.

Protocol reference: [agent-browser streaming](https://agent-browser.dev/streaming). No new application or sandbox package is required.

Connections lists domains with saved cookies or storage and supports deletion with confirmation.
These entries do not verify an active login. Only domain names leave encrypted browser state for this inventory.
Website deletion uses the existing sandbox Playwright 1.64.0 and Chromium's local debugging connection.
It clears cookies, local storage, IndexedDB, and other origin storage for the selected domain and subdomains.
Matching open tabs navigate to a blank page before deletion. Other websites retain their data.
The debugging connection stays inside the browser sandbox. No application package dependency was added.

The browser profile remains outside task workspaces. It includes cookies, local storage, IndexedDB, and other profile files.
The runtime captures live authentication state and briefly pauses browser writers to snapshot profile files with their SQLite journals.
A separate watchdog resumes the browser if capture fails or its process exits.
The application encrypts snapshots with Fernet before SQLite storage. The generated `browser.key` stays in the private application data directory.
Stopped-application backups include that key. Forget all browser data deletes the owner's saved profile and active browser.
Expired browser sandboxes restore their last saved profile before new work.

Source: [managed browser](../src/theos/services/sandbox/browser.py), [browser control](../src/theos/services/sandbox/control.py), [website deletion](../src/theos/services/sandbox/site_data.py), and [private routes](../src/theos/transports/browser/managed_browser.py).

Binary file reads use bounded HTTP byte ranges for delivery, image inspection, and workspace checkpoints.
The SDK's line-based limits must not handle binary files because they can alter line endings.

## Account connection setup

Shared account setup uses owner-scoped records through `services/account_setup.py`.
`GET /api/connections` includes optional onboarding and per-account setup states.
`POST /api/connections/onboarding` saves optional profile edits and completes setup.
`POST /api/connections/{service}/cancel` cancels pending consent without disconnecting the previous account.
The existing connect and disconnect routes retain owner checks. OAuth callbacks return only to the fixed Connections route.

Telegram account setup uses native Bot API URL buttons and callback controls through `transports/telegram/connections.py`.
`/connections` reopens the account list after onboarding.
Zepto's **Paste return link** button uses `ForceReply` with an input placeholder.
Owner-scoped `telegram_connections` records retain only recent prompt message IDs.
Prompt replies are encrypted before inbox storage and never reach the model.
The existing services still own OAuth state validation, token storage, cancellation, and verification.
No new package or proxy service is required.

## Gmail

HTTPX, Google OAuth, and encrypted owner tokens. Tools require a browser or private Telegram conversation.

Source: [service tools](../src/theos/services/gmail/tools.py).

| Callable | Action |
| --- | --- |
| `gmail_connect` | Create a Google authorization link for your Gmail account. |
| `gmail_disconnect` | Disconnect your Gmail account and revoke its grant. |
| `gmail_search_messages(query, page_token?, max_results=10)` | Return up to 25 message headers and short snippets outside Spam and Trash. Pass `next_page_token` to continue. |
| `gmail_get_message(message_id, body_offset=0, body_limit=4000, include_body=true, include_quoted=false)` | Read one bounded body range and attachment metadata; use `next_body_offset` to continue or `include_quoted=true` to include quoted replies. Attachment contents stay out of the result. |
| `gmail_get_thread(thread_id, message_limit=10)` | Return recent thread headers; fetch a selected message by ID for its body. |
| `gmail_download_attachment(message_id, attachment_id)` | Download one selected attachment after reviewing its metadata; use its returned workspace path for analysis when sandbox execution is configured. |
| `gmail_list_drafts(page_token?, max_results=10)` | List draft and message IDs without loading draft bodies. |
| `gmail_get_draft(draft_id, body_offset=0, body_limit=4000)` | Read a bounded draft body range and its review metadata. |
| `gmail_create_draft` | Create a draft in your connected account. |
| `gmail_send_draft` | Send after explicit approval of the current draft. Recheck its contents immediately before sending. |
| `gmail_list_labels` | List Gmail labels. |
| `gmail_create_label` | Create a Gmail label. |
| `gmail_modify_labels` | Add or remove labels on a message or thread. |

## Google Calendar

HTTPX and the existing Google OAuth service provide private owner-bound Calendar access.
The service adds no SDK, dependency, or database migration. See [Calendar setup](calendar.md).

| Callable | Action |
| --- | --- |
| `calendar_connect` | Create a Google Calendar authorization link for the current owner. |
| `calendar_disconnect` | Remove the local Calendar connection without revoking other Google project grants. |
| `calendar_list_calendars(page_token?, max_results=25)` | List one page of calendars, IDs, timezones, and access roles. Pass `next_page_token` to continue. |
| `calendar_list_events(time_min, time_max, calendar_id="primary", query?, timezone?, page_token?, max_results=25)` | Find events overlapping a date-time range. Recurring events appear as instances. Continue provider pagination with unchanged filters. |
| `calendar_get_event(event_id, calendar_id="primary")` | Read details and the exact event `etag` before a mutation. |
| `calendar_free_busy(time_min, time_max, calendar_ids?, timezone?)` | Read busy intervals for up to 50 calendars per request. Preserve individual access errors. |
| `calendar_create_event(summary, start, end, calendar_id="primary", timezone?, all_day=false, description="", location?)` | Create one regular event without attendees or recurrence. All-day end dates are exclusive. |
| `calendar_update_event(event_id, etag, calendar_id="primary", summary?, start?, end?, timezone?, all_day?, description?, location?)` | Change selected fields or reschedule a single event using its current version. |
| `calendar_delete_event(event_id, etag, calendar_id="primary")` | Delete the verified single event using its current version. |

Mutations reject events with attendees, recurrence, or specialized event types.
Updates and deletion use `If-Match`. Unknown write outcomes remain uncertain and are not retried automatically.
Known creation IDs permit read-only reconciliation after a lost response.
The shared agent prompt remains general. Tool descriptions explain pagination, event times, and exclusive all-day end dates.

## Health

HTTPX, Google OAuth, and encrypted owner tokens. Tools require a browser or private Telegram conversation.

Source: [service tools](../src/theos/services/health/tools.py).

| Callable | Action |
| --- | --- |
| `health_connect` | Create an authorization link for Google Health. |
| `health_disconnect` | Disconnect Google Health and stop pending imports and exports. |
| `get_health_summary(start_date?, end_date?, metrics?, refresh=false)` | Read daily metrics and vitals for up to 31 days. Pass both dates or neither. Select `steps`, `distance_meters`, `active_calories_kcal`, `active_minutes`, `active_zone_minutes`, `resting_heart_rate_bpm`, `weight_kg`, `body_fat_percent`, `heart_rate_zones`, `heart_rate_zone_thresholds`, `workouts`, `sleep`, `vitals`, `heart_rate_variability`, `oxygen_saturation`, `respiratory_rate`, `skin_temperature`, `heart_rate`, `core_body_temperature`, or `blood_glucose`. |
| `get_meal_sync_status` | List recent nutrition export states without meal contents. |
| `retry_meal_sync` | Queue failed exports for reconciliation before any retry. |
| `backfill_nutrition` | Queue historical meals that have no backfill marker. |

Default Health summaries include normalized vitals and category coverage counts.
New Health consent checks `/v4/users/me/identity` before saving credentials, under the existing scopes.
The connector reads ten additional stable v4 collections under the existing health metrics permission.
Daily provider values remain separate from sample statistics. Missing readings remain absent.
See [vitals and units](google-health.md#vitals-and-heart-rate-variability).

## Zepto

Streamable HTTP MCP, OAuth, JSON Schema validation, and encrypted owner credentials.

Source: [service tools](../src/theos/services/zepto/tools.py).

Each user connects Zepto from the browser Connections view or a private Telegram chat.
The client discovers remote tools and registers them with the `zepto_` prefix.
It excludes the `zepto_shop` wrapper and validates arguments against each remote schema.
Only Zepto cart confirmation, checkout, order placement, and payment tools require approval.
Searches, reads, store setup, and ordinary cart updates run without approval.
Product search needs a selected delivery store.
Use `zepto_list_saved_addresses` and `zepto_select_saved_address` for the user's chosen address.
Use `zepto_get_location_serviceability` for a new delivery location's coordinates.
The tools explain the known missing-store error without exposing arbitrary remote error bodies.
Each account retains its own MCP session to preserve the selected store between calls.
Calls run in order. Failed or canceled calls do not replay automatically.

## Delegated research

`delegate_tasks` runs up to three research tasks with the parent's research allowance.
Each assignment supplies a descriptive `name`, `task`, relevant `context`, quoted `requirements`, and optional deep-research `source_ids`. Results and OTel spans include that name.
Theos chooses names from task scope. Users do not need to request delegation or name agents.
The runtime instructions prefer concurrent delegation for substantial independent research and direct execution for simple lookups.
Delegate instructions limit research to two focused search calls with three results each, then request findings and unverified facts.
These search limits are model instructions. Runtime limits enforce a configurable call cap and 85 seconds per delegate.
`AGENT_DELEGATE_MAX_MODEL_CALLS` defaults to ten calls. Each call also consumes the shared research allowance.
Delegates share the research budget and retain one parent call for synthesis.
Normal tools retain their 90-second deadline. Delegate groups permit each final handoff to finish.
Named delegates receive a focused brief and the original user messages selected by quoted requirements. Unrelated parent history stays with the parent.
Delegates return model-written answers with source URLs, status, and a limit reason to the parent.
The parent receives the full answers, rather than only a source list.
Legacy string assignments remain supported.
Delegates receive search, weather, and skill tools only.
They cannot create more delegates or change account data.
Source: [runtime tool registration](../src/theos/runtime/tools.py).

## Explicit deep research

Deep research requires the browser mode or an explicit user command. It applies to one turn.
The `deep_research` tool runs independent assignments within the same shared call ceiling.
Each researcher saves its full transcript, report, notes, and summary checkpoints in SQLite migration 010.
Evidence records live in the separate `research_scratchpad` table from migration 013.
The browser **Research** view permits later inspection within the same account and conversation.
Normal questions do not receive these tools or create research records.

The lead researcher retains configured workspace tools to compute results and deliver report files.
Research delegates remain read-only, and personal account tools remain outside explicit research.

| Tool | Behavior | Dependency |
| --- | --- | --- |
| `deep_research` | Up to three named delegates with relevant briefs and durable records | Existing harness and runtime |
| `save_research_note` | Save plans, findings, conflicts, and questions with source IDs and status | Existing SQLite database |
| `list_research` | List research in the current conversation | Existing SQLite database |
| `read_research` | Reopen full saved reports and the evidence scratchpad | Existing SQLite database |
| `read_source` | Read and save extracted source text without an application excerpt limit | Exa contents API and `AGENT_EXA_KEY` |

Source extraction uses `POST https://api.exa.ai/contents` with `urls` and `text: true`.
It does not request `maxCharacters`. No new package dependency is required.
Search excerpts retain their search-provider limits. The source reader is separate.
Extraction can fail for inaccessible pages. Returned text is not proof that all page content was accessible.
See [Exa contents documentation](https://exa.ai/docs/reference/get-contents) and [research behavior](runtime/deep-research.md).

## Context and answer limits

Parents and delegates use the same model capacity and compaction policy.
OpenRouter metadata supplies the provider context and maximum output tokens.
The runtime caches metadata for one hour and uses verified catalog values when retrieval fails.
Unknown models use a logged 24,000-token context fallback unless the operator sets a window.
Unknown Anthropic models use the configured output default because that API requires an output maximum.
`AGENT_CONTEXT_TOKENS` optionally selects a smaller window, within known provider capacity.
The harness updates one rolling summary with the active model.
It compacts at 90% of the context window or when input plus output does not fit.
It keeps a 2.5% recent tail and summarizes a split turn's original request with its earlier progress.
Separate history and turn-prefix summary calls form one checkpoint before the retained messages.
Summary requests reuse the prepared conversation prefix and active model. Tool definitions remain for cache matching, but summary calls never execute tools.
The provider decides whether an eligible prefix produces a cache hit. No new dependency or cache service is required.
New unanswered user requests and unfinished tool batches remain verbatim.
Context overflow triggers shorter summary tiers and a smaller retry without replaying tools.
History tools read the untouched transcript. Research scratchpad records remain separate.
See [compression and workspaces](runtime/context-recovery.md) for the full algorithm.

For agents, only `max_output_tokens` enforces response length, through the provider's supported parameter.
OpenAI Responses and Gemini use `max_output_tokens`. OpenRouter and Anthropic use the equivalent `max_tokens` field.
Requests default to `AGENT_MAX_OUTPUT_TOKENS`, which defaults to 8,192, bounded by the provider maximum.
An explicit conversation output setting overrides this default.
Space checks reserve the full requested output before reducing input through summaries.
Answer and summary requests must fit their input and requested output within the model window.
The runtime does not silently lower the answer output setting to fit an oversized input.
Application code never clips generated answers or rejects them by byte size.
Calls without a known output setting use one shared 8,192-token space estimate.
`harness/output.py` defines that estimate for agents and turn entry points.
Summary calls start at 4,096 output tokens. Truncated summaries retry at 8,192 and then up to 12,288 tokens, for at most three attempts.
Provider output capacity, available context, and optional call budgets bound these retries. The tail ratio controls retained history only.
The estimate never enters a generation parameter or cuts returned text.
Provider-stopped answers remain intact and carry an incomplete notice.

## Optional bounded mode and partial answers

The call allocations below apply only to `Runtime(enforce_budgets=True)`.
Theos disables them by default and retains usage accounting.

`AGENT_MAX_MODEL_CALLS` sets the total ceiling, including research, compaction, titles, and final responses.
Omitted summary and delegate counts derive from the total, rounded up, using configurable one-sixth and one-third ratios.
Explicit counts override their ratios. The runtime resolves the allocation once per turn.
At the default total of 30, allocation is 24 research calls, five compaction calls, and one parent response call.
At 50, allocation becomes 40 research, nine compaction, and one parent response call.
Each delegate reserves one research slot for its final handoff before any sibling starts.
Its derived ceiling includes that handoff and is bounded by the research pool: ten at a total of 30, 17 at 50.
Compaction uses the separate shared compaction allowance and counts toward the total, outside the delegate ceiling.
The parent holds one summary call for its final response. Each active delegate holds one when available.
Ordinary summaries use unheld calls. Completed delegates release unused holds.
See the [call budget map](runtime/call-budgets.md) for request checks and exhaustion paths.
A total budget of one reserves the parent response without starting research.
The runtime accepts the legacy `AGENT_MAX_RECOVERY_CALLS` setting, but always permits one final response attempt.

Call, research-time, or context exhaustion stops new research and requests one final response without tools.
That request retains the task, corrections, complete available context, and a limit notice.
Final responses use the model window after reserving the requested output and compact only when necessary to fit.
Failed or oversized summaries trigger further cuts until the full request fits.
There is no fixed cut or provider-overflow retry count. Recovery retries only smaller requests and never repeats tools.
If mandatory content cannot fit, the runtime preserves it and returns a clear failure.
A failed final response never triggers a second attempt or repeats tools.
Research deadlines do not cancel active answer generation or final responses.
Provider connection idle timeouts and explicit cancellation remain active.
The connected terminal stream waits without a response read deadline.

Failed final generation returns a provider-specific error with no raw tool results.
Useful answers have `partial` status. Empty failures have `failed` status.
Incomplete scheduled runs pause their schedule. Explicit cancellation retains `interrupted` status.
Telegram, browser chat, and terminals replace incomplete drafts with the final answer.
Stored history retains replaced drafts for diagnosis and hides them when conversations reopen.
Connected terminals use protocol version 2. Update the client and deployment together.
OTel content capture has separate byte limits. Those limits do not change model answers.
Source: [context policy](../src/theos/runtime/context.py), [runtime recovery](../src/theos/runtime/recovery.py), and [model checkpoints](../src/theos/runtime/hooks.py).

## OpenTelemetry tracing

The server uses `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`.
It exports turn, model, tool, delegate, and title spans through OTLP/HTTP protobuf.
Optional content capture includes messages, tool arguments, results, and named delegate tasks within configurable byte limits.
The runtime owns its tracer provider and background batch processor.
When configured, Langfuse receives the same OTLP spans. Its observation attributes map captured input/output into its chat view.
The `langfuse.session.id` attribute groups turns from one conversation.
Content capture remains disabled by default. Langfuse can store traces, while OpenObserve can store application logs.
The content-free `first_model_call` application event records elapsed harness time when the first request starts, whether or not OTel is enabled.
The optional local Langfuse helper pins `v4.80.0` for development and evaluation.
The supplied OpenObserve Compose file pins `v1.1.2` and seven-day log retention.
OpenTelemetry Collector Contrib `v0.165.0` can forward JSON logs from any runtime host with access to the log file.
The supplied Compose collector reads a persistent log volume through a read-only mount.
The collector keeps file offsets and a retry queue in persistent storage on its host.
Operators choose where to run these services and how to protect their private viewer URLs.
These observability services are operations dependencies, not assistant tools.
See [observability](base-infra/observability.md) for endpoints, streams, and retention.
Source: [tracing](../src/theos/operations/tracing.py), [Langfuse export](../compose.langfuse.yaml), [Langfuse local Compose overlay](../config/langfuse-local.compose.yaml), [OpenObserve service](../compose.openobserve.yaml), [log collector](../compose.openobserve-collector.yaml), and [collector configuration](../config/openobserve-collector.yaml).
The [content serializer](../src/theos/operations/trace_content.py) uses the OTel GenAI role and parts schema without new dependencies.
Runtime phase spans measure queue waits, history restoration, model capacity, tool registration, memory retrieval, and local checkpoint persistence.
HTTPX hooks measure each OpenAI-compatible HTTP request through response headers.
Model spans retain first-chunk and complete generation timing separately.
The [provider diagnostics](../src/theos/operations/provider_diagnostics.py) retain validated identifiers and allowlisted classifications.
Raw provider errors, prompts, authentication headers, and unknown metadata never enter diagnostic fields.
OpenRouter can retry a transient accepted stream twice before any output, without repeating tools or weakening ZDR.

## Scheduled agent tasks

SQLite, croniter, and the normal agent runtime execute one-time or recurring tasks.
The scheduler owns occurrence claims and delivery status.
Source: [task tools](../src/theos/services/schedules/tools.py) and [dispatch](../src/theos/runtime/scheduled.py).

| Tool | Action |
| --- | --- |
| `schedule_task` | Schedule a named agent task in the creating conversation |
| `list_scheduled_tasks` | List the owner's schedules |
| `pause_scheduled_task` | Pause future runs |
| `resume_scheduled_task` | Resume a paused schedule from a future time |
| `cancel_scheduled_task` | Cancel future runs without deleting history |
| `list_scheduled_runs` | Read execution and delivery states |

## Memory automation

HTTPX supplies bounded owner-scoped retrieval before private-chat model calls.
SQLite queues consented user text for Mem0 OSS fact extraction and consolidation.
The worker uses the existing Mem0 inference, embedding, and vector-store dependencies.
Source: [memory automation](../src/theos/services/memory/automation.py).

| Tool | Action |
| --- | --- |
| `configure_memory_automation` | Set retrieval and consolidation policy at the user's request |
| `get_memory_automation_status` | Read owner policy and batch status counts |

## Approval boundary

The global policy requires approval for Gmail sending and Zepto cart confirmation, checkout, order placement, and payment-related tools.
This includes online payments, UPI, wallet payments, and payment status tools.
Searches, cart updates, delivery-store setup, and account reads do not prompt.
Sandbox execution, draft creation, file and table deletion, and memory settings do not prompt.
Gmail checks the recipients, subject, body, attachments, and raw draft hash against the approved preview before sending.
Account ownership, tool validation, transcript checkpoints, and uncertain-action recovery remain active.
Each approval still binds one user, conversation, call ID, and exact arguments, with a 15-minute expiry.
Old pending cards for tools that no longer need approval are retired without changing their saved snapshots.

Source: [approval policy](../src/theos/runtime/approvals.py).


## Context compaction and durable workspaces

The harness stores one rolling summary and coverage index in `src/harness/compaction.py`.
It preserves the raw transcript and places the checkpoint before the retained messages.
Covered original requests enter the checkpoint and are not repeated after it.
Split turns use a separate turn-prefix summary call.
It uses a 90% trigger and a 2.5% recent tail.
It retries provider context errors with shorter summaries and does not rerun completed tools.
Large messages remain in history. The summary points to their message indexes for exact retrieval.
Research evidence uses the separate `research_scratchpad` table and is not part of the summary.

The harness registers `history_read` and `history_search` in `src/harness/tools.py`.
Gmail and Health tools return concise first-pass results and accept provider-specific arguments for details.
The Gmail service excludes MIME attachment contents from message results and downloads only a selected attachment.
MCP tools and connector implementations remain unchanged.

`services/files/checkpoints.py` uses the existing boto3 dependency for R2 objects and the SQLite transfer index.
One background worker uploads bounded batches and publishes only complete recovery pointers.
Checkpoint persistence and connector reads do not wait for those uploads.
The storage client is reused and has bounded connection, read, and retry settings.
`services/sandbox/workspace.py` uses the existing OpenSandbox SDK for `/workspace` files and restoration.
The agent can choose this workspace without an explicit sandbox request from the user.
The runtime reconnects, replaces confirmed expired or missing instances, and restores saved files. If connection fails before a tool action starts, the model may retry that same action once. It must not use lifecycle controls for routine recovery or repeat an action with an unknown outcome.
Changed files, including nested files and output from failed commands, receive versioned checkpoints.
Sources and model checkpoints require the authenticated owner and conversation.
See [compression and workspaces](runtime/context-recovery.md) for the complete storage contract.


## Slack MCP connector

Theos uses the official remote MCP server through an owner-bound account adapter.
The reviewed allowlist contains 18 read identifiers.
Only the subset returned by authenticated discovery enters a conversation.
Write tools and unknown tools remain unavailable.

See [setup and usage](slack-mcp.md), the [allowlist](connectors/slack-tools.json), and the [implementation plan](connectors/slack-plan.md).
The adapter validates arguments against the discovered JSON schema before execution.
Small results remain inline. Large reads use the existing 8 KiB inline, 1 MiB staging, and bounded preview limits.
The tool journal records the returned result. Temporary result files are not durable workspace checkpoints.
The runtime preserves the existing private-account boundaries and approval policy.

Dependencies remain mcp, httpx, cryptography, and jsonschema.
Local contract tests pass. Enable Slack MCP access before live provider tool discovery.

## GitHub MCP connector

Theos uses the official remote MCP server through an owner-bound account adapter.
The reviewed allowlist contains 23 read identifiers.
Only the subset returned by authenticated discovery enters a conversation.
Write tools and unknown tools remain unavailable.

See [setup and usage](github-mcp.md), the [allowlist](connectors/github-tools.json), and the [implementation plan](connectors/github-plan.md).
The adapter validates arguments against the discovered JSON schema before execution.
Small results remain inline. Large reads use the existing 8 KiB inline, 1 MiB staging, and bounded preview limits.
The tool journal records the returned result. Temporary result files are not durable workspace checkpoints.
The runtime preserves the existing private-account boundaries and approval policy.

Dependencies remain mcp, httpx, cryptography, and jsonschema.
Local contract tests pass. Real account authorization and provider tool discovery remain pending.


## GitHub event notifications

The application receives POST /webhooks/github through a dedicated Next.js byte proxy.
This endpoint uses HMAC-SHA256 rather than browser cookies. Other browser mutation routes retain their existing origin and CSRF checks.
The API validates X-Hub-Signature-256, X-GitHub-Delivery, and X-GitHub-Event.
It saves authenticated pending payloads with the existing Fernet encryption key and a durable SQLite queue in migration 016.
The scheduler runs one background GitHub batch without blocking reminders or starting an agent turn.

Per-owner configuration uses PUT /api/connections/github/notifications.
POST /api/connections/github/notifications/{id}/read acknowledges only that owner's notice.
GET /api/connections includes private subscription status and recent alerts.
GET /api/notifications includes unread GitHub alerts for the authenticated browser or connected terminal owner.
Private Telegram identities can use /github_notifications on and /github_notifications off.

The service checks the current GitHub identity and repository access through authenticated GET /user and GET /repositories/{id}.
It formats direct mentions, assignments, review requests, and relevant failed workflow runs as literal text and canonical GitHub links.
It does not expose an agent tool or execute webhook instructions.
Uncertain Telegram sends remain recorded and are not retried automatically.
Dependencies remain HTTPX, cryptography, SQLite, FastAPI, and the existing Telegram client.
See [setup and retention](github-mcp.md#event-notifications).


Temporary webhook testing uses cloudflared 2026.10.5 from Homebrew.
A loopback FastAPI/HTTPX/Uvicorn proxy exposes only POST /webhooks/github and GET /ready.
The temporary URL, local port, and process IDs live in .theos/github-testing/tunnel-state.json.
Stop both recorded processes after the live check to end public ingress.
The development tunnel is separate from the production application dependencies.
