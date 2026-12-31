# Browser chat

The browser supports private conversations, files, model choices, approvals, and an administrator dashboard.
It stores conversation history in SQLite across restarts.
The Next.js frontend presents `AGENT_NAME` on the login page and conversation labels.
FastAPI serves the authenticated API as a separate process.
Next.js forwards browser API requests over the private service connection.
The frontend does not receive model keys, connector secrets, or the database.

Choose **Notifications → Proactive nudges** to set up [optional background suggestions](nudges.md) for your account.

## Configure a user

1. Generate a random token.

   ```sh
   python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```

2. Add the token to `AGENT_USERS` in `.env`.
3. If the user needs the administrator dashboard, add the user ID to `AGENT_ADMINS`.
4. Recreate the container after the configuration change.

```dotenv
AGENT_USERS={"owner":"replace-with-at-least-32-random-characters"}
AGENT_ADMINS=["owner"]
```

Each token identifies one user.
Tokens must be unique and contain at least 32 characters.
Empty user and administrator maps disable configured browser accounts.
Telegram-confirmed browser access works independently of these maps when `AGENT_WEB_URL` is configured.
An entry in `AGENT_USERS` grants ordinary browser access.
Only an explicit entry in `AGENT_ADMINS` grants administrator access.
The first configured or enrolled user does not become an administrator automatically.
Telegram onboarding issues ordinary browser credentials after the user confirms their browser in Telegram.

## Open the web UI from Telegram

The operator sets `AGENT_WEB_URL` to the deployment's HTTPS origin, such as `https://theos.example.com`.
HTTP origins are allowed only for localhost development.
The operator also configures the Telegram bot token and makes the web UI reachable.

1. Send `/start` in your private bot chat. Complete or skip the optional profile questions.
2. Send `/web`, then select **🌐 Open Theos**.
3. Compare the browser code with the code sent to your private bot chat.
4. If the codes match, select **Approve browser** in Telegram.
5. Choose a username and password. You can optionally generate and save a recovery phrase.
6. Select **Open workspace** in the browser.

Select **Deny** if you did not request the sign-in or the codes do not match.
The link expires after ten minutes and can open only one browser sign-in request.
The code is a visual confirmation. It cannot replace the private browser cookie or Telegram approval.
The browser removes the invitation from its address bar before sending it in the setup request.
Permanent tokens never enter URLs or Telegram messages.

The approved browser receives an HttpOnly session cookie with a seven-day absolute lifetime.
A session also expires after twelve hours without an authenticated request.
HTTPS deployments use a Secure, host-only `__Host-theos-session` cookie with `SameSite=Strict`.
Local HTTP development uses the unprefixed cookie name.
You can reload the browser during confirmation or return to an active device session without entering the token.
On another device, enter your username and password, or send `/web` in Telegram for a new confirmation link.
A new confirmed Telegram sign-in replaces your previous saved token. Other active device sessions remain valid.
Send `/web revoke` in your private bot chat to revoke generated tokens and device sessions and remove your password and recovery phrase.
Sign-out ends the current browser session. It retains your saved credentials and other device sessions.

The browser uses your existing `telegram:<id>` owner, preferred name, personal records, and combined usage.
Browser conversations and Telegram conversations remain separate threads.
The application does not merge a configured browser account with Telegram by name.
The administrator account remains separate from new Telegram users.
Token reset and revocation retain personal records and history.

## Set up password login

The sign-in screen opens with **Username** and **Password**.
Existing account IDs and assigned usernames still work. Your saved data keeps its original owner.

1. Select **Set up a password** on the sign-in screen, or open a confirmed Telegram link.
2. Verify ownership with your existing access token or the Telegram confirmation.
3. Choose a username using 3–64 letters, numbers, or underscores. You can retain an existing account ID.
4. Enter and confirm a password from 12 to 128 characters.
5. Optionally select **Add a recovery phrase** before saving.
6. Select **Set password**. Save any generated recovery phrase, then select **Open workspace**.

