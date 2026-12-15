import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
async function signIn(page: Page, slug: string, account: string) {
  await page.goto("/sign-in");
  await page.getByLabel("Company slug").fill(slug);
  await page.getByLabel("Work email").fill(account + "@example.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.ASK_TEST_PASSWORD!);
  const login = page.waitForResponse("**/auth/login");
  await button(page, "Sign in").click();
  await expect(page.getByLabel("Your question")).toBeVisible();
  return "Bearer " + (await (await login).json()).access_token;
}

async function visit(page: Page, name: string) {
  if (page.viewportSize()!.width === 390)
    await button(page, "Navigation").click();
  await page.getByRole("link", { name, exact: true }).click();
  await expect(
    page.getByRole("heading", { level: 1, name, exact: true }),
  ).toBeVisible();
}

test("Non-admins receive HTTP 403 from every administration API", async ({
  page,
  request,
}, info) => {
  const slug = "office-" + info.project.name;
  const api = "http://127.0.0.1:8011";
  const login = await request.post(api + "/auth/login", {
    data: {
      company_slug: slug,
      email: "admin@example.test",
      password: process.env.ASK_TEST_PASSWORD,
    },
  });
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
  };
  const [doc] = await (
    await request.get(api + "/admin/documents", { headers })
  ).json();
  const [role] = await (
    await request.get(api + "/admin/roles", { headers })
  ).json();
  const user = (
    await (await request.get(api + "/admin/users", { headers })).json()
  ).find((u: { email: string }) => u.email === "employee@example.test");
  const bearer = await signIn(page, slug, "employee");
  await expect(page.getByRole("link", { name: "People" })).toHaveCount(0);
  await page.goto("/administration/people");
  await expect(
    page.getByRole("heading", { name: "Access denied" }),
  ).toBeVisible();
  const routes: [string, string, object?][] = [
    ["GET", "/admin/overview"],
    ["GET", "/admin/users"],
    ["GET", "/admin/roles"],
    ["GET", "/admin/roles/" + role.id],
    ["GET", "/admin/documents"],
    ["GET", "/admin/security"],
    ["GET", "/admin/ai"],
    ["GET", "/admin/usage"],
    ["PUT", "/admin/ai", { allow_external_ai: true }],
    ["GET", "/admin/activity"],
    ["GET", "/audit/documents/" + doc.document_id],
    ["GET", "/audit/documents/" + doc.document_id + "/export.csv"],
    ["PATCH", "/admin/security", { require_admin_mfa: true }],
    ["POST", "/admin/roles", { name: "design" }],
    ["PATCH", "/admin/roles/" + role.id, { name: "editor" }],
    ["DELETE", "/admin/roles/" + role.id],
    ["POST", "/admin/invitations", { email: "invite@example.test" }],
    ["PATCH", "/admin/users/" + user.id, { is_active: false }],
    ["PUT", `/admin/users/${user.id}/roles/${role.id}`],
    ["DELETE", `/admin/users/${user.id}/roles/${role.id}`],
    [
      "POST",
      `/admin/documents/${doc.document_id}/approvals/example/approve`,
      { confirm: true },
    ],
  ];
  for (const [method, path, data] of routes) {
    const res = await request.fetch(api + path, {
      method,
      data,
      headers: { Authorization: bearer, "X-Role": "admin" },
    });
    expect(res.status(), method + " " + path).toBe(403);
  }
});

