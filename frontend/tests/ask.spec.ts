import { test, expect, type Page } from "@playwright/test";

const question = "What is the annual leave allowance?";
const quote = "The annual leave allowance is 24 working days.";
const empty = "No information found";
const source = /Source 1.*Leave policy.txt/;

async function signIn(page: Page, name: string, slug: string) {
  await page.goto("/sign-in");
  await page.getByLabel("Company slug").fill(slug);
  await page.getByLabel("Work email").fill(name + "@example.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.ASK_TEST_PASSWORD!);
  const login = page.waitForResponse("**/auth/login");
  const me = page.waitForResponse("**/auth/me");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ask" })).toBeVisible();
  return {
    id: (await (await me).json()).user_id,
    bearer: "Bearer " + (await (await login).json()).access_token,
  };
}

async function send(page: Page) {
  const box = page.getByLabel("Your question");
  await box.fill(question);
  const response = page.waitForResponse("**/rag/query");
  await box.press("Enter");
  expect((await response).ok()).toBe(true);
  await expect(box).toHaveValue("");
  return (await response).request();
}

test("HR, employee and admin access, revoke then ask again with the same session", async ({
  browser,
  page,
  request,
}, info) => {
  const slug = "studio-" + info.project.name;
  const hr = await browser.newPage();
  const admin = await browser.newPage();
  await signIn(hr, "hr", slug);
  await send(hr);
  const citation = hr.getByRole("button", { name: source });
  await expect(
    hr
      .getByRole("article")
      .getByText("Confidential", { exact: true })
      .filter({ visible: true }),
  ).toBeVisible();
  await citation.click();
  const drawer = hr.getByRole("dialog");
  await expect(drawer.getByText("Confidential")).toBeVisible();
  await expect(drawer.locator("mark")).toHaveText(quote);
  if (hr.viewportSize()!.width === 390) {
    expect(await drawer.boundingBox()).toMatchObject({
      x: 0,
      y: 0,
      width: 390,
      height: 844,
    });
  }
  await hr.keyboard.press("Escape");
  await expect(citation).toBeFocused();
  await hr.getByLabel("Account menu").click();
  await hr.getByRole("menuitem", { name: "Sign out", exact: true }).click();
  await expect(hr).toHaveURL("/sign-in");
  await hr.close();

  const manager = await signIn(admin, "admin", slug);
  await send(admin);
  await expect(admin.getByText(empty)).toBeVisible();
  await expect(admin.getByText(quote)).toHaveCount(0);

  const employee = await signIn(page, "employee", slug);
  const before = await send(page);
  await expect(page.getByText(empty)).toBeVisible();
  const api = "http://127.0.0.1:8011";
  const headers = { Authorization: manager.bearer };
  const listing = await request.get(api + "/admin/documents", { headers });
  expect(listing.ok()).toBe(true);
  const [doc] = await listing.json();
  expect(doc.can_read).toBe(false);
  const grant =
    api + "/documents/" + doc.document_id + "/grants/users/" + employee.id;
  expect(
    (await request.put(grant, { headers, data: { confirm: true } })).status(),
  ).toBe(200);
  await send(page);
  await expect(page.getByRole("button", { name: source })).toBeVisible();
  await expect(page.getByText(quote, { exact: true }).first()).toBeVisible();
  expect((await request.delete(grant, { headers })).status()).toBe(200);
  const after = await send(page);
  expect(after.headers().authorization === before.headers().authorization).toBe(
    true,
  );
  await expect(page.getByText(empty)).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(1);
  await expect(page.getByRole("article")).not.toContainText(
    /access|permission|restricted|hidden|confidential/i,
  );
  await expect(page.getByText(quote)).toHaveCount(0);
  await expect(page.getByRole("button", { name: source })).toHaveCount(0);
  await expect(page.locator("dialog")).not.toContainText("Leave policy.txt");
  expect(
    await page.evaluate(() => localStorage.length + sessionStorage.length),
  ).toBe(0);
  await page.reload();
  await expect(page.getByText("Example questions")).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(0);
  await admin.close();
});
