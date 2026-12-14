import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function documents(page: Page, account: string, company: string) {
  await page.goto("/sign-in");
  await page.getByLabel("Company slug").fill(company);
  await page.getByLabel("Work email").fill(account + "@example.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.ASK_TEST_PASSWORD!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByLabel("Your question").waitFor();
  if (page.viewportSize()!.width === 390)
    await page.getByRole("button", { name: "Navigation" }).click();
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByRole("heading", { name: "Documents" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Upload document" }),
  ).toBeVisible();
}

const file = (page: Page, name: string) =>
  page.getByRole("button", { name: new RegExp(name) });
const dialog = (page: Page) => page.getByRole("dialog").last();
const button = (page: Page, name: string) =>
  dialog(page).getByRole("button", { name, exact: true });
const close = (page: Page) => button(page, "Close").click();
async function search(page: Page, name: string) {
  const response = page.waitForResponse(
    (res) =>
      res.url().endsWith("/documents/browse") &&
      res.request().postDataJSON().search === name,
  );
  await page.getByLabel("Search documents").fill(name);
  await response;
}

// Hold one real request until the transient UI has been checked and captured.
async function holdRequest(page: Page, path: string) {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    path,
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  return release;
}

test("Documents gallery, upload, sharing, revoke then ask again and admin metadata", async ({
  page,
  browser,
}, info) => {
  const company = "library-" + info.project.name;
  const employee = await (await browser.newContext()).newPage();
  const admin = await (await browser.newContext()).newPage();
  const mobile = page.viewportSize()!.width === 390;
  const shot = async (name: string, target = page) => {
    await target.evaluate(() => document.fonts.ready);
    await target.mouse.move(0, 0);
    await target.screenshot({
      path: "screenshots/" + info.project.name + "/documents-" + name + ".png",
      animations: "disabled",
    });
    expect
      .soft(
        await target.evaluate(() => document.documentElement.scrollWidth),
        name,
      )
      .toBeLessThanOrEqual(target.viewportSize()!.width);
    const axe = await new AxeBuilder({ page: target })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect
      .soft(
        axe.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
        name,
      )
      .toEqual([]);
  };

  await documents(page, "hr", company);
  await expect(page.getByText("1–10 of 12")).toBeVisible();
  const table = page.getByRole("table", { name: "Documents" });
  if (mobile) {
    await expect(table).toHaveCount(0);
    await expect(page.getByLabel("Sort by")).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Owned by.*Updated/ }),
    ).toHaveCount(10);
  } else {
    await expect(table.getByRole("row")).toHaveCount(11);
    await expect(
      table.getByRole("columnheader", { name: "Updated" }),
    ).toHaveAttribute("aria-sort", "descending");
    await expect(page.getByLabel("Sort by")).toBeHidden();
  }
  await shot("list");
  const resumeBrowse = await holdRequest(page, "**/documents/browse");
  await page.getByLabel("Next page").click();
  await expect(
    page.getByRole("status").filter({ hasText: "Loading documents" }),
  ).toBeAttached();
  await expect(
    page.getByRole("button", { name: "Upload document" }),
  ).toHaveCount(0);
  await shot("loading");
  resumeBrowse();
  await expect(page.getByText("11–12 of 12")).toBeVisible();
  await page.getByLabel("Previous page").click();
  if (mobile) await page.getByLabel("Sort by").selectOption("name");
  else await page.getByRole("button", { name: "Name", exact: true }).click();
  await expect(file(page, "Benefits guide")).toBeVisible();
  await page.getByLabel("Filter by classification").selectOption("public");
  await expect(page.getByText("1–4 of 4")).toBeVisible();
  await page.getByLabel("Filter by status").selectOption("failed");
  await expect(page.getByText("No matching documents")).toBeVisible();
  await shot("empty");
  await page.getByText("Clear search and filters").click();
  await page.getByRole("button", { name: "Upload document" }).click();
  const input = page.locator('input[type="file"]');
  await expect(page.getByRole("radio", { name: /Confidential/ })).toBeChecked();
  await shot("upload");
  await input.setInputFiles({
    name: "file.png",
    mimeType: "image/png",
    buffer: Buffer.from("image"),
  });
  await expect(page.getByRole("alert")).toContainText("PDF or TXT");
  await input.setInputFiles({
    name: "large.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.alloc(5242881),
  });
  await expect(page.getByRole("alert")).toContainText("exceeds");
  await expect(button(page, "Upload")).toBeDisabled();
  await input.setInputFiles({
    name: "Blank.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("   "),
  });
  await button(page, "Upload").click();
  await expect(dialog(page).getByText("Failed", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await shot("failed");
  await button(page, "Choose another file").click();
  const data = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.items.add(
      new File(["The relocation allowance is 850 dollars."], "Relocation.txt", {
        type: "text/plain",
      }),
    );
    return transfer;
  });
  await page
    .getByRole("button", { name: /Drop a file/ })
    .dispatchEvent("drop", { dataTransfer: data });
  await expect(dialog(page).getByText("Relocation.txt")).toBeVisible();
  const resumeUpload = await holdRequest(page, "**/documents/upload");
  await button(page, "Upload").click();
  await expect(button(page, "Uploading…")).toBeDisabled();
  await expect(button(page, "Cancel")).toBeDisabled();
  await expect(button(page, "Close")).toBeDisabled();
  await shot("uploading");
  resumeUpload();
  await expect(dialog(page).getByText("Ready", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await expect(dialog(page).getByRole("status")).toContainText(
    "Your document is ready for Ask.",
  );
  await shot("ready");
  await button(page, "Done").click();

  await search(page, "Relocation");
  await file(page, "Relocation.txt").click();
  await button(page, "Rename").click();
  await page.getByLabel("Document name").fill("Relocation benefits.txt");
  await button(page, "Save name").click();
  await expect(dialog(page).getByText("Relocation benefits.txt")).toBeVisible();
  await expect(
    dialog(page).getByRole("region", { name: "Document access" }),
  ).toContainText("No additional users or roles.");
  await shot("drawer");

  await documents(employee, "employee", company);
  await search(employee, "Relocation");
  await expect(employee.getByText("No matching documents")).toBeVisible();
  await documents(admin, "admin", company);
  await search(admin, "Relocation");
  await file(admin, "Relocation benefits").click();
  await expect(dialog(admin).getByText(/Metadata only/)).toBeVisible();
  await expect(button(admin, "Rename")).toBeVisible();
  await shot("admin", admin);
  await admin.getByLabel("Change classification").selectOption("public");
  await expect(admin.getByLabel("Reason for access")).toBeVisible();
  await expect(button(admin, "Change classification")).toBeDisabled();
  await shot("reason", admin);
  await button(admin, "Cancel").click();
  await admin.context().close();

  await button(page, "Add access").click();
  await page.getByLabel("Find recipient").fill("employee");
  await expect(button(page, "Add employee@example.test")).toBeVisible();
  await shot("picker");
  await button(page, "Add employee@example.test").click();
  await expect(
    dialog(page).getByText("1 person will gain access."),
  ).toBeVisible();
  await button(page, "Grant access").click();
  await expect(button(page, "Remove employee@example.test")).toBeVisible();
  await employee.reload();
  await file(employee, "Relocation benefits").click();
  await expect(dialog(employee).getByText("hr@example.test")).toBeVisible();
  for (const control of ["Rename", "Add access", "Delete document"])
    await expect(button(employee, control)).toHaveCount(0);
  await expect(employee.getByLabel("Change classification")).toHaveCount(0);
  await shot("reader", employee);
  await close(employee);
  if (mobile)
    await employee.getByRole("button", { name: "Navigation" }).click();
  await employee.getByRole("link", { name: "Ask", exact: true }).click();
  const ask = async () => {
    await employee
      .getByLabel("Your question")
      .fill("What is the relocation allowance?");
    await employee.getByLabel("Your question").press("Enter");
  };
  await ask();
  await expect(
    employee.getByRole("button", { name: /Source 1.*Relocation/ }),
  ).toBeVisible();
  await button(page, "Remove employee@example.test").click();
  await expect(
    dialog(page).getByText("1 person will lose access."),
  ).toBeVisible();
  await shot("confirm");
  await button(page, "Remove grant").click();
  await expect(button(page, "Add access")).toBeVisible();
  await expect(button(page, "Remove employee@example.test")).toHaveCount(0);
  await ask();
  await expect(
    employee.getByText("No information found", { exact: true }),
  ).toBeVisible();
  await employee.context().close();

  await button(page, "Add access").click();
  await page.getByLabel("Recipient type").selectOption("roles");
  await button(page, "Add employee").click();
  await button(page, "Grant access").click();
  await button(page, "Remove employee").click();
  await button(page, "Remove grant").click();
  await expect(
    dialog(page).getByText("No additional users or roles."),
  ).toBeVisible();
  await expect(button(page, "Remove employee")).toHaveCount(0);
  await page.getByLabel("Change classification").selectOption("internal");
  await expect(
    dialog(page).getByText("2 people will gain access."),
  ).toBeVisible();
  await button(page, "Change classification").click();
  await expect(
    dialog(page).locator("dd").getByText("Internal", { exact: true }),
  ).toBeVisible();
  await button(page, "Delete document").click();
  await expect(
    dialog(page).getByText("3 people will lose access."),
  ).toBeVisible();
  await shot("delete");
  await button(page, "Delete document").click();
  await expect(page.getByText("No matching documents")).toBeVisible();
  await expect(page.getByText("Document deleted.")).toBeVisible();
});
