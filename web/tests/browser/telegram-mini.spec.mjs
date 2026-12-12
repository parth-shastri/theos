import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const SESSION = "1".repeat(32);
const frame = readFileSync(
  new URL("./browser-login.png", import.meta.url),
).toString("base64");

async function fixture(page, info, { rejected = false, missing = false } = {}) {
  const state = {
    configured: true,
    started: true,
    human: true,
    blocked: false,
    revision: 1,
    reason: "Sign in to Northstar to continue.",
    channel: "telegram-private",
    continuation: null,
  };
  const calls = [];
  await page.route("https://telegram.org/js/telegram-web-app.js", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: "/* SDK provided by the isolated fixture */",
    }),
  );
  await page.addInitScript(
    ({ theme, missing, frame }) => {
      const events = new Map();
      window.__mini = {
        expanded: 0,
        closed: 0,
        streams: 0,
        aborted: 0,
        ready: 0,
      };
      window.__miniEvent = (name) => {
        for (const callback of events.get(name) || []) callback();
      };
      window.Telegram = {
        WebApp: {
          initData: missing ? "" : "signed-private-launch-fixture",
          colorScheme: theme,
          viewportStableHeight: innerHeight,
          isActive: true,
          ready: () => window.__mini.ready++,
          expand: () => window.__mini.expanded++,
          close: () => window.__mini.closed++,
          onEvent: (name, fn) => {
            if (!events.has(name)) events.set(name, new Set());
            events.get(name).add(fn);
          },
          offEvent: (name, fn) => events.get(name)?.delete(fn),
          BackButton: { show() {}, hide() {}, onClick() {}, offClick() {} },
        },
      };
      const original = window.fetch;
      window.fetch = (resource, options = {}) => {
        if (!String(resource).endsWith("/browser/stream"))
          return original(resource, options);
        window.__mini.streams++;
        let timer;
        const body = new ReadableStream({
          start(controller) {
            const send = (value) =>
              controller.enqueue(
                new TextEncoder().encode(
                  "data: " + JSON.stringify(value) + "\n\n",
                ),
              );
            send({ type: "ready", stream: "a".repeat(32) });
            send({ type: "url", url: "https://northstar.example/sign-in" });
            let seq = 0;
            const paint = () =>
              send({
                type: "frame",
                seq: ++seq,
                data: frame,
                metadata: {
                  deviceWidth: 1920,
                  deviceHeight: 1200,
                  timestamp: Date.now(),
                },
              });
            paint();
            timer = setInterval(paint, 150);
            options.signal.addEventListener(
              "abort",
              () => {
                clearInterval(timer);
                window.__mini.aborted++;
                controller.error(new DOMException("Canceled", "AbortError"));
              },
              { once: true },
            );
          },
          cancel() {
            clearInterval(timer);
          },
        });
        return Promise.resolve(
          new Response(body, {
            headers: { "content-type": "text/event-stream" },
          }),
        );
      };
    },
    { theme: info.project.use.colorScheme, missing, frame },
  );
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    expect(path.startsWith("/api/telegram-mini/")).toBe(true);
    const body = route.request().postData()
      ? route.request().postDataJSON()
      : null;
    const headers = await route.request().allHeaders();
    calls.push({ path, body, headers });
    if (path.endsWith("/auth"))
      return route.fulfill({
        status: rejected ? 403 : 200,
        json: rejected
          ? { detail: "Reopen the browser from your private Telegram chat." }
          : {
              token: "isolated-mini-capability",
              session_id: SESSION,
              expires: Date.now() / 1000 + 1800,
            },
      });
    expect(headers.authorization).toBe("Bearer isolated-mini-capability");
    expect(headers.cookie).toBeUndefined();
    if (path.endsWith("/resume"))
      Object.assign(state, {
        human: false,
        revision: 2,
        reason: "",
        continuation: "queued",
      });
    await route.fulfill({ json: state });
  });
  await page.goto(
    `/mini/browser?session=${SESSION}#tgWebAppData=private-launch-fragment`,
  );
  return { state, calls };
}

