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
  const contextOptions = {
    viewport: info.project.use.viewport,
    colorScheme: info.project.use.colorScheme,
    reducedMotion: info.project.use.reducedMotion,
  };
  async function shot(screen: Page, name: string, fullPage = false) {
    await screen.evaluate(() => document.fonts.ready);
    await screen.mouse.move(0, 0);
    await screen.screenshot({
      path: folder + name + ".png",
      fullPage,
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
  await shot(page, "demo-login", true);
  await button(page, "Send feedback").click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Sign in" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  const employee = await demo(page, "acme-employee");
  const hrContext = await browser.newContext(contextOptions);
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
  await shot(page, "demo-employee", true);
  await shot(hr, "demo-hr", true);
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
  const productPill = page.getByRole("radio", { name: "Product feedback" });
  await expect(productPill).toBeChecked();
  const field = page.getByRole("textbox", { name: "Comment", exact: true });
  await expect(field).toHaveAttribute("maxlength", "2000");
  await expect(field).toHaveAccessibleDescription(
    /Your company’s admins can read this comment. Leave out sensitive details. No documents or screenshots are attached./,
  );
  await shot(page, "feedback-form");
  await productPill.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Bug report" })).toBeChecked();
  await page
    .getByLabel("Comment")
    .fill("The print preview cuts off the footer.");
  await shot(page, "send-feedback");
  let release!: () => void;
  const sending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    "**/feedback",
    async (route) => {
      await sending;
      await route.fulfill({ status: 503, json: {} });
    },
    { times: 1 },
  );
  await button(page, "Submit feedback").click();
  await expect(button(page, "Sending…")).toBeDisabled();
  await expect(field).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeVisible();
  await shot(page, "feedback-sending");
  release();
  await expect(page.getByRole("alert")).toContainText(
    "We couldn’t send your feedback.",
  );
  await expect(field).toHaveValue("The print preview cuts off the footer.");
  await shot(page, "feedback-error");
  const product = page.waitForRequest("**/feedback");
  await button(page, "Submit feedback").click();
  expect((await product).postDataJSON()).toEqual({
    kind: "bug",
    comment: "The print preview cuts off the footer.",
  });
  await expect(page.getByText("Feedback sent")).toBeVisible();
  await shot(page, "feedback-sent");
  // The four projects share a demo company. Find this project's own submission.
  const longComment = (
    {
      "1440-light":
        "Could we pin the most useful filters in the sidebar? I often switch between a small set of views and have to select the same options each time. A shortcut for returning to my last view would also help when working on mobile.\n\nIt would be useful to have a quick way to clear those filters, too.",
      "1440-dark":
        "A keyboard shortcut for opening search would save me a few steps when looking up a policy. I switch between the document list and search throughout the day, and would love to keep my hands on the keyboard.\n\nCould the shortcut appear beside the search field?",
      "390-light":
        "Could you make it easier to switch between a citation and the answer on a phone? I often open several references while reading and have to scroll to find my place again.\n\nReturning to the citation I tapped would be a big help.",
      "390-dark":
        "I often check several documents on the way to a meeting. It would help to see which ones have changed since I last opened the list, especially when the titles are similar.\n\nCould you add a way to sort by the last update?",
    } as Record<string, string>
  )[info.project.name];
  await button(page, "Send feedback").click();
  await field.fill(longComment);
  await expect(page.getByText(longComment.length + " / 2000")).toBeVisible();
  await button(page, "Submit feedback").click();
  await expect(page.getByText("Feedback sent")).toBeVisible();
  const adminContext = await browser.newContext(contextOptions);
  const admin = await adminContext.newPage();
  await demo(admin, "acme-admin");
  const inbox = /\/admin\/feedback\?/;
  let fail!: () => void;
  const loading = new Promise<void>((resolve) => {
    fail = resolve;
  });
  await admin.route(inbox, async (route) => {
    await loading;
    await route.fulfill({ status: 503, json: {} });
  });
  await admin.goto("/administration/feedback");
  await expect(admin.getByText("Loading feedback")).toBeAttached();
  await shot(admin, "feedback-loading");
  fail();
  await expect(admin.getByRole("alert")).toContainText(
    "We couldn’t load these records.",
  );
  await shot(admin, "feedback-load-error");
  await admin.unroute(inbox);
  const list = admin.waitForResponse(inbox);
  await button(admin, "Try again").click();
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
  const row = admin.getByRole("article").filter({ hasText: comment });
  await expect(row).toBeVisible();
  await expect(admin.getByText(/118,450|salary band|salary.txt/)).toHaveCount(
    0,
  );
  await shot(admin, "feedback", true);
  await admin.screenshot({
    path: folder + "admin-feedback.png",
    animations: "disabled",
  });
  const suggestion = admin
    .getByRole("article", { name: "Product feedback" })
    .filter({ hasText: longComment.slice(0, 48) });
  const ending = longComment.slice(-20);
  const expand = suggestion.getByRole("button", { name: "Expand" });
  await expand.click();
  await expect(suggestion).toContainText(ending);
  await shot(admin, "feedback-expanded");
  await suggestion.getByRole("button", { name: "Show less" }).click();
  await expect(suggestion).not.toContainText(ending);
  const details = suggestion.getByRole("button", { name: "Details" });
  await details.press("Enter");
  const drawer = admin.getByRole("dialog", { name: "Feedback details" });
  await expect(drawer).toContainText(longComment);
  await shot(admin, "feedback-details");
  await admin.keyboard.press("Escape");
  await expect(details).toBeFocused();
  await expect(suggestion.getByLabel("Review status")).toHaveValue("new");
  const suggestionRecord = records.items.find(
    (item: { comment: string }) => item.comment === longComment,
  );
  const review = suggestion.getByLabel("Review status");
  const reviewUrl = "**/admin/feedback/" + suggestionRecord.id;
  await admin.route(
    reviewUrl,
    (route) => route.fulfill({ status: 503, json: {} }),
    { times: 1 },
  );
  const restored = admin.waitForResponse(inbox);
  await review.selectOption("reviewed");
  await restored;
  await expect(admin.getByRole("alert")).toContainText(
    "We couldn’t update the status.",
  );
  await expect(review).toHaveValue("new");
  await admin.evaluate(() => window.scrollTo(0, 0));
  await shot(admin, "feedback-update-error");
  const reviewed = admin.waitForResponse(reviewUrl);
  await review.selectOption("reviewed");
  const response = await reviewed;
  expect(response.status()).toBe(204);
  expect(response.request().method()).toBe("PATCH");
  expect(response.request().postDataJSON()).toEqual({ status: "reviewed" });
  await expect(review).toBeEnabled();
  await expect(review).toHaveValue("reviewed");
  await expect(admin.getByRole("alert")).toHaveCount(0);
  await shot(admin, "feedback-reviewed");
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
  await shot(admin, "feedback-filtered");
  await admin.getByRole("combobox", { name: "Category" }).selectOption("bug");
  await expect(admin.getByText("No feedback yet")).toBeVisible();
  await shot(admin, "feedback-empty");
  await button(admin, "Clear filters").click();
  await expect(row).toBeVisible();
  await adminContext.close();
});
