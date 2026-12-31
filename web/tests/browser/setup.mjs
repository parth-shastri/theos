import { expect } from "@playwright/test";

export async function authenticateFixture(page, token) {
  // Non-auth journeys start with an existing session. Login behavior has its own
  // password, migration, and recovery acceptance cases.
  const response = await page.request.post("/api/auth/login", {
    headers: { "X-Theos-Request": "1", Origin: new URL(page.url()).origin },
    data: { token },
  });
  expect(response.ok()).toBe(true);
  await page.reload();
}

export async function startChatting(page) {
  // Profile controls render only after sign-in finishes loading the workspace.
  await expect(page.locator("#workspace")).toBeVisible();
  const skip = page.getByRole("button", {
    name: "Start chatting",
    exact: true,
  });
  if (await skip.isVisible()) {
    await skip.click();
    await expect(page.locator("#chat-setup-title")).toBeHidden();
  }
}
