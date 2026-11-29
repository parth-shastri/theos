import { expect } from "@playwright/test";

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
