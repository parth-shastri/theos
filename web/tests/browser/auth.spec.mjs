import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";

const token =
  process.env.THEOS_E2E_TOKEN || "nextjs-browser-preview-token-123456789";
const original = "quiet river day";
const replacement = "calm garden days";
const headers = {
  "X-Theos-Request": "1",
  Origin: new URL(process.env.THEOS_E2E_URL || "http://127.0.0.1:3000").origin,
};

test.beforeEach(async ({ page }, info) => {
  await page.addInitScript(
    (theme) => localStorage.setItem("theos-theme", theme),
    info.project.use.colorScheme,
  );
  await page.goto("/");
  await page.request.post("/api/auth/login", { headers, data: { token } });
  await page.request.delete("/api/auth/password", { headers });
  await page.request.post("/api/auth/logout", { headers });
  await page.reload();
});

test.afterEach(async ({ page }) => {
  await page.request.post("/api/auth/login", { headers, data: { token } });
  await page.request.delete("/api/auth/password", { headers });
  await page.request.post("/api/auth/logout", { headers });
});

async function verifyExistingAccount(page) {
  const login = page.locator("#login-form");
  await login.getByRole("button", { name: "Set up a password" }).click();
  await expect(
    login.getByRole("heading", { name: "Set up a password" }),
  ).toBeFocused();
  await login.getByLabel("Access token").fill(token);
  await login.getByRole("button", { name: "Verify access token" }).click();
  const setup = page.locator("#web-signin");
  await expect(setup.getByLabel("New password")).toBeEnabled();
  await expect(
    setup.getByRole("button", { name: "Open workspace" }),
  ).toBeDisabled();
  return setup;
}

async function fillPassword(setup, recovery = false) {
  await setup.getByLabel("Username", { exact: true }).fill("preview_user");
  await setup.getByLabel("New password", { exact: true }).fill(original);
  await setup.getByLabel("Confirm password", { exact: true }).fill(original);
  if (recovery)
    await setup.getByLabel("Add a recovery phrase (optional)").check();
  await setup
    .getByRole("button", { name: "Set password", exact: true })
    .click();
}

async function noOverflow(page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}

test("password is the default and existing users can migrate without a recovery phrase", async ({
  page,
}, info) => {
  const login = page.locator("#login-form");
  await expect(login.getByLabel("Username", { exact: true })).toBeVisible();
  await expect(login.getByLabel("Password", { exact: true })).toBeVisible();
  await expect(page.locator("#token")).toBeHidden();
  await login.screenshot({ path: info.outputPath("password-login.png") });
  const setup = await verifyExistingAccount(page);
  await setup.getByLabel("Username", { exact: true }).fill("preview_user");
  await setup.getByLabel("New password").fill(original);
  await setup.getByLabel("Confirm password").fill("different password");
  await setup.getByLabel("Show password").check();
  await expect(setup.getByLabel("New password")).toHaveAttribute(
    "type",
    "text",
  );
  await setup
    .getByRole("button", { name: "Set password", exact: true })
    .click();
  await expect(setup.getByRole("alert")).toHaveText(
    "The passwords do not match.",
  );
  await expect(setup.getByLabel("New password")).toHaveValue(original);
  await setup.getByLabel("Confirm password").fill(original);
  await setup.screenshot({ path: info.outputPath("password-setup.png") });
  await setup
    .getByRole("button", { name: "Set password", exact: true })
    .click();
  await expect(
    setup.getByRole("status").filter({ hasText: "Password saved." }),
  ).toBeVisible();
  await expect(
    setup.getByLabel("Recovery phrase", { exact: true }),
  ).toBeHidden();
  await noOverflow(page);
  await setup.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.locator("#workspace")).toBeVisible();
  await page.request.post("/api/auth/logout", { headers });
  await page.reload();
  await login.getByLabel("Username", { exact: true }).fill("PREVIEW_USER");
  await login.getByLabel("Password", { exact: true }).fill(original);
  await login.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator("#workspace")).toBeVisible();
});