Spaces are allowed. Capitals, numbers, and special characters are optional.
Theos rejects known common passwords and passwords made of one repeated character.
There is no strength-score requirement. Passwords are normalized to Unicode NFC; spaces are preserved.
Use **Show password** to check your entry. A rejected form retains your entry so you can correct it.

You can change your username, password, and recovery settings under **Browser password**.
Username changes never move or merge accounts. Another account's username or ID cannot be claimed.
Changing a password removes the previous recovery phrase. Select the replacement option to save a new one.
Changing or removing a password ends other sessions that signed in with that password.

### Recover a forgotten password

1. Select **Forgot password?**.
2. Enter your username and saved recovery phrase. Hyphens and spaces are interchangeable; case is ignored.
3. Enter and confirm a new password, then select **Reset password**.
4. Save the replacement recovery phrase. The old phrase cannot be used again.
5. Return to sign-in and enter your username and new password.

Recovery ends all browser sessions for that account. It does not automatically sign you in.
It preserves account roles, history, and separate API credentials.
A recovery phrase is optional. It contains eight randomly selected short words and is shown once.
Only a salted hash is stored. Copy or download it into private storage; it cannot be retrieved later.
The separate recovery controls in account settings require the current password.
Password setup and changes can issue a phrase together with the new password.

If you did not save a phrase, use **Don't have your recovery phrase?** to find the existing-access options.
In your private bot chat, `/password` opens password settings after confirmation and preserves your API token.
When the operator rotates a configured account's token, its old password, recovery phrase, and device sessions stop working.
Verify the new token to set up password login again.

### API access

Tokens remain available for terminal and API clients. They are separate from recovery phrases.
The browser keeps them out of ordinary sign-in. Existing token holders can verify their account through password setup.
After Telegram confirmation and password setup, **API access (advanced)** contains the one-time personal API token.
A new confirmed `/web` sign-in replaces that generated token while retaining other device sessions.

## Watch and control the browser

Give Theos a task in ordinary chat. A small live browser preview appears within the conversation when browsing starts.
The preview stays compact during sign-in and takeover. Select **Maximize** to enlarge it; **Minimize** or Escape returns it to chat.
Resizing preserves the live stream, current page, and who has control. There is no separate task-start screen.
You can also select the globe button in the conversation header.

Select **Take control** to use the current page. Click a field, then type or paste.
Open **Private input and navigation** for optional typing and navigation controls.
Use **Private input** to enter a password or verification code without a chat message.
Select **Resume Theos** when finished. Theos continues from the same page and saves the authenticated session.
Closing the panel keeps you in control until you resume.
Watch the page live while Theos works. You can take control at any time; an action already in progress may finish before control transfers.
Closing the panel or hiding the browser tab stops the live stream and keeps your saved login data.

For private Telegram tasks, select **Open browser** in the bot message. The Mini App verifies your Telegram identity and opens the same task without a separate Theos sign-in.
Sign in on the website only when needed. Select **Resume Theos** to save the browser state and continue in the original Telegram chat.
The server continues after you close the panel. Closing it while you have control keeps the task paused.

Under **Connections**, **Saved browser access** lists websites with stored cookies or other browser data.
Use **Forget** to delete one website's data, or **Forget all browser data** to clear the profile.
A saved entry does not confirm that the website still accepts the session.

## Telegram browser Mini App

The dedicated Mini App page is `/mini/browser` on the frontend's public HTTPS origin.
Private task messages contain an inline Web App button with the task ID. Telegram opens that URL inside its own client.
These buttons do not require a Main Mini App registration. An optional Main Mini App entry can use the same page without a query string.

After deployment, open **@BotFather**, select the existing Theos bot, and configure its **Main Mini App** URL as `https://YOUR_THEOS_HOST/mini/browser` if you want the persistent app entry.
Set compact opening mode in BotFather for that entry. Direct Mini App launch links can also specify `mode=compact`.
The viewer calls Telegram's expand method only when the user selects **Maximize**.
No new bot token, browser provider, database migration, or frontend dependency is required.
The existing `AGENT_TELEGRAM_TOKEN`, `AGENT_WEB_URL`, enrollment rules, and sandbox configuration remain in use.

