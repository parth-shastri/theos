"""Clear one website's browser data inside the sandbox, using its existing Playwright."""

import asyncio
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit


def matches(host, domain):
    return host == domain or host.endswith("." + domain)


async def forget(domain, profile=Path("/tmp/theos-browser/profile")):
    from playwright.async_api import async_playwright

    # agent-browser launches Chromium with a private local debugging port. It is
    # never exposed to the user, the application network, or the task workspace.
    port = int((profile / "DevToolsActivePort").read_text().splitlines()[0])
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0]
        state = await context.storage_state(indexed_db=True)
        origins = {
            item["origin"]
            for item in state["origins"]
            if matches(urlsplit(item["origin"]).hostname or "", domain)
        }
        for page in context.pages:
            uri = urlsplit(page.url)
            if matches(uri.hostname or "", domain):
                origins.add(f"{uri.scheme}://{uri.netloc}")
                # Retain tab labels but stop pages from immediately recreating login data.
                await page.goto("about:blank")
        page = await context.new_page()
        try:
            cdp = await context.new_cdp_session(page)
            for origin in origins:
                await cdp.send(
                    "Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "all"}
                )
            await context.clear_cookies(domain=re.compile(r"(^|\.)" + re.escape(domain) + r"$"))
        finally:
            await page.close()
        # Stopping Playwright disconnects; browser.close() would terminate the shared browser.


if __name__ == "__main__":
    asyncio.run(forget(sys.argv[1]))
