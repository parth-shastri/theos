"""Illustrations require checked, inspected versions and retain owner boundaries."""

import hashlib
import json
from html import unescape
from importlib.resources import files
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from harness import RunContext, UserMessage
from theos.services.illustrations.document import document
from theos.services.illustrations.tools import illustration_tools
from theos.storage.messages import update_display_metadata
from theos.transports.telegram.media import deliver_illustration

from .test_browser_auth import browser


def reviewed(runtime, session="chat", published=False):
    html = document(
        "<svg data-figure></svg><p data-label>Example</p>", "Example", "A text alternative."
    )
    row = runtime.files.save("alice", "example.html", "text/html", html.encode())
    runtime.db.put_record(
        "alice",
        "illustration_review",
        row["id"],
        {
            "session": session,
            "title": "Example",
            "description": "A text alternative.",
            "digest": hashlib.sha256(html.encode()).hexdigest(),
            "images": [str(i) * 32 for i in range(1, 5)],
            "published": published,
        },
    )
    return row


async def execute(runtime, ctx, **kwargs):
    tool = illustration_tools(runtime.sandboxes, "alice", "chat")[0]
    return await tool.execute(tool.input_model(**kwargs), ctx)


def test_fragment_contract_and_wrapper_do_not_allow_embedded_pages():
    for fragment in (
        '<iframe src="https://example.com">',
        '<meta http-equiv="refresh">',
        '<script src="/script.js"></script>',
        "<html></html>",
    ):
        with pytest.raises(ValueError):
            document(fragment, "Title", "Description")
    source = document("<p data-label>Text</p>", "<title>", 'Description "escaped"')
    assert source.index("Content-Security-Policy") < source.index("<main")
    assert "connect-src 'none'" in unescape(source) and "form-action 'none'" in unescape(source)
    assert "&lt;title&gt;" in source


async def test_instructions_need_no_workspace_and_publication_requires_all_screenshot_inputs(
    runtime,
):
    ctx = RunContext(None)
    guide = await execute(runtime, ctx)
    assert "shallow oblique" in guide["instructions"] and "data-figure" in guide["starter_fragment"]
    row = reviewed(runtime)
    with pytest.raises(ValueError, match="Inspect all four"):
        await execute(runtime, ctx, review_id=row["id"])
    ctx.history.extend(
        update_display_metadata(UserMessage("Inspected"), {"workspace_inspection": str(i) * 32})
        for i in range(1, 5)
    )
    result = await execute(runtime, ctx, review_id=row["id"])
    assert result["file_id"] == row["id"] and result["illustration"] is True
    assert runtime.db.record("alice", "illustration_review", row["id"])["published"]


async def test_publication_rejects_another_conversation_and_modified_bytes(runtime, monkeypatch):
    ctx = RunContext(None)
    row = reviewed(runtime, session="another")
    with pytest.raises(ValueError, match="original conversation"):
        await execute(runtime, ctx, review_id=row["id"])
    row = reviewed(runtime)
    ctx.history.extend(
        update_display_metadata(UserMessage("Inspected"), {"workspace_inspection": str(i) * 32})
        for i in range(1, 5)
    )
    monkeypatch.setattr(runtime.files, "read", AsyncMock(return_value=b"changed"))
    with pytest.raises(ValueError, match="version changed"):
        await execute(runtime, ctx, review_id=row["id"])


async def test_browser_requires_authentication_ownership_and_publication(runtime):
    row = reviewed(runtime)
    path = "/api/illustrations/" + row["id"]
    async with browser(runtime) as client:
        assert (await client.get(path)).status_code == 401
        await client.post("/api/auth/login", json={"token": "a" * 32})
        assert (await client.get(path)).status_code == 404
        review = runtime.db.record("alice", "illustration_review", row["id"])
        review["published"] = True
        runtime.db.put_record("alice", "illustration_review", row["id"], review)
        response = await client.get(path)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["description"] == "A text alternative."
        rendered = await client.get(path + "/frame")
        assert rendered.status_code == 200
        assert "sandbox allow-scripts" in rendered.headers["content-security-policy"]
        assert "frame-ancestors 'self'" in rendered.headers["content-security-policy"]
        assert rendered.headers["content-type"].startswith("text/html")
        await client.post("/api/auth/login", json={"token": "b" * 32})
        assert (await client.get(path)).status_code == 404
        assert (await client.get(path + "/frame")).status_code == 404


async def test_prepare_queues_four_screenshots_but_never_publishes_failed_layout(
    runtime, monkeypatch
):
    starter = files("theos.services.illustrations").joinpath("starter.html").read_bytes()
    # A genuine image is needed because catalog validation rejects invalid PNG bytes.
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (20, 20)).save(buffer, format="PNG")
    checks = [
        {"width": width, "theme": theme, "issues": [], "height": 400, "labels": 4, "figures": 3}
        for width in (736, 320)
        for theme in ("light", "dark")
    ]
    sandbox = SimpleNamespace(
        commands=SimpleNamespace(run=AsyncMock(return_value=SimpleNamespace(error=None))),
        files=SimpleNamespace(write_file=AsyncMock()),
    )
    monkeypatch.setattr(runtime.sandboxes, "get", AsyncMock(return_value=sandbox))

    async def read(box, path):
        if path.endswith("report.json"):
            return json.dumps({"checks": checks}).encode()
        return buffer.getvalue() if path.endswith(".png") else starter

    monkeypatch.setattr(runtime.sandboxes, "read_bytes", read)
    ctx = RunContext(None)
    prepared = await execute(
        runtime, ctx, path="diagram.html", title="Diagram", description="A flow."
    )
    assert prepared["ready"] and "file_id" not in prepared
    assert len(ctx.state["view_images"]) == 4
    assert not runtime.db.record("alice", "illustration_review", prepared["review_id"])["published"]
    checks[0]["issues"] = ["Label overlap"]
    failed = await execute(
        runtime, RunContext(None), path="diagram.html", title="Diagram", description="A flow."
    )
    assert not failed["ready"] and "review_id" not in failed
    assert "Label overlap" in failed["issues"][0]


async def test_telegram_delivers_owned_preview_and_private_link(runtime):
    row = reviewed(runtime, published=True)
    review = runtime.db.record("alice", "illustration_review", row["id"])
    preview = runtime.files.save("alice", "preview.txt", "text/plain", b"preview fixture")
    review["images"][0] = preview["id"]
    runtime.db.put_record("alice", "illustration_review", row["id"], review)
    bot = SimpleNamespace(
        runtime=runtime, settings=SimpleNamespace(web_url="https://theos.test"), api=AsyncMock()
    )
    await deliver_illustration(bot, "alice", 123, 4, {"file_id": row["id"]})
    method, payload = bot.api.call_args.args
    assert method == "sendDocument" and payload["message_thread_id"] == "4"
    assert payload["caption"] == "Example\nA text alternative."
    assert "/?illustration=" + row["id"] in payload["reply_markup"]
    with pytest.raises(LookupError):
        await deliver_illustration(bot, "bob", 123, None, {"file_id": row["id"]})


async def test_custom_visual_guide_requires_the_same_review(runtime):
    ctx = RunContext(None)
    visual = await execute(runtime, ctx, design="visual")
    assert "Reference compositions" in visual["instructions"]
    assert "Inspect all four" in visual["instructions"]
    assert "data-check-state" in visual["starter_fragment"]
    assert "data-figure" in visual["starter_fragment"]
    with pytest.raises(ValueError, match="design only"):
        await execute(runtime, ctx, design="visual", review_id="a" * 32)
