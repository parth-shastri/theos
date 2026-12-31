"""Prepare illustrations for model inspection, then publish an immutable version."""

import hashlib
import json
import shlex
from datetime import timedelta
from importlib.resources import files
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field

from harness import RunContext, tool
from theos.prompts import render
from theos.storage.messages import display_metadata

from .document import document


def illustration_tools(client, owner, session_id):
    @tool
    async def illustrate(
        ctx: RunContext,
        path: Annotated[str | None, Field(max_length=1000)] = None,
        title: Annotated[str, Field(max_length=160)] = "",
        description: Annotated[str, Field(max_length=1000)] = "",
        review_id: Annotated[str | None, Field(pattern=r"^[a-f0-9]{32}$")] = None,
        design: Literal["diagram", "visual"] | None = None,
    ):
        """Call with design="visual" for custom analysis, timelines, comparisons, editorial or interactive visuals. Call without arguments for technical drawings. Both return design instructions and a starter. Prepare a self-contained fragment from /workspace with path, title, and a text description. Checks desktop/mobile in both themes and supplies four screenshots as image inputs. Inspect them, fix issues, and prepare again when needed. Publish the checked immutable version after inspection by calling with only review_id. Never use attach_file to bypass illustration review."""
        if not path and not review_id and not title and not description:
            assets = files(__package__)
            if design == "visual":
                return {
                    "instructions": render("illustrations/visual.md"),
                    "starter_fragment": assets.joinpath("visual.html").read_text(),
                }
            return {
                "instructions": render("illustrations/guide.md"),
                "starter_fragment": assets.joinpath("starter.html").read_text(),
            }
        if design:
            raise ValueError("Use design only when requesting instructions.")
        if review_id:
            if path or title or description:
                raise ValueError("Publish with review_id only.")
            review = client.db.record(owner, "illustration_review", review_id)
            if review["session"] != session_id:
                raise ValueError("Review this illustration in its original conversation.")
            seen = {
                display_metadata(message).get("workspace_inspection") for message in ctx.history
            }
            if not set(review["images"]).issubset(seen):
                raise ValueError("Inspect all four screenshot inputs before publishing.")
            # Publishing needs no live sandbox. It uses the exact checked catalog bytes.
            content = await client.files.read(owner, review_id)
            if hashlib.sha256(content).hexdigest() != review["digest"]:
                raise ValueError("The illustration version changed. Prepare a fresh review.")
            review["published"] = True
            client.db.put_record(owner, "illustration_review", review_id, review)
            return {
                "file_id": review_id,
                "name": review["title"] + ".html",
                "media_type": "text/html",
                "illustration": True,
                "title": review["title"],
                "description": review["description"],
                "preview_file_id": review["images"][0],
            }
        if not path or not title.strip() or not description.strip():
            raise ValueError("Supply path, title, and a meaningful text description.")
        source = client.workspace_path(path)
        sandbox = await client.get(owner, session_id)
        fragment = (await client.read_bytes(sandbox, source)).decode("utf-8")
        content = document(fragment, title, description).encode()
        work = "/tmp/theos-illustrations/" + uuid4().hex
        setup = await sandbox.commands.run("mkdir -p " + shlex.quote(work))
        if getattr(setup, "error", None):
            raise RuntimeError("The illustration preview directory could not be prepared.")
        await sandbox.files.write_file(work + "/document.html", content)
        await sandbox.files.write_file(
            work + "/check.py", files(__package__).joinpath("check.py").read_bytes()
        )
        from opensandbox.models.execd import RunCommandOpts

        checked = await sandbox.commands.run(
            "python "
            + shlex.quote(work + "/check.py")
            + " "
            + shlex.quote(work + "/document.html")
            + " "
            + shlex.quote(work),
            opts=RunCommandOpts(timeout=timedelta(seconds=60)),
        )
        if getattr(checked, "error", None):
            raise ValueError(
                "Illustration rendering failed. Check the fragment and sandbox Chromium runtime."
            )
        report = json.loads(await client.read_bytes(sandbox, work + "/report.json"))
        checks = report.get("checks", [])
        expected = {(width, theme) for width in (736, 320) for theme in ("light", "dark")}
        if {(item["width"], item["theme"]) for item in checks} != expected or len(checks) != 4:
            raise ValueError("The illustration needs all four layout checks.")
        issues = [
            f"{item['width']}/{item['theme']}: {issue}"
            for item in checks
            for issue in item["issues"]
        ]
        images = []
        for item in checks:
            # Use our own paths; a generated report cannot select another sandbox file.
            filename = f"{item['width']}-{item['theme']}.png"
            data = await client.read_bytes(sandbox, work + "/" + filename)
            image = client.files.save(owner, filename, "image/png", data)
            images.append(image["id"])
        ctx.state.setdefault("view_images", []).extend(images)
        if issues:
            return {
                "ready": False,
                "issues": issues[:40],
                "next_step": "Inspect the screenshot inputs, fix the layout, and prepare again. Nothing was published.",
            }
        row = client.files.save(owner, title + ".html", "text/html", content)
        client.db.put_record(
            owner,
            "illustration_review",
            row["id"],
            {
                "session": session_id,
                "title": title,
                "description": description,
                "digest": hashlib.sha256(content).hexdigest(),
                "images": images,
                "published": False,
            },
        )
        return {
            "ready": True,
            "review_id": row["id"],
            "checks": [
                {key: item[key] for key in ("width", "theme", "height", "labels", "figures")}
                for item in checks
            ],
            "next_step": "Inspect all four image inputs for the main point, accurate values, layout, contrast, readability, and any connector anchors. Fix and prepare again if needed. Then publish with review_id only.",
        }

    return [illustrate]