The frontend loads Telegram's official Web App SDK only on the Mini App page.
The API verifies the complete signed `initData`, its timestamp, and the user's current enrollment and sender restrictions.
It issues a 30-minute capability for one private Telegram task. The capability stays in memory and is accepted only by `/api/telegram-mini/`.
It cannot open the workspace, read a Telegram transcript, or select another user's browser. No password or cookie value is sent through chat.
The Next.js proxy forwards Mini App capabilities only to that API. Ordinary workspace pages continue to refuse framing.
Only the Mini App page permits the official Telegram web client as a frame parent.

**Resume Theos** saves the profile and queues one continuation while releasing human control.
The scheduler rechecks enrollment, browser control revision, and conversation history, then uses the existing Telegram renderer to deliver the turn.
Queued work survives restart. Already claimed work and uncertain delivery are not replayed automatically; check Telegram before manually continuing an interrupted task.
If a newer conversation message or takeover supersedes the queued continuation, it does not act on the old request.

Minimizing the Mini App stops its stream and clears unsubmitted private input. Reopening it reconnects to the same browser.
An expired Mini App session must be opened again from Telegram. Website sessions remain in the encrypted owner browser profile and can be forgotten through Connections.
Real Telegram handset checks and live provider sign-in remain acceptance checks until performed.

