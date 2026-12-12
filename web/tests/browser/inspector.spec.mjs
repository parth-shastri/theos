import { test, expect } from "@playwright/test";
import { startChatting } from "./setup.mjs";

const token =
  process.env.THEOS_E2E_TOKEN || "nextjs-browser-preview-token-123456789";
const fixture = (sessionId) => ({
  context: {
    id: "request-one",
    model: "gpt-6-luna",
    created_at: 1796474400,
    capacity: 100000,
    capacity_source: "operator",
    reserved_output: 8000,
    input_tokens: 24000,
    count_method: "reported",
    categories: [
      {
        id: "messages",
        label: "Messages",
        tokens: 16000,
        method: "estimated",
        sources: [
          {
            id: "summary",
            label: "Earlier conversation summary",
            tokens: 800,
            representation: "summary",
            detail: "Earlier messages were compacted.",
          },
        ],
      },
      {
        id: "tools",
        label: "Tool definitions",
        tokens: 7000,
        method: "estimated",
        sources: [],
      },
      {
        id: "skills",
        label: "Skills",
        tokens: 1000,
        method: "estimated",
        sources: [
          {
            id: "skill",
            label: "report-style/SKILL.md",
            tokens: 1000,
            representation: "full",
          },
        ],
      },
    ],
  },
  files: [
    {
      id: "notes",
      name: "notes.md",
      representation: "reference",
      tokens: null,
      detail: "File path included. Contents not loaded.",
      size: 12000,
    },
    {
      id: "image",
      name: "diagram.png",
      representation: "image",
      tokens: 4096,
      detail: "Image included in request.",
      media_type: "image/png",
      size: 5000,
    },
    {
      id: "output",
      name: "report.pdf",
      representation: "output",
      tokens: null,
      detail: "Generated output; not loaded.",
      url: "/api/files/output",
      size: 2000,
    },
  ],
  tasks: [
    {
      id: "child-one",
      session_id: sessionId,
      name: "Context research",
      kind: "delegate",
      status: "running",
      phase: "Reading architecture",
      started_at: Date.now() / 1000 - 75,
    },
    {
      id: "child-two",
      session_id: sessionId,
      name: "Memory research",
      kind: "delegate",
      status: "running",
      phase: "Checking dated entries",
      started_at: Date.now() / 1000 - 30,
    },
    {
      id: "finished",
      session_id: sessionId,
      name: "Earlier task",
      kind: "turn",
      status: "interrupted",
      started_at: 1796474300,
      finished_at: 1796474350,
    },
    {
      id: "other",
      session_id: "telegram-session",
      name: "Telegram task",
      channel: "telegram-private",
      status: "waiting_for_approval",
      phase: "Awaiting approval",
      started_at: Date.now() / 1000 - 10,
    },
  ],
  active: true,
});

async function signIn(page, info) {
  await page.addInitScript(
    (theme) => localStorage.setItem("theos-theme", theme),
    info.project.use.colorScheme,
  );
  await page.goto("/");
  await page.locator("#token").fill(token);
  await page.locator("#login-form button[type=submit]").click();
  await startChatting(page);
}

