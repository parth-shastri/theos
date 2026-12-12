import { test, expect } from "@playwright/test";
import { startChatting } from "./setup.mjs";
import { readFileSync } from "node:fs";

const frame = readFileSync(
  new URL("./browser-login.png", import.meta.url),
).toString("base64");

const token =
  process.env.THEOS_E2E_TOKEN || "nextjs-browser-preview-token-123456789";

async function fixture(page, { telegram = false, journey = false } = {}) {
  const state = {
    configured: true,
    started: false,
    revision: 0,
    human: false,
    blocked: false,
    reason: "",
  };
  const actions = [],
    turns = [];
  await page.addInitScript(
    ({ frame }) => {
      const original = window.fetch;
      window.__browserFrames = 0;
      window.__browserStreams = 0;
      window.fetch = async (resource, options = {}) => {
        if (!String(resource).endsWith("/browser/stream"))
          return original(resource, options);
        window.__browserStreams++;
        let timer;
        const body = new ReadableStream({
          start(controller) {
            const send = (event) =>
              controller.enqueue(
                new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`),
              );
            send({ type: "ready", stream: "a".repeat(32) });
            send({ type: "url", url: "https://login.example.test/signin" });
            const render = () =>
              send({
                type: "frame",
                seq: ++window.__browserFrames,
                data: frame,
                metadata: {
                  deviceWidth: 1920,
                  deviceHeight: 1200,
                  timestamp: Date.now(),
                },
              });
            render();
            timer = setInterval(render, 150);
            options.signal.addEventListener(
              "abort",
              () => {
                clearInterval(timer);
                controller.error(new DOMException("Canceled", "AbortError"));
              },
              { once: true },
            );
          },
          cancel() {
            clearInterval(timer);
          },
        });
        return new Response(body, {
          headers: { "content-type": "text/event-stream" },
        });
      };
    },
    { frame },
  );
  await page.route("**/api/me", async (route) => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    await route.fulfill({
      json: {
        ...(await response.json()),
        browser: true,
        journey: { needed: false, step: "ready" },
      },
    });
  });
  await page.route("**/api/sessions/*/browser**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const body =
      route.request().method() === "POST" && route.request().postData()
        ? route.request().postDataJSON()
        : {};
    if (path.endsWith("/take-control")) {
      state.human = true;
      state.started = true;
      state.revision++;
    }
    if (path.endsWith("/resume")) {
      state.human = false;
      state.revision++;
    }
    if (path.endsWith("/action")) actions.push(body);
    if (path.endsWith("/input")) actions.push(...body.events);
    await route.fulfill({
      json: {
        ...state,
        channel: telegram ? "telegram-private" : "browser",
      },
    });
  });
  await page.route("**/api/sessions/*/turn", async (route) => {
    turns.push(route.request().postDataJSON());
    const answer =
      turns.length === 1
        ? "Northstar needs you to sign in. Use the browser preview and resume me when ready."
        : "Your latest Northstar invoice is NS-1042: ₹1,499, dated 1 December 2026. It is marked paid.";
    if (journey && turns.length === 1)
      Object.assign(state, {
        started: true,
        human: true,
        revision: 1,
        reason: "Sign in to Northstar to find your latest invoice.",
      });
    const events = journey
      ? [
          { type: "text", text: answer },
          { type: "assistant_complete", text: answer },
          { type: "done", status: "completed" },
        ]
      : [{ type: "done", status: "completed" }];
    await route.fulfill({
      contentType: "text/event-stream",
      body: events
        .map((event) => "data: " + JSON.stringify(event) + "\n\n")
        .join(""),
    });
  });
  await page.goto(telegram ? "/?browser_session=telegram-test" : "/");
  await page.locator("#token").fill(token);
  await page.locator("#login-form button[type=submit]").click();
  await startChatting(page);
  await expect(page.locator("#login-form button[type=submit]")).toBeEnabled();
  return {
    state,
    actions,
    turns,
    frames: () => page.evaluate(() => window.__browserFrames),
  };
}

test("browser appears during work, supports private takeover, and resumes the same conversation", async ({
  page,
}, info) => {
  const { state, actions, turns, frames } = await fixture(page);
  const panel = page.locator("#conversation-browser");
  await expect(panel).toBeHidden();
  state.started = true;
  await expect(panel).toBeVisible();
  await expect(panel.locator(".browser-screen")).toBeVisible();
  await expect.poll(frames).toBeGreaterThan(0);
  await panel
    .getByRole("button", { name: "Take control", exact: true })
    .click();
  await expect(
    panel.getByText("You’re in control", { exact: true }),
  ).toBeVisible();
  await panel
    .getByText("Private input and navigation", { exact: true })
    .click();
  await panel
    .getByLabel("Private input", { exact: true })
    .fill("secret-never-in-chat");
  await panel
    .getByRole("button", { name: "Type into page", exact: true })
    .click();
  await expect
    .poll(() => actions.some((item) => item.text === "secret-never-in-chat"))
    .toBe(true);
  await expect(panel.getByLabel("Private input", { exact: true })).toHaveValue(
    "",
  );
  expect(turns).toHaveLength(0);
  await expect(
    panel.getByRole("button", { name: "Next field", exact: true }),
  ).toBeEnabled();
  await panel.getByRole("button", { name: "Next field", exact: true }).click();
  await expect
    .poll(() => actions.some((item) => item.key === "Tab"))
    .toBe(true);
  const image = panel.locator(".browser-screen");
  await image.focus();
  await page.keyboard.type("hello browser");
  await expect
    .poll(() =>
      actions
        .filter((item) => item.eventType === "char")
        .map((item) => item.text)
        .join(""),
    )
    .toContain("hello browser");
  await expect(
    panel.getByRole("button", { name: "Resume Theos", exact: true }),
  ).toBeEnabled();
  await panel.screenshot({ path: info.outputPath("chat-browser-control.png") });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await panel.getByRole("button", { name: "Maximize browser" }).click();
  await panel
    .getByRole("button", { name: "Hide browser", exact: true })
    .click();
  await expect(panel).toBeHidden();
  expect(state.human).toBe(true);
  await page.getByRole("button", { name: "Show browser", exact: true }).click();
  await expect(panel).toHaveAttribute("role", "region");
  expect((await panel.boundingBox()).width).toBeLessThanOrEqual(380);
  await panel
    .getByRole("button", { name: "Resume Theos", exact: true })
    .click();
  await expect.poll(() => turns.length).toBe(1);
  expect(turns[0].text).toContain("Inspect it again before acting");
  expect(JSON.stringify(turns)).not.toContain("secret-never-in-chat");
  await expect(
    panel.getByRole("button", { name: "Take control", exact: true }),
  ).toBeVisible();
});

test("a sign-in request opens the page in human control without Connections", async ({
  page,
}) => {
  const { state, actions, turns } = await fixture(page);
  Object.assign(state, {
    started: true,
    human: true,
    revision: 1,
    reason: "Sign in to continue your task.",
  });
  const panel = page.locator("#conversation-browser");
  await expect(panel).toBeVisible();
  await expect(panel.getByText("Sign in to continue your task.")).toBeVisible();
  await expect(
    panel.getByRole("button", { name: "Resume Theos", exact: true }),
  ).toBeVisible();
  expect(actions.filter((item) => item.type !== "ack")).toHaveLength(0);
  expect(turns).toHaveLength(0);
  await expect(page.locator("#chat-view")).toBeVisible();
  await expect(page.locator("#connections-view")).toBeHidden();
});

test("Telegram handoff returns control without starting an unrelated browser chat turn", async ({
  page,
}) => {
  const { state, turns } = await fixture(page, { telegram: true });
  Object.assign(state, {
    started: true,
    human: true,
    revision: 1,
    reason: "Finish signing in for your Telegram task.",
  });
  const panel = page.locator("#conversation-browser");
  await expect(
    panel.getByRole("button", {
      name: "Done, return to Telegram",
      exact: true,
    }),
  ).toBeVisible();
  await panel
    .getByRole("button", { name: "Done, return to Telegram", exact: true })
    .click();
  await expect(
    panel.getByText(
      "Return to your Telegram chat and tell Theos to continue.",
      { exact: true },
    ),
  ).toBeVisible();
  expect(turns).toHaveLength(0);
  expect(state.human).toBe(false);
});

test("a chat question leads through a compact sign-in preview to an answer; only the user maximizes it", async ({
  page,
}, info) => {
  const { state, turns, actions } = await fixture(page, { journey: true });
  const panel = page.locator("#conversation-browser");
  await page
    .locator("#message")
    .fill("Find my latest Northstar invoice and tell me whether it is paid.");
  await page.locator("#send").click();
  await page.locator("#message").focus();
  await expect(panel).toBeVisible();
  await expect(panel.locator(".browser-screen")).toBeVisible();
  await expect(panel).toHaveAttribute("role", "region");
  await expect(page.locator("#message")).toBeFocused();
  expect(await page.evaluate(() => scrollY)).toBe(0);
  expect(
    await panel.evaluate((element) => element.closest("#messages") !== null),
  ).toBe(true);
  expect((await panel.boundingBox()).width).toBeLessThanOrEqual(380);
  expect(await panel.evaluate((element) => element.matches(":modal"))).toBe(
    false,
  );
  await expect(page.locator("#message")).toBeInViewport();
  await expect(
    page.getByRole("button", { name: "Start task", exact: true }),
  ).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("inline-sign-in.png") });
  const sidebarToggle = page.locator("#toggle-sidebar");
  await sidebarToggle.click();
  await expect(page.locator("#sidebar")).toBeVisible();
  await page.locator("#sidebar button").first().focus();
  await page.keyboard.press("Escape");
  await expect(page.locator("#sidebar")).toBeHidden();
  await panel
    .getByText("Private input and navigation", { exact: true })
    .click();
  const privateInput = panel.getByLabel("Private input", { exact: true });
  await privateInput.fill("private-password");
  const streamCount = await page.evaluate(() => window.__browserStreams);
  await panel.evaluate((element) => {
    window.__sameBrowserImage = element.querySelector("img");
  });
  await panel.getByRole("button", { name: "Maximize browser" }).click();
  await expect(panel).toHaveAttribute("aria-modal", "true");
  expect(await panel.evaluate((element) => element.matches(":modal"))).toBe(
    true,
  );
  const image = panel.locator(".browser-screen");
  const size = await image.boundingBox();
  await image.click({ position: { x: size.width / 4, y: size.height / 2 } });
  await expect
    .poll(
      () => actions.findLast((event) => event.eventType === "mousePressed")?.x,
    )
    .toBeCloseTo(480, 0);
  await expect
    .poll(
      () => actions.findLast((event) => event.eventType === "mousePressed")?.y,
    )
    .toBeCloseTo(600, 0);
  await expect(privateInput).toHaveValue("private-password");
  await privateInput.focus();
  await page.keyboard.press("Escape");
  await expect(panel).toHaveAttribute("role", "region");
  await expect(
    panel.getByRole("button", { name: "Maximize browser" }),
  ).toBeFocused();
  expect((await panel.boundingBox()).width).toBeLessThanOrEqual(380);
  expect(await page.evaluate(() => window.__browserStreams)).toBe(streamCount);
  expect(
    await panel.evaluate(
      (element) => element.querySelector("img") === window.__sameBrowserImage,
    ),
  ).toBe(true);
  await panel.getByRole("button", { name: "Maximize browser" }).click();
  await panel.getByRole("button", { name: "Minimize browser" }).click();
  await expect(panel).toHaveAttribute("role", "region");
  expect(await page.evaluate(() => window.__browserStreams)).toBe(streamCount);
  expect(state.human).toBe(true);
  await panel.getByRole("button", { name: "Type into page" }).click();
  await expect(
    panel.getByRole("button", { name: "Resume Theos", exact: true }),
  ).toBeEnabled();
  await panel
    .getByRole("button", { name: "Resume Theos", exact: true })
    .click();
  await expect(page.locator("#messages")).toContainText(
    "Your latest Northstar invoice is NS-1042",
  );
  await page.screenshot({ path: info.outputPath("inline-answer.png") });
  expect(turns).toHaveLength(2);
  expect(JSON.stringify(turns)).not.toContain("private-password");
  await expect(page.locator("#messages")).not.toContainText("private-password");
  expect((await panel.boundingBox()).width).toBeLessThanOrEqual(380);
  expect(
    await page.locator("#messages").evaluate((element) => {
      const browser = element.querySelector("#conversation-browser");
      const answer = [...element.querySelectorAll(".message")].find((row) =>
        row.textContent.includes("Your latest Northstar invoice"),
      );
      return Boolean(
        answer &&
          browser.compareDocumentPosition(answer) &
            Node.DOCUMENT_POSITION_FOLLOWING,
      );
    }),
  ).toBe(true);
});
