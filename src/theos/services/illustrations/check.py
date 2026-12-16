"""Run inside the task sandbox. Chromium checks the exact publication document."""

import argparse
import asyncio
import json
import os
from html import escape
from pathlib import Path


async def check(source, destination):
    from playwright.async_api import async_playwright

    document = Path(source).read_text()
    output = Path(destination)
    output.mkdir(parents=True, exist_ok=True)
    results = []
    async with async_playwright() as playwright:
        executable = os.environ.get("THEOS_BROWSER_EXECUTABLE") or os.environ.get("CHROME")
        browser = await playwright.chromium.launch(
            headless=True, **({"executable_path": executable} if executable else {})
        )
        try:
            for width in (736, 320):
                for theme in ("light", "dark"):
                    context = await browser.new_context(
                        viewport={"width": width, "height": 900},
                        color_scheme=theme,
                        reduced_motion="reduce",
                        service_workers="block",
                        has_touch=width == 320,
                        is_mobile=width == 320,
                    )
                    # Generated code can run locally, but cannot reach any host or service.
                    await context.route("**/*", lambda route: route.abort())
                    page = await context.new_page()
                    errors = []
                    page.on("pageerror", lambda error, found=errors: found.append(str(error)[:240]))
                    await page.set_content(
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        '<body style="margin:0"><iframe sandbox="allow-scripts" '
                        'style="border:0;width:100%;height:2400px" srcdoc="'
                        + escape(document, quote=True)
                        + '"></iframe></body>'
                    )
                    frame = page.frames[1]
                    await frame.wait_for_function("window.__theosReady === true", timeout=5000)
                    await frame.evaluate("document.fonts.ready")
                    await page.wait_for_timeout(100)
                    result = await frame.evaluate("window.__theosLayout()")
                    # Inspect all declared presentation states as well as the initial view.
                    controls = frame.locator("[data-check-state]")
                    if await controls.count() > 8:
                        result["issues"].append("Use at most eight checked presentation states.")
                    for index in range(min(8, await controls.count())):
                        control = controls.nth(index)
                        label = (await control.inner_text())[:80]
                        await control.click(timeout=2000)
                        await page.wait_for_timeout(50)
                        state = await frame.evaluate("window.__theosLayout()")
                        result["issues"].extend(label + ": " + issue for issue in state["issues"])
                    # Restore the initial document for the screenshots supplied to the model.
                    await page.set_content(
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        '<body style="margin:0"><iframe sandbox="allow-scripts" '
                        'style="border:0;width:100%;height:2400px" srcdoc="'
                        + escape(document, quote=True)
                        + '"></iframe></body>'
                    )
                    frame = page.frames[1]
                    await frame.wait_for_function("window.__theosReady === true", timeout=5000)
                    await page.wait_for_timeout(50)
                    if result["height"] > 2400:
                        result["issues"].append("Illustration exceeds 2400 pixels in height.")
                    result["issues"].extend(errors)
                    # Screenshots stay bounded, even for a broken generated layout.
                    height = min(2400, max(120, result["height"]))
                    await page.locator("iframe").evaluate(
                        "(node, height) => node.style.height = height + 'px'", height
                    )
                    screenshot = output / f"{width}-{theme}.png"
                    await page.locator("iframe").screenshot(path=str(screenshot))
                    results.append(
                        {"width": width, "theme": theme, "screenshot": str(screenshot), **result}
                    )
                    await context.close()
        finally:
            await browser.close()
    (output / "report.json").write_text(json.dumps({"checks": results}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    asyncio.run(check(args.source, args.destination))