test("inspector uses real runtime snapshots and survives reload", async ({
  page,
}, info) => {
  await signIn(page, info);
  await page.getByRole("button", { name: "Toggle context inspector" }).click();
  const panel = page.locator("#context-inspector");
  await expect(panel).toBeVisible();
  await expect(
    panel.getByRole("tab", { name: "Context", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await panel.getByRole("button", { name: "Close context inspector" }).click();
  await page.locator("#message").fill("Inspector acceptance check");
  await page.locator("#send").click();
  await expect(page.locator("#send")).toBeEnabled();
  await page.getByRole("button", { name: "Toggle context inspector" }).click();
  await expect(panel.locator(".inspector-model")).toContainText(
    "Latest request",
  );
  await expect(panel.locator(".inspector-meter-caption")).toContainText(
    /Estimated total|Reported total/,
  );
  await panel.getByRole("tab", { name: "Activity" }).click();
  await expect(panel.getByText(/finished task/)).toBeVisible();
  await panel.getByRole("button", { name: "Close context inspector" }).click();
  await page.reload();
  await expect(page.locator("#workspace")).toBeVisible();
  await page.getByRole("button", { name: "Toggle context inspector" }).click();
  await expect(page.locator(".inspector-model")).toContainText(
    "Latest request",
  );
});

test("inspector tabs, file provenance, scoped activity, and drawer focus work", async ({
  page,
}, info) => {
  await page.route("**/api/sessions/*/inspector", async (route) => {
    const id = route.request().url().split("/").at(-2);
    await route.fulfill({ json: fixture(id) });
  });
  await signIn(page, info);
  const toggle = page.getByRole("button", { name: "Toggle context inspector" });
  await toggle.click();
  const panel = page.locator("#context-inspector");
  await expect(
    panel.getByText("Reported total", { exact: true }),
  ).toBeVisible();
  await expect(panel.locator(".inspector-meter-heading")).toContainText(
    "24,000 / 100K",
  );
  await panel.locator("summary").filter({ hasText: "Messages" }).click();
  await page.screenshot({ path: info.outputPath("inspector-context.png") });
  await expect(
    panel.getByText("Earlier conversation summary", { exact: true }),
  ).toBeVisible();
  await panel.getByRole("tab", { name: "Context", exact: true }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(
    panel.getByRole("tab", { name: "Files", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await panel.getByRole("button", { name: "notes.md" }).click();
  await expect(panel.locator(".inspector-file-detail")).toContainText(
    "File path included. Contents not loaded.",
  );
  await expect(panel.locator(".inspector-file-detail")).toContainText(
    "Unavailable",
  );
  await panel.getByRole("button", { name: "diagram.png" }).click();
  await expect(panel.locator(".inspector-file-detail")).toContainText(
    "Image in context",
  );
  await panel.getByRole("button", { name: "report.pdf" }).click();
  await expect(
    panel.getByRole("link", { name: "Download file" }),
  ).toHaveAttribute("href", "/api/files/output");
  await page.screenshot({ path: info.outputPath("inspector-files.png") });
  await panel.getByRole("tab", { name: "Activity" }).click();
  await expect(
    panel.getByRole("heading", { name: "2 active tasks", exact: true }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: "Context research" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: "Memory research" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: "Telegram task" }),
  ).toBeVisible();
  await panel.locator(".inspector-finished summary").click();
  await expect(
    panel
      .locator(".inspector-finished .inspector-task-meta")
      .getByText("Interrupted", { exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: info.outputPath("inspector-activity.png") });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  if (page.viewportSize().width <= 1100) {
    await expect(panel).toHaveAttribute("open", "");
    await page.keyboard.press("Escape");
  } else {
    await panel
      .getByRole("button", { name: "Close context inspector" })
      .click();
  }
  await expect(panel).toHaveCount(0);
  await expect(toggle).toBeFocused();
});

test("failed refresh is visible without replacing the conversation", async ({
  page,
}, info) => {
  await page.route("**/api/sessions/*/inspector", (route) =>
    route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
  );
  await signIn(page, info);
  await page.getByRole("button", { name: "Toggle context inspector" }).click();
  await expect(
    page.locator("#context-inspector").getByRole("status"),
  ).toContainText("Context could not be refreshed.");
  await page.getByRole("button", { name: "Close context inspector" }).click();
  await expect(page.locator("#message")).toBeEnabled();
});

test("switching conversations hides the previous context before a new response arrives", async ({
  page,
}, info) => {
  let firstSession;
  let releaseNext;
  const nextReady = new Promise((resolve) => {
    releaseNext = resolve;
  });
  await page.route("**/api/sessions/*/inspector", async (route) => {
    const sessionId = route.request().url().split("/").at(-2);
    firstSession ||= sessionId;
    if (sessionId === firstSession) {
      await route.fulfill({ json: fixture(sessionId) });
    } else {
      await nextReady;
      await route.fulfill({
        json: { context: null, files: [], tasks: [], active: false },
      });
    }
  });
  try {
    await signIn(page, info);
    await page
      .getByRole("button", { name: "Toggle context inspector" })
      .click();
    await expect(page.locator(".inspector-model")).toContainText("gpt-6-luna");
    await page.getByRole("button", { name: "Close context inspector" }).click();
    if (page.viewportSize().width <= 700)
      await page.locator("#toggle-sidebar").click();
    await page.locator("#new-session:visible").click();
    await expect(page.locator("#message")).toBeFocused();
    await page
      .getByRole("button", { name: "Toggle context inspector" })
      .click();
    await expect(
      page.locator("#context-inspector").getByRole("status"),
    ).toContainText("Loading workspace context");
    await expect(page.locator(".inspector-model")).toHaveCount(0);
    releaseNext();
    await expect(
      page.getByRole("heading", { name: "No request snapshot yet" }),
    ).toBeVisible();
  } finally {
    releaseNext();
  }
});
