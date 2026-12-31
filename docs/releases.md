# Git, CI, and Raspberry Pi releases

The public repository is `parth-shastri/theos`.
`dev` holds integrated development. `main` holds promoted changes. `rpi` holds the version selected for the Raspberry Pi.
Start normal fixes, features, chores, and documentation changes on a topic branch from `dev`.
For an urgent Pi release fix, use the [hotfix procedure](#publish-an-urgent-pi-hotfix).
Use branch names such as `fix/<name>`, `feature/<name>`, `chore/<name>`, or `docs/<name>`.
Never use the `codex/` branch prefix.
Merge normal topic branches into `dev` through a PR.
Promote `dev` through a separate PR for each destination when ready: `main`, `rpi`, or both.
Promotions are independent. Every change does not require both promotion PRs.
`main` does not need to precede `rpi` in the release process.
Use merge commits for branch promotion and history synchronization PRs. Do not squash or rebase these PRs.
Merge commits preserve shared branch history so later promotion PRs do not repeat previously promoted commits.
Publish Raspberry Pi releases from `rpi`. Do not commit changes directly to these three integration branches.
The Pi's SSH alias is `neuralbox-pi` on the operator's Tailscale network.

## Release 1.8.0

Happy New Year! 🎉

Theos 1.8.0 adds richer visual answers, opt-in nudges and simpler password sign-in with optional recovery. It also fixes browser schedules for Telegram-linked accounts.

Use `rpi-v1.8.0` at the promoted Pi tip. Migration 025 adds password and recovery storage. Review previously paused schedules individually before resuming them.
Nudges start off. See [the setup guide](nudges.md) to select sources and quiet hours.

## Release 1.7.1

Release 1.7.1 retains the application features prepared for 1.7.0.
Registry uploads retry at most three times with bounded delays.
Failed or cancelled deployment jobs run a separate recovery step against the existing activation journal.
Recovery holds the deployment lock, preserves committed releases, and restores previous services before recording rollback.
The delegate timeout test uses a fixed deadline clock; its scripted slow delegate still raises the timeout.
No application dependency, migration, or private configuration change is required.
Keep the cancelled `rpi-v1.7.0` tag and its data. Publish a new tag after the hotfix PR passes required CI and merges into `rpi`.

## Release 1.7.0

Package version 1.7.0 includes all development changes since the previous Pi release.
Chat embeds a compact live browser with takeover, private sign-in, explicit maximization, saved website data deletion, and same-page resumption.
Private Telegram tasks open the browser Mini App using signed Telegram identity. Resume queues continuation and delivery to the original chat after the panel closes.
The release also includes the tabbed context inspector, interactive technical illustrations, host image retention policy, and automatic compaction using the conversation model and reusable prefix.
The browser and Mini App reuse the existing sandbox, encrypted profile, bot token, and public web origin. No new private configuration value or database migration is required.
The optional persistent BotFather Main Mini App entry uses the public frontend's `/mini/browser` page. Per-task Web App buttons work without that entry.

Promote the complete `dev` branch to `main` and `rpi` through separate merge-commit PRs after required CI passes.
Publish immutable tag `rpi-v1.7.0` from the current promoted `rpi` tip.
Confirm the tagged workflow, both service health checks, and the active manifest before reporting deployment.
Real Telegram handset interaction and live provider sign-in remain separate acceptance checks.

## Release 1.6.11

Package version 1.6.11 retries deployment of the chat journey changes prepared for 1.6.10.
The prior deployment failed during its first API image pull when GHCR timed out; the Pi also logged upstream DNS failures.
No backup or service replacement started. The previous 1.6.9 services stayed active.
This release changes metadata only and requires no new migration, dependency, or private configuration value.
Retain the failed `rpi-v1.6.10` tag. Publish `rpi-v1.6.11` from the promoted `rpi` tip after required CI passes.
Confirm the tagged workflow, both service health checks, and the active manifest before reporting deployment.

## Release 1.6.10

Package version 1.6.10 moves optional profile setup into Telegram and browser chat, with confirmed details and saved requests.
Telegram settings provide editing controls, consistent icons, and navigation to the actual parent menu. Direct commands close with Done.
Account authorization returns to the conversation that started it. Stale or repeated menu actions are rejected.
Call audio confirmation is separate from reminder and approval preferences. New preferences default to off.
No database migration, new dependency, or private configuration change is required. Existing profiles and credentials remain valid.
Promote `dev` to `main` and `rpi` through separate merge-commit PRs after their destination checks pass.
Publish `rpi-v1.6.10` from the promoted `rpi` tip. Confirm both service health checks and the active manifest before reporting deployment.
Live handset and provider authorization acceptance remain open.

## Release 1.6.9

Package version 1.6.9 limits helper copies to the newest `AGENT_STORAGE__CHECKPOINT_KEEP` per session. The default is three.
A helper copy is the full transcript that a delegate saves before each model call and when it finishes.
Delegates no longer save a copy after each model call or tool result.
After activation, the background worker deletes existing older helper copies locally and in R2, in batches.
Migration 024 removes helper copies from existing checkpoint reference records so that retention can delete them.
Deployment backups skip remote-only helper copies that retention deletes. This keeps the backup within its time limit.
The release also carries the two-way calling work prepared for 1.6.7 and the backup retry from 1.6.8.

## Release 1.6.8

Package version 1.6.8 retries interrupted remote reads during backup hydration with a bounded delay.
The completed response must still pass the existing digest check. Permanent errors and corrupt objects still stop the backup.
Deployment helper failures now identify the helper, exit code, and exception class without exposing private output.
The release retains the two-way calling changes and Pi gateway location prepared for 1.6.7.
No additional local tests or live calls were requested.

## Release 1.6.7

Activation failed during backup creation. Automatic rollback restored healthy 1.6.6.

Package version 1.6.7 uses tag `rpi-v1.6.7` from the promoted `rpi` tip.
Telegram calls accept freeform voice, follow-up questions, explicit approval or decline, and spoken requests to end the call.
Ordinary voice requests use the existing Theos runtime after pending approvals are resolved.
The same loop handles reminders, immediate calls, approval calls, and onboarding test calls.
Migration 023 stores private call transcripts, sequence numbers, and exact decision bindings. Migration 022 remains the browser alias migration.
Calls retain the configured Kokoro voice and transcription service. No new provider credential is required.
Install the compatible native gateway before enabling `AGENT_TELEGRAM_CALLS__TWO_WAY` and `AGENT_CALLING_TWO_WAY` in their private environments.
Both flags default to false for other installations.
The production calling gateway now runs on the Pi as the user service `theos-calling.service`.
The operator Mac no longer owns the Telegram account session or gateway runtime.
Telegram bot messaging continues inside the existing Theos API container on the Pi.
A call permits twenty responses within five minutes, with thirty-second bounds for speech and idle listening.
Questions, conditional speech, unrelated replies, and ending a call do not approve a pending action.
The operator confirmed clear replies during a live five-turn conversation that exercised questions, decline, and spoken hangup.
Positive spoken approval retains isolated automated coverage but still lacks live handset acceptance.
The operator requested deployment without additional local tests or live calls.

## Release 1.6.5

Package version 1.6.5 uses tag `rpi-v1.6.5` from a Pi backup throughput fix.
The deployment backup fetches remote-only checkpoint contents with bounded concurrency and retains complete digest verification.
The candidate image creates the backup from the previous volume; the previous image still restores it.
Confirm backup completion, both service health checks, and the active manifest before assigning the private browser login alias.

## Release 1.6.4

Package version 1.6.4 uses tag `rpi-v1.6.4` from the Pi login fix.
Migration 022 adds optional browser password login aliases without changing Telegram owner IDs or existing credentials.
Assign the requested alias in the private Pi database after activation and confirm password sign-in opens the same account.
The original account ID remains a valid sign-in name.

## Release 1.6.3

Package version 1.6.3 uses tag `rpi-v1.6.3` from the corrected `rpi` tip.
Backup helpers receive only the R2 settings already resolved by Compose.
This preserves quoted credentials and excludes unrelated application settings.
The temporary environment file has mode 0600 and disappears after success or failure.
The release retains the R2 storage behavior prepared for 1.6.2.
Confirm activation, remote checksums, local spool removal, and both service health checks before reporting deployment.

## Release 1.6.2

Activation failed in the backup archive helper. Automatic rollback restored healthy 1.6.1.
The raw Docker environment-file parser retained quotes in tracing and R2 settings. Release 1.6.3 corrects this handling.

Package version 1.6.2 uses tag `rpi-v1.6.2` from the promoted `rpi` tip.
Catalog files and checkpoint contents leave the Pi after the background worker verifies their R2 copies.
Completed reads use R2 without a persistent local file cache. Pending transfers remain local until verification succeeds.
New image messages store file references. Older inline image history remains unchanged.
Deployment transfers complete backup archives to R2 and verifies them before removing their local copies.
Existing R2 credentials require object read, write, and delete access. No new configuration value or database migration is required.
The existing release-volume limit still keeps the current release and two previous successful releases.
R2 backup archive retention remains separate. Existing unindexed files and local backup archives require separate review.
Confirm the tagged workflow, both service health checks, remote checksums, and local spool removal before reporting deployment.

## Release 1.6.1

Package version 1.6.1 uses tag `rpi-v1.6.1` from the promoted `rpi` tip.
New users can connect Telegram calls during optional onboarding without operator changes for each recipient.
Migration 021 saves verified recipients, test calls, and separate reminder and approval choices by owner.
The global environment gate remains required. Calling discovery stays hidden until the user verifies and tests their connection.
Update the native calling gateway before activating the application. It adds authenticated connection setup and private message verification.
The existing account session, shared key, static recipient mappings, and call deduplication records remain valid.
Confirm the tagged workflow, both service health checks, migration 021, and the active Pi manifest before reporting deployment.

## Release 1.6.0

Package version 1.6.0 uses tag `rpi-v1.6.0` from the promoted `rpi` tip.
Mapped private users can request immediate and scheduled Telegram calls with the app's existing voice.
Calling tools and phone delivery appear only when the required environment configuration is complete.
Approvals that remain pending for two minutes trigger a generic call alert. Decisions remain in the authenticated application.
Migrations 019 and 020 save reminder delivery choices and one call attempt per request, reminder, or approval.
The Mac mini's separate calling gateway owns the regular Telegram account and native audio dependencies.
Configure its private URL, shared key, and explicit owner-to-recipient mapping before activation.
The optional Twilio provider remains disabled while account provisioning is restricted.
The release also includes the verified Pi release retention policy from `dev`.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.

## Release 1.5.5

Package version 1.5.5 uses tag `rpi-v1.5.5` from the promoted `rpi` tip.
The Telegram preflight uses a disposable data volume before backup restoration.
This keeps the candidate data volume empty when the deployment uses the shared logs mount.
The release includes the changes prepared for 1.5.4.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.

## Release 1.5.4

The deployment failed during restore because the preflight created a mount point in the candidate volume.
The workflow restored 1.5.3. Release 1.5.5 replaces this failed activation.

Package version 1.5.4 uses tag `rpi-v1.5.4` from the promoted `rpi` tip.
The browser keeps responses with their conversations during navigation and marks unread completions.
Users can enable browser completion notifications while the workspace is open.
Voice recording shows a microphone-responsive waveform.
Complex visual answers can group views in a dropdown or an ordered journey.
The release also updates health imports, speech timeouts, and optional observability tools.
No database migration or new private configuration value is required.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.

## Release 1.5.3

Package version 1.5.3 uses tag `rpi-v1.5.3` from the current `rpi` tip.
OpenUI lets the model choose the visual form from the question and evidence. Mixed units alone no longer favor a table.
Tables wrap long values and notes inside each cell. Wide tables still scroll when columns need more room.
No database migration or private configuration change is required.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.

## Release 1.5.2

Package version 1.5.2 uses tag `rpi-v1.5.2` from the promoted `rpi` tip.
The browser adds the Focus layout, a notification inbox, clearer process diagrams, and revised answer wording.
The workspace opens after account and conversation loading completes, so sign-in actions do not interrupt account menus.
The harness retries a truncated context summary once with the configured output allowance.
Migration 018 saves browser notification dismissals and adds an owner index.
The release needs no new private configuration value.
Promote `dev` through separate merge-commit PRs to `main` and `rpi` after destination CI passes.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.

## Release 1.5.1

Package version 1.5.1 uses tag `rpi-v1.5.1` from the promoted `rpi` tip.
OpenUI adds compact cards, relationship diagrams, and scenario explorers. Saved versions 1 through 4 still render.
If interactive details fail validation, the browser keeps the readable summary.
Users can set an optional browser password and reset it from the sign-in screen.
An existing access token or private Telegram confirmation verifies access before setup or reset.
Migration 017 adds password storage and preserves existing browser sessions and invitations.

## Release 1.5.0

Package version 1.5.0 uses tag `rpi-v1.5.0` from the promoted `rpi` tip.
The browser shows one thinking orb when the user sends a message.
Reasoning summaries and expandable tool rows appear in order in one timeline.
At completion, the timeline collapses under `Thought for …`. Its duration includes tool execution and persists across reloads.

Both themes use the orb green for user messages and primary buttons. Dark mode uses a deeper background.
The release uses the existing history format and private configuration.

## Release 1.4.5

Package version 1.4.5 uses tag `rpi-v1.4.5` from the promoted `rpi` tip.
This patch includes the separate authenticated MLX transcription service and its locked dependencies, login installer, and operating notes.
The Mac mini already runs Whisper Large v3 Turbo through Metal. The Pi already selects its private endpoint on port `8002`.
Keep the active model on the Mac mini's internal storage because macOS blocks launchd from reading the SSD copy.
Retain the SSD download and CPU Whisper Small endpoint on port `8001` for rollback.

CI uses portable JavaScript file discovery and a narrow exclusion for one historical synthetic test credential finding.
No database migration or new private environment value is required. Preserve the existing transcription credential and endpoint during deployment.
Promote `dev` through separate PRs and merge commits into `main` and `rpi` after their destination checks pass.
Publish both ARM64 images through the tagged workflow. Confirm both service health checks and the active Pi manifest before reporting deployment.
Real Telegram voice-note delivery, natural language mixing, and reboot recovery remain open acceptance checks.

## Release 1.4.4

Package version 1.4.4 uses tag `rpi-v1.4.4` from the promoted `rpi` tip.
It adds the Slack and GitHub read connectors, signed GitHub notifications, and Google Calendar operations.
Browser updates include Calendar views, completed thinking disclosures, and revised approval panels.
Migration 016 adds the signed event queue and private notification records.

Copy the connector credentials and webhook secret from the private local `.env` into the private Pi environment.
Set the Slack, GitHub, and Calendar callbacks to the production HTTPS origin and their respective `/oauth/<service>/callback` paths.
Preserve the Pi encryption key and unrelated settings. Keep a private environment backup before editing.
Register each exact callback with its provider. Existing local account grants do not transfer to the Pi.

After activation, edit the GitHub App webhook URL to `https://theos.parth-shastri.com/webhooks/github`.
Use the same `AGENT_GITHUB_WEBHOOK_SECRET` value in the app's webhook Secret field.
Keep webhooks active and SSL verification enabled. See [GitHub setup](github-mcp.md#event-notifications) for event subscriptions and owner opt-in.

Promote through separate PRs and merge commits into `main` and `rpi`.
Confirm the tagged workflow, both service health checks, and the active Pi manifest before reporting deployment.
Live production account consent and real webhook delivery require separate acceptance checks.

## Release 1.4.3

Package version 1.4.3 uses tag `rpi-v1.4.3` from the current `rpi` tip.
It contains the workspace tools, browser recovery, checkpoint retention, and Telegram connector controls prepared for 1.4.2.
It also includes the native Mac mini startup guard.
Backup helpers now have a 30-minute deadline. Restore helpers have a 15-minute deadline, within a 60-minute deployment job.
Named helper containers are removed after failure or interruption before rollback reopens the previous database.
Journal recovery also removes helpers left by an abrupt runner crash.
Their removal retains the original volume, candidate volume, and backup files.

Prepare this urgent deployment fix from `rpi`, then copy it to a separate topic branch from `dev` through a PR.
Keep the failed `rpi-v1.4.2` tag unchanged. Confirm both service health and the active manifest after activation.

## Release 1.4.2

The deployment exceeded its five-minute backup limit and initially failed rollback because the helper retained the database lock.
The operator's deployment request permitted recovery. The helper was stopped, and both 1.4.1 services passed readiness after restoration.
Release 1.4.3 supersedes this failed activation. The 1.4.2 tag remains immutable.

Package version 1.4.2 uses tag `rpi-v1.4.2` from the promoted `rpi` tip.
Workspace execution uses `run_command`, with optional image inspection. Responses deliver files through `attach_file`.
The runtime stages inputs, saves workspace versions, and collects unreferenced checkpoint objects after a grace period.
History read and search remain separate tools.
Each owner has a dedicated browser with encrypted login recovery and private sign-in controls under Connections.
Telegram account setup uses native sign-in buttons, return-link prompts, and connection checks without model turns.

Migration 015 adds the durable checkpoint deletion journal. Backups include the generated private browser encryption key.
No new private environment value is required. Default retention preserves three recent checkpoints and all recovery roots.
Promote both feature PRs to `main` and `rpi` through separate PRs and merge commits.
Publish both ARM64 images through the tagged workflow. Confirm the active Pi manifest after activation.

## Release 1.4.1

Package version 1.4.1 uses tag `rpi-v1.4.1` from the promoted `rpi` tip.
The mobile application frame retains the full Safari viewport offset through repeated keyboard toggles.
The ambient glow fades into the document backdrop above the native keyboard.
The saved theme applies before React loads, so Safari starts with the correct backdrop.
One pulsing Thinking label and glowing orb remain in the conversation throughout the streamed turn.
Tool states stay in their collapsible events. The composer retains errors and voice feedback without run state labels.

No database migration or new private environment value is required.
Promote the release to both `main` and `rpi` through separate PRs and merge commits.
Publish both ARM64 images through the tagged release workflow and confirm the active Pi manifest after activation.
Native Safari checks cover iPhone 17 Pro Max. Final Home Screen mode and physical iPhone checks remain pending.
Safari can retain its previous native bar color after a live theme switch until reload.

## Release 1.4.0

Package version 1.4.0 uses tag `rpi-v1.4.0` from the promoted `rpi` tip.
The mobile application frame follows keyboard viewport height and vertical movement.
Navigation, dialogs, and the composer stay within the visible area. Drafts survive keyboard dismissal, and pinch zoom retains native control.
Sidebar and sign-in actions use SVG northeast arrows instead of Unicode arrows that iOS can display as emoji.
The existing frost effect, green palette, and theme colors remain unchanged.

No database migration or new private environment value is required.
Publish and activate both ARM64 images through the tagged release workflow, with the previous image pair and data volume available for rollback.
Automated keyboard checks passed in Chromium and WebKit. Physical iPhone keyboard animation and Home Screen mode remain unverified.
Confirm the tagged workflow and active Pi manifest before claiming deployment.

## Release 1.3.0

Package version 1.3.0 uses tag `rpi-v1.3.0` from the promoted `rpi` tip.
The browser runs as a separate Next.js frontend with protected cookie sessions and the existing assistant API.
OpenUI renders browser answers, metric cards, charts, tables, source images, source logos, and reminder drafts.
Reminder actions retain the existing tools, validation, and approval policy. Terminal and Telegram retain their transport boundaries.
Search media uses an authenticated same-origin endpoint. Saved version 1 and 2 OpenUI answers remain compatible.
The browser retains the existing green palette, glass effects, and responsive navigation.

Before activation, configure `AGENT_FRONTEND_SECRET` in the private Pi environment and retain the public `AGENT_WEB_URL`.
Use sandbox image `theos/sandbox-skills:v1.1.0-20261019-18e1cc81d4c3`.
The frontend keeps browser port 8080. Direct API and terminal access uses private port 8081.
The release workflow publishes both ARM64 images, restores a candidate data volume, and checks both services before activation.
Confirm the tagged workflow and active Pi manifest before claiming deployment.

## Release 1.2.1

Package version 1.2.1 uses tag `rpi-v1.2.1` from the promoted `rpi` tip.
Rolling compaction uses Markdown prompts with explicit roles, inputs, and output rules.
Split turns preserve the original request and earlier progress in separate checkpoint summaries.
Overflow recovery shortens summaries before retrying and never repeats completed tools.
Research evidence stays in a separate scratchpad and survives compaction.
Reports can include useful charts and diagrams, with bundled Space Grotesk in PDF and DOCX output.
Mobile navigation improves contrast in both light and dark themes.
Telegram asks ready users before it restarts onboarding and preserves their saved conversations.
Telegram progress shows shell commands, browser commands, and Python code as literal code blocks.
Migration 013 renames `research_items` to `research_scratchpad` and preserves its rows.
Use sandbox image `theos/sandbox-skills:v1.1.0-20261019-18e1cc81d4c3` for new sandboxes.
Update `AGENT_SANDBOX__IMAGE` in the local and Pi deployment environments before activation.
Confirm the tagged workflow and active Pi manifest before claiming deployment.

## Release 1.2.0

Package version 1.2.0 uses tag `rpi-v1.2.0` from the promoted `rpi` tip.
This release adds the philosophical personality, expressive spoken-text preparation, and the approved subtle robotic voice.
Every browser and tool speech request prepares spoken wording before synthesis while retaining displayed text and conversation history.
Preparation records model usage and stops on invalid output instead of reading plain source text.

The private local `.env`, local `.env.pi`, and Pi deployment environment use the selected Michael/George blend at speed `0.9`.
They point to the authenticated Mac mini speech gateway at port `8881`.
The gateway runs separately from Kokoro under the user's `com.parthshastri.theos-speech` launch agent.
Its source stays under `/Volumes/extssd/voice/theos-speech`.
Its runtime and private environment live under `~/.local/share/theos-speech` so macOS can launch its Python entry point.
Console logs live under `~/Library/Logs/Theos`.
Keep the speech key outside Git. Private backups retain the previous environment values.
No database migration is required. Confirm release activation through the tagged workflow and the Pi manifest.

## Release 0.1.18

Package version 0.1.18 uses tag `rpi-v0.1.18` from the promoted `rpi` tip.
The shared ARM64 sandbox image supplies document, spreadsheet, OCR, browser, and paper research dependencies.
Workspace tools use ordinary names. The runtime restores saved files after confirmed workspace loss.
Connection failures before execution permit one retry. Unknown outcomes still prevent automatic repetition.
Telegram progress shows readable tool arguments. Traces measure progress delivery and turn latency.
The Pi already uses sandbox image `theos/sandbox-skills:v1.1.0-20261015`.
No database migration or new Pi environment value is required.
Confirm activation through the tagged workflow and the active Pi manifest.

## Release 0.1.17

Package version 0.1.17 uses tag `rpi-v0.1.17` from the promoted `rpi` tip.
OpenRouter uses `glm-5.3` as its alternate model and keeps ZDR enabled.
OpenAI keeps `gpt-5.6-luna` as its alternate model.
Fallback spans record the primary failure and the alternate model.
Usage records attribute tokens and cost to the model that answered.
No database migration or new Pi environment value is required.

## Release 0.1.16

Package version 0.1.16 uses tag `rpi-v0.1.16` from the promoted `rpi` tip.
Remove endpoint orders from runtime configuration. Do not add a model-specific order map.
Every OpenRouter model uses generic latency and throughput preferences with mandatory ZDR and eligible fallbacks.
Reasoning, context, output limits, direct provider clients, and safe recovery retain their existing behavior.

## Release 0.1.15

Package version 0.1.15 uses tag `rpi-v0.1.15` from the promoted `rpi` tip.
OpenRouter prefers responsive endpoints instead of its default price-based routing.
Pi prefers Azure EU while retaining ZDR and eligible fallback providers.
Reasoning, context, output limits, retry bounds, and tool recovery rules remain unchanged.
Spans record request controls, request size, routing preferences, and reported reasoning tokens.
The synthetic provider probe never executes its advertised tool.

## Release 0.1.14

Package version 0.1.14 uses tag `rpi-v0.1.14` from the promoted `rpi` tip.
Local checkpoints remain durable before model requests and tool execution.
One background worker uploads R2 objects and publishes complete recovery pointers.
Independent Gmail reads can overlap. Writes and approved sends retain their existing order and checks.
Phase spans separate queue waits, setup, local persistence, HTTP response headers, and model generation.
Provider diagnostics retain validated request IDs and error classifications without raw provider bodies.
Transient OpenRouter stream errors can retry twice before any output, during the first 30 seconds.
Retries never execute saved tools again.
The Pi host guard checks Raspberry Pi Connect memory independently of the application release.

## Release 0.1.13

Package version 0.1.13 uses tag `rpi-v0.1.13` from the promoted `rpi` tip.
This correction restores explicit approval for Gmail sending.
Gmail checks the reviewed draft during approval and immediately before sending.
A changed draft requires a new review. An uncertain send does not replay automatically.
Sandbox actions remain ungated, and the one-hour lifetime remains fixed from creation.
No private environment edits or new migration are required.

## Release 0.1.12

Package version 0.1.12 uses tag `rpi-v0.1.12` from the promoted `rpi` tip.

- Large tool responses continue in execution batches, retain all call IDs, and receive model feedback.
- Telegram removes temporary activity and resolved approval cards, then sends measured final stats.
- Approval prompts apply only to Zepto confirmation, checkout, order placement, and payment tools.
- Sandboxes expire one hour from creation. Cached expiry is checked and confirmed missing instances are replaced without replaying operations.
- Installed skill descriptions guide task selection. Document requests receive default report and format instructions before drafting.

Prepare private configuration and installed skills before merging the release:

```sh
gh workflow run release-rpi.yml --ref fix/telegram-turn-progress
```

Manual dispatch runs configuration preparation and a disposable live sandbox probe. It does not publish or deploy an image.
It sets the private Pi environment lifetime to 3,600 seconds and updates installed report assets through the existing Pi runner.
SSH access is not required. Logs exclude credentials and private conversation content.
Keep context, output, compaction, and call-budget settings unchanged.
Promote through PRs and merge commits before tagging. Confirm activation in the tagged release workflow.

## Release 0.1.11

This release adds full request fitting, Markdown summaries with exact references, durable workspaces, and readable action reviews.
Package version 0.1.11 uses the deployment tag `rpi-v0.1.11`.

- Failed or oversized summaries trigger more cuts until the complete request fits with reserved output space.
- Fit cuts and context overflow retries have no fixed count. Recovery retries only smaller requests and never repeats completed tools.
- The original transcript, full reference index, uncertain outcomes, and versioned workspace files remain recoverable.
- Browser chat and Telegram show scoped compaction activity. Telegram tool status includes readable action names and icons.
- Approval reviews group items and keep exact request details expandable. Zepto cart prices display paise as rupees without changing approval snapshots.

No new private environment setting is required.
At the time of this release, Pi used a 100,000-token context cap, an 8,192-token output limit,
and a 70 percent compaction trigger. Current compaction defaults to a 90 percent trigger and
2.5 percent tail. Both ratios can be set in the environment. Summaries use the active conversation model.
Existing explicit conversation output settings retain precedence.
Promote the release through PRs before tagging. Confirm activation through the tagged release workflow.

## Release 0.1.10

This release contains the Pi configuration, provider failure, and approval review updates.
Package version 0.1.10 uses the deployment tag `rpi-v0.1.10`.

- Model output defaults to 8,192 tokens. Explicit conversation output settings retain precedence.
- Pi uses a 100,000-token context cap and a 70 percent compaction trigger.
- Compaction normally starts at 70,000 input tokens. Output reservations can require earlier compaction.
- Provider failures identify the provider and safe error category without returning raw findings or unfinished response text.
- Browser and Telegram approvals show labeled fields, formatted prose, and literal code. Exact snapshots still control approval.

Before tagging, set these values in the private deployment `.env.pi`:

```dotenv
AGENT_CONTEXT_TOKENS=100000
AGENT_MAX_OUTPUT_TOKENS=8192
```

Preserve the other settings and keep a private configuration backup. The release activation applies the new environment.
No database migration is required. Existing conversation output overrides remain valid.
These notes describe the prepared release. Confirm deployment through the workflow result and Pi `current.json` manifest.

## Continuous integration

The frontend job has a 25-minute limit for dependency setup, browser acceptance, and its standalone container check.
This budget accommodates cold browser installation without removing test steps or changing browser concurrency.

[Theos CI](../.github/workflows/theos.yml) runs on pushes to `dev`, `main`, and `rpi`, and PRs into those branches.
Topic branches run CI through their PR. A topic push does not start a second run.
Every run retains these application checks:

- Python 3.12 and 3.13, locked dependencies, lint, formatting, and deterministic tests.
- Syntax checks for every owned browser JavaScript file.
- Package builds, wheel assets, and the lightweight client installation.
- Production and development Compose configuration.
- Workflow validation with actionlint and Git-history secret scanning with Gitleaks.

Container coverage depends on the destination:

| Event | Container coverage |
| --- | --- |
| PR into `dev`, or push to `dev` | ARM64 when build or deployment files change. Otherwise, no container build |
| PR into `main`, or push to `main` | amd64, arm64, 386, ARMv7, and PPC64LE |
| PR into `rpi`, or push to `rpi` | Native ARM64 |
| Pi release tag | The release job tests the exact ARM64 image before publication |
| Manual run | Five standard targets, or all seven with the extended option |

The [CI policy](../scripts/ci_policy.py) checks Dockerfiles, `.dockerignore`, Compose files, dependency files, workflows, and deployment scripts and tests.
PR comparisons use their merge base. Push comparisons include every commit in the push.
File deletions and renames retain build coverage. Missing history also selects ARM64.
Application changes on `dev` can expose container failures later, during promotion to `main` or `rpi`.
Review the destination PR's container checks before merging it.

Development pushes and updated PRs cancel superseded runs. Main pushes, Pi pushes, and tagged releases retain active runs.
Each selected image runs readiness, authenticated chat, restart recovery, native-library, non-root, and CPU word-size checks.
The `CI passed` check requires successful application checks and every selected container check.
It accepts a skipped container job only when the policy explicitly selects no container architectures.
Tagged releases retain application checks and require separate image acceptance before publication and deployment.
One active [repository ruleset](https://github.com/parth-shastri/theos/rules/24850327) targets `dev`, `main`, and `rpi`.
The `Integration branches: PR and CI` ruleset requires a PR and `CI passed` from GitHub Actions.
It has no bypass actors. The old branch protection rules were removed after the ruleset was verified.
These requirements apply to administrators. Force pushes and branch deletion are blocked.
Reviewer approvals remain optional. Merge commits remain allowed for promotions and history synchronization.
Branches need not be current with the destination before merge. Destination PR CI validates the proposed merge.
Review `CI passed` before creating a release tag.
Workflow actions are pinned to commit hashes.
Live services still need the separate [acceptance checks](runtime/acceptance.md#live-service-checks).

## Architecture coverage

| Docker platform | CPU family | CI execution |
| --- | --- | --- |
| `linux/amd64` | 64-bit x86, including Intel and AMD | Native |
| `linux/arm64` | 64-bit ARM, including the Pi deployment | Native |
| `linux/386` | 32-bit x86 | Emulated |
| `linux/arm/v7` | 32-bit ARMv7 | Emulated |
| `linux/ppc64le` | IBM POWER, little endian | Emulated |
| `linux/s390x` | IBM Z | Extended, emulated |
| `linux/riscv64` | 64-bit RISC-V | Extended, emulated |

The image uses the multi-platform Python 3.13 Debian Trixie base.
On targets without matching dependency wheels, the builder installs C and Rust build tools.
Those tools stay in the builder stage. The runtime includes the shared libraries needed by source-built Pillow.
Emulated checks verify behavior; they do not establish performance or memory requirements on real hardware.
The `CI passed` gate requires every selected architecture to pass. Source builds can make a cold CI run slower.
Main promotions check the first five targets before merge. Pi promotions check ARM64.
IBM Z and RISC-V are extended checks because their source builds are much slower under emulation.
Run all seven from the Actions page with the extended-architectures option, or use:

```sh
gh workflow run theos.yml --ref main -f extended_architectures=true
```

Extended targets need a successful extended run before they can be claimed as validated for a release.

Build on the destination Linux host with the normal Compose procedure; Docker selects that host's architecture.
For a cross-build, use Buildx with the platform from this table, for example:

```sh
docker buildx build --platform linux/386 --load --tag theos:local .
```

Cross-builds need QEMU emulation when the build host cannot execute the target binaries.
The tagged Raspberry Pi pipeline currently publishes an ARM64 image.
Use a source build for other architectures.
Docker Desktop can run Linux containers on compatible Windows and macOS machines.
Native server execution on Windows is not supported because the process lock uses `fcntl`.
Other CPU families and native operating systems require separate validation.

## Raspberry Pi setup

The release pipeline uses GitHub-hosted machines for CI and image builds.
A repository-specific runner on the Pi performs deployment.
It connects outbound to GitHub; GitHub does not need inbound access to the tailnet.
Branch and pull-request checks do not use this runner.
See [GitHub's self-hosted runner instructions](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners).

The runner requires:

- A 64-bit Linux installation on the Pi, Docker, and the Compose plugin.
- Python 3.11 or later and Git.
- A runner service owned by `neuron`, with Docker access.
- The custom runner label `theos-rpi`, in addition to `self-hosted`, `linux`, and `ARM64`.
- A private configuration file at `/home/neuron/theos-deploy/.env.pi`, with `.env` linking to it.

Set the repository variable `THEOS_DEPLOY_DIR` to use another deployment directory.
Keep this directory outside the runner checkout.
Use the normal [deployment configuration](DEPLOYMENT.md#configure-the-application).
The local `.env.pi` is ignored by Git and has mode `0600`.
Its Pi copy also has mode `0600`. The local development `.env` remains separate.

For universal agent skills, copy `compose.skills.yaml` into the deployment directory.
Set `THEOS_SHARED_SKILLS_DIR=/home/neuron/.agents/skills` and `AGENT_SKILLS_DIR=/skills` in `.env.pi`.
The deployment script includes this file for releases and rollback.
Theos reads the host directory through a read-only mount.
Keep this mount outside `/data`. Preflight can leave a mount directory in a new data volume.
Backup restoration requires that volume to remain empty until restore starts.
Host skill installations and updates appear immediately.
Back up the shared host directory separately from application data.
For manual Compose commands, pass `-f compose.skills.yaml` after the saved release file.
This deployment-script support requires promotion to `rpi` before the release runner uses it.
The configured browser user and administrator are `owner`.
Gmail uses `https://theos.parth-shastri.com/oauth/gmail/callback`.
Google Health uses `https://theos.parth-shastri.com/oauth/health/callback`.
These HTTPS callbacks use the selected Pi hostname.
Register those exact callback URIs with the corresponding Google OAuth clients.
The active Cloudflare tunnel routes all paths on `theos.parth-shastri.com` to `http://localhost:8080`.
The proxied CNAME points to `4584e314-7c3f-448a-8118-7b6e324ebe3c.cfargotunnel.com`.
Both public callback routes returned the expected missing-state validation response.
The operator updated the Google redirect list; full Google consent and account linking remain untested.
Open `https://theos.parth-shastri.com/` for the full Pi browser app. Protected API routes require a valid browser token.
Public HTTPS checks passed for the homepage and its assets, health endpoints, authenticated owner APIs, and rejection of anonymous API requests.
A real model turn completed through the public SSE stream, and its conversation history was saved.
The operator Mac also loaded the browser workspace, signed in as `owner`, and received `BROWSER_OK` from a browser-submitted real model turn after refreshing Tailscale's stale DNS state.
The original Tailscale DNS preference was restored.
The existing Vercel frontend remains at `mytheos.parth-shastri.com`.
Application credentials remain on the Pi, outside Git.
The workflow uses its temporary GitHub token to pull the private GHCR image.

Before activating the runner, inspect any existing Theos service and preserve its image, Compose configuration, environment file, and data volume.
The deployment script refuses to replace a service without a saved `current.json` manifest.
An existing installation must be adopted after verifying its configuration.
This prevents a first release from silently replacing unrelated state.

## Publish a release

1. Prepare the intended code and package version on a topic branch from `dev`.
2. Update `uv.lock` with `uv lock` when required.
3. Merge the topic branch into `dev` through a PR after `CI passed`.
4. Merge `dev` into `rpi` through a PR after `CI passed`.
5. Fetch the current branch and tags.

   ```sh
   git fetch origin --tags
   git switch rpi
   git pull --ff-only origin rpi
   ```

6. Create an annotated tag with the matching package version.

   ```sh
   git tag -a rpi-v0.1.0 -m "Theos 0.1.0 for Raspberry Pi"
   git push origin rpi-v0.1.0
   ```

The example applies only when the package version is `0.1.0`.
Use a new version and tag for each later release, including a retry after a failed deployment attempt.
Do not move or reuse published release tags.

Git tags do not belong to a branch.
The release gate requires the tag to identify the current `origin/rpi` commit and match the package version.
It rejects a tag for another revision or an older `rpi` commit.
The workflow rechecks the branch before publishing and before deployment.
Avoid advancing `rpi` while its release is running.
Ordinary pushes to `rpi` run CI but do not deploy.

## Publish an urgent Pi hotfix

Use this procedure when `rpi` needs an urgent fix and `dev` contains changes that are not ready for release.

1. Create a `fix/<name>` topic branch from the current remote `rpi` commit.
2. Implement the urgent fix.
3. Set a new patch version for the Pi release.
4. Update `uv.lock` with `uv lock` when required.
5. Validate the fix with the relevant tests and Pi acceptance checks.
6. Merge the hotfix branch into `rpi` through a PR after `CI passed`.
7. Publish a new release tag for the current remote `rpi` commit, as described in [Publish a release](#publish-a-release).
8. Create a separate topic branch from the current remote `dev` commit.
9. Cherry-pick the fix commits onto that branch.
10. Adapt the fix if development code differs.
11. Validate the fix on `dev`.
12. Merge the branch into `dev` through a separate PR after `CI passed`.

Keep the hotfix limited to the urgent issue. Do not merge unfinished `dev` changes into `rpi` for this release.
The next normal promotion to `main` includes the fix from `dev`.
The hotfix uses the same release gate and deployment checks as a normal Pi release.

## Activation and rollback

[The release workflow](../.github/workflows/release-rpi.yml) performs these steps:

1. Validate the tag and run application CI checks.
2. Build an arm64 image and test that exact image before publishing it to GHCR.
3. Pull its immutable digest on the Pi while the previous service remains available.
4. Validate Compose and prepare a separate candidate data volume.
5. Check Telegram authentication and polling configuration with the candidate image and private Pi environment.
6. Stop the previous worker and create a consistent backup with its previous image.
7. Restore that backup into the candidate volume using the old code.
8. Start the candidate image. New migrations affect only the candidate volume.
9. Wait for Docker health checks against `/ready`.
10. Repeat the Telegram check inside the active container.
11. Save the active release manifest and create a GitHub release after success.

A build, test, or image-pull failure leaves the previous service running.
A failure after the previous worker stops restarts its saved image with its original volume.
The original database does not receive the candidate's migrations.
The deployment lock and workflow concurrency limit keep deployments sequential.
A journal lets the next invocation recover an interrupted activation.

An upgrade has downtime while the database is backed up and the candidate starts.
Full backups include indexed remote-only file contents through temporary local staging.
The backup helper needs outbound R2 access and resolved private storage settings from Compose.
Restoration uses the previous image and an isolated network before candidate migrations run.
The candidate image then uploads the completed archive to R2 and verifies it before removing the local archive.
The deployment result records an `r2:` backup reference when this transfer succeeds.
Without R2, deployment retains the local archive. A failed transfer also retains it.
The pipeline keeps one application worker and scheduler active at a time.
Readiness checks the application and database; it does not prove live model or Telegram access.
The separate Telegram check calls `getMe` and `getWebhookInfo` with bounded HTTPS timeouts.
It rejects invalid credentials, network failures, invalid responses, and active webhooks that prevent polling.
It sends no messages, reads no updates, and changes no webhook settings.
An empty bot token disables Telegram and skips its connection check.
A failed preflight keeps the previous worker active. A failed check after activation causes rollback.
Branch and pull-request CI cover these checks with mocked responses and need no production credentials.
The live check runs only during tagged deployment on the Pi, using the environment outside the runner checkout.
This check does not prove reply delivery, model access, or the absence of another polling process.
External actions and new records created during a failed activation are not undone by rollback.
Keep failed candidate volumes for inspection before removing them.

## Inspect the result

A failed activation remains a failed GitHub Actions run even when rollback succeeds.
The deployment job summary identifies the result and active release.
The Pi retains:

| File | Purpose |
| --- | --- |
| `current.json` | Last successfully activated image, commit, Compose file, and volume |
| `deployment-result.json` | Most recent attempt, backup location, and rollback result |
| `pending.json` | Interrupted activation requiring recovery |
| `releases/<tag>/compose.yaml` | Saved Compose configuration for that release |

Read the result through SSH:

```sh
ssh neuralbox-pi 'cat ~/theos-deploy/deployment-result.json'
```

After a successful activation, the deployment script tracks verified release volumes.
It keeps the active release and the two previous tracked successful releases.
It removes older tracked volumes only when no container uses them.
Untracked volumes and volumes used by a container remain for manual review.
Backups inside a removed release volume are also removed.
R2 backup archives remain outside release-volume retention. Configure their retention separately.
Local-only deployments still need an independent off-host backup policy.
Cleanup errors are recorded as `retention_warning` in `deployment-result.json`.
An error leaves the active release running and preserves unremoved volumes for a later attempt.
The release-volume policy does not remove release records or Docker images.
The Pi's separate `theos-image-retention.service` keeps the current image for each service after a successful activation.
It observes all Compose projects, including FreshRSS, and records image IDs before their containers are replaced.
Previous images remain available while new containers start. Cleanup waits for all known services to remain healthy for two minutes.
For services without a Docker health check, it waits for two minutes of running state.
Theos cleanup also holds the deployment lock, requires no pending activation, and matches the running images to `current.json`.
This preserves the previous image through the Telegram check and rollback window.
Images attached to any container remain protected. Unobserved images being built or pulled remain available for deployment.
An older release's saved manifest can still identify its immutable images for a later registry pull.
Install the observer with `sh scripts/install_image_retention.sh` as the Pi's Docker operator.
A `rollback_failed` result requires operator attention.
Use the [manual restore procedure](operations.md#restore) when the old deployment cannot restart.

## Rehearse rollback

Use a locally available Theos image to exercise deployment with fake services and a disposable database.
The rehearsal uses its own Docker project and port. It does not load the production environment file.

```sh
python3 scripts/rehearse_rpi.py --image theos:rehearsal
```

The rehearsal installs a release, writes a SQLite record, replaces the release, then starts an intentionally unhealthy image.
It verifies rollback and the records in both retained databases before removing its containers and volumes.

## Separate frontend releases

The Next.js frontend uses the Docker `web-runtime` target. The API uses `runtime`.
Pi releases publish both images and retain both immutable digests in the release manifest.
Deployment checks both services before committing the release. Rollback restores the previous image pair and data volume.
The API retains its existing architecture coverage. The Next.js frontend release currently targets ARM64.
Local frontend builds also run on the development host.

Before the first separate-service release, set a random `AGENT_FRONTEND_SECRET` in the deployment environment.
Keep `AGENT_WEB_URL` pointed at the public frontend origin.
The frontend retains the host browser port, 8080. Direct API and terminal access moves to the private API port, 8081.
Existing browser tokens remain valid for sign-in. Previously stored tab tokens are removed by the new client.
Sessions from earlier versions can require sign-in when their last activity exceeds the new idle limit.