test("Telegram sign-in opens a compact viewer and Resume continues in chat", async ({
  page,
}, info) => {
  const { calls } = await fixture(page, info);
  const viewer = page.locator("#conversation-browser");
  await expect(viewer.locator("img")).toBeVisible();
  await expect(viewer).toHaveAttribute("role", "region");
  expect((await viewer.boundingBox()).width).toBeLessThanOrEqual(380);
  expect(await page.evaluate(() => window.__mini.expanded)).toBe(0);
  await expect(page).toHaveURL(/\/mini\/browser$/);
  await expect(page.locator("#login-form")).toHaveCount(0);
  await expect(page.locator("#message")).toHaveCount(0);
  await viewer
    .getByText("Private input and navigation", { exact: true })
    .click();
  await viewer
    .getByLabel("Private input", { exact: true })
    .fill("private-password");
  await viewer
    .getByRole("button", { name: "Type into page", exact: true })
    .click();
  await expect
    .poll(() =>
      calls.some((call) =>
        call.body?.events?.some((event) => event.text === "private-password"),
      ),
    )
    .toBe(true);
  const streams = await page.evaluate(() => window.__mini.streams);
  await viewer.getByRole("button", { name: "Maximize browser" }).click();
  expect(await page.evaluate(() => window.__mini.expanded)).toBe(1);
  await page.keyboard.press("Escape");
  await expect(viewer).toHaveAttribute("role", "region");
  expect(await page.evaluate(() => window.__mini.streams)).toBe(streams);
  await viewer
    .getByRole("button", { name: "Resume Theos", exact: true })
    .click();
  await expect(
    page.getByText(
      "Your task is continuing in Telegram. You can close this panel.",
      { exact: true },
    ),
  ).toBeVisible();
  expect(calls.filter((call) => call.path.endsWith("/resume"))).toHaveLength(1);
  await page.getByRole("button", { name: "Back to chat", exact: true }).click();
  expect(await page.evaluate(() => window.__mini.closed)).toBe(1);
  expect(
    await page.evaluate(() =>
      Object.values(localStorage).some((value) =>
        String(value).includes("isolated-mini-capability"),
      ),
    ),
  ).toBe(false);
  await page.screenshot({
    path: info.outputPath("telegram-browser-resumed.png"),
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("minimizing Telegram closes the viewer stream and reactivation reconnects", async ({
  page,
}, info) => {
  await fixture(page, info);
  const viewer = page.locator("#conversation-browser");
  await expect(viewer.locator("img")).toBeVisible();
  await viewer
    .getByText("Private input and navigation", { exact: true })
    .click();
  await viewer
    .getByLabel("Private input", { exact: true })
    .fill("unsubmitted-secret");
  await page.evaluate(() => window.__miniEvent("deactivated"));
  await expect
    .poll(() => page.evaluate(() => window.__mini.aborted))
    .toBeGreaterThan(0);
  await expect(viewer.getByLabel("Private input", { exact: true })).toHaveValue(
    "",
  );
  await page.evaluate(() => window.__miniEvent("activated"));
  await expect
    .poll(() => page.evaluate(() => window.__mini.streams))
    .toBeGreaterThan(1);
  await expect(viewer.locator("img")).toBeVisible();
});

test("rejected launches never fall back to workspace credentials", async ({
  page,
}, info) => {
  const { calls } = await fixture(page, info, { rejected: true });
  await expect(
    page.locator(".telegram-mini-app").getByRole("alert"),
  ).toContainText("Reopen the browser from your private Telegram chat.");
  await expect(page.locator("#conversation-browser")).toHaveCount(0);
  expect(calls.every((call) => call.path.endsWith("/auth"))).toBe(true);
});

test("ordinary browser visits require a Telegram launch", async ({
  page,
}, info) => {
  const { calls } = await fixture(page, info, { missing: true });
  await expect(
    page.locator(".telegram-mini-app").getByRole("alert"),
  ).toContainText(
    "Open this browser using the button in your private Theos Telegram chat.",
  );
  expect(calls).toHaveLength(0);
});

test("only the Mini App page permits Telegram framing", async ({
  page,
}, info) => {
  await fixture(page, info);
  const mini = await page.request.get("/mini/browser");
  expect(mini.headers()["content-security-policy"]).toContain(
    "frame-ancestors 'self' https://web.telegram.org https://*.web.telegram.org",
  );
  expect(mini.headers()["x-frame-options"]).toBeUndefined();
  const workspace = await page.request.get("/");
  expect(workspace.headers()["content-security-policy"]).toContain(
    "frame-ancestors 'none'",
  );
  expect(workspace.headers()["x-frame-options"]).toBe("DENY");
});