References: [Telegram Mini Apps](https://core.telegram.org/bots/webapps), [launch validation](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app).

## Open a conversation

1. Open the Next.js frontend, on port 8080 with Compose or port 3000 during [local development](development.md#nextjs-frontend).
2. Enter your token.
3. Select **New conversation**.
4. Open **Settings** in the header, or in the sidebar on mobile.
5. Select an allowed model and reasoning effort.
6. Select **Save settings**.
7. Enter your message.
8. Select **Send**.

Model and reasoning choices use animated glass menus with a check beside the selected value.
Keyboard focus moves through separate rows while the current selection retains its checkmark.
Each menu matches its field width and opens above the field when space permits.
Use arrow keys, **Home**, **End**, or type a choice name to move through options.
Use **Enter** or **Space** to select a choice. **Escape** closes only the menu.
Reasoning choices follow the selected model. **Cancel** discards changes to both fields.

Manual sign-in submits the token once to `/api/auth/login` and receives a protected session cookie.
The frontend clears the token field after successful sign-in and removes previously saved tab tokens.
All sign-in methods keep session credentials outside JavaScript storage and URLs.
The API stores session fingerprints, checks expiry on each request, and revokes the current session at logout.
Changing a configured account token also invalidates sessions created from that token.
Origin checks and the custom request header protect browser mutations against CSRF.
The API limits failed sign-ins to twenty per upstream network address in fifteen minutes.
Password sign-in also limits failed attempts per account ID over the same period.
It returns the same error for invalid and expired tokens.
A configured trusted ingress can supply validated client addresses for separate limits.
See [frontend service settings](base-infra/environment-variables.md#nextjs-service-settings).
The conversation list contains only browser sessions for that user.
The sidebar contains conversations and workspace links.
Use the sidebar icon to hide or show conversations.
On mobile, the sidebar contains the theme button, Settings, and conversation actions.
The mobile chat has no top bar.

## Files and approvals

Select **+**, then **Attach files** to upload files.
The default file limit is 10 MiB.
Image checks also apply before the model receives an image.
Generated file links require the same authenticated owner.

Approval cards show the tool and saved action details.
Select **Approve** or **Deny** after reviewing the action.
The card clears when the server accepts the decision, before the resumed reply finishes.
The tool row then shows its current state without a duplicate waiting row.
After a connection error, the browser refreshes saved approvals when the server is reachable.
Approvals expire after 15 minutes.
The [tool catalog](tool-catalog.md#approval-boundary) lists protected actions.

## Continue or reset

Open **Conversation actions** beside the title, or in the sidebar on mobile.
**Resume conversation** continues saved work after an interruption or model-call limit.
Reopen the conversation if a browser stream disconnects.
The runtime can finish a turn after the browser stops reading events.
Check the saved result before repeating an external action.

**Reset conversation** clears the current history and approval history.
It retains personal records, files, and conversation model settings.
Model changes require a finished turn with no pending approvals.

## Personal activity and administrator access

**Activity & usage** appears for every signed-in user.
It shows only that user's conversations, model requests, token counts, costs, and tool activity.
The login token supplies the owner for every query.
Administrators also see only their own data in this view.

**Admin dashboard** appears for configured administrators.
It shows workspace totals and usage per user across all transports.
It also shows conversation IDs, model usage, traces, job status, and application logs.
Conversation titles and message history do not appear in the administrator response.

Charts summarize daily model requests, recorded cost, input/output tokens by model, and main-agent tool starts.
Choose **Last 7 days**, **Last 30 days**, or **Last 90 days**.
Chart dates use UTC and include today. Workspace totals and tables cover all time.
Model request counts include title and delegate requests.
Charts include complete records across transports, beyond the recent-row limits in diagnostic tables.

Hover over or tap a daily chart to inspect its values.
Select a model or tool bar for its breakdown. Expand **View exact values** for accessible exact values.
Cost charts exclude unpriced requests and show their count. Hollow points mark days without a recorded price.
Both usage views use glass panels, a theme-specific Theos logo, and a return-to-chat button that stays visible during scrolling.
On narrow screens, the arrow button returns to chat. Its accessible name remains **Back to chat**.
The glass chart-period picker offers 7, 30, and 90 days. Lifetime totals and detailed records stay separate from period charts.
Tap a day to inspect requests, tokens, or recorded USD. Use the arrow keys, **Home**, and **End** for keyboard selection.
Rankings show token splits and usage shares. Expand **View exact values** for every source row, including grouped models and tools.
The top navigation shares the pane material. Desktop panes tint on hover only. Mobile panes retain touch feedback.

The server enforces owner scope and administrator access independently of the visible buttons.
See [observability](base-infra/observability.md).

These access checks do not encrypt database contents.
An operator with database access can still read saved content.
Encryption onboarding and encrypted personal storage remain deferred.

## Costs, thinking, and tools

The sidebar shows your total cost across transports.
The conversation header shows the cost of the selected conversation, including usage before a reset.
Use `/usage` to open cost, request, and token cards.
The cards compare the selected conversation with your totals across transports.
Unpriced requests remain visible. Use **Refresh usage** to reload the totals.
New browser conversations receive a short title from the selected model after the first completed exchange.
The title can update once after three user messages clarify the topic.
Custom titles remain unchanged. A naming failure keeps the first-message fallback and the completed reply.
Title generation uses only bounded opening message text, has no tools, and contributes to usage totals.
Set `AGENT_AUTO_TITLES=false` to disable model-generated titles.
Costs use OpenRouter-reported amounts when available, then configured USD token estimates.
Missing rates show **Unavailable**. Mixed priced and unpriced usage shows **partial**.
Administrator cost tables include all saved conversations, including Telegram and terminal sessions.

Expand **Thinking** in chat to read the model's reasoning summary when available.
The section starts collapsed and also appears in saved conversations.
This display control does not change reasoning effort.
A glowing dot shows active thinking before reasoning text arrives and while the model generates its reply.
The dot uses the companion orb style from mini-theos and stops when the model finishes.
The browser respects the reduced-motion preference.

Select **Tools** to search the tools available to the current conversation.
Expand a tool to read its description and input schema.
Protected tools show **Approval required**.
Expand a tool call in chat to inspect its inputs, result, and status.
The view uses the runtime registry and does not execute tools.

## Markdown in chat

Thinking summaries and assistant replies render Markdown during streaming and after reloads.
Supported formatting includes headings, emphasis, lists, quotes, links, task lists, tables, inline code, and fenced code blocks.
Tables and code blocks scroll within the message on small screens.
Select **Copy** on a code block to copy its code.

Raw HTML appears as text. Unsafe links cannot execute scripts, and remote images appear as links.
Speech playback uses the rendered text without code toolbar labels.

## Interactive answers

Browser chat answers use OpenUI Lang with Theos components. Simple replies use a required visible summary.
Other replies can include metric grids, charts, goal rings, tables, linked evidence, status notes, or a reminder draft.
The OpenUI library defines each component and generates the matching model instructions and schema. The OpenUI renderer composes the answer.

Bar charts compare quantities with the same unit. Line charts show recorded time series and preserve gaps for missing samples.
Donut charts show parts of one total. Goal rings require a goal supplied by the user or a completed tool.
Hover, tap, or use arrow keys to inspect chart values. Expand **View exact values** for the underlying table.
Select chart legends to inspect a share or toggle a series. Different metrics, units, or currencies require separate charts.
The component library preserves earlier saved answers and uses the existing workspace palette and typography.

Calendar answers can show an agenda, one event, or an availability timeline.
The agenda groups returned events by date and shows their calendar, time, and duration.
Event cards show the location and source-provided links to open the event or join its meeting.
Timed events use the selected IANA timezone. All-day dates retain their exclusive end date and do not shift with the timezone.
Event descriptions stay collapsed until opened. They display as text.

Availability uses the requested range and the supplied Calendar free/busy results.
Select an interval or use arrow keys to inspect its time and duration. Expand **View time intervals** for the full list.
Free time applies across all checked calendars. Failed calendar reads leave unconfirmed gaps, rather than free time.
Coverage notes retain partial pages, query filters, and unavailable calendars. Displaying these views does not change events.

Search results use source cards with a domain, title, excerpt, and readable path.
The query label shows readable search terms. Site and file filters appear separately.
Expand **Search details** to inspect the original provider query, including operators such as `site:`.
The renderer removes repeated excerpt prefixes and excludes URLs from reference-ID labels. It preserves the saved source content.

The browser previews the interface while the model streams. It enables actions only when the answer finishes and the renderer confirms that the root, references, and components are valid. It does not show OpenUI source. If an answer cannot render, select **Explain in text** to request a plain-text explanation. That recovery turn uses the saved conversation and does not call tools.

Reminder forms keep edits as a draft. Select **Schedule reminder** to send the reviewed fields through the existing `schedule_reminder` tool and its approval rules. The server validates the date, timezone, recurrence, and daylight-saving time before the assistant calls the tool. Rendering a form does not save a reminder.
The repeat picker shares the settings menu's glass material and keyboard controls. The date field includes a matching calendar.
Custom recurrence uses weekday selection buttons. Saved drafts retain these selections after a reload.

The **Read aloud** control for an OpenUI answer reads only its visible summary. The browser saves the form draft and summary as display metadata. Terminal history shows the saved summary when available; otherwise it shows a notice to open that conversation in the browser.

If the browser stream ends early, the application reloads saved history and does not replay the turn. Review the conversation before sending another request.

The frosted composer starts with one line on mobile and desktop.
The **+** button sits on the left. Microphone and send buttons sit on the right.
Focus the input to expand it into a text row above the controls and message mode.
A draft keeps the composer expanded. Longer drafts grow up to 140px.
At mobile widths up to 700px, **Return** inserts a new line. Select **Send message** to send the draft.
On desktop, **Enter** sends the draft. **Shift + Enter** inserts a new line.
Select the message mode to open its glass menu above the input.
Normal has a conversation icon. Deep research has a search icon.
Use the arrow keys, **Home**, or **End** to move between modes.
Use **Enter** or **Space** to select a mode. **Escape** closes the menu.
The selected mode applies to one message.
Select **+** for attachments, commands, and conversation settings.
The browser preserves both color themes and respects reduced-motion and reduced-transparency preferences.
The composer floats above the chat. Content behind it blurs as you scroll.
On mobile, the Theos name appears in the sidebar.
A soft green tint rises from the full bottom edge in both themes, with minimal color at the top corner.
The dark theme uses less tint. The color remains visible through the sidebar, dialogs, and menus.
The panes show blurred content behind them, with moving edge highlights and light that follows pointer interaction.
Chromium also refracts backdrop pixels around the pane edges. Other browsers retain the CSS blur and edge highlights.
Dialog content scrolls inside the pane without moving its optical layer.
During microphone recording, three green waves move along the bottom edge.
Their height and opacity follow microphone volume. Stopping or canceling the recording stops the waves.
Reduced motion retains static feedback. The effect does not change the recorded audio.
The header has no private-workspace badge or status dot.
Idle input prompts rotate every eight seconds. Focus changes the placeholder to **Start Typing...**.
Phone layouts up to 700px use exaggerated philosophical prompts in three short words.
Examples include **Sue the void** and **Fix free will**.
Recording and transcription replace the placeholder with **Listening...** and **Transcribing...**.
If the field already contains a draft, voice feedback appears inside the composer below the controls.
Progress and errors also stay inside the composer. A completed transcription adds no readiness message.
In the light theme, user messages use the same green as the send button, with white text.
Dropdown arrows have a 14px right margin and reserved space for long values.

## Commands and generation settings

Type `/` in the message field to see commands and descriptions.
Use the arrow keys to select a suggestion.
On desktop, use **Enter** or **Tab** to insert it, then **Enter** to run it.
On mobile, select a suggestion, then select **Send message**. **Return** inserts a new line while suggestions are visible.
Use **Escape** to close suggestions.
`/help` and **+ → Commands & connections** show the command list and keyboard controls.
Select a command in the help dialog to run it or see its options.
Commands include `/new`, `/reset`, `/resume`, `/model`, `/reasoning`, `/settings`, `/tools`, `/connections`, `/usage`, and `/voice`.
Selecting `/model` or `/reasoning` opens a menu of supported options.
Submitting either command without an argument also opens its option menu.
`/thinking` remains a compatibility alias for `/reasoning`. It does not appear as a duplicate command.
`/settings` opens Settings. `/usage` opens the usage cards.
These controls do not send a prompt to the model.
`/resume` continues the saved model turn.

Type `@` at the start of a word to mention a connection.
Suggestions include `@gmail`, `@health`, `@zepto`, and configured workspace services such as `@sandbox`.
Each suggestion shows whether the account is connected, needs sign-in, or is not configured.
On desktop, use the arrow keys to select a suggestion, then **Enter** or **Tab** to insert it.
On mobile, select a suggestion to insert it. **Return** inserts a new line.
You can insert mentions anywhere in a draft, including multiple mentions in one request.
For example: `@gmail find the latest receipt and @zepto search for milk`.
Mentions enter the conversation as user text. They do not connect accounts or approve tools.
Connect an account through **Connections** when its suggestion shows **Sign-in required**.
Provider icons identify Gmail, Google Health, and Zepto in Connections and mention suggestions.
Workspace services use icons for execution, memory, search, storage, transcription, speech, weather, and skill resources.
The same icons appear in Connections and mention suggestions.

OpenRouter exposes seven model choices plus the existing default model.
The aliases are `glm-5.3`, `gpt-5.6-luna`, `sonnet-5.5`, `deepseek-flash-v4.1`, `gemini-3.8-flash`, `glm-5.3-flash`, and `qwen-3.8-27b`.
The runtime maps these aliases to provider model IDs.
An explicit operator allowlist controls which choices appear.

Select **Settings** in the header to configure the selected conversation.
The form contains the model, supported reasoning choices, generation parameters, and voice controls.
Expand **Generation parameters** in Settings for advanced controls.
`/voice` opens the same form at the voice controls.
Parameters include output token limit, temperature, Top P, Top K, seed, and repetition penalties where supported.
Empty fields use provider defaults.
SQLite saves generation values across restarts.
Select **Save settings** to apply all changes together. **Cancel** or **Escape** discards the draft.

Changing models removes unsupported values and bounds the output token limit.
The [OpenRouter catalog](https://openrouter.ai/api/v1/models) supplied the capability snapshot on 2026-10-06.

## Message tokens, timing, and timestamps

Each assistant reply shows output tokens, generation duration, and a timestamp below its text.
During streaming, the token estimate and elapsed time update automatically.
The `~` prefix marks an estimate from visible text and reasoning.
The final count uses provider usage when available, including reasoning tokens where the provider includes them.
Replies without provider usage retain the estimate.
Each model generation has its own duration. Tool execution and title generation do not add to that duration.

User messages also show their timestamps.
Dates use the browser's local time and include the year, such as `6 Oct 2026 14:32`.
Hover over the timestamp for the full date, time, and timezone.
New timestamps and final durations survive conversation reloads and application restarts.
Older messages retain their token counts, with an estimate when usage is unavailable. They receive no invented timestamps or durations.

## Microphone and speech playback

Configure the [voice services](speech-hosting.md) to enable microphone transcription and TTS playback.
Select the microphone icon and allow microphone access in the browser.
The message box glows with the theme accent during recording.
Microphone volume controls the glow intensity. Silence returns it to a soft baseline.
The glow stops when recording ends. Reduced motion keeps a static recording glow.
The local audio analyzer closes on stop, cancellation, errors, and page exit.
Select the stop icon to transcribe the recording or the cancel icon to discard it.
Recordings stop after two minutes or at the configured upload limit.
Review the transcript in the message field before sending it.
Microphone access requires HTTPS or localhost and browser MediaRecorder support.

Select the speaker icon on a reply to read it aloud.
The button shows a loading indicator while the service prepares audio, then a stop icon during playback.
Select the stop icon to stop playback. Select the speaker again to replay the cached audio.
Only one reply plays at a time. A conversation change stops playback.
Enable **Read new replies aloud** in voice settings for automatic playback in this tab.
Some browsers require another click on the speaker icon before audio can start.
Speech supports replies up to 12,000 characters.
The UI uses the configured transcription and Kokoro services, independently of native model audio support.
Audio files require the signed-in owner's token.

The login, header, and empty conversation use theme-specific logos from mini-theos.
Dark mode uses `design-lab/public/assets/theos-icon.png`. Light mode uses the app's Daylight icon.
The theme button shows a sun or moon for the available theme change.
Chat messages and the composer share a left gutter instead of a fixed, centered message column.
Attachment and command icons sit on the left. Microphone and send icons sit on the right.
Multiline drafts grow automatically. Streaming preserves your position when you scroll to earlier messages.
The mobile sidebar closes after navigation, with the backdrop button, or with **Escape**.
The [asset manifest](browser-asset-provenance.json) records its source and hash.

## Connections

The operator configures optional services through the existing environment settings.
Users authorize their own Gmail, Google Health, and Zepto accounts.

1. Select **Connections** or use `/connections`.
2. Select **Connect** for an available account service.
3. Authorize the account in the opened sign-in tab.
4. If a popup was blocked, select **Open sign-in** on the account card.
5. Wait for verified account access. A callback returns to the conversation or Connections where setup began.

Profile onboarding appears inside chat. Confirm a name and timezone, skip a question, or choose **Start chatting**.
Every connection is optional. Ask to connect an account, such as “Connect Gmail,” to open its controls in the conversation.
Connections remains available for account management. Profile progress is shared with Telegram for the same owner.
An expired or unsuccessful connection shows a retry action. Cancelling setup preserves an account connected before the attempt.

Google Health consent includes nutrition writes.
Connection enables exports of existing unsynced meals and future meal changes.
See [Google Health](google-health.md) before consent.

For Zepto's localhost callback, paste the complete return URL into the connection form.
Select **Finish connection**.
The return URL goes to the authenticated account endpoint, never to model history.
Public HTTPS callbacks complete the handoff directly when the provider permits that URI.
Unfinished Zepto setup expires after ten minutes and does not survive a server restart.

Use **Cancel setup** to invalidate a pending connection.
The provider tab can remain open after cancellation. Its old return link can no longer complete setup.
Use **Disconnect** to remove local credentials and cancel pending setup.
Health disconnection also cancels incomplete imports and meal exports.
Use the provider's account settings to remove remaining remote access when needed.

The view refreshes account status while open.
Account cards and workspace services share the glass material. Status badges distinguish saved authorization from service configuration.
**Connected** means Theos has saved authorization. It does not prove that every provider request will succeed.
**Workspace services** shows configured sandbox, memory, search, storage, transcription, speech, weather, and skill resources.
**Configured** does not prove service reachability or a successful live operation.
Sandbox tools already work in browser conversations when enabled.
Shell, Python, and browser execution require approval.
See [sandbox setup](sandbox.md) for the server and remote browser dependencies.

## Account boundaries

The browser token supplies the owner. A request or model cannot select another owner.
Personal records, files, and credentials belong to that owner across private conversations.
Conversation history, approvals, tool checkpoints, and sandbox references remain separate for each conversation.
An approval cannot authorize another conversation's action.
Google and Zepto callbacks bind consent to the owner who started setup.
Gmail sending retains draft review and approval. Zepto payment, cart confirmation, checkout, and order placement tools require approval.

Telegram-confirmed browser access uses the same owner as the enrolled private Telegram sender.
Existing configured browser accounts remain separate unless a future explicit account migration links them.
Configured browser IDs cannot start with `telegram:`, `telegram-group:`, or `terminal:`.
Keep each browser ID stable when rotating its token.
Groups and standalone terminal sessions receive no account tools.
Connected terminal clients use the authenticated browser owner's account access.

Source: [browser application](../src/theos/transports/browser/app.py), [connection routes](../src/theos/transports/browser/connections.py), and [browser assets](../web/src/).

## Explicit deep research

Select **Deep research** beside the composer before sending a research question.
The selection applies to that message and then returns to Normal.
You can also use `/research QUESTION`. Ordinary questions do not enable this mode.
Select **Research** above the conversation to inspect saved researchers, reports, sources, notes, transcripts, and summary checkpoints.
The records remain in the conversation's persistent SQLite database after a restart or conversation reset.
See [research behavior](runtime/deep-research.md) and the [call budget map](runtime/call-budgets.md).

## Light navigation readability

Light mode uses darker sidebar text for costs, account identity, conversation actions, and navigation controls.
The optical material retains its existing opacity, blur, saturation, and refraction.
The collapsed mobile navigation now has a header box behind its sidebar trigger.
This box lets the existing glass layer separate the trigger from messages during scrolling.
Dark mode retains its previous styles and layout.
The browser favicon and touch icon use the existing Theos Daylight image.

### Search images and logos

OpenUI source cards show search-provided thumbnails beside their excerpts. Mobile cards place the image above the excerpt.
Each image opens its original source page. Logos use provider metadata or an icon declared by the source origin.
Missing logos retain domain initials. Failed thumbnails collapse without hiding the title, excerpt, or link.
Saved answers without image fields remain compatible. They can use discovered site icons.

The authenticated `/api/search-image` route serves raster images from the same origin. It retains the existing content policy.
The server validates DNS addresses at connection time and checks each redirect. It sends no browser cookies or tokens to source sites.
Downloads allow three redirects, ten seconds, and two MiB per image. Logo discovery reads at most 256 KiB of HTML.
The shared cache holds at most 128 entries and 24 MiB for one hour. At most eight downloads run at once.
SVG and unsupported media use the fallback. Search tools preserve provider payloads and expose `image_url`, `image_alt`, and `logo_url` when supplied.