test("Administration gallery and WCAG AA", async ({ page }, info) => {
  const shot = async (name: string) => {
    await page.evaluate(() => document.fonts.ready);
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: "screenshots/" + info.project.name + "/admin-" + name + ".png",
      animations: "disabled",
    });
    expect
      .soft(
        await page.evaluate(() => document.documentElement.scrollWidth),
        name,
      )
      .toBeLessThanOrEqual(page.viewportSize()!.width);
    const axe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect
      .soft(
        axe.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
        name,
      )
      .toEqual([]);
  };
  const dialog = page.getByRole("dialog");
  await signIn(page, "office-" + info.project.name, "admin");
  const overview = page.waitForResponse("**/admin/overview");
  const recent = page.waitForResponse("**/admin/activity?limit=5");
  await visit(page, "Overview");
  await page.getByText("Active users").waitFor();
  await page.getByRole("table").waitFor();
  const totals = await (await overview).json();
  for (const [label, value] of [
    ["Active users", totals.users],
    ["Documents", totals.documents],
    ["Queries this week", totals.queries],
    ["Alerts · 30 days", totals.alerts],
  ]) {
    await expect(
      page.getByRole("main").getByRole("link", { name: new RegExp(label) }),
    ).toContainText(value.toLocaleString());
  }
  const events = await (await recent).json();
  const breakdown = page.getByRole("region", { name: "Action breakdown" });
  await expect(breakdown).toContainText(
    "Latest " + events.items.length + " events",
  );
  await shot("overview");
  // Hold the first page while we check loading, then exercise a retry against the real API.
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/admin/users?**", async (route) => {
    await ready;
    await route.fulfill({ status: 503, json: {} });
  });
  await visit(page, "People");
  await expect(page.getByText("Loading people")).toBeAttached();
  await shot("people-loading");
  release();
  await expect(page.getByRole("alert")).toContainText(
    "We couldn’t load these records.",
  );
  await shot("people-error");
  await page.unroute("**/admin/users?**");
  await button(page, "Try again").click();
  const employee = button(page, "Manage employee@example.test");
  await employee.waitFor();
  await shot("people");
  const all = page.getByRole("radio", { name: "All", exact: true });
  await expect(all).toBeChecked();
  await expect(page.getByRole("radio", { name: "Invited" })).toHaveCount(0);
  await all.press("ArrowRight");
  await expect(
    page.getByRole("radio", { name: "Active", exact: true }),
  ).toBeChecked();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("No people match your search")).toBeVisible();
  await shot("people-empty");
  await button(page, "Clear filters").click();
  await expect(page.getByLabel("Search people")).toBeFocused();
  await expect(all).toBeChecked();
  const employeeId = page.getByRole("button", {
    name: /User ID for .*employee@example\.test/,
  });
  await employeeId.click();
  await expect(page.getByText("User ID", { exact: true })).toBeVisible();
  await employeeId.click();
  await button(page, "Invite person").click();
  await shot("invite");
  await page.keyboard.press("Escape");
  await employee.press("Enter");
  const manage = page.getByRole("menuitem", { name: "Manage access" });
  await expect(manage).toBeFocused();
  await shot("people-menu");
  await page.keyboard.press("ArrowDown");
  await expect(
    page.getByRole("menuitem", { name: "Deactivate account" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(employee).toBeFocused();
  await employee.click();
  await manage.click();
  await expect(
    dialog.getByRole("heading", { name: "Manage access" }),
  ).toBeVisible();
  await shot("manage");
  await button(page, "Deactivate account").click();
  await shot("confirm");
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("dialog", { name: "Deactivate account?" }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(employee).toBeFocused();
  await visit(page, "Roles");
  await button(page, "Details for hr").waitFor();
  await expect(page.getByRole("article", { name: "admin" })).toContainText(
    "Reserved role",
  );
  await expect(button(page, "Rename admin")).toHaveCount(0);
  await expect(button(page, "Delete admin")).toHaveCount(0);
  await shot("roles");
  const search = page.getByLabel("Search roles");
  await search.fill("HR");
  await expect(button(page, "Details for hr")).toBeVisible();
  await expect(button(page, "Details for admin")).toHaveCount(0);
  await button(page, "Role ID for hr").click();
  await expect(page.getByText("Role ID", { exact: true })).toBeVisible();
  await shot("role-filter");
  await button(page, "Role ID for hr").click();
  await search.fill("missing role");
  await expect(page.getByText("No matching roles")).toBeVisible();
  await shot("roles-empty");
  await button(page, "Clear search").click();
  await expect(search).toBeFocused();
  await expect(button(page, "Details for admin")).toBeVisible();
  const hr = button(page, "Details for hr");
  await hr.press("Enter");
  await dialog.getByText("Leave policy.txt").waitFor();
  await expect(dialog.getByText("hr@example.test")).toBeVisible();
  await expect(
    dialog.getByRole("listitem").filter({ hasText: "Leave policy.txt" }),
  ).toContainText("Read");
  await shot("role-details");
  await page.keyboard.press("Escape");
  await expect(hr).toBeFocused();
  await button(page, "Delete hr").click();
  await expect(dialog).toContainText(
    "First remove 1 member and 1 document grant.",
  );
  await shot("role-in-use");
  await button(page, "Cancel").click();
  await expect(hr).toBeVisible();
  await visit(page, "Document activity");
  await page.getByLabel("Document", { exact: true }).waitFor();
  await shot("choose");
  await page
    .getByLabel("Document", { exact: true })
    .selectOption({ label: "Leave policy.txt" });
  await page.getByText("View query").click();
  await expect(button(page, "View query")).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  await shot("document");
  await page.getByLabel("Date range").selectOption("custom");
  await shot("custom");
  await page.getByLabel("From (UTC)").fill("2000-01-01");
  await page.getByLabel("Through (UTC)").fill("2000-01-02");
  await expect(page.getByText("No retrievals in this period")).toBeVisible();
  await expect(button(page, "Export CSV")).toBeDisabled();
  await shot("empty");
  await page.getByLabel("Date range").selectOption("90");
  await expect(page.getByText("View query")).toBeVisible();
  await page.getByLabel("Date range").selectOption("7");
  const file = page.waitForEvent("download");
  await button(page, "Export CSV").click();
  expect((await file).suggestedFilename()).toBe("document-activity.csv");
  await visit(page, "Admin activity");
  await page
    .getByText("Exported document activity", { exact: true })
    .last()
    .waitFor();
  await expect(page.getByLabel("Filter by action")).toHaveCSS("height", "44px");
  await shot("activity");
  if (page.viewportSize()!.width === 1440) {
    const size = page.viewportSize()!;
    await page.setViewportSize({ ...size, height: 480 });
    const header = page.getByRole("columnheader", { name: "Time (UTC)" });
    await page
      .getByRole("table")
      .evaluate((table) =>
        window.scrollTo(
          0,
          table.getBoundingClientRect().top + window.scrollY + 60,
        ),
      );
    await expect
      .poll(async () => (await header.boundingBox())?.y)
      .toBeCloseTo(0, 0);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.setViewportSize(size);
  }
  const detail = page
    .getByRole("row")
    .filter({ hasText: "Exported document activity" })
    .getByRole("button", { name: /Event details for target/ })
    .first();
  await detail.press("Enter");
  await expect(detail).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByText("Event ID", { exact: true })).toBeVisible();
  await shot("event");
  await detail.press("Space");
  await expect(detail).toHaveAttribute("aria-expanded", "false");
  await page
    .getByLabel("Filter by action")
    .selectOption("audit.document_export");
  await expect(
    page.getByRole("table").getByText("Exported document activity"),
  ).toHaveCount(1);
  await visit(page, "Security");
  await expect(
    page.getByRole("heading", { name: "Company usage" }),
  ).toBeVisible();
  for (const label of ["Allow external AI", "Block external AI"]) {
    await button(page, label).click();
    await dialog.getByRole("button", { name: label, exact: true }).click();
    await expect(dialog).not.toBeVisible();
  }
  await expect(button(page, "Allow external AI")).toBeVisible();
  await page.getByText("Dropped result", { exact: true }).waitFor();
  const policyNotice = page
    .getByRole("status")
    .filter({ hasText: "External AI policy updated" });
  await expect(policyNotice).toBeVisible();
  await page
    .getByRole("heading", { name: /^Alerts/ })
    .evaluate((el) => el.scrollIntoView());
  await expect(policyNotice).toBeInViewport();
  const bottom = await policyNotice.evaluate(
    (el) => el.getBoundingClientRect().bottom,
  );
  const alertsTop = await page
    .getByRole("table")
    .evaluate((el) => el.getBoundingClientRect().top);
  expect(bottom).toBeLessThanOrEqual(alertsTop);
  await shot("policy-updated");
  await expect(page.getByText("External AI policy updated")).toBeHidden({
    timeout: 8000,
  });
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("security");
  if (page.viewportSize()!.width === 390) {
    await page
      .getByRole("region", { name: "Company usage" })
      .evaluate((el) => el.scrollIntoView());
    await shot("usage");
  }
  const requestDetails = page
    .getByRole("button", { name: /Request ID for/ })
    .first();
  await requestDetails.click();
  await expect(page.getByText("Request ID", { exact: true })).toBeVisible();
  await page
    .getByRole("heading", { name: /^Alerts/ })
    .evaluate((el) => el.scrollIntoView());
  await shot("alerts");
  await page.getByLabel("Filter alerts").selectOption("login");
  await expect(page.getByText("Sign-in blocked")).toBeVisible();
  await button(page, "Require for admins").click();
  await shot("policy");
  await page.keyboard.press("Escape");

  // Delay just the role list, then exercise retry against the isolated API.
  let finishLoading!: () => void;
  const pendingRoles = new Promise<void>((resolve) => {
    finishLoading = resolve;
  });
  const listPath = "**/admin/roles?**";
  await page.route(listPath, async (route) => {
    await pendingRoles;
    await route.fulfill({ status: 503, json: {} });
  });
  await visit(page, "Roles");
  await expect(page.getByText("Loading roles")).toBeAttached();
  await shot("roles-loading");
  finishLoading();
  await expect(page.getByRole("alert")).toContainText(
    "We couldn’t load these records.",
  );
  await shot("roles-error");
  await page.unroute(listPath);
  await button(page, "Try again").click();
  await expect(hr).toBeVisible();
  const confirm = (name: string) =>
    page
      .getByRole("dialog")
      .last()
      .getByRole("button", { name, exact: true })
      .click();
  await button(page, "Create role").click();
  await page.getByLabel("Role name").fill("operations");
  await shot("create");
  await confirm("Create role");
  await expect(page.getByText("Role created")).toBeVisible();
  await button(page, "Dismiss").click();
  await button(page, "Details for operations").click();
  await expect(dialog.getByText(/No members yet/)).toBeVisible();
  await expect(dialog.getByText(/No document grants/)).toBeVisible();
  await shot("role-unused");
  await page.keyboard.press("Escape");
  await button(page, "Rename operations").click();
  await page.getByLabel("Role name").fill("support");
  await shot("role-rename");
  await confirm("Save name");
  await expect(button(page, "Details for support")).toBeVisible();

  await visit(page, "People");
  await button(page, "Invite person").click();
  await page.getByLabel("Work email").fill("invited@example.test");
  await confirm("Send invitation");
  await expect(page.getByText("Invitation sent")).toBeVisible();
  await page.getByLabel("Search people").fill("employee");
  await expect(button(page, "Manage hr@example.test")).toHaveCount(0);
  await employee.click();
  await manage.click();
  await page.getByLabel("Role to assign").selectOption({ label: "support" });
  await button(page, "Assign").click();
  await confirm("Assign role");
  await button(page, "Remove support").click();
  await confirm("Remove role");
  await expect(button(page, "Remove support")).toHaveCount(0);
  await button(page, "Deactivate account").click();
  await confirm("Deactivate");
  await expect(button(page, "Reactivate account")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("Invitation sent")).toBeHidden();
  await page
    .getByText("Account deactivated", { exact: true })
    .waitFor({ state: "hidden" });
  await page
    .getByRole("group", { name: "Account status on this page" })
    .getByText("Disabled", { exact: true })
    .click();
  await expect(page.getByRole("radio", { name: "Disabled" })).toBeChecked();
  await expect(
    page.getByRole("table").getByText("Disabled", { exact: true }),
  ).toBeVisible();
  await shot("people-disabled");
  await employee.click();
  await page.getByRole("menuitem", { name: "Reactivate account" }).click();
  await expect(
    dialog.getByText("employee@example.test will be able to sign in again."),
  ).toBeVisible();
  await button(page, "Cancel").click();
  await employee.click();
  await manage.click();
  await button(page, "Reactivate account").click();
  await confirm("Reactivate");
  await expect(button(page, "Deactivate account")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Search people")).toBeFocused();
  await visit(page, "Roles");
  await button(page, "Delete support").click();
  await expect(dialog).toContainText(
    "This permanently removes the role “support”. It has no members or document grants.",
  );
  await shot("role-delete");
  await confirm("Delete role");
  await expect(page.getByText("Role deleted")).toBeVisible();
  await visit(page, "Security");
  await button(page, "Require for admins").click();
  await confirm("Require for admins");
  await expect(page).toHaveURL("/sign-in");
});
