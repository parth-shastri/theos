import { readFileSync } from "node:fs";
import { test, expect } from "@playwright/test";
import { startChatting, authenticateFixture } from "./setup.mjs";

const identifier = "c".repeat(32);
const asset = (name) =>
  readFileSync(
    new URL(
      "../../../src/theos/services/illustrations/" + name,
      import.meta.url,
    ),
    "utf8",
  );
const document = (fragment = asset("starter.html")) =>
  `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; img-src data:; frame-src 'none'; form-action 'none'"><style>${asset("frame.css")}</style></head><body><main id="theos-illustration">${fragment}</main><script>${asset("frame.js")}</script></body></html>`;
async function open(page, fragment) {
  await page.route("**/api/illustrations/" + identifier, (route) =>
    route.fulfill({
      json: {
        title: "Conversation compaction",
        description:
          "Older work becomes a checkpoint. Recent messages stay exact.",
      },
    }),
  );
  await page.route("**/api/illustrations/" + identifier + "/frame", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: document(fragment),
      headers: {
        "Content-Security-Policy":
          "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; frame-src 'none'; sandbox allow-scripts; frame-ancestors 'self'",
      },
    }),
  );
  await page.goto("/?illustration=" + identifier);
  await authenticateFixture(
    page,
    process.env.THEOS_E2E_TOKEN || "nextjs-browser-preview-token-123456789",
  );
  await expect(page.locator("#workspace")).toBeVisible();
  await startChatting(page);
  await expect(page.locator(".technical-illustration iframe")).toBeVisible();
  const frame = page.frameLocator(".technical-illustration iframe");
  await expect(
    frame.getByRole("button", {
      name:
        fragment === asset("visual.html") ? "On board" : "Follow the summary",
    }),
  ).toBeVisible();
  return frame;
}
test.afterEach(async ({ page }) =>
  page.unrouteAll({ behavior: "ignoreErrors" }),
);

test("technical illustrations reflow, interact, and retain readable labels in both themes", async ({
  page,
}, testInfo) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const frame = await open(page);
  const exact = frame.getByRole("button", { name: "Follow exact messages" });
  await exact.click();
  await expect(exact).toHaveAttribute("aria-pressed", "true");
  await expect(frame.locator(".illustration-detail")).toContainText(
    "complete saved transcript",
  );
  const content = page
    .frames()
    .find((candidate) => candidate.url().endsWith("/frame"));
  await expect
    .poll(() => content.evaluate(() => document.documentElement.dataset.theme))
    .toBe(testInfo.project.use.colorScheme);
  expect(await content.evaluate(() => window.__theosLayout().issues)).toEqual(
    [],
  );
  const boxes = await page
    .locator(".technical-illustration iframe")
    .evaluate((node) => ({
      width: node.getBoundingClientRect().width,
      height: node.getBoundingClientRect().height,
      scroll: document.documentElement.scrollWidth,
      viewport: innerWidth,
    }));
  expect(boxes.scroll).toBeLessThanOrEqual(boxes.viewport);
  expect(boxes.height).toBeGreaterThan(300);
  if (testInfo.project.use.viewport.width === 320)
    expect(boxes.width).toBeLessThanOrEqual(320);
  await page.screenshot({
    path: testInfo.outputPath("illustration-in-workspace.png"),
  });
  await page
    .locator(".technical-illustration iframe")
    .screenshot({ path: testInfo.outputPath("technical-illustration.png") });
  await page.reload();
  await expect(
    frame.getByRole("button", { name: "Follow the summary" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Return to conversation" }).click();
  await expect(page.locator(".linked-illustration")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("generated scripts cannot access the app, connect to services, or navigate to another origin", async ({
  page,
}) => {
  const probe = `<p data-label id="probe">Checking frame isolation</p><svg data-figure width="100" height="40"></svg><script>
    try { parent.document.body.dataset.illustrationEscape = 'yes'; } catch { document.getElementById('probe').textContent = 'App access blocked'; }
    fetch('https://illustration-egress.invalid/probe').catch(() => {});
    setTimeout(() => { location.href = 'https://illustration-egress.invalid/probe'; }, 500);
  </script>`;
  await open(page, asset("starter.html") + probe);
  await expect(
    page.frameLocator(".technical-illustration iframe").locator("#probe"),
  ).toHaveText("App access blocked");
  await page.waitForTimeout(800);
  expect(
    await page.evaluate(() => document.body.dataset.illustrationEscape),
  ).toBeUndefined();
  await expect(page.locator(".technical-illustration iframe")).toHaveAttribute(
    "sandbox",
    "allow-scripts",
  );
  expect(
    page
      .frames()
      .some((frame) => frame.url().includes("illustration-egress.invalid")),
  ).toBe(false);
});

test("layout checks reject overlapping labels and clipped SVG artwork", async ({
  page,
}) => {
  await open(
    page,
    asset("starter.html") +
      `
    <div style="position:relative;height:70px">
      <p data-label style="position:absolute;left:0;top:0">First label</p>
      <p data-label style="position:absolute;left:0;top:0">Second label</p>
    </div>
    <svg width="100" height="40"><g data-figure transform="translate(85 0)"><rect width="80" height="30" /></g></svg>
    <svg width="200" height="40"><text data-label x="10" y="22">Crossed label</text><path data-connector d="M0 18H150" /></svg>
  `,
  );
  const frame = page
    .frames()
    .find((candidate) => candidate.url().endsWith("/frame"));
  const issues = await frame.evaluate(() => window.__theosLayout().issues);
  expect(issues.some((issue) => issue.startsWith("Label overlap"))).toBe(true);
  expect(issues.some((issue) => issue.startsWith("Artwork clipped"))).toBe(
    true,
  );
  expect(issues).toContain("Connector crosses a label.");
});

test("custom travel visual switches between elapsed time and time on board", async ({
  page,
}, info) => {
  const frame = await open(page, asset("visual.html"));
  await expect(frame.getByRole("heading")).toHaveText("Rail saves 35 minutes");
  await frame.getByRole("button", { name: "On board" }).click();
  await expect(frame.getByRole("heading")).toHaveText("Air saves 105 minutes");
  const content = page.frames().find((f) => f.url().endsWith("/frame"));
  expect(await content.evaluate(() => window.__theosLayout().issues)).toEqual(
    [],
  );
  await page
    .locator(".technical-illustration iframe")
    .screenshot({ path: info.outputPath("custom.png") });
});
