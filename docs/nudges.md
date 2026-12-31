# Private nudges

Nudges start off. Theos can periodically check specific sources for a small step worth taking now.
For example, a reminder about a proposal and an upcoming calendar review might prompt Theos to suggest opening your draft before the meeting.

## Choose what to review

In a private Telegram chat, open `/nudges`, choose sources and tap **Turn on here**.
Editing settings pauses the review until you turn it on again.

- `/nudges hours 9 20` allows suggestions from 09:00 until 20:00 in your profile timezone.
- `/nudges limit 2` lowers the daily maximum. Choose one to three.
- `/nudges focus Finish the proposal by Thursday` sets a priority. Use `/nudges focus` alone to clear it.
- `/nudges off` stops reviews.

In the browser, open **Notifications → Proactive nudges**. Select sources, set hours and a daily limit, check **Enable nudges** and save.
Uncheck and save to stop. Saving here selects delivery in Notifications only.
Enabling in Telegram delivers to that private chat and the browser inbox. The settings are shared by the same account across these channels.
If you select chat, the conversation you use to save is the one reviewed. Group chats and terminal conversations cannot enable nudges.

## What the model can see

Theos shares the current time, optional priority, recent source and feedback categories, and a limited selection from the sources you choose.
The configured model can incur usage costs even when it chooses silence. Keep private codes and credentials out of your priority.

| Source | Scope per review |
| --- | --- |
| Primary calendar | Free/busy and up to eight upcoming event titles and times in the next six hours. Busy now, busy within five minutes or unavailable free/busy information defers the entire check. |
| Unread Gmail | Up to five recent unread inbox messages from a two-day search. Subject, date and short snippet when available. |
| Public Slack mentions | Short results from the connected account's public search for messages to you since yesterday. No private search fallback. |
| GitHub alert count | Number of unread, undismissed alerts from the past day. Requires the GitHub notification subscription. |
| Upcoming reminders | Up to eight pending reminders due in 15 minutes to six hours. The original reminder remains scheduled. |
| Recent messages in this chat | Up to four of your recent text messages from the last three days. Skips attachments, interface actions, slash commands and scheduled prompts. |
| Sleep and steps | Daily sleep duration and steps from at least three recent completed days in the saved Health summary. Skips imports over 14 hours old. |
| Meals and workouts | Recent logged types, completion status and times from up to six entries in three days. |

Except for the calendar availability check, unavailable sources are skipped. A selected source can become available when you connect it.
Without the calendar selected, Theos cannot check for meetings. Review suggestions against original records because inputs can be partial or out of date.

## Timing and feedback

The default window is 09:00–21:00 local time. While eligible, Theos checks at most once every 30 minutes under unchanged settings.
It waits at least two hours between suggestions and sends at most three per local day.
It skips active conversations, pending approvals and exhausted runs. Checks missed during downtime do not accumulate.
The model receives no tools. It can suggest an action, but cannot send mail, change your calendar or place an order.
A suggestion needs valid evidence references and a high model rating. The rating can be wrong.

Each suggestion lists its sources. For seven days, choose one response.

- **Useful** gives the primary source a little more weight in later reviews.
- **Later** or **Pause 2 hours** pauses all suggestions for two hours. Theos reassesses current information after that.
- **Mute** removes the first named source. Removing the last source stops nudges.

Theos keeps settings, fingerprints for repeat suppression, timestamps, source names and feedback in SQLite.
A review drops feedback history older than seven days. The same evidence is normally suppressed for 48 hours.
The suggestion itself follows the usual notification history rules. Theos saves it before sending to Telegram and avoids a second send if delivery is uncertain.