test("optional phrase backup resets the password once and returns to ordinary sign-in", async ({
  page,
}, info) => {
  const setup = await verifyExistingAccount(page);
  await fillPassword(setup, true);
  const phrase = await setup
    .getByLabel("Recovery phrase", { exact: true })
    .inputValue();
  expect(phrase.split("-")).toHaveLength(8);
  await expect(
    setup.getByRole("button", { name: "Open workspace" }),
  ).toBeDisabled();
  await setup.screenshot({ path: info.outputPath("recovery-backup.png") });
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    setup.getByRole("button", { name: "Download backup" }).click(),
  ]);
  expect(await readFile(await download.path(), "utf8")).toContain(
    "Recovery phrase: " + phrase,
  );
  expect(
    await page.evaluate(() =>
      JSON.stringify({ ...localStorage, ...sessionStorage }),
    ),
  ).not.toContain(phrase);
  await setup
    .getByRole("button", { name: "I saved my recovery phrase" })
    .click();
  await setup.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.locator("#workspace")).toBeVisible();
  await page.request.post("/api/auth/logout", { headers });
  await page.reload();
  const login = page.locator("#login-form");
  await login.getByRole("button", { name: "Forgot password?" }).click();
  await login.getByLabel("Username", { exact: true }).fill("preview_user");
  await login
    .getByLabel("Recovery phrase", { exact: true })
    .fill(phrase.replaceAll("-", " ").toUpperCase());
  await login.getByLabel("New password", { exact: true }).fill(replacement);
  await login.getByLabel("Confirm password", { exact: true }).fill(replacement);
  await noOverflow(page);
  await login.screenshot({ path: info.outputPath("password-recovery.png") });
  await login
    .getByRole("button", { name: "Reset password", exact: true })
    .click();
  const backup = page.getByRole("region", { name: "Password reset complete" });
  await expect(backup).toBeVisible();
  const nextPhrase = await backup
    .getByLabel("Recovery phrase", { exact: true })
    .inputValue();
  expect(nextPhrase).not.toBe(phrase);
  expect((await page.request.get("/api/me")).status()).toBe(401);
  await expect(page.locator("#workspace")).toBeHidden();
  // Invalid credentials share a persistent account limit. Check reuse once;
  // the other projects repeat the successful journey at each viewport and theme.
  if (info.project.name === "1280-light") {
    expect(
      (
        await page.request.post("/api/auth/recovery/reset", {
          headers,
          data: {
            account: "preview_user",
            phrase,
            password: replacement,
            confirmation: replacement,
          },
        })
      ).status(),
    ).toBe(401);
  }
  await noOverflow(page);
  await backup
    .getByRole("button", { name: "I saved my recovery phrase" })
    .click();
  if (info.project.name === "1280-light") {
    await login.getByLabel("Password", { exact: true }).fill(original);
    await login.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(login.getByRole("alert")).toHaveText(
      "The username or password is incorrect.",
    );
  }
  await login.getByLabel("Password", { exact: true }).fill(replacement);
  await login.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator("#workspace")).toBeVisible();
});

test("account settings can replace and remove a phrase after checking the current password", async ({
  page,
}) => {
  const setup = await verifyExistingAccount(page);
  await fillPassword(setup);
  await setup.getByRole("button", { name: "Open workspace" }).click();
  await expect(page.locator("#workspace")).toBeVisible();
  const skip = page.getByRole("button", {
    name: "Start chatting",
    exact: true,
  });
  if (await skip.isVisible()) await skip.click();
  if (page.viewportSize().width <= 700)
    await page.locator("#toggle-sidebar").click();
  await page.locator("#account-button").click();
  await page.locator("#account-password-button").click();
  const dialog = page.getByRole("dialog", { name: "Browser password" });
  await dialog
    .getByLabel("Current password", { exact: true })
    .fill("wrong password");
  await dialog
    .getByRole("button", { name: "Add recovery phrase", exact: true })
    .click();
  await expect(dialog.getByRole("alert")).toHaveText(
    "The password is incorrect.",
  );
  await expect(page.locator("#workspace")).toBeVisible();
  await dialog.getByLabel("Current password", { exact: true }).fill(original);
  await dialog
    .getByRole("button", { name: "Add recovery phrase", exact: true })
    .click();
  const first = await dialog
    .getByLabel("Recovery phrase", { exact: true })
    .inputValue();
  await dialog
    .getByRole("button", { name: "I saved my recovery phrase" })
    .click();
  await dialog.getByLabel("Current password", { exact: true }).fill(original);
  await dialog
    .getByRole("button", { name: "Replace recovery phrase", exact: true })
    .click();
  expect(
    await dialog.getByLabel("Recovery phrase", { exact: true }).inputValue(),
  ).not.toBe(first);
  await dialog
    .getByRole("button", { name: "I saved my recovery phrase" })
    .click();
  await dialog.getByLabel("Current password", { exact: true }).fill(original);
  await dialog
    .getByRole("button", { name: "Remove recovery phrase", exact: true })
    .click();
  await expect(dialog.getByRole("status")).toHaveText(
    "Recovery phrase removed.",
  );
  expect(
    (await (await page.request.get("/api/auth/password")).json())
      .recovery_enabled,
  ).toBe(false);
  await noOverflow(page);
});
