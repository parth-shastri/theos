"""Private, owner-bound controls for proactive suggestions."""

from typing import get_args

from theos.services.nudges import preferences as prefs

from . import menus


async def show(bot, session, chat, topic, argument="", callback=None):
    owner = session["owner"]
    if not prefs.allowed(bot.runtime, session):
        await bot.send(chat, "Use /nudges in your private chat after /start.", topic)
        return
    state = prefs.read(bot.db, owner)
    config = state["config"].copy()
    notice = ""
    if callback:
        _, action, revision = callback["data"].split(":", 2)
        if revision != state["revision"]:
            notice = "Settings changed. Check your choices again."
        else:
            argument = action
    action, _, value = argument.partition(" ")
    try:
        if action:
            if action in prefs.LABELS:
                selected = list(config["sources"])
                if action in selected:
                    selected.remove(action)
                else:
                    selected.append(action)
                config.update(sources=selected, enabled=False)
                notice = "Selection saved. Turn on nudges when ready."
            elif action in {"on", "off"}:
                config["enabled"] = action == "on"
            elif action == "hours":
                start, end = value.split()
                config.update(start_hour=int(start), end_hour=int(end), enabled=False)
            elif action == "limit":
                config.update(limit=int(value), enabled=False)
            elif action == "focus":
                config.update(priority=value.strip(), enabled=False)
            else:
                raise ValueError
            prefs.configure(
                bot.runtime,
                owner,
                session["id"],
                prefs.Preferences.model_validate(config),
                state["revision"],
            )
    except ValueError:
        notice = "Choose a source before enabling. Use whole hours, a limit of 1 to 3 and a focus up to 200 characters."
    if callback:
        await bot.api("answerCallbackQuery", {"callback_query_id": callback["id"], "text": ""})
    state = prefs.read(bot.db, owner)
    config = state["config"]
    enabled = config["enabled"]
    status = (
        ("On in the browser" if state.get("channel") == "browser" else "On in Telegram")
        if enabled
        else "Off"
    )
    text = (
        f"Nudges · {status}\n"
        f"{config['start_hour']:02}:00 to {config['end_hour']:02}:00 · {prefs.timezone(bot.runtime, owner)} · up to {config['limit']} daily\n"
        f"Focus: {config['priority'] or 'Timely next steps'}\n\n"
        "Every 30 minutes during these hours, Theos can send selected information to its model for a read-only review. "
        "Reviews can use model credits. Gmail includes short previews. Chat includes up to four of your messages. "
        "Select your primary calendar to pause when busy or availability is unknown. "
        "Suggestions appear in private notifications. Enabling here also sends them to this chat. "
        "Editing pauses reviews until you turn them back on. Only connected sources are available.\n\n"
        "Change with /nudges hours 9 20, /nudges limit 2 or /nudges focus Finish the proposal. "
        "Stop with /nudges off."
    )

    def button(label, action):
        return {"text": label, "callback_data": f"nudges:{action}:{state['revision']}"}

    rows = [
        [button(("✓ " if key in config["sources"] else "○ ") + label, key)]
        for key, label in prefs.LABELS.items()
    ]
    rows.append([button("Turn off nudges", "off") if enabled else button("Turn on here", "on")])
    await menus.show(
        bot,
        owner,
        chat,
        topic,
        (notice + "\n\n" if notice else "") + text,
        {"inline_keyboard": rows},
        "nudges",
    )


async def deliver(bot, session, identifier, text, source):
    chat, topic = session["address"].split(":")
    buttons = [
        {"text": label, "callback_data": f"nf:{identifier}:{choice}"}
        for label, choice in [
            ("Useful", "useful"),
            ("Later · 2h", "later"),
            ("Mute " + source, "mute"),
        ]
    ]
    await bot.send(
        int(chat), text, int(topic) or None, {"inline_keyboard": [buttons[:2], buttons[2:]]}
    )


async def respond(bot, session, callback):
    identifier, _, choice = callback["data"][3:].partition(":")
    changed = (
        prefs.allowed(bot.runtime, session)
        and choice in get_args(prefs.Feedback)
        and prefs.feedback(bot.db, session["owner"], identifier, choice)
    )
    text = {
        "useful": "Thanks, noted.",
        "later": "Nudges paused for two hours.",
        "mute": "Source muted.",
    }.get(choice)
    await bot.api(
        "answerCallbackQuery",
        {
            "callback_query_id": callback["id"],
            "text": text if changed else "This feedback is no longer active.",
        },
    )
