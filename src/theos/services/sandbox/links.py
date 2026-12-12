"""Public entry URLs; task IDs identify a page, never authorize access."""

from urllib.parse import urlencode


def browser_url(settings, session_id=None):
    if not settings.web_url:
        raise ValueError("The deployment's web address is required.")
    return (
        settings.web_url
        + "/mini/browser"
        + ("?" + urlencode({"session": session_id}) if session_id else "")
    )
