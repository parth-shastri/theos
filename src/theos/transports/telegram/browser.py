"""Task-specific live browser buttons for private Telegram conversations."""

from urllib.parse import urlsplit

from theos.services.sandbox.links import browser_url


async def show_browser(bot, turn):
    owner, session_id = getattr(turn, "owner", ""), getattr(turn, "session_id", None)
    if not owner.startswith("telegram:") or not session_id or not bot.settings.web_url:
        return
    session = bot.runtime.session(owner, session_id)
    if session["channel"] != "telegram-private":
        return
    state = bot.runtime.browsers.control.status(owner, session_id)
    chat, topic = session["address"].split(":")
    url = browser_url(bot.settings, session_id)
    button = {"text": "🌐 Open browser"}
    button.update({"web_app": {"url": url}} if urlsplit(url).scheme == "https" else {"url": url})
    await bot.send(
        int(chat),
        state["reason"]
        if state["human"] and state["reason"]
        else "Watch the browser or take control when you need to.",
        int(topic) or None,
        markup={"inline_keyboard": [[button]]},
    )
