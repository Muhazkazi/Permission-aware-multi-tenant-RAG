import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
async function demo(page: Page, preset: string) {
  await page.goto("/sign-in");
  const accounts = page.getByLabel("Demo account");
  await expect(accounts.locator("option")).toHaveCount(10);
  await accounts.selectOption(preset);
  const session = page.waitForResponse("**/auth/demo/login");
  await button(page, "Try demo").click();
  await expect(page.getByLabel("Your question")).toBeVisible();
  return {
    Authorization: "Bearer " + (await (await session).json()).access_token,
  };
}

test("Demo access, private ratings and company feedback review", async ({
  page,
  browser,
  request,
}, info) => {
  const folder = "screenshots/" + info.project.name + "/";
  const comment = (
    {
      "1440-light": "Could the source show the page number?",
      "1440-dark": "Please show the date of the last policy update.",
      "390-light": "It would help to see a date beside each source.",
      "390-dark": "Can I copy a citation with the answer?",
    } as Record<string, string>
  )[info.project.name];
  async function shot(screen: Page, name: string) {
    await screen.evaluate(() => document.fonts.ready);
    await screen.mouse.move(0, 0);
    await screen.screenshot({
      path: folder + name + ".png",
      fullPage: true,
      animations: "disabled",
    });
    expect(
      await screen.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(screen.viewportSize()!.width);
    const result = await new AxeBuilder({ page: screen })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect
      .soft(
        result.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
        name,
      )
      .toEqual([]);
  }

  await page.goto("/sign-in");
  await expect(page.getByLabel("Demo account")).toBeVisible();
  await shot(page, "demo-login");
  await button(page, "Send feedback").click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Sign in" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  const employee = await demo(page, "acme-employee");
  const hrContext = await browser.newContext();
  const hr = await hrContext.newPage();
  await demo(hr, "acme-hr");
  for (const person of [page, hr]) {
    const box = person.getByLabel("Your question");
    await box.fill("What is the salary band?");
    await box.press("Enter");
    await expect(button(person, "Helpful")).toBeVisible();
  }
  await expect(
    page.getByText("No information found", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/118,450/)).toHaveCount(0);
  await expect(hr.getByText(/118,450/).first()).toBeVisible();
  await shot(page, "demo-employee");
  await shot(hr, "demo-hr");
  await button(hr, "Not helpful").click();
  await hr.getByLabel("Reason (optional)").selectOption("incomplete");
  await hr.getByLabel("Comment (optional)").fill(comment);
  await shot(hr, "answer-rating");
  const rating = hr.waitForRequest("**/feedback");
  await button(hr, "Send rating").click();
  const body = (await rating).postDataJSON();
  expect(body).toEqual({
    kind: "answer",
    request_id: expect.any(String),
    vote: "down",
    reason: "incomplete",
    comment,
  });
  await expect(hr.getByText("Thanks for your feedback")).toBeVisible();
  await hrContext.close();
  await button(page, "Send feedback").click();
  await page.getByLabel("Feedback type").selectOption("bug");
  await page
    .getByLabel("Comment")
    .fill("The print preview cuts off the footer.");
  await shot(page, "send-feedback");
  const product = page.waitForRequest("**/feedback");
  await button(page, "Submit feedback").click();
  expect((await product).postDataJSON()).toEqual({
    kind: "bug",
    comment: "The print preview cuts off the footer.",
  });
  await expect(page.getByText("Feedback sent")).toBeVisible();
  const adminContext = await browser.newContext();
  const admin = await adminContext.newPage();
  await demo(admin, "acme-admin");
  const list = admin.waitForResponse(/\/admin\/feedback\?/);
  await admin.goto("/administration/feedback");
  const records = await (await list).json();
  const record = records.items.find(
    (row: { comment: string }) => row.comment === comment,
  );
  expect(record.status).toBe("new");
  const url = "http://127.0.0.1:8011/admin/feedback";
  expect((await request.get(url, { headers: employee })).status()).toBe(403);
  expect(
    (
      await request.patch(url + "/" + record.id, {
        headers: employee,
        data: { status: "resolved" },
      })
    ).status(),
  ).toBe(403);
  const row = admin.getByRole("row").filter({ hasText: comment });
  await expect(row).toBeVisible();
  await expect(admin.getByText(/118,450|salary band|salary.txt/)).toHaveCount(
    0,
  );
  await shot(admin, "feedback");
  await admin.screenshot({
    path: folder + "admin-feedback.png",
    animations: "disabled",
  });
  const reportId = row.getByRole("button", { name: /Report ID for Answer/ });
  await reportId.click();
  await expect(reportId).toHaveAttribute("aria-expanded", "true");
  await expect(admin.getByText(record.id, { exact: true })).toBeVisible();
  await reportId.click();
  await admin
    .getByRole("combobox", { name: "Rating", exact: true })
    .selectOption("down");
  await expect(
    admin.getByText("The print preview cuts off the footer."),
  ).toHaveCount(0);
  const saved = admin.waitForResponse("**/admin/feedback/" + record.id);
  await row.getByLabel("Review status").selectOption("resolved");
  expect((await saved).status()).toBe(204);
  await expect(row.getByLabel("Review status")).toBeEnabled();
  await admin
    .getByRole("combobox", { name: "Status", exact: true })
    .selectOption("resolved");
  await expect(row.getByLabel("Review status")).toHaveValue("resolved");
  await adminContext.close();
});
