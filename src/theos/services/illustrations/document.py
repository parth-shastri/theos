"""Build self-contained documents for an untrusted, isolated illustration frame."""

from html import escape
from html.parser import HTMLParser
from importlib.resources import files

MAX_FRAGMENT_BYTES = 262_144
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; connect-src 'none'; font-src 'none'; frame-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; worker-src 'none'"
)


class FragmentParser(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag in {"html", "head", "body", "meta", "base", "iframe", "object", "embed", "link"}:
            raise ValueError(
                "Use a self-contained fragment without document or embedded page tags."
            )
        if tag == "script" and dict(attrs).get("src"):
            raise ValueError(
                "Keep illustration scripts inline; external resources are unavailable."
            )


def document(fragment, title, description):
    """Apply the same theme, layout runtime, and policy in preview and delivery."""
    if not fragment.strip() or len(fragment.encode()) > MAX_FRAGMENT_BYTES:
        raise ValueError("Use an illustration fragment between 1 byte and 256 KiB.")
    FragmentParser().feed(fragment)
    assets = files(__package__)
    style = assets.joinpath("frame.css").read_text()
    script = assets.joinpath("frame.js").read_text()
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="' + escape(CSP, quote=True) + '">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>" + escape(title) + "</title><style>" + style + "</style></head><body>"
        '<main id="theos-illustration" aria-label="'
        + escape(description, quote=True)
        + '">'
        + fragment
        + "</main><script>"
        + script
        + "</script></body></html>"
    )
