import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("Company sign-in and second factor keep the invitation local", async ({
  page,
  baseURL,
}, info) => {
  const provider = "https://accounts.google.com/o/oauth2/v2/auth";
  const visit = async (name: string) => {
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: "screenshots/" + info.project.name + "/sso-" + name + ".png",
      animations: "disabled",
    });
    const checks = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(checks.violations).toEqual([]);
    expect(
      await page.evaluate(() => document.body.scrollWidth),
    ).toBeLessThanOrEqual(page.viewportSize()!.width);
  };
  await page.route("**/auth/sso/start", async (route) => {
    expect(route.request().postDataJSON()).toEqual({
      company_slug: "acme",
      provider: "google",
      invitation: "sample-invite",
    });
    await route.fulfill({ json: { url: provider } });
  });
  // Simulate the provider's return without an external network request.
  await page.route(provider, (route) =>
    route.fulfill({
      status: 303,
      headers: { location: baseURL + "/sso/finish" },
    }),
  );
  await page.route("**/auth/sso/finish", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ code: "123456" });
    await route.fulfill({ status: 401 });
  });
  await page.goto("/sign-in");
  await page
    .getByRole("link", { name: "Continue with Google or Microsoft" })
    .click();
  await visit("start");
  await page.getByLabel("Company slug").fill("acme");
  await page
    .getByLabel("Invitation code (optional)", { exact: true })
    .fill("sample-invite");
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page).toHaveURL("/sso/finish");
  await visit("finish");
  await page.getByLabel("Authenticator or recovery code").fill("123456");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue" })).toBeDisabled();
  await page.getByRole("link", { name: "Start again" }).click();
  await expect(page.getByLabel("Company slug")).toHaveValue("");
  await page.route(
    "**/auth/sso/start",
    async (route) => {
      expect(route.request().postDataJSON()).toEqual({
        company_slug: "acme",
        provider: "microsoft",
      });
      await route.fulfill({ status: 429 });
    },
    { times: 1 },
  );
  await page.getByLabel("Company slug").fill("acme");
  await page.getByRole("button", { name: "Continue with Microsoft" }).click();
  await expect(page.getByRole("alert")).toContainText("Too many attempts.");
  await visit("start-error");
  // No code is required in the form. Keep the error capture free of entered codes.
  await page.route(
    "**/auth/sso/finish",
    async (route) => {
      expect(route.request().postDataJSON()).toEqual({});
      await route.fulfill({ status: 401 });
    },
    { times: 1 },
  );
  await page.goto("/sso/finish");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await visit("finish-error");
  await page.goto("/sso/error");
  await visit("error");
  await expect(page.getByRole("link", { name: "Start again" })).toHaveAttribute(
    "href",
    "/sso",
  );
});
